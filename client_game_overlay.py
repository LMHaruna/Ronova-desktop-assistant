"""A non-activating, mouse-transparent hardware card for visible games."""
import json
from pathlib import Path
from PySide6.QtCore import QPoint, QRectF, Qt
from PySide6.QtGui import QColor, QFont, QGuiApplication, QLinearGradient, QPainter, QPen
from PySide6.QtWidgets import QWidget
from client_hardware import HardwareReading


def game_rows(reading):
    def value(number, suffix):
        return '—' if number is None else f'{number:.0f}{suffix}'
    return [('显卡占用',value(reading.gpu_load,'%')),
            ('显卡温度',value(reading.gpu_temperature,'°C')),
            ('内存占用',value(reading.memory_load,'%')),
            ('游戏帧率',value(reading.game_fps,' FPS'))]


class GameOverlay(QWidget):
    def __init__(self):
        super().__init__(None,Qt.WindowType.Tool | Qt.WindowType.FramelessWindowHint |
                         Qt.WindowType.WindowStaysOnTopHint | Qt.WindowType.WindowDoesNotAcceptFocus |
                         Qt.WindowType.WindowTransparentForInput)
        self.setWindowTitle('若娜瓦 · 游戏性能')
        self.setAttribute(Qt.WidgetAttribute.WA_TranslucentBackground)
        self.setAttribute(Qt.WidgetAttribute.WA_ShowWithoutActivating)
        self.setAttribute(Qt.WidgetAttribute.WA_TransparentForMouseEvents)
        self.setFocusPolicy(Qt.FocusPolicy.NoFocus)
        try:
            options=json.loads((Path(__file__).parent/'config/game-overlay.json').read_text('utf-8'))
        except (OSError,ValueError):
            options={}
        if not isinstance(options,dict): options={}
        self.corner=options.get('corner')
        if self.corner not in ('top-left','top-right','bottom-left','bottom-right'): self.corner='top-left'
        metrics=options.get('metrics')
        self.indices=[i for i,key in enumerate(('gpu','temperature','memory','fps'))
                      if isinstance(metrics,list) and key in metrics] or list(range(4))
        opacity=options.get('opacity')
        self.opacity=opacity if type(opacity) in (int,float) and .2<=opacity<=1 else .7
        self.setFixedSize(24+80*len(self.indices),32)
        self.reading = HardwareReading()

    def present(self, reading):
        self.reading = reading
        bounds = reading.game_bounds
        center = QPoint((bounds[0]+bounds[2])//2,(bounds[1]+bounds[3])//2) if bounds else QPoint()
        screen = (QGuiApplication.screenAt(center) if bounds else None) or QGuiApplication.primaryScreen()
        area=screen.geometry().adjusted(16,16,-16,-16)
        self.move(area.right()+1-self.width() if self.corner.endswith('right') else area.left(),
                  area.bottom()+1-self.height() if self.corner.startswith('bottom') else area.top())
        self.setAccessibleDescription('，'.join(game_rows(reading)[i][0]+' '+game_rows(reading)[i][1] for i in self.indices))
        self.update()
        if not self.isVisible():
            self.show()

    def paintEvent(self, event):
        painter = QPainter(self)
        painter.setRenderHint(QPainter.RenderHint.Antialiasing)
        rect = QRectF(self.rect()).adjusted(1,1,-1,-1)
        glass = QLinearGradient(rect.topLeft(),rect.bottomRight())
        glass.setColorAt(0,QColor(48,51,59,round(255*self.opacity)))
        glass.setColorAt(1,QColor(21,23,29,round(225*self.opacity)))
        painter.setBrush(glass)
        painter.setPen(QPen(QColor(255,255,255,78),1))
        painter.drawRoundedRect(rect,10,10)
        font = QFont(self.font())
        font.setPixelSize(11)
        digits = QFont(font)
        digits.setFamilies(['Consolas', *font.families()])
        painter.setFont(font)
        column = 80
        rows=game_rows(self.reading)
        for index,metric in enumerate(self.indices):
            _,value=rows[metric]
            left = 12+index*column
            if index:
                painter.setPen(QPen(QColor(255,255,255,35),1))
                painter.drawLine(QPoint(round(left-5),10),QPoint(round(left-5),22))
            label = ('GPU','温度','内存','FPS')[metric]
            value = value.removesuffix(' FPS')
            line = QRectF(left,4,column-10,24)
            painter.setFont(font)
            painter.setPen(QColor(218,224,234))
            painter.drawText(line,Qt.AlignmentFlag.AlignLeft | Qt.AlignmentFlag.AlignVCenter,label)
            hot=metric==1 and (self.reading.gpu_temperature or 0)>=85
            painter.setPen(QColor('#ffb37d' if hot else '#fafafa'))
            if metric==3 and self.reading.game_fps is None:
                value='— 暂缺'
                digits=QFont(font)
            painter.setFont(digits)
            painter.drawText(line,Qt.AlignmentFlag.AlignRight | Qt.AlignmentFlag.AlignVCenter,value)
