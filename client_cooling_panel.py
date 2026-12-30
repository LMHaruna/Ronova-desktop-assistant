"""Desktop settings and process supervision for GPU cooling."""

import json
from pathlib import Path
import sys
import time

from PySide6.QtCore import QPointF, QProcess, QRectF, Qt, QTimer, Signal
from PySide6.QtGui import QColor, QPainter, QPainterPath, QPen
from PySide6.QtWidgets import (QHBoxLayout, QLabel, QPushButton, QScrollArea,
                               QSpinBox, QToolButton, QVBoxLayout, QWidget)

from client_gpu_cooling import (DEFAULT_CURVE, DRIVER_HANDOFF_TEMPERATURE, MAX_CURVE_TEMPERATURE,
                                MIN_CURVE_TEMPERATURE, MIN_SPEED, TEMPERATURE_LIMIT,
                                configured_speed, validate_curve)
from client_theme import COLORS, themed
from client_settings_views import AppearanceChoice


def extend_curve_draft(points):
    """Extend older profiles in the editor without overwriting the applied curve."""
    draft = list(points)
    temperature,speed = draft[0]
    if temperature>MIN_CURVE_TEMPERATURE and len(draft)<12:
        if temperature==40 and speed==MIN_SPEED:
            draft[0] = (temperature,min(MIN_SPEED+5,draft[1][1]))
        draft.insert(0,(MIN_CURVE_TEMPERATURE,MIN_SPEED))
    if draft[-1][0]<MAX_CURVE_TEMPERATURE and len(draft)<12:
        draft.append((MAX_CURVE_TEMPERATURE,100))
    return tuple(draft)


class CurvePlot(QWidget):
    dragged = Signal(int,int,int)
    selected = Signal(int)

    def __init__(self):
        super().__init__()
        self.setMinimumHeight(206)
        self.setAccessibleName('显卡风扇曲线，控制点可拖动，也可在下方输入数值')
        self.setToolTip(f'曲线可编辑至 {MAX_CURVE_TEMPERATURE}°C。达到 {TEMPERATURE_LIMIT}°C 时全速，'
                        f'达到 {DRIVER_HANDOFF_TEMPERATURE}°C 时交回驱动。')
        self.points = DEFAULT_CURVE
        self.index = 0
        self.drag_index = None

    def chart(self):
        return QRectF(46,13,max(1,self.width()-70),max(1,self.height()-49))

    def position(self, temperature, speed):
        area = self.chart()
        span = MAX_CURVE_TEMPERATURE-MIN_CURVE_TEMPERATURE
        return QPointF(area.left()+(temperature-MIN_CURVE_TEMPERATURE)*area.width()/span,
                       area.bottom()-(speed-MIN_SPEED)*area.height()/70)

    def paintEvent(self, _event):
        painter = QPainter(self)
        painter.setRenderHint(QPainter.RenderHint.Antialiasing)
        painter.setRenderHint(QPainter.RenderHint.TextAntialiasing)
        area = self.chart()
        guard = self.position(TEMPERATURE_LIMIT,MIN_SPEED).x()
        painter.fillRect(QRectF(guard,area.top(),area.right()-guard,area.height()),QColor(COLORS['elevated']))
        for speed in (30, 50, 75, 100):
            p = self.position(20,speed)
            painter.setPen(QColor(COLORS['border']))
            painter.drawLine(p,QPointF(area.right(),p.y()))
            painter.setPen(QColor(COLORS['muted']))
            painter.drawText(QPointF(3,p.y()+4),f'{speed}%')
        for temp in (20, 40, 60, 70, 80, 100):
            p = self.position(temp,MIN_SPEED)
            painter.setPen(QColor(COLORS['muted']))
            label = f'{temp}°C' if temp==MAX_CURVE_TEMPERATURE else str(temp)
            width = painter.fontMetrics().horizontalAdvance(label)
            painter.drawText(QPointF(p.x()-width/2,area.bottom()+19),label)
        painter.setPen(QPen(QColor(COLORS['primary']),2))
        path = QPainterPath(self.position(MIN_CURVE_TEMPERATURE,self.points[0][1]))
        for point in self.points:
            path.lineTo(self.position(*point))
        path.lineTo(self.position(MAX_CURVE_TEMPERATURE,self.points[-1][1]))
        painter.drawPath(path)
        for index,point in enumerate(self.points):
            painter.setBrush(QColor(COLORS['primary'] if index==self.index else COLORS['surface']))
            radius = 6 if index==self.index else 4
            painter.drawEllipse(self.position(*point),radius,radius)

    def mousePressEvent(self, event):
        if event.button()!=Qt.MouseButton.LeftButton:
            return
        distances = [(event.position()-self.position(*point)).manhattanLength() for point in self.points]
        index = min(range(len(distances)),key=distances.__getitem__)
        if distances[index]<=13:
            self.drag_index = index
            self.selected.emit(index)

    def mouseMoveEvent(self, event):
        if self.drag_index is None:
            return
        area = self.chart()
        p = event.position()
        span = MAX_CURVE_TEMPERATURE-MIN_CURVE_TEMPERATURE
        temp = round(MIN_CURVE_TEMPERATURE+(p.x()-area.left())*span/area.width())
        speed = round(MIN_SPEED+(area.bottom()-p.y())*70/area.height())
        self.dragged.emit(self.drag_index,temp,speed)

    def mouseReleaseEvent(self, _event):
        self.drag_index = None


class CoolingPanel(QWidget):
    def __init__(self, root, header):
        super().__init__()
        self.config = root/'config/gpu-fan-curve.json'
        self.lease = root/'data/gpu-fan-lease.json'
        self.draft = self.saved = DEFAULT_CURVE
        self.enabled = True
        self.latest = {}
        self.worker_status = self.save_error = ''
        self.recovering = self.stopping = self.closing = False
        self.last_output = 0.
        layout = QVBoxLayout(self)
        layout.setContentsMargins(0,0,0,0)
        layout.addWidget(header)
        scroll = QScrollArea(widgetResizable=True)
        scroll.setHorizontalScrollBarPolicy(Qt.ScrollBarPolicy.ScrollBarAlwaysOff)
        body = QWidget()
        scroll.setWidget(body)
        layout.addWidget(scroll,1)
        form = QVBoxLayout(body)
        form.setContentsMargins(16,8,16,14)
        self.status = QLabel()
        self.status.setWordWrap(True)
        self.telemetry = QLabel()
        self.telemetry.setWordWrap(True)
        self.status.hide()
        self.telemetry.hide()
        form.addWidget(self.status)
        form.addWidget(self.telemetry)
        self.plot = CurvePlot()
        form.addWidget(self.plot)
        self.plot.dragged.connect(self.edit_point)
        fields = QHBoxLayout()
        self.setStyleSheet(themed('''
            QSpinBox { background:$elevated;color:$text;border:1px solid $border;border-radius:8px;padding:6px 20px 6px 8px; }
            QSpinBox:focus { border-color:$focus; }
            QSpinBox::up-button,QSpinBox::down-button { border:0;background:transparent;width:18px; }
        '''))
        self.point = AppearanceChoice()
        self.point.setAccessibleName('选择曲线控制点')
        self.temperature = QSpinBox(suffix=' °C')
        self.temperature.setAccessibleName('控制点温度')
        self.speed = QSpinBox(minimum=MIN_SPEED,maximum=100,suffix=' %')
        self.speed.setAccessibleName('控制点风扇速度')
        self.temperature.setKeyboardTracking(False)
        self.speed.setKeyboardTracking(False)
        for field in (self.point,self.temperature,self.speed):
            fields.addWidget(field,1)
        form.addLayout(fields)
        self.point.currentIndexChanged.connect(self.select_point)
        self.temperature.valueChanged.connect(self.edit_numbers)
        self.speed.valueChanged.connect(self.edit_numbers)
        self.plot.selected.connect(self.point.setCurrentIndex)
        edits = QHBoxLayout()
        self.add = self.make_icon_button('新增点','<path d="M12 5v14M5 12h14"/>',self.add_point)
        self.remove = self.make_icon_button('删除点',
            '<path d="M4 7h16M9 7V4h6v3M6 7l1 13h10l1-13M10 10v7m4-7v7"/>',self.remove_point)
        edits.addWidget(self.add)
        edits.addWidget(self.remove)
        edits.addStretch(1)
        edits.addWidget(self.make_button('默认曲线',self.defaults))
        form.addLayout(edits)
        from client_panels import SettingsRow, Switch, group
        self.toggle = Switch(True)
        self.toggle.setAccessibleName('自动调速')
        self.toggle.setToolTip('打开后按当前曲线调速，关闭后交回显卡驱动。')
        form.addWidget(group([SettingsRow('自动调速',toggle=self.toggle)]))
        form.addStretch(1)
        self.process = QProcess(self)
        self.process.started.connect(self.started)
        self.process.readyReadStandardOutput.connect(self.read_output)
        self.process.readyReadStandardError.connect(self.process.readAllStandardError)
        self.process.finished.connect(self.finished)
        self.process.errorOccurred.connect(self.process_error)
        self.timer = QTimer(self,interval=900)
        self.timer.timeout.connect(self.tick)
        self.timer.start()
        self.save_timer = QTimer(self,singleShot=True,interval=250)
        self.save_timer.timeout.connect(self.save_settings)
        try:
            if self.config.exists():
                settings = json.loads(self.config.read_text(encoding='utf-8'))
                points = settings
                if isinstance(settings,dict):
                    self.enabled = settings.get('enabled',True)
                    if type(self.enabled) is not bool:
                        raise ValueError('自动调速开关值无效')
                    points = settings.get('curve')
                self.saved = validate_curve(points)
                self.draft = extend_curve_draft(self.saved)
        except (ValueError,OSError):
            self.enabled = False
            self.set_status('曲线配置无法读取，已载入默认曲线')
        self.toggle.sync(self.enabled)
        self.toggle.toggled.connect(self.change_enabled)
        self.update_points(0)

    def activate(self):
        if self.lease.exists():
            self.start_worker(recover=True)
        elif self.enabled:
            if self.saved==self.draft or self.save_settings():
                self.start_worker()
            else:
                self.enabled = False
                self.toggle.sync(False)

    @staticmethod
    def make_button(label, callback):
        result = QPushButton(label)
        result.setMinimumHeight(36)
        result.clicked.connect(callback)
        return result

    @staticmethod
    def make_icon_button(label, glyph, callback):
        from client_workspace_controls import tool_icon
        result = QToolButton()
        result.setFixedSize(36,36)
        result.setIcon(tool_icon(glyph))
        result.setAccessibleName(label)
        result.setToolTip(label)
        result.clicked.connect(callback)
        return result

    def set_status(self, text):
        self.worker_status = text
        displayed = self.save_error or text
        self.status.setText(displayed)
        self.status.setVisible(bool(displayed))

    def update_points(self, index):
        self.point.blockSignals(True)
        self.point.clear()
        for number in range(len(self.draft)):
            self.point.addItem(f'点 {number+1}')
        self.point.setCurrentIndex(index)
        self.point.blockSignals(False)
        self.remove.setEnabled(len(self.draft)>2)
        self.add.setEnabled(len(self.draft)<12)
        self.plot.points = self.draft
        self.select_point(index)

    def select_point(self, index):
        if not 0<=index<len(self.draft):
            return
        low = self.draft[index-1][0]+1 if index else MIN_CURVE_TEMPERATURE
        high = self.draft[index+1][0]-1 if index+1<len(self.draft) else MAX_CURVE_TEMPERATURE
        self.temperature.blockSignals(True)
        self.speed.blockSignals(True)
        self.temperature.setRange(low,high)
        self.temperature.setValue(self.draft[index][0])
        self.speed.setRange(self.draft[index-1][1] if index else MIN_SPEED,
                            self.draft[index+1][1] if index+1<len(self.draft) else 100)
        self.speed.setValue(self.draft[index][1])
        self.temperature.blockSignals(False)
        self.speed.blockSignals(False)
        self.plot.index = index
        self.plot.update()

    def edit_point(self,index,temp,speed):
        low = self.draft[index-1][0]+1 if index else MIN_CURVE_TEMPERATURE
        high = self.draft[index+1][0]-1 if index+1<len(self.draft) else MAX_CURVE_TEMPERATURE
        minimum = self.draft[index-1][1] if index else MIN_SPEED
        maximum = self.draft[index+1][1] if index+1<len(self.draft) else 100
        point = (max(low,min(high,temp)),max(minimum,min(maximum,speed)))
        if point==self.draft[index]:
            return
        self.draft = (*self.draft[:index],point,*self.draft[index+1:])
        self.plot.points = self.draft
        if self.point.currentIndex()!=index:
            self.point.setCurrentIndex(index)
        self.select_point(index)
        self.save_timer.start()

    def edit_numbers(self):
        self.edit_point(self.point.currentIndex(),self.temperature.value(),self.speed.value())

    def add_point(self):
        temps = sorted({MIN_CURVE_TEMPERATURE,MAX_CURVE_TEMPERATURE,*(temp for temp,_ in self.draft)})
        left,right = max(zip(temps,temps[1:]),key=lambda pair:pair[1]-pair[0])
        temp = (left+right)//2
        point = (temp,round(configured_speed(self.draft,temp)))
        self.draft = tuple(sorted((*self.draft,point)))
        self.update_points(self.draft.index(point))
        self.save_timer.start()

    def remove_point(self):
        index = self.point.currentIndex()
        self.draft = (*self.draft[:index],*self.draft[index+1:])
        self.update_points(min(index,len(self.draft)-1))
        self.save_timer.start()

    def defaults(self):
        self.draft = DEFAULT_CURVE
        self.update_points(0)
        self.save_timer.start()

    def save_settings(self):
        self.save_timer.stop()
        try:
            points = validate_curve(self.draft)
            self.config.parent.mkdir(parents=True,exist_ok=True)
            temporary = self.config.with_suffix('.tmp')
            temporary.write_text(json.dumps({'enabled':self.enabled,'curve':points}),encoding='utf-8')
            temporary.replace(self.config)
        except (OSError,ValueError) as error:
            self.save_error = f'无法保存风扇曲线：{error}'
            self.set_status(self.worker_status)
            return False
        if self.save_error:
            self.save_error = ''
            self.set_status(self.worker_status)
        changed = self.saved!=points
        self.saved = points
        if (changed and self.enabled and self.process.state()==QProcess.ProcessState.Running
                and not (self.recovering or self.stopping or self.closing)):
            self.send({'curve':points})
        return True

    def change_enabled(self, enabled):
        self.enabled = enabled
        if enabled:
            if self.save_settings():
                self.start_worker()
            else:
                self.enabled = False
                self.toggle.sync(False)
            return
        self.stopping = self.process.state()!=QProcess.ProcessState.NotRunning
        if self.stopping:
            self.toggle.setEnabled(False)
            self.set_status('正在恢复显卡自动调速…')
            self.process.closeWriteChannel()
        self.save_settings()

    def disable_after_exit(self):
        if self.enabled and not self.closing:
            self.enabled = False
            self.toggle.sync(False)
            self.save_settings()
        self.toggle.setEnabled(True)

    def start_worker(self, recover=False):
        if self.process.state()!=QProcess.ProcessState.NotRunning:
            return
        self.recovering = recover
        self.stopping = False
        self.latest = {}
        self.last_output = time.monotonic()
        self.toggle.setEnabled(False)
        self.set_status('正在恢复显卡自动调速…' if recover else '正在检查显卡并启动调速…')
        script = Path(__file__).with_name('client_gpu_cooling.py')
        self.process.start(sys.executable,[str(script),'--recover' if recover else '--control',str(self.lease)])

    def send(self, message):
        self.process.write((json.dumps(message)+'\n').encode('utf-8'))

    def started(self):
        if self.stopping or self.closing and not self.recovering:
            self.process.closeWriteChannel()
        elif not self.recovering:
            self.send({'curve':self.saved})

    def read_output(self):
        while self.process.canReadLine():
            try:
                value = json.loads(bytes(self.process.readLine()))
            except ValueError:
                continue
            self.last_output = time.monotonic()
            self.latest = value
            state = value.get('state')
            if state=='running' and not self.stopping:
                self.set_status('')
                self.toggle.setEnabled(True)
            elif state=='error':
                self.set_status(value.get('detail','风扇控制已退出'))
            elif state=='automatic':
                self.set_status('')
        self.show_reading()

    def show_reading(self):
        reading = self.latest
        text = ''
        if reading.get('state')=='running' and not self.stopping:
            rpm = ' / '.join('—' if value is None else str(value) for value in reading['rpm'])
            text = f'目标 {reading["speed"]}% · 转速 {rpm} RPM'
        self.telemetry.setText(text)
        self.telemetry.setVisible(bool(text))

    def tick(self):
        if self.process.state()==QProcess.ProcessState.Running:
            if time.monotonic()-self.last_output>8:
                self.process.kill()
            elif not (self.stopping or self.recovering):
                self.send({})
        if self.isVisible():
            self.show_reading()

    def finished(self, _code, _status):
        self.read_output()
        if self.lease.exists() and not (self.recovering or self.closing):
            self.start_worker(recover=True)
            return
        if not self.latest or self.latest.get('state')=='running':
            self.set_status('调速进程已退出，请检查显卡风扇状态' if self.lease.exists() else '')
            self.latest = {}
            self.show_reading()
        self.disable_after_exit()

    def process_error(self, error):
        if error==QProcess.ProcessError.FailedToStart:
            self.set_status('无法启动显卡调速进程')
            self.disable_after_exit()

    def shutdown(self):
        if self.closing:
            return
        self.closing = True
        self.temperature.interpretText()
        self.speed.interpretText()
        if self.save_timer.isActive():
            self.save_settings()
        self.timer.stop()
        if self.process.state()!=QProcess.ProcessState.NotRunning:
            self.process.closeWriteChannel()
            if not self.process.waitForFinished(4500):
                self.process.kill()
                self.process.waitForFinished(1500)
        if self.lease.exists():
            self.start_worker(recover=True)
            self.process.waitForFinished(4500)
