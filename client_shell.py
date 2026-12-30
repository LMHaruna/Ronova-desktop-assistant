"""Native desktop avatar and independent assistant windows."""

import math
import re

from PIL import Image, ImageFilter
from PySide6.QtCore import QAbstractAnimation, QEasingCurve, QEvent, QLineF, QObject, QPoint, QRect, QRectF, QSize, QTimer, Qt, QVariantAnimation
from PySide6.QtGui import QBrush, QColor, QCursor, QGuiApplication, QIcon, QImage, QLinearGradient, QPainter, QPen, QTransform
from PySide6.QtSvg import QSvgRenderer
from PySide6.QtWidgets import QHBoxLayout, QLabel, QPushButton, QSizeGrip, QVBoxLayout, QWidget
from client_fonts import emphasis_font
from client_hardware import HardwareReading, HardwareSampler
from client_motion import start_motion, pixel_aligned_rect
from client_scene import pil_pixmap
from client_theme import COLORS, themed, RADIUS


WINDOW_FLAGS = Qt.WindowType.Tool | Qt.WindowType.FramelessWindowHint


def available_at(point):
    screen = QGuiApplication.screenAt(point) or QGuiApplication.primaryScreen()
    return screen.availableGeometry()


def constrain(point, size, area):
    return QPoint(max(area.left(), min(point.x(), area.right() - size.width() + 1)),
                  max(area.top(), min(point.y(), area.bottom() - size.height() + 1)))


def show_window(window):
    window.showNormal()
    window.raise_()
    window.activateWindow()


class WindowDrag(QObject):
    def __init__(self, handle, target, move=None, *, started=None, finished=None):
        super().__init__(handle)
        self.target = target
        self.move = move or self.move_window
        self.started = started
        self.finished = finished
        self.press = None
        self.dragging = False
        handle.setCursor(Qt.CursorShape.OpenHandCursor)
        handle.installEventFilter(self)

    def move_window(self, position):
        area = available_at(QCursor.pos())
        self.target.move(constrain(position, self.target.size(), area))

    def eventFilter(self, handle, event):
        kind = event.type()
        if kind == QEvent.Type.MouseButtonPress and event.button() == Qt.MouseButton.LeftButton:
            if isinstance(handle,QPushButton) and not handle.hitButton(event.position().toPoint()):
                return False
            self.press = event.globalPosition().toPoint()
            self.origin = self.target.pos()
            self.dragging = False
        elif kind == QEvent.Type.MouseMove and self.press is not None:
            delta = event.globalPosition().toPoint() - self.press
            if self.dragging or delta.manhattanLength() > 5:
                if not self.dragging:
                    self.dragging = True
                    if self.started is not None:
                        self.started()
                self.move(self.origin + delta)
                return True
        elif kind in (QEvent.Type.MouseButtonRelease, QEvent.Type.UngrabMouse, QEvent.Type.Hide):
            if kind == QEvent.Type.MouseButtonRelease and event.button() != Qt.MouseButton.LeftButton:
                return False
            if kind == QEvent.Type.MouseButtonRelease and self.dragging and self.finished is not None:
                self.move(self.origin + event.globalPosition().toPoint() - self.press)
            self.press = None
            if self.dragging:
                self.dragging = False
                if self.finished is not None:
                    self.finished(kind == QEvent.Type.MouseButtonRelease)
                if isinstance(handle, QPushButton):
                    handle.setDown(False)
                return kind == QEvent.Type.MouseButtonRelease
        return False


def hardware_rows(reading):
    def value(number, unit):
        return '—' if number is None else f'{number:.0f}{unit}'
    rows=[('CPU', value(reading.cpu_load, '%'), ''),
          ('GPU', value(reading.gpu_load, '%'), value(reading.gpu_temperature, '°C')),
          ('内存', value(reading.memory_load, '%'), '')]
    if reading.game_fps is not None:
        rows.append(('游戏', value(reading.game_fps, ' FPS'), ''))
    return rows


class AvatarButton(QPushButton):
    def __init__(self, pixmap, parent):
        super().__init__(parent)
        self.pixmap = pixmap
        self.frosted = None
        self.sampler = None
        self.keep_sampling = False
        self.dragging = False
        self.reading = HardwareReading()
        self.setAccessibleName('若娜瓦圆形头像')
        self.setAccessibleDescription('点击查看本机硬件状态')
        self.setMouseTracking(True)
        self.setFocusPolicy(Qt.FocusPolicy.StrongFocus)
        self.setStyleSheet('background:transparent;border:0;')
        self.animation = QVariantAnimation(self, duration=280, startValue=0., endValue=1.)
        self.animation.setEasingCurve(QEasingCurve.Type.InOutCubic)
        self.animation.valueChanged.connect(self.update_glass)
        self.animation.finished.connect(self.finish_animation)
        self.hold = QTimer(self, singleShot=True, interval=5000, timerType=Qt.TimerType.PreciseTimer)
        self.hold.timeout.connect(self.restore_portrait)
        self.refresh = QTimer(self, interval=250)
        self.refresh.timeout.connect(self.refresh_reading)
        self.clicked.connect(self.show_hardware)

    def hitButton(self, point):
        center=QRectF(self.rect()).center()
        radius=max(1,(self.width()-8)/2)
        return (point.x()-center.x())**2+(point.y()-center.y())**2<=radius**2

    def show_hardware(self):
        if self.frosted is None and not self.pixmap.isNull():
            image = self.pixmap.scaled(QSize(200, 200), Qt.AspectRatioMode.IgnoreAspectRatio,
                                      Qt.TransformationMode.SmoothTransformation)
            rgba = image.toImage().convertToFormat(QImage.Format.Format_RGBA8888)
            pixels = Image.frombytes('RGBA', (rgba.width(), rgba.height()), bytes(rgba.constBits()))
            self.frosted = pil_pixmap(pixels.filter(ImageFilter.GaussianBlur(11)))
        if self.sampler is not None:
            self.sampler.hardware_visible.set()
        self.animation.setDirection(QAbstractAnimation.Direction.Forward)
        if self.animation.currentTime() == self.animation.duration():
            self.hold.start()
        else:
            start_motion(self.animation)

    def update_glass(self, _value):
        self.update()

    def finish_animation(self):
        if self.animation.direction() == QAbstractAnimation.Direction.Forward:
            self.hold.start()
        elif self.sampler is not None:
            self.sampler.hardware_visible.clear()

    def restore_portrait(self):
        self.animation.setDirection(QAbstractAnimation.Direction.Backward)
        start_motion(self.animation)

    def refresh_reading(self):
        if self.sampler is None:
            return
        reading = self.sampler.reading
        if self.reading != reading:
            self.reading = reading
            self.setAccessibleDescription('；'.join(' '.join(row).strip() for row in hardware_rows(reading)))
            self.update()

    def showEvent(self, event):
        super().showEvent(event)
        if self.sampler is None:
            self.sampler = HardwareSampler()
        self.refresh.start()

    def hideEvent(self, event):
        self.animation.stop()
        self.animation.setCurrentTime(0)
        self.hold.stop()
        self.refresh.stop()
        if self.sampler is not None and not self.keep_sampling:
            self.sampler.stop()
            self.sampler = None
        self.reading = HardwareReading()
        super().hideEvent(event)

    def image_brush(self, pixmap, rect=None):
        brush = QBrush(pixmap)
        size = pixmap.deviceIndependentSize()
        if not pixmap.isNull():
            rect = rect or QRectF(self.rect())
            transform = QTransform().translate(rect.x(),rect.y()).scale(rect.width()/size.width(),rect.height()/size.height())
            brush.setTransform(transform)
        return brush

    def paintEvent(self, event):
        painter = QPainter(self)
        painter.setRenderHint(QPainter.RenderHint.Antialiasing)
        painter.setRenderHint(QPainter.RenderHint.TextAntialiasing)
        painter.setRenderHint(QPainter.RenderHint.SmoothPixmapTransform)
        rect = QRectF(self.rect()).adjusted(4,4,-4,-4)
        painter.setPen(Qt.PenStyle.NoPen)
        for margin,alpha in ((4,10),(2.5,16),(1,24)):
            painter.setBrush(QColor(0,0,0,alpha))
            painter.drawEllipse(rect.adjusted(-margin,-margin,margin,margin))
        painter.setBrush(self.image_brush(self.pixmap,rect))
        painter.drawEllipse(rect)
        progress = self.animation.currentValue() or 0.
        if self.reading.game_fps is not None and progress < 1.:
            painter.setOpacity(1. - progress)
            self.paint_fps_badge(painter, rect)
        if progress:
            painter.setOpacity(progress)
            if self.frosted is not None:
                painter.setBrush(self.image_brush(self.frosted,rect))
                painter.drawEllipse(rect)
            tint = QLinearGradient(rect.topLeft(), rect.bottomRight())
            top,bottom=QColor(COLORS['surface']),QColor(COLORS['elevated'])
            top.setAlpha(236); bottom.setAlpha(246)
            tint.setColorAt(0,top); tint.setColorAt(1,bottom)
            painter.setBrush(tint); painter.drawEllipse(rect)
            self.paint_readings(painter)
        painter.setOpacity(1.)
        painter.setBrush(Qt.BrushStyle.NoBrush)
        painter.setPen(QPen(QColor(COLORS['primary']) if self.dragging or self.hasFocus() else QColor(255,255,255,110),
                            2 if self.dragging or self.hasFocus() else 1))
        painter.drawEllipse(rect.adjusted(.5,.5,-.5,-.5))

    def paint_fps_badge(self, painter, rect):
        text = f'{self.reading.game_fps:.0f} FPS'
        font = emphasis_font()
        font.setPixelSize(13)
        painter.setFont(font)
        width = painter.fontMetrics().horizontalAdvance(text) + 18
        badge = QRectF(rect.center().x() - width / 2, rect.bottom() - 35, width, 23)
        background = QColor(COLORS['surface'])
        background.setAlpha(238)
        painter.setBrush(background)
        painter.setPen(Qt.PenStyle.NoPen)
        painter.drawRoundedRect(badge, 11.5, 11.5)
        painter.setPen(QColor(COLORS['text']))
        painter.drawText(badge, Qt.AlignmentFlag.AlignCenter, text)

    def paint_readings(self, painter):
        scale=self.width()/164
        rows=[('CPU',self.reading.cpu_load,'%'),('GPU',self.reading.gpu_load,'%'),('内存',self.reading.memory_load,'%')]
        if self.reading.game_fps is not None: rows.append(('游戏',self.reading.game_fps,'FPS'))
        top=(164-len(rows)*28)/2
        painter.save(); painter.scale(scale,scale)
        font=self.font(); font.setPixelSize(10); painter.setFont(font)
        painter.setPen(QColor(COLORS['muted']))
        painter.drawText(QRectF(40,max(10,top-21),84,15),Qt.AlignmentFlag.AlignCenter,'本机状态')
        for index,(label,value,unit) in enumerate(rows):
            y=top+index*28
            font.setPixelSize(11); painter.setFont(font); painter.setPen(QColor(COLORS['text']))
            painter.drawText(QRectF(27,y,31,19),Qt.AlignmentFlag.AlignVCenter,label)
            font.setPixelSize(16); painter.setFont(font)
            painter.drawText(QRectF(57,y-1,39,20),Qt.AlignmentFlag.AlignRight|Qt.AlignmentFlag.AlignVCenter,
                             '—' if value is None else f'{value:.0f}')
            font.setPixelSize(10); painter.setFont(font); painter.setPen(QColor(COLORS['muted']))
            painter.drawText(QRectF(99,y+1,22,18),Qt.AlignmentFlag.AlignVCenter,unit if value is not None else '')
            if label=='GPU':
                temperature=self.reading.gpu_temperature
                painter.drawText(QRectF(118,y+1,28,18),Qt.AlignmentFlag.AlignVCenter,
                                 '—' if temperature is None else f'{temperature:.0f}°C')
            if unit=='%':
                track=QRectF(28,y+22,108,2.5)
                painter.setPen(Qt.PenStyle.NoPen); painter.setBrush(QColor(COLORS['border']))
                painter.drawRoundedRect(track,1.25,1.25)
                if value is not None:
                    painter.setBrush(QColor(COLORS['muted']))
                    painter.drawRoundedRect(QRectF(track.x(),track.y(),track.width()*max(0,min(100,value))/100,track.height()),1.25,1.25)
        painter.restore()


class OrbitButton(QPushButton):
    def __init__(self, icon, text='', parent=None, *, key='', source=''):
        super().__init__(icon,text,parent)
        self.key=key; self.source=source; self.renderer=None; self.renderer_key=None
        self.hover_amount=0.
        self.hover_animation=QVariantAnimation(self,duration=120,startValue=0.,endValue=1.)
        self.hover_animation.valueChanged.connect(self.set_hover)
        self.setCheckable(True)

    def hitButton(self, point):
        center=QRectF(self.rect()).center()
        return (point.x()-center.x())**2+(point.y()-center.y())**2<=25**2

    def set_hover(self, value):
        self.hover_amount=value; self.update()

    def hover(self, active):
        self.hover_animation.stop()
        self.hover_animation.setStartValue(self.hover_amount); self.hover_animation.setEndValue(float(active))
        start_motion(self.hover_animation)

    def enterEvent(self, event):
        self.hover(True); super().enterEvent(event)

    def leaveEvent(self, event):
        self.hover(self.hasFocus()); super().leaveEvent(event)

    def focusInEvent(self, event):
        self.hover(True); super().focusInEvent(event)

    def focusOutEvent(self, event):
        self.hover(self.underMouse()); super().focusOutEvent(event)

    def paintEvent(self, event):
        painter = QPainter(self)
        painter.setRenderHint(QPainter.RenderHint.Antialiasing)
        painter.setPen(Qt.PenStyle.NoPen)
        painter.setBrush(QColor(0,0,0,22)); painter.drawEllipse(QRectF(2,3,48,48))
        inset=3-1.5*self.hover_amount+(1 if self.isDown() else 0)
        rect=QRectF(self.rect()).adjusted(inset,inset,-inset,-inset)
        base=QColor(COLORS['hover'] if self.hover_amount>.1 else COLORS['popup']); base.setAlpha(230)
        painter.setBrush(base)
        edge=QColor(COLORS['primary'] if self.isChecked() or self.hasFocus() else COLORS['border'])
        painter.setPen(QPen(edge,1.5 if self.isChecked() or self.hasFocus() else 1))
        painter.drawEllipse(rect)
        if self.source:
            key=(COLORS['text'],COLORS['primary'])
            if key!=self.renderer_key:
                source=re.sub(r'stroke="[^"]+"',f'stroke="{key[0]}"',self.source)
                source=re.sub(r'stroke-width="[^"]+"','stroke-width="2"',source)
                source=re.sub(r'fill="(?!none)[^"]+"',f'fill="{key[1] if self.key=="companion" else "none"}"',source)
                self.renderer=QSvgRenderer(source.encode()); self.renderer_key=key
            self.renderer.render(painter,QRectF(14,14,24,24))
        else:
            self.icon().paint(painter,QRect(14,14,24,24))
        if self.isChecked():
            painter.setPen(Qt.PenStyle.NoPen); painter.setBrush(QColor(COLORS['primary']))
            painter.drawEllipse(QRectF(24,43,4,4))


class DesktopLauncher(QWidget):
    SIZE = 284
    AVATAR = 164
    RADIUS = 112
    ANGLES = (-170, -132, -94)
    FOUR_ANGLES = (-174, -140, -106, -72)
    FIVE_ANGLES = (-195, -165, -135, -105, -75)

    def __init__(self, assets, icons, actions):
        super().__init__(None, WINDOW_FLAGS | Qt.WindowType.WindowStaysOnTopHint)
        self.setWindowTitle('若娜瓦桌面助手')
        self.setAttribute(Qt.WidgetAttribute.WA_TranslucentBackground)
        self.setFixedSize(self.SIZE, self.SIZE)
        self.center = self.rect().center()
        self.avatar = AvatarButton(assets.avatar, self)
        from client_game_overlay import GameOverlay
        self.game_overlay = GameOverlay()
        self.game_mode = False
        self.game_capture_hidden = False
        self.game_watch = QTimer(self,interval=250)
        self.game_watch.timeout.connect(self.refresh_game_mode)
        self.avatar.setFixedSize(self.AVATAR, self.AVATAR)
        self.avatar.move(self.center - QPoint(self.AVATAR // 2, self.AVATAR // 2))
        self.workspace_panel = QRect()
        self.workspace_area = QRect()
        self.avatar_home = None
        self.avatar_motion = QVariantAnimation(self, duration=260)
        self.avatar_motion.setEasingCurve(QEasingCurve.Type.OutCubic)
        self.avatar_motion.valueChanged.connect(self.move)
        self.avatar_motion.finished.connect(self.finish_avatar_motion)
        self.avatar.installEventFilter(self)
        self.drag = WindowDrag(self.avatar, self, self.move_avatar, started=self.start_drag,finished=self.finish_drag)
        self.task_notice = QLabel('任务已完成', self)
        self.task_notice.setAlignment(Qt.AlignmentFlag.AlignCenter)
        self.task_notice.setTextFormat(Qt.TextFormat.PlainText)
        self.task_notice.setAttribute(Qt.WidgetAttribute.WA_TransparentForMouseEvents)
        self.task_notice.setGeometry(22, 5, self.SIZE - 44, 54)
        self.task_notice.setStyleSheet(themed('background:$popup;color:$text;'
                                       'border:1px solid $border;border-radius:14px;'
                                       'padding:6px;font-size:14px;'))
        self.task_notice.hide()
        self.task_notice_timer = QTimer(self, singleShot=True, interval=8000)
        self.task_notice_timer.timeout.connect(self.task_notice.hide)
        self.buttons = []
        self.keys = []
        self.panel_key=None; self.external_keys=set()
        for key, label, callback in actions:
            path=icons/(key+'.svg')
            item = OrbitButton(QIcon(str(path)), '', self,key=key,
                               source=path.read_text(encoding='utf-8') if path.is_file() else '')
            item.setFixedSize(52, 52)
            item.setIconSize(QSize(24, 24))
            item.setAccessibleName(label)
            item.setToolTip(label)
            item.setCursor(Qt.CursorShape.PointingHandCursor)
            item.clicked.connect(lambda _checked=False, action=callback: self.activate(action))
            self.buttons.append(item)
            self.keys.append(key)
        self.expanded = False
        self.animation = QVariantAnimation(self)
        self.animation.setDuration(300)
        self.animation.valueChanged.connect(self.place_buttons)
        self.enter_timer = QTimer(self, singleShot=True, interval=150)
        self.enter_timer.timeout.connect(lambda: self.expand(True))
        self.leave_timer = QTimer(self, singleShot=True, interval=300)
        self.leave_timer.timeout.connect(lambda: self.expand(False))
        self.watch = QTimer(self, interval=40)
        self.watch.timeout.connect(self.watch_pointer)
        area = QGuiApplication.primaryScreen().availableGeometry()
        self.move(area.bottomRight() - self.center - QPoint(105, 105))
        self.place_buttons(0.)
        self._screens=set()
        app=QGuiApplication.instance()
        app.screenAdded.connect(self.screen_added)
        app.screenRemoved.connect(self.screen_removed)
        for screen in app.screens(): self.screen_added(screen)

    def activate(self, action):
        action()
        self.sync_selected()

    def set_panel_key(self, key):
        self.panel_key=key; self.sync_selected()

    def set_external_keys(self, keys):
        self.external_keys=set(keys); self.sync_selected()

    def sync_selected(self):
        keys=self.external_keys|({self.panel_key} if self.panel_key else set())
        for key,button in zip(self.keys,self.buttons):
            button.setChecked(key in keys)

    def start_drag(self):
        self.avatar_motion.stop(); self.expand(False)
        self.avatar.dragging=True; self.avatar.setCursor(Qt.CursorShape.ClosedHandCursor); self.avatar.update()

    def finish_drag(self, released):
        self.avatar.dragging=False; self.avatar.setCursor(Qt.CursorShape.OpenHandCursor); self.avatar.update()

    def screen_added(self, screen):
        if screen not in self._screens:
            self._screens.add(screen)
            screen.availableGeometryChanged.connect(self.recover_screen_position)
            screen.geometryChanged.connect(self.recover_screen_position)
        self.recover_screen_position()

    def screen_removed(self, screen):
        self._screens.discard(screen)
        self.recover_screen_position()

    def bounded_avatar_position(self, position, area=None):
        avatar=self.avatar.geometry()
        area=area if area is not None else available_at(position+avatar.center())
        return constrain(position+avatar.topLeft(),avatar.size(),area)-avatar.topLeft()

    def recover_screen_position(self, *_):
        position=self.bounded_avatar_position(self.pos())
        if position!=self.pos():
            self.avatar_motion.stop(); self.move(position); self.expand(False)
        if self.avatar_home is not None: self.avatar_home=self.bounded_avatar_position(self.avatar_home)
        self.avoid_workspace(self.workspace_panel,self.workspace_area)

    def show_task_completed(self, title=''):
        title = ' '.join(title.split())
        visible_title = self.task_notice.fontMetrics().elidedText(
            title, Qt.TextElideMode.ElideRight, self.task_notice.width() - 24)
        self.task_notice.setText(f'任务已完成\n{visible_title}' if title else '任务已完成')
        self.task_notice.setAccessibleDescription(title)
        self.task_notice.show()
        self.task_notice.raise_()
        self.task_notice_timer.start()

    def set_avatar_size(self, size):
        if self.avatar.width() == size:
            return
        center = self.mapToGlobal(self.avatar.geometry().center())
        prior_center = QPoint(self.center)
        self.AVATAR = size
        self.RADIUS = max(112,size//2+32)
        self.SIZE = 2*(self.RADIUS+30)
        self.setFixedSize(self.SIZE,self.SIZE)
        self.center = self.rect().center()
        self.avatar.setFixedSize(size,size)
        self.avatar.move(self.center-QPoint(size//2,size//2))
        self.task_notice.setGeometry(22,5,self.SIZE-44,54)
        self.move(center-self.center)
        if self.avatar_home is not None:
            self.avatar_home += prior_center-self.center
        self.place_buttons(self.animation.currentValue() or 0.)
        area = available_at(center)
        self.move(constrain(self.pos()+self.avatar.pos(),self.avatar.size(),area)-self.avatar.pos())
        self.avoid_workspace(self.workspace_panel,self.workspace_area)

    def set_pinned(self, pinned):
        flag = Qt.WindowType.WindowStaysOnTopHint
        if bool(self.windowFlags() & flag) != pinned:
            visible = self.isVisible()
            position = self.pos()
            self.setWindowFlag(flag, pinned)
            self.move(position)
            if visible:
                self.show()

    def move_avatar(self, position):
        position = self.bounded_avatar_position(position)
        self.avatar_motion.stop()
        target = self.clear_workspace_position(position)
        self.avatar_home = position if target != position else None
        self.move(target)
        self.expand(False)

    def avoid_workspace(self, panel_rect, area):
        self.workspace_panel = panel_rect
        self.workspace_area = area
        if panel_rect.isNull() and self.avatar_home is None:
            return
        home = self.bounded_avatar_position(self.avatar_home if self.avatar_home is not None else self.pos())
        target = self.clear_workspace_position(home)
        self.avatar_home = home if target != home or self.avatar_home is not None else None
        if self.avatar_motion.state() == QAbstractAnimation.State.Running and self.avatar_motion.endValue() == target:
            return
        self.avatar_motion.stop()
        if target != self.pos():
            self.expand(False)
            self.avatar_motion.setStartValue(self.pos())
            self.avatar_motion.setEndValue(target)
            start_motion(self.avatar_motion)
        else:
            self.finish_avatar_motion()

    def finish_avatar_motion(self):
        if self.avatar_home == self.pos():
            self.avatar_home = None

    def clear_workspace_position(self, position):
        avatar = self.avatar.geometry().translated(position)
        if not avatar.intersects(self.workspace_panel):
            return position
        panel, area = self.workspace_panel, self.workspace_area
        area=available_at(avatar.center()) if not area.contains(avatar.center()) else area
        candidates=(QPoint(panel.left()-avatar.width()-8,avatar.top()),
                    QPoint(panel.right()+9,avatar.top()),
                    QPoint(avatar.left(),panel.top()-avatar.height()-8),
                    QPoint(avatar.left(),panel.bottom()+9))
        for candidate in candidates:
            bounds=QRect(candidate,avatar.size())
            if area.contains(bounds) and not bounds.intersects(panel):
                return position+candidate-avatar.topLeft()
        return self.bounded_avatar_position(position,area)

    def eventFilter(self, watched, event):
        if watched is self.avatar:
            if event.type()==QEvent.Type.FocusIn:
                self.expand(True)
            elif (event.type() in (QEvent.Type.Enter, QEvent.Type.MouseMove) and
                    not self.expanded and not self.enter_timer.isActive() and not self.avatar.isDown()
                    and not self.drag.dragging):
                self.enter_timer.start()
            elif event.type() in (QEvent.Type.Leave, QEvent.Type.MouseButtonPress):
                self.enter_timer.stop()
            elif (event.type() == QEvent.Type.MouseButtonRelease and self.avatar.underMouse()
                  and not self.expanded):
                self.enter_timer.start()
        return super().eventFilter(watched, event)

    def keyPressEvent(self, event):
        if event.key()==Qt.Key.Key_Escape:
            for button in self.buttons: button.clearFocus()
            self.avatar.clearFocus(); self.expand(False); event.accept(); return
        super().keyPressEvent(event)

    def expand(self, value):
        self.enter_timer.stop()
        if value == self.expanded:
            return
        self.expanded = value
        self.leave_timer.stop()
        self.animation.stop()
        current=self.animation.currentValue() or 0.
        target=600. if value else 0.
        self.animation.setStartValue(current)
        self.animation.setEndValue(target)
        self.animation.setDuration(max(60,round((300 if value else 220)*abs(target-current)/600)))
        start_motion(self.animation)
        if value:
            self.watch.start()
        else:
            self.watch.stop()

    def watch_pointer(self):
        point = self.mapFromGlobal(QCursor.pos())
        delta = point - self.center
        keyboard = any(button.hasFocus() for button in self.buttons)
        if keyboard or delta.x() ** 2 + delta.y() ** 2 <= (self.RADIUS + 33) ** 2:
            self.leave_timer.stop()
        elif not self.leave_timer.isActive():
            self.leave_timer.start()

    def place_buttons(self, elapsed):
        travel = 600 - (len(self.buttons) - 1) * 70
        for index, button in enumerate(self.buttons):
            progress = max(0., min(1., (elapsed - index * 70) / travel))
            if progress == 0.:
                button.hide()
                continue
            eased = QEasingCurve(QEasingCurve.Type.OutCubic).valueForProgress(progress)
            button.move(self.orbit_position(index, eased))
            button.show()

    def orbit_position(self, index, progress=1.):
        global_center = self.mapToGlobal(self.center)
        area = available_at(global_center)
        flip = global_center.x() - area.left() < self.SIZE // 2
        down = global_center.y() - area.top() < self.SIZE // 2
        angles = {4: self.FOUR_ANGLES, 5: self.FIVE_ANGLES}.get(len(self.buttons), self.ANGLES)
        angle = -60 + (angles[index] + 60) * progress
        angle = math.radians(180 - angle if flip else angle)
        offset = QPoint(round(self.RADIUS * math.cos(angle)),
                        round(self.RADIUS * math.sin(angle) * (-1 if down else 1)))
        return self.center + offset - QPoint(26, 26)

    def icon_rect(self, key, *, moving=False):
        index = self.keys.index(key)
        button = self.buttons[index]
        origin = button.pos() if moving and button.isVisible() else self.orbit_position(index)
        return QRect(self.mapToGlobal(origin), button.size())

    def refresh_game_mode(self):
        sampler = self.avatar.sampler
        reading = sampler.reading if sampler is not None else HardwareReading()
        if self.game_capture_hidden:
            self.game_overlay.hide()
            return
        if reading.game_active:
            self.game_mode = self.avatar.keep_sampling = True
            if self.isVisible():
                super().hide()
            self.game_overlay.present(reading)
        elif self.game_mode:
            self.game_mode = self.avatar.keep_sampling = False
            self.game_overlay.hide()
            self.show()

    def set_game_capture_hidden(self, hidden):
        self.game_capture_hidden = hidden
        if hidden:
            self.game_overlay.hide()
        else:
            self.refresh_game_mode()

    def showEvent(self, event):
        super().showEvent(event)
        handle=self.windowHandle()
        if handle is not getattr(self,'_window_handle',None):
            self._window_handle=handle
            handle.screenChanged.connect(self.recover_screen_position)
        self.game_watch.start()

    def hide(self):
        self.game_watch.stop()
        self.game_mode = self.avatar.keep_sampling = False
        self.game_overlay.hide()
        super().hide()
        if self.avatar.sampler is not None:
            self.avatar.sampler.stop()
            self.avatar.sampler = None

    def closeEvent(self, event):
        self.game_watch.stop()
        self.game_mode = self.avatar.keep_sampling = False
        self.game_overlay.close()
        if self.avatar.sampler is not None:
            self.avatar.sampler.stop()
            self.avatar.sampler = None
        super().closeEvent(event)

    def hideEvent(self, event):
        if not self.game_mode:
            self.game_watch.stop()
            self.game_overlay.hide()
        self.expand(False)
        super().hideEvent(event)


class CloseButton(QPushButton):
    def __init__(self, parent=None, *, color=None):
        super().__init__(parent)
        self.glyph_color = QColor(color) if color is not None else None
        self.setCursor(Qt.CursorShape.PointingHandCursor)

    def paintEvent(self, event):
        super().paintEvent(event)
        painter = QPainter(self)
        painter.setRenderHint(QPainter.RenderHint.Antialiasing)
        size = min(self.width(), self.height())
        reach = size * .15
        painter.translate(QRectF(self.rect()).center())
        painter.setPen(QPen(self.glyph_color or QColor(COLORS['muted']), max(1.4, size * .06), Qt.PenStyle.SolidLine, Qt.PenCapStyle.RoundCap))
        painter.drawLine(QLineF(-reach, -reach, reach, reach))
        painter.drawLine(QLineF(-reach, reach, reach, -reach))


class FloatingPanel(QWidget):
    def __init__(self, title, content, size, close_panel, *, resizable=False, inner_corner_radius=None):
        super().__init__(None, WINDOW_FLAGS)
        self.setWindowTitle(title)
        self.setObjectName('assistantPanel')
        self.close_panel = close_panel
        self.setAttribute(Qt.WidgetAttribute.WA_TranslucentBackground)
        self.setStyleSheet(themed('''
            QLabel#assistantTitle{color:$text;font-size:18px;}
            QPushButton#assistantClose{background:transparent;border:0;border-radius:14px;}
            QPushButton#assistantClose:hover, QPushButton#assistantClose:focus{background:$selection;}
            QPushButton#assistantClose:pressed{background:$pressed;}'''))
        layout = QVBoxLayout(self)
        inset = 22
        self.corner_radius = RADIUS['panel'] if inner_corner_radius is None else RADIUS['workspace']
        layout.setContentsMargins(inset, 13, inset, 19 if inner_corner_radius is None else inset)
        header = QHBoxLayout()
        name = self.title_label = QLabel(title)
        name.setFont(emphasis_font())
        name.setObjectName('assistantTitle')
        name.setFixedHeight(36)
        self.drag = WindowDrag(name, self)
        header.addWidget(name, 1)
        self.dismiss = CloseButton()
        self.dismiss.setObjectName('assistantClose')
        self.dismiss.setAccessibleName('关闭' + title)
        self.dismiss.setFixedSize(28, 28)
        self.dismiss.clicked.connect(self.close)
        header.addWidget(self.dismiss)
        layout.addLayout(header)
        layout.addWidget(content, 1)
        self.grip = QSizeGrip(self) if resizable else None
        if self.grip is not None:
            self.grip.setToolTip('拖动调整工作区大小')
            self.grip.setFixedSize(22,22)
            self.setMouseTracking(True)
        self.resize(*size)

    def resizeEvent(self, event):
        super().resizeEvent(event)
        if self.grip is not None:
            self.grip.move(self.width()-self.grip.width()-34, self.height()-self.grip.height()-6)
            self.grip.raise_()

    def resize_edges(self, position):
        edges = Qt.Edge(0)
        if self.grip is None:
            return edges
        if position.x() < 8:
            edges |= Qt.Edge.LeftEdge
        elif position.x() >= self.width()-8:
            edges |= Qt.Edge.RightEdge
        if position.y() < 8:
            edges |= Qt.Edge.TopEdge
        elif position.y() >= self.height()-8:
            edges |= Qt.Edge.BottomEdge
        return edges

    def mouseMoveEvent(self, event):
        edges = self.resize_edges(event.position())
        if edges in (Qt.Edge.LeftEdge|Qt.Edge.TopEdge, Qt.Edge.RightEdge|Qt.Edge.BottomEdge):
            self.setCursor(Qt.CursorShape.SizeFDiagCursor)
        elif edges in (Qt.Edge.LeftEdge|Qt.Edge.BottomEdge, Qt.Edge.RightEdge|Qt.Edge.TopEdge):
            self.setCursor(Qt.CursorShape.SizeBDiagCursor)
        elif edges & (Qt.Edge.LeftEdge|Qt.Edge.RightEdge):
            self.setCursor(Qt.CursorShape.SizeHorCursor)
        elif edges:
            self.setCursor(Qt.CursorShape.SizeVerCursor)
        else:
            self.unsetCursor()
        super().mouseMoveEvent(event)

    def mousePressEvent(self, event):
        edges = self.resize_edges(event.position())
        handle = self.windowHandle()
        if edges and event.button() == Qt.MouseButton.LeftButton and handle and handle.startSystemResize(edges):
            event.accept()
            return
        super().mousePressEvent(event)

    def place_near(self, anchor):
        if not self.testAttribute(Qt.WidgetAttribute.WA_Moved):
            area = available_at(anchor)
            self.resize(min(self.width(), area.width()), min(self.height(), area.height()))
            self.move(constrain(anchor - QPoint(self.width() + 120, self.height() // 2), self.size(), area))

    def panel_rect(self):
        return self.rect()

    def paintEvent(self, event):
        painter = QPainter(self)
        painter.setRenderHint(QPainter.RenderHint.Antialiasing)
        fill = QLinearGradient(0,0,self.width(),self.height())
        fill.setColorAt(0,QColor(COLORS['background']))
        fill.setColorAt(1,QColor(COLORS['background']))
        painter.setBrush(fill)
        painter.setPen(QPen(QColor(COLORS['border']),1))
        rect = QRectF(self.panel_rect()).adjusted(.5,.5,-.5,-.5)
        radius = self.corner_radius-.5
        painter.drawRoundedRect(rect,radius,radius)

    def closeEvent(self, event):
        event.ignore()
        self.close_panel(self)


class PanelMotion(QWidget):
    HANDOFF_MS = 32

    def __init__(self):
        super().__init__(None, WINDOW_FLAGS | Qt.WindowType.WindowStaysOnTopHint |
                         Qt.WindowType.WindowTransparentForInput)
        self.setAttribute(Qt.WidgetAttribute.WA_TranslucentBackground)
        self.setAttribute(Qt.WidgetAttribute.WA_ShowWithoutActivating)
        self.frame = None
        self.animation = QVariantAnimation(self)
        self.animation.setStartValue(0.)
        self.animation.setEndValue(1.)
        self.animation.valueChanged.connect(self.step)
        self.animation.finished.connect(self.finish)
        self.handoff_window = None
        self.handoff_timer = QTimer(self, singleShot=True, timerType=Qt.TimerType.PreciseTimer)
        self.handoff_timer.timeout.connect(self.complete)

    def play(self, frame, source, destination, opening, done, *, opening_target=None):
        self.frame = frame
        self.source, self.destination = source, destination
        self.opening, self.done = opening, done
        self.opening_target = opening_target
        self.fixed_canvas = QGuiApplication.screenAt(source.center()) == QGuiApplication.screenAt(destination.center())
        offset = QPoint()
        if self.fixed_canvas:
            canvas = source.united(destination)
            offset = -canvas.topLeft()
            self.setGeometry(canvas)
        self.start_rect = QRectF(source.translated(offset))
        self.end_rect = QRectF(destination.translated(offset))
        self.set_reversed(False)
        self.animation.setDuration(260 if opening else 200)
        self.animation.setEasingCurve(QEasingCurve.Type.InOutCubic)
        self.step(0.)
        self.show()
        self.raise_()
        start_motion(self.animation)

    def set_reversed(self, reverse):
        direction = QVariantAnimation.Direction
        self.animation.setDirection(direction.Backward if reverse else direction.Forward)

    def step(self, progress):
        if self.frame is None: return
        start, end = self.start_rect, self.end_rect
        self.draw_rect = QRectF(start.topLeft() + (end.topLeft()-start.topLeft())*progress,
                                start.size() + (end.size()-start.size())*progress)
        if not self.fixed_canvas:
            # A large window spanning screens may use different scaling at
            # each end. Let its native position follow the moving snapshot.
            self.setGeometry(self.draw_rect.toRect())
            self.draw_rect = QRectF(self.rect())
        self.update()

    def paintEvent(self, event):
        if self.frame is None: return
        painter = QPainter(self)
        painter.setRenderHint(QPainter.RenderHint.SmoothPixmapTransform)
        progress = self.animation.currentValue()
        painter.setOpacity(.18 + .82 * (progress if self.opening else 1. - progress))
        painter.drawPixmap(pixel_aligned_rect(painter,self.draw_rect),self.frame,QRectF(self.frame.rect()))

    def finish(self):
        target = self.opening_target() if self.opening_target else None
        if target is None:
            self.complete()
            return
        window, reveal = target
        self.handoff_window = window
        window.installEventFilter(self)
        # An occluded window may never receive a paint event.
        self.handoff_timer.start(250)
        reveal()

    def eventFilter(self, watched, event):
        if watched is self.handoff_window:
            if event.type() == QEvent.Type.Paint and self.handoff_timer.interval() != self.HANDOFF_MS:
                # Keep the snapshot up while Qt flushes the first paint and
                # the desktop compositor presents the real window underneath.
                self.handoff_timer.start(self.HANDOFF_MS)
            elif event.type() == QEvent.Type.Hide:
                self.handoff_timer.start(0)
        return super().eventFilter(watched, event)

    def clear(self):
        self.handoff_timer.stop()
        if self.handoff_window is not None:
            self.handoff_window.removeEventFilter(self)
            self.handoff_window = None
        self.hide()
        self.frame = None

    def complete(self):
        self.clear()
        self.done()

    def stop(self):
        self.animation.stop()
        self.clear()


class PanelTransitions:
    """Run the closing animation first, then open the last requested panel."""

    def __init__(self, launcher):
        self.launcher = launcher
        self.motion = PanelMotion()
        self.current = self.requested = None
        self.prepared = None

    def open(self, key, window, dismiss, reveal):
        self.requested = (key, window, dismiss, reveal, self.launcher.icon_rect(key, moving=True))
        self.launcher.set_panel_key(key)
        self.prepared = None
        if (self.current and self.current[1] is window and self.motion.frame is not None and
                self.motion.opening and not window.isVisible()):
            self.motion.set_reversed(False)
        self.advance()

    def toggle(self, key, open_panel):
        if self.requested and self.requested[0] == key:
            self.close(self.requested[1])
        else:
            open_panel()

    def close(self, window):
        if self.requested and self.requested[1] is window:
            self.requested = None
            self.launcher.set_panel_key(None)
            self.prepared = None
            if (self.current and self.current[1] is window and self.motion.frame is not None and
                    self.motion.opening and not window.isVisible()):
                self.motion.set_reversed(True)
            self.advance()

    def advance(self):
        if self.motion.frame is not None:
            return
        if self.current:
            key, window, dismiss, reveal, _ = self.current
            if self.requested and self.requested[1] is window:
                if window.isVisible(): reveal()
                return
            frame, source = window.grab(), window.geometry()
            self.current = None
            dismiss()
            if self.requested:
                self.prepared = (self.requested, self.requested[1].grab())
            self.motion.play(frame, source, self.launcher.icon_rect(key, moving=True), False, self.advance)
        elif self.requested:
            self.current = self.requested
            _, window, dismiss, reveal, anchor = self.current
            def opening_target():
                if self.requested and self.requested[1] is window:
                    return window, reveal

            def opened():
                if opening_target() is not None:
                    return
                if self.motion.animation.direction() == QVariantAnimation.Direction.Backward:
                    self.current = None
                    dismiss()
                self.advance()

            frame = self.prepared[1] if self.prepared and self.prepared[0] is self.current else window.grab()
            self.prepared = None
            self.motion.play(frame, anchor, window.geometry(), True, opened, opening_target=opening_target)

    def stop(self):
        self.current = self.requested = None
        self.launcher.set_panel_key(None)
        self.prepared = None
        self.motion.stop()
