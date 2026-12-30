"""Main-screen chat and phone settings, scaled with the desktop scene."""
from dataclasses import replace
from fractions import Fraction
from concurrent.futures import Future
from threading import Thread
import math
from datetime import datetime
from client_calls import SHANGHAI
from client_models import VOICE_SETTINGS_ENGINES, uses_shared_qwen_key
from qwen_realtime import REALTIME_ENGINES
from qwen_tts_next import TTS_NEXT

from PySide6.QtCore import (QEvent, QEasingCurve, QPoint, QPointF, Property, QPropertyAnimation, QRectF,
                           QTimer, Qt, QUrl, Signal)
from PySide6.QtGui import (QBrush, QColor, QDesktopServices, QFont, QImage, QPainter, QPainterPath, QRegion,
                          QPen, QPixmap)
from PySide6.QtWidgets import (QAbstractButton, QApplication, QComboBox, QFrame, QGraphicsOpacityEffect,
    QGraphicsScene, QGraphicsView, QHBoxLayout, QLabel, QLineEdit, QPlainTextEdit,
    QScrollArea, QSizePolicy, QSlider, QStackedWidget,
    QVBoxLayout, QWidget)
from client_scene import PHONE_BODY, PHONE_SCREEN, PHONE_SCREEN_RADIUS, CHAT_PANEL, CHAT_PANEL_RADIUS, phone_clock

from client_fonts import typography, emphasis_font
from client_motion import animations_enabled, start_motion, MotionButton, pixel_aligned_point
from client_chat_widgets import ChatBubble, ChatMessage
from client_controls import compact_scroll
from client_settings_views import SettingsStatus, ProviderMark, build_appearance, build_about, model_name, read_artwork, write_artwork
from client_theme import COLORS, LIGHT_COLORS, themed
from voice_input import input_devices
from pcm_player import output_devices

CHAT_BOTTOM_MARGIN = 8
CHAT_COMPOSER_INSET = 12
CHAT_COMPOSER_RADIUS = 22

PHONE_CSS_TEMPLATE = '''
QWidget {background:transparent;color:$text;}
QWidget#phoneSurface {background:transparent;}
QWidget#chatPage {background:$surface;color:$text;}
QWidget#chatPage QWidget {color:$text;}
QLabel#userBubble, QLabel#assistantBubble {
    color:$text; border:0; font-size:15px; border-radius:16px; padding:10px 14px;
}
QLabel#userBubble {background:$bubble;}
QLabel#assistantBubble {background:$elevated;}
QWidget#chatPage QPushButton#navButton {color:$muted;}
QWidget#chatPage QPushButton#actionButton {color:$muted;font-size:12px;}
QWidget#chatPage QPushButton#actionButton:disabled {color:$disabled;}
QWidget#chatPage QPushButton#sendButton {background:$action;color:white;}
QWidget#chatPage QPushButton#sendButton:disabled {background:$border;color:$muted;}
QWidget#chatPage QWidget#composer {background:$input;border:1px solid $border;border-radius:COMPOSER_RADIUSpx;}
QWidget#chatPage QWidget#composer[editing="true"] {border-color:$focus;}
QWidget#chatPage QPlainTextEdit {color:$text;placeholder-text-color:$muted;selection-background-color:$selection;selection-color:$text;}
QWidget#chatPage QLabel#noteLabel, QWidget#chatPage QLabel#chatAuthor, QWidget#chatPage QLabel#chatTime {color:$muted;font-size:12px;}
QWidget#chatPage QLabel#replyFailed {color:$error;font-size:12px;}

QWidget#settingsPage {background:$background;color:$text;}
QWidget#settingsPage QWidget {color:$text;}
QWidget#settingsPage QWidget#groupCard {background:$card;border-radius:16px;}
QWidget#settingsPage QWidget#profileCard {background:transparent;}
QWidget#settingsPage QPushButton {color:$text;}
QWidget#settingsPage QPushButton#navButton {color:$text;}
QWidget#settingsPage QPushButton#settingsRow:hover {background:$hover;border-radius:10px;}
QWidget#settingsPage QPushButton#primaryButton {background:$action;color:white;}
QWidget#settingsPage QPushButton#primaryButton:disabled {background:$border;color:$muted;}
QWidget#settingsPage QPushButton#primaryButton[codexSignedIn="true"]:disabled {background:$action;color:white;}
QWidget#settingsPage QPushButton#secondaryButton {background:$elevated;}
QWidget#settingsPage QPushButton#secondaryButton:hover:enabled {background:$selection;}
QWidget#settingsPage QPushButton#secondaryButton:pressed {background:$pressed;}
QWidget#settingsPage QPushButton#secondaryButton:disabled {background:$border;color:$muted;}
QWidget#settingsPage QLabel#noteLabel {color:$muted;font-size:13px;}
QWidget#settingsPage QSlider::groove:horizontal {background:$border;height:3px;}
QWidget#settingsPage QSlider::sub-page:horizontal {background:$primary;height:3px;}
QWidget#settingsPage QSlider::handle:horizontal {
    background:$surface;border:1px solid $primary;width:17px;margin:-8px 0;border-radius:9px;}
QWidget#settingsPage QLineEdit#modelInput {background:$background;color:$text;border:1px solid $border;border-radius:10px;padding:8px 9px;placeholder-text-color:$muted;selection-background-color:$selection;selection-color:$text;}
QWidget#settingsPage QLineEdit#modelInput:focus {border-color:$gray;}
QWidget#settingsPage QComboBox {background:$elevated;color:$text;border:1px solid $border;border-radius:8px;padding:5px 8px;}
QWidget#settingsPage QComboBox:focus {border-color:$focus;}
QWidget#settingsPage QComboBox QAbstractItemView {background:$popup;color:$text;selection-background-color:$selection;}
QWidget#groupCard {background:$card;border-radius:16px;}
QWidget#composer {background:$input;border-radius:18px;}
QPushButton {background:transparent;border:0;padding:0;color:$text;}
QPushButton:focus,QPushButton:hover {border:0;}
QPushButton:disabled {color:$disabled;}
QPushButton#navButton {color:$muted;text-align:left;}
QPushButton#navButton:hover,QPushButton#navButton:pressed,QPushButton#navButton:focus {background:transparent;border:0;}
QPushButton#settingsRow:hover {background:$hover;border-radius:10px;}
QPushButton#actionButton {color:$muted;font-size:12px;padding:6px 2px;}
QPushButton#actionButton:disabled {color:$disabled;}
QPushButton#sendButton {background:$action;color:white;border-radius:17px;font-size:23px;}
QPushButton#sendButton:disabled {background:$border;color:$muted;}
QPushButton#primaryButton {background:$action;color:white;border-radius:10px;padding:13px;}
QPushButton#secondaryButton {background:$elevated;border-radius:10px;padding:13px;}
QPushButton#secondaryButton:hover, QPushButton#actionButton:hover,
QPushButton#navButton:hover {background:$hover;border-radius:8px;}
QPushButton#dangerButton {background:$alertBackground;color:$error;border:1px solid $alertBorder;border-radius:10px;padding:12px;}
QPushButton#dangerButton:hover {border-color:$error;}
QWidget#settingsPage QPushButton#primaryButton:hover:enabled {background:$actionHover;}
QWidget#settingsPage QPushButton#settingsRow:pressed,
QPushButton#secondaryButton:pressed, QPushButton#navButton:pressed {background:$pressed;}
QPushButton#dangerButton:disabled, QPushButton#secondaryButton:disabled {background:$border;color:$muted;}
QLabel#sectionLabel {color:$muted;font-size:12px;padding-left:14px;}
QLabel#noteLabel {color:$muted;font-size:12px;}
QLabel#pageTitle {font-size:24px;}
QLabel#navTitle {font-size:16px;}
QPlainTextEdit {background:transparent;border:0;padding:3px;color:$text;selection-background-color:$selection;selection-color:$text;}
QScrollArea {background:transparent;border:0;}
QScrollBar:vertical {background:transparent;width:6px;margin:2px 0;}
QScrollBar::handle:vertical {background:$border;min-height:24px;border-radius:3px;}
QScrollBar::add-line:vertical,QScrollBar::sub-line:vertical {height:0;}
QScrollBar::add-page:vertical,QScrollBar::sub-page:vertical {background:transparent;}
QSlider::groove:horizontal {height:4px;background:$border;border-radius:2px;}
QSlider::sub-page:horizontal {background:$primary;border-radius:2px;}
QSlider::handle:horizontal {background:white;border:0;width:19px;margin:-8px 0;border-radius:9px;}
'''.replace('COMPOSER_RADIUS', str(CHAT_COMPOSER_RADIUS))

def phone_css():
    return themed(PHONE_CSS_TEMPLATE)

def button(text, callback, name='navButton'):
    result = MotionButton(text)
    result.setObjectName(name)
    result.setCursor(Qt.CursorShape.PointingHandCursor)
    result.clicked.connect(callback)
    result.setMinimumHeight(34)
    return result


def note(text):
    label = QLabel(text)
    label.setObjectName('noteLabel')
    label.setWordWrap(True)
    return label


def api_key_input(label):
    edit = QLineEdit()
    edit.setObjectName('modelInput'); edit.setMinimumHeight(37); edit.setMaxLength(4096)
    edit.setAccessibleName(label); edit.setEchoMode(QLineEdit.EchoMode.Password)
    edit.setPlaceholderText('填写你的 API Key')
    return edit


def ronova_status(state, profile, now=None):
    if profile['angry']: return '想静一静'
    if state.get('incoming'): return '想找你聊聊'
    if state.get('call_requested'): return '陪你聊天'
    if state.get('responding') or state.get('busy'): return '忙碌'
    if profile['stage'] in ('close','bond'): return '开心'
    hour=(now or datetime.now(SHANGHAI)).hour
    if 9<=hour<18: return '忙碌'
    if hour>=21 or hour<3: return '加班中'
    return '休息中'


def navigation(back_text, title, back, trailing=None, avatar=None, leading=None):
    bar = QWidget()
    bar.setFixedHeight(44)
    layout = QHBoxLayout(bar)
    layout.setContentsMargins(14, 0, 14, 0)
    back_button = leading if leading is not None else button(back_text, back)
    back_button.setFixedWidth(82)
    layout.addWidget(back_button)
    heading = QLabel(title)
    heading.setObjectName('navTitle')
    heading.setFont(emphasis_font())
    heading.setAlignment(Qt.AlignmentFlag.AlignCenter)
    if avatar is None: layout.addWidget(heading, 1)
    else:
        identity = QWidget(); identity_layout = QHBoxLayout(identity)
        identity_layout.setContentsMargins(0,0,0,0); identity_layout.setSpacing(7)
        identity_layout.addStretch(); identity_layout.addWidget(avatar)
        identity_layout.addWidget(heading); identity_layout.addStretch()
        layout.addWidget(identity,1)
    if trailing is None:
        blank = QWidget(); blank.setFixedWidth(82); layout.addWidget(blank)
    else:
        trailing.setFixedWidth(82); layout.addWidget(trailing)
    return bar


class ElidedLabel(QLabel):
    def paintEvent(self, event):
        painter = QPainter(self)
        painter.setFont(self.font())
        painter.setPen(self.palette().color(self.foregroundRole()))
        if self.text()=='✓':
            painter.setRenderHint(QPainter.RenderHint.Antialiasing)
            painter.setPen(QPen(QColor(COLORS['error']),2.2,Qt.PenStyle.SolidLine,Qt.PenCapStyle.RoundCap,Qt.PenJoinStyle.RoundJoin))
            x,y=self.width()/2,self.height()/2
            painter.drawPolyline([QPointF(x-6,y),QPointF(x-2,y+4),QPointF(x+7,y-6)])
            return
        text = self.fontMetrics().elidedText(self.text(), Qt.TextElideMode.ElideMiddle, self.width())
        painter.drawText(self.rect(), int(Qt.AlignmentFlag.AlignVCenter | Qt.AlignmentFlag.AlignRight), text)


class SettingsIcon(QWidget):
    def __init__(self, name):
        super().__init__(); self.name=name; self.setFixedSize(24,24)
        self.setAttribute(Qt.WidgetAttribute.WA_TransparentForMouseEvents)

    def paintEvent(self,event):
        painter=QPainter(self); painter.setRenderHint(QPainter.RenderHint.Antialiasing)
        painter.translate(1,1)
        painter.scale(22/24,22/24)
        painter.setPen(QPen(QColor(COLORS['gray']),1.6,
                            Qt.PenStyle.SolidLine,Qt.PenCapStyle.RoundCap,Qt.PenJoinStyle.RoundJoin))
        painter.setBrush(Qt.BrushStyle.NoBrush)
        if self.name=='startup':
            painter.drawArc(QRectF(4,4,16,16),125*16,290*16)
            painter.drawLine(12,2,12,11)
        elif self.name=='pin':
            painter.drawPolyline([QPointF(x,y) for x,y in
                [(8,4),(16,4),(15,11),(19,15),(5,15),(9,11),(8,4)]])
            painter.drawLine(12,15,12,21)
        elif self.name=='desktop':
            painter.drawRoundedRect(QRectF(3,4,18,16),3,3)
            painter.drawLine(10,4,10,20)
            painter.drawLine(10,12,21,12)
        elif self.name=='account':
            painter.drawEllipse(QRectF(8,3,8,8))
            painter.drawArc(QRectF(4,12,16,12),0,180*16)
        elif self.name=='game':
            painter.drawRoundedRect(QRectF(3,7,18,12),4,4)
            painter.drawLine(6,13,12,13); painter.drawLine(9,10,9,16)
            painter.drawPoint(16,11); painter.drawPoint(18,14)
        elif self.name=='about':
            painter.drawEllipse(QRectF(3,3,18,18))
            painter.drawLine(12,11,12,17); painter.drawPoint(12,7)
        elif self.name=='animation':
            painter.drawPolyline([QPointF(4,7),QPointF(10,12),QPointF(4,17)])
            painter.drawPolyline([QPointF(12,7),QPointF(18,12),QPointF(12,17)])
        elif self.name=='avatar':
            painter.drawEllipse(QRectF(4,3,16,18))
            painter.drawArc(QRectF(8,7,8,9),180*16,180*16)
        elif self.name=='engine':
            painter.drawRoundedRect(QRectF(6,6,12,12),3,3)
            painter.drawRoundedRect(QRectF(10,10,4,4),1,1)
            for position in (9,15):
                painter.drawLine(position,3,position,6); painter.drawLine(position,18,position,21)
                painter.drawLine(3,position,6,position); painter.drawLine(18,position,21,position)
        elif self.name=='service':
            painter.drawRoundedRect(QRectF(4,9,10,7),3,3); painter.drawRoundedRect(QRectF(10,5,10,7),3,3)
        elif self.name=='mode':
            path=QPainterPath(); path.moveTo(8,4); path.cubicTo(5,4,4,7,5,10)
            path.cubicTo(7,15,11,19,16,20); path.cubicTo(19,20,21,17,19,15)
            path.lineTo(16,13); path.lineTo(13,15); path.lineTo(9,11); path.lineTo(11,8)
            path.closeSubpath(); painter.drawPath(path)
        elif self.name=='mic':
            painter.drawRoundedRect(QRectF(9,3,6,11),3,3)
            painter.drawArc(QRectF(6,7,12,11),180*16,180*16)
            painter.drawLine(12,18,12,21); painter.drawLine(9,21,15,21)
        elif self.name=='speaker':
            path=QPainterPath(); path.moveTo(5,10); path.lineTo(9,10); path.lineTo(13,6)
            path.lineTo(13,19); path.lineTo(9,15); path.lineTo(5,15); path.closeSubpath(); painter.drawPath(path)
            painter.drawArc(QRectF(12,7,9,11),-60*16,120*16)
        elif self.name=='autoplay':
            path=QPainterPath(); path.moveTo(8.5,6); path.lineTo(19,12); path.lineTo(8.5,18); path.closeSubpath()
            painter.drawEllipse(QRectF(3,3,18,18)); painter.drawPath(path)
        elif self.name=='memory':
            painter.drawRoundedRect(QRectF(5,4,14,17),3,3)
            painter.drawLine(9,9,15,9); painter.drawLine(9,13,15,13)
            painter.drawLine(9,17,13,17)
        elif self.name=='appearance':
            painter.drawRoundedRect(QRectF(4,5,16,11),2,2)
            painter.drawLine(12,16,12,20)
            painter.drawLine(8,20,16,20)
        elif self.name=='fontSize':
            painter.drawPolyline([QPointF(3,17),QPointF(6.5,9),QPointF(10,17)])
            painter.drawLine(QPointF(4.5,14),QPointF(8.5,14))
            painter.drawPolyline([QPointF(11,17),QPointF(16,6),QPointF(21,17)])
            painter.drawLine(QPointF(13,13),QPointF(19,13))
        elif self.name=='cooling':
            painter.drawEllipse(QRectF(10,10,4,4))
            blade=QPainterPath()
            blade.moveTo(11,10)
            blade.cubicTo(8,7,10,3,13,4)
            blade.cubicTo(16,5,15,8,13,10)
            painter.translate(12,12)
            blade.translate(-12,-12)
            for _ in range(3):
                painter.drawPath(blade)
                painter.rotate(120)
        else:
            painter.drawLine(5,7,19,7); painter.drawLine(9,4,15,4)
            painter.drawRoundedRect(QRectF(7,7,10,14),2,2)
            painter.drawLine(10,11,10,17); painter.drawLine(14,11,14,17)


class Chevron(QWidget):
    def __init__(self):
        super().__init__(); self.setFixedSize(10,20)
        self.setAttribute(Qt.WidgetAttribute.WA_TransparentForMouseEvents)

    def paintEvent(self,event):
        painter=QPainter(self); painter.setRenderHint(QPainter.RenderHint.Antialiasing)
        painter.setPen(QPen(QColor(COLORS['gray']),1.5,Qt.PenStyle.SolidLine,Qt.PenCapStyle.RoundCap,Qt.PenJoinStyle.RoundJoin))
        painter.drawPolyline([QPointF(3,5),QPointF(7,10),QPointF(3,15)])


class FoldoutChevron(Chevron):
    def __init__(self):
        super().__init__(); self.progress = 0.0

    def paintEvent(self, event):
        painter = QPainter(self); painter.setRenderHint(QPainter.RenderHint.Antialiasing)
        painter.setPen(QPen(QColor(self.property('chevronColor') or COLORS['gray']),1.5,Qt.PenStyle.SolidLine,
                           Qt.PenCapStyle.RoundCap,Qt.PenJoinStyle.RoundJoin))
        painter.translate(5,10); painter.rotate(90*self.progress)
        painter.drawPolyline([QPointF(-2,-5),QPointF(2,0),QPointF(-2,5)])


class ModelFoldout(QWidget):
    """Reveal a cached form while the surrounding cards follow its height."""
    def __init__(self, form, chevron):
        super().__init__(); self.form = form; form.setParent(self)
        form.installEventFilter(self)
        self.chevron = chevron; self.expanded = False; self._reveal = 0.0
        self._form_width = None; self._form_height = 0
        self._snapshot = None; self._snapshot_geometry = None
        self.setSizePolicy(QSizePolicy.Policy.Expanding,QSizePolicy.Policy.Fixed)
        self.setFixedHeight(0); self.hide(); self.setEnabled(False)
        self.animation = QPropertyAnimation(self,b'reveal',self)
        self.animation.setDuration(240)
        self.animation.setEasingCurve(QEasingCurve.Type.OutCubic)
        self.animation.finished.connect(self.finish)

    def get_reveal(self): return self._reveal

    def set_reveal(self, value):
        # Reserve space below the full form for the expansion's visible
        # overshoot. The fields retain their full geometry throughout.
        self._reveal = min(1.10,max(0.0,value))
        if not self.expanded and self._reveal==0:
            self._snapshot=None; self._snapshot_geometry=None
        if self.chevron is not None:
            self.chevron.progress = min(1.0,self._reveal); self.chevron.update()
        self.place_form()

    reveal = Property(float,get_reveal,set_reveal)

    def place_form(self, *, measure=False):
        width = max(1,self.width())
        if measure or self._form_width!=width:
            height = self.form.heightForWidth(width) if self.form.hasHeightForWidth() else self.form.sizeHint().height()
            height = max(height,self.form.minimumSizeHint().height())
            if (self._form_width,self._form_height)!=(width,height):
                self._form_width,self._form_height = width,height
                self.form.setGeometry(0,0,width,height)
        visible_height = round(self._form_height*self._reveal)
        if self.height()!=visible_height: self.setFixedHeight(visible_height)
        if self._snapshot is not None:
            if self._snapshot_geometry!=(width,self._form_height): self.capture_form()
            self.update()

    def capture_form(self):
        # Render text/inputs once at the view's actual raster scale. During
        # the height animation only the bitmap and sibling layout change.
        scale=self.devicePixelRatioF()
        proxy=self.window().graphicsProxyWidget()
        if proxy is not None and proxy.scene() is not None:
            views=proxy.scene().views()
            if views:
                scale=views[0].devicePixelRatioF()
        self._snapshot_geometry=(self.form.width(),self.form.height())
        image=QPixmap(max(1,math.ceil(self.form.width()*scale)),
                      max(1,math.ceil(self.form.height()*scale)))
        image.setDevicePixelRatio(scale); image.fill(Qt.GlobalColor.transparent)
        self.form.show()
        painter=QPainter(image)
        if self.form.property('transparentFoldoutSnapshot'):
            self.form.render(painter,QPoint(),QRegion(),QWidget.RenderFlag.DrawChildren)
        else:
            self.form.render(painter,QPoint())
        painter.end()
        self._snapshot=image
        self.form.hide()

    def paintEvent(self,event):
        if self._snapshot is not None:
            painter=QPainter(self)
            painter.setRenderHint(QPainter.RenderHint.SmoothPixmapTransform)
            painter.drawPixmap(pixel_aligned_point(painter,QPointF()),self._snapshot)

    def eventFilter(self, watched, event):
        if watched is self.form and event.type()==QEvent.Type.LayoutRequest:
            self.place_form(measure=True)
        return super().eventFilter(watched,event)

    def resizeEvent(self, event):
        super().resizeEvent(event); self.place_form()

    def animate(self, expanded):
        if self.expanded == expanded: return
        self.expanded = expanded; self.animation.stop()
        if expanded:
            self.setEnabled(True); self.show(); self.place_form(measure=True)
        if not animations_enabled():
            self.set_reveal(float(expanded)); self.finish(); return
        distance=abs(float(expanded)-self._reveal)
        if distance<.001:
            self.set_reveal(float(expanded)); self.finish(); return
        curve = QEasingCurve(QEasingCurve.Type.InOutCubic)
        self.animation.setEasingCurve(curve)
        self.animation.setDuration(max(90,round((240 if expanded else 200)*distance)))
        self.animation.setStartValue(self._reveal)
        self.animation.setEndValue(float(expanded))
        if self._snapshot is None: self.capture_form()
        start_motion(self.animation)

    def finish(self):
        self._snapshot=None; self._snapshot_geometry=None
        self.form.setVisible(self.expanded)
        if not self.expanded:
            self.hide()
            self.setEnabled(False)
        self.update()


class Switch(QAbstractButton):
    """An accessible binary switch with an animated thumb."""
    def __init__(self, checked=False, parent=None):
        super().__init__(parent)
        self.setCheckable(True); self.setChecked(checked)
        self.setFixedSize(44, 30)
        self._press_x = 0.0
        self._dragging = False
        self.setCursor(Qt.CursorShape.PointingHandCursor)
        self.setAccessibleName('自动播放文字回复')
        self._position = float(checked)
        self.animation = QPropertyAnimation(self, b'position', self)
        self.animation.setDuration(180)
        self.animation.setEasingCurve(QEasingCurve.Type.OutCubic)
        self.toggled.connect(self.animate)

    def get_position(self): return self._position
    def set_position(self, value): self._position = value; self.update()
    position = Property(float, get_position, set_position)

    def animate(self, checked):
        self.animation.stop()
        self.animation.setStartValue(self._position)
        self.animation.setEndValue(float(checked)); start_motion(self.animation)

    def sync(self, checked):
        if checked == self.isChecked(): return
        self.blockSignals(True); self.setChecked(checked); self.blockSignals(False)
        self.animate(checked)

    def paintEvent(self, event):
        painter = QPainter(self); painter.setRenderHint(QPainter.RenderHint.Antialiasing)
        painter.setOpacity(1 if self.isEnabled() else .45)
        painter.setPen(Qt.PenStyle.NoPen)
        off,on=QColor(COLORS['border']),QColor(COLORS['primary'])
        painter.setBrush(QColor.fromRgbF(*[
            start+(end-start)*self._position
            for start,end in zip(off.getRgbF()[:3],on.getRgbF()[:3])]))
        painter.drawRoundedRect(QRectF(4, 4.5, 36, 21), 10.5, 10.5)
        painter.setBrush(QColor('#FFFFFF'))
        painter.drawEllipse(QRectF(6 + 15*self._position, 6.5, 17, 17))
        if self.hasFocus():
            painter.setBrush(Qt.BrushStyle.NoBrush); painter.setPen(QPen(QColor(COLORS['muted']), 1))
            painter.drawRoundedRect(QRectF(1.5, 2, 41, 26), 13, 13)



    def mousePressEvent(self, event):
        self._press_x = event.position().x()
        self._dragging = False
        super().mousePressEvent(event)

    def mouseMoveEvent(self, event):
        if event.buttons() & Qt.MouseButton.LeftButton:
            if abs(event.position().x() - self._press_x) >= 5:
                self._dragging = True
            if self._dragging:
                self.animation.stop()
                self.set_position(max(0.0, min(1.0, (event.position().x() - 14.5) / 15)))
                event.accept()
                return
        super().mouseMoveEvent(event)

    def mouseReleaseEvent(self, event):
        if event.button() == Qt.MouseButton.LeftButton and (self._dragging or abs(event.position().x() - self._press_x) >= 5):
            self.setDown(False)
            checked = event.position().x() >= self.width() / 2
            if checked == self.isChecked():
                self.animate(checked)
            else:
                self.setChecked(checked)
            event.accept()
            return
        super().mouseReleaseEvent(event)


ThemeSwitch = Switch


class FontSizeSlider(QSlider):
    def wheelEvent(self, event):
        event.ignore()


class PageTransition(QWidget):
    """Blend complete frames; interrupted navigation captures the visible blend."""
    def __init__(self, parent, *, translucent=False):
        super().__init__(parent); self.snapshot=None; self.incoming=None; self._progress=1.0
        self.direction=0; self.translucent=translucent
        self.setAttribute(Qt.WidgetAttribute.WA_TransparentForMouseEvents)
        self.setAttribute(Qt.WidgetAttribute.WA_OpaquePaintEvent, not translucent)
        self.setFocusPolicy(Qt.FocusPolicy.NoFocus)
        self.animation=QPropertyAnimation(self,b'progress',self)
        self.animation.setEasingCurve(QEasingCurve.Type.InOutCubic)
        self.animation.finished.connect(self.finish)
        self.hide()

    def get_progress(self): return self._progress
    def set_progress(self, value): self._progress=value; self.update()
    progress=Property(float,get_progress,set_progress)

    def start(self, snapshot, incoming, duration=280, direction=0, bounds=None, content_rect=None):
        self.animation.stop(); self.snapshot=snapshot; self.incoming=incoming
        self.direction=direction; self.set_progress(0)
        self.animation.setEasingCurve(QEasingCurve.Type.OutCubic if direction else QEasingCurve.Type.InOutCubic)
        self.setGeometry(self.parentWidget().rect() if bounds is None else bounds)
        self.content_rect=QRectF(self.rect()) if content_rect is None else content_rect
        self.show(); self.raise_()
        self.animation.setDuration(duration)
        self.animation.setStartValue(0); self.animation.setEndValue(1); start_motion(self.animation)

    def finish(self):
        self.hide(); self.snapshot=None; self.incoming=None

    def cancel(self):
        self.animation.stop(); self.finish()

    def paintEvent(self,event):
        if self.snapshot is not None:
            painter=QPainter(self)
            painter.setRenderHint(QPainter.RenderHint.SmoothPixmapTransform)
            if self.translucent:
                # These frames already include the phone and its antialiased
                # outline. Replace the live backing with a premultiplied blend.
                painter.setCompositionMode(QPainter.CompositionMode.CompositionMode_Source)
            else:
                painter.fillRect(self.rect(),QColor(COLORS['background']))
            origin = pixel_aligned_point(painter,QPointF())
            painter.drawPixmap(origin,self.snapshot)
            painter.setOpacity(self._progress)
            painter.drawPixmap(origin,self.incoming)
            if not self.direction:
                return
            content=self.content_rect; width=content.width(); progress=self._progress
            painter.setCompositionMode(QPainter.CompositionMode.CompositionMode_SourceOver)
            painter.setOpacity(1)
            painter.setClipRect(content)
            def page(frame, offset):
                painter.save()
                painter.translate(pixel_aligned_point(painter,QPointF(offset,0)))
                # Child widgets have transparent backgrounds. Every moving
                # page needs its own backing, including the blank areas, so
                # old controls are fully covered before the compositor leaves.
                painter.setClipRect(content,Qt.ClipOperation.IntersectClip)
                painter.fillRect(content,QColor(COLORS['background']))
                painter.drawPixmap(QPointF(),frame); painter.restore()
            if self.direction>0:
                page(self.snapshot,-width*.22*progress)
                page(self.incoming,width*(1-progress))
            else:
                page(self.incoming,-width*.22*(1-progress))
                page(self.snapshot,width*progress)


class AnimatedStack(QStackedWidget):
    def __init__(self,parent=None):
        super().__init__(parent); self.transition=PageTransition(self); self._trail=[]

    def setCurrentWidget(self, widget, *, animate=True):
        if self.indexOf(widget)<0: return
        if widget is self.currentWidget(): return
        animate = animate and animations_enabled()
        visible=animate and self.isVisible() and self.currentWidget() is not None
        ancestor=self.parentWidget(); overlay=None
        while ancestor is not None and overlay is None:
            candidate=getattr(getattr(ancestor,'main',None),'overlay',None)
            if candidate and candidate.surface.isAncestorOf(self):
                overlay=candidate
            ancestor=ancestor.parentWidget()
        context=overlay.stack_context(self) if visible and overlay and overlay.isVisible() else None
        if context:
            bounds,content=context
            snapshot=overlay.main.grab(bounds)
            overlay.cancel_subpages()
            if overlay.transition.snapshot is not None:
                overlay.transition.cancel(); overlay.finished()
        else: snapshot=self.grab() if visible else None
        self.transition.cancel()
        current=self.currentWidget()
        if current is not None:
            for scroll in current.findChildren(QScrollArea):
                scroll.setProperty('_ronova_scroll_y',scroll.verticalScrollBar().value())
        if not self._trail and current is not None: self._trail.append(current)
        direction=-1 if widget in self._trail else 1
        if widget in self._trail: self._trail=self._trail[:self._trail.index(widget)+1]
        else: self._trail.append(widget)
        super().setCurrentIndex(self.indexOf(widget))
        QApplication.sendPostedEvents(None,QEvent.Type.LayoutRequest)
        for scroll in widget.findChildren(QScrollArea):
            position = scroll.property('_ronova_scroll_y')
            if position is not None:
                scroll.verticalScrollBar().setValue(position)
        if animate and snapshot is not None:
            # Scroll areas settle their ranges through posted layout requests.
            # Capture the final viewport, not a transient scrollbar/layout.
            for _ in range(2): QApplication.sendPostedEvents(None,QEvent.Type.LayoutRequest)
            if context:
                # Capture through the actual view at its display transform. A
                # widget grab inside a proxy can rasterize text at a different
                # pixel phase, then sharpen/move when the real page returns.
                incoming=overlay.main.grab(bounds)
                self.transition.setParent(overlay.main)
                self.transition.start(snapshot,incoming,duration=240,direction=direction,
                                      bounds=bounds,content_rect=content)
            else:
                self.transition.start(snapshot,self.grab(),duration=240,direction=direction)

    def setCurrentIndex(self, index):
        widget=self.widget(index)
        if widget is not None: self.setCurrentWidget(widget)

    def resizeEvent(self,event):
        super().resizeEvent(event)
        if hasattr(self,'transition'): self.transition.cancel()


class SettingsRow(MotionButton):
    def __init__(self, title, value='', icon='', callback=None, toggle=None, disclosure=True, subtitle=''):
        super().__init__()
        self.setObjectName('settingsRow'); self.setMinimumHeight(50)
        self.setAccessibleName(title); self.setCursor(Qt.CursorShape.PointingHandCursor)
        layout = QHBoxLayout(self); layout.setContentsMargins(13, 7, 13, 7); layout.setSpacing(9)
        if icon:
            layout.addWidget(SettingsIcon(icon))
        self.title = QLabel(title)
        self.title.setAttribute(Qt.WidgetAttribute.WA_TransparentForMouseEvents)
        if subtitle:
            column = QVBoxLayout(); column.setContentsMargins(0,0,0,0); column.setSpacing(3)
            column.addWidget(self.title)
            self.subtitle = QLabel(subtitle); self.subtitle.setWordWrap(True)
            self.subtitle.setStyleSheet(themed('color:$muted;font-size:13px;'))
            self.subtitle.setAttribute(Qt.WidgetAttribute.WA_TransparentForMouseEvents)
            column.addWidget(self.subtitle); layout.addLayout(column,1)
        else: layout.addWidget(self.title)
        if not subtitle: layout.addStretch(1)
        self.value = ElidedLabel(value); self.value.setMaximumWidth(128)
        self.value.setStyleSheet(themed('color:$muted;font-size:13px;'))
        self.value.setAttribute(Qt.WidgetAttribute.WA_TransparentForMouseEvents)
        layout.addWidget(self.value)
        if toggle:
            layout.addWidget(toggle)
            self.clicked.connect(toggle.click)
        elif callback:
            if disclosure:
                layout.addWidget(Chevron())
            # QPushButton's checked argument must never replace a choice value.
            self.clicked.connect(lambda _checked=False:callback())


class InlineChoicePicker(QWidget):
    """An inline disclosure with the same spring finish as model cards."""
    currentIndexChanged = Signal(int)

    def __init__(self):
        super().__init__(); self._choices=[]; self._index=-1; self.options=[]
        self.setObjectName('ttsEngineInput')
        self.setStyleSheet(themed('QWidget#ttsEngineInput {background:$surface;border:1px solid $border;border-radius:10px;}'))
        layout=QVBoxLayout(self);layout.setContentsMargins(0,0,0,0);layout.setSpacing(0)
        self.header=SettingsRow('',callback=self.toggle,disclosure=False)
        self.setFocusProxy(self.header)
        self.header.setMinimumHeight(40);self.header.layout().setContentsMargins(10,5,10,5)
        self.header.title.setWordWrap(True)
        self.header.title.setSizePolicy(QSizePolicy.Policy.Expanding,QSizePolicy.Policy.Preferred)
        self.header.layout().setStretch(0,1);self.header.layout().setStretch(1,0)
        self.header.value.hide()
        self.chevron=FoldoutChevron();self.header.layout().addWidget(self.chevron)
        self.header.setAccessibleDescription('点击展开语音合成引擎选项')
        layout.addWidget(self.header)
        form=QWidget();self.option_layout=QVBoxLayout(form)
        self.option_layout.setContentsMargins(4,0,4,6);self.option_layout.setSpacing(0)
        self.foldout=ModelFoldout(form,self.chevron);layout.addWidget(self.foldout)

    def addItem(self, text, data):
        index=len(self._choices);self._choices.append((text,data))
        option=SettingsRow(text,callback=lambda:self.choose(index),disclosure=False)
        option.setMinimumHeight(39);option.title.setWordWrap(True)
        option.title.setSizePolicy(QSizePolicy.Policy.Expanding,QSizePolicy.Policy.Preferred)
        option.layout().setStretch(0,1);option.layout().setStretch(1,0)
        option.layout().setContentsMargins(8,5,8,5)
        option.value.setFixedWidth(18);option.value.setStyleSheet(themed('color:$muted;font-size:17px;'))
        option.setProperty('choice',data);self.option_layout.addWidget(option);self.options.append(option)
        if self._index<0:self.setCurrentIndex(0)

    def count(self):return len(self._choices)
    def itemData(self,index):return self._choices[index][1]
    def itemText(self,index):return self._choices[index][0]
    def findData(self,data):return next((i for i,item in enumerate(self._choices) if item[1]==data),-1)
    def currentData(self):return self.itemData(self._index) if self._index>=0 else None
    def currentText(self):return self.itemText(self._index) if self._index>=0 else ''

    def setCurrentIndex(self,index):
        if not 0<=index<self.count():return
        changed=index!=self._index;self._index=index
        self.header.title.setText(self.currentText());self.header.setAccessibleName(self.currentText())
        for i,option in enumerate(self.options):option.value.setText('✓' if i==index else '')
        if changed:self.currentIndexChanged.emit(index)

    def toggle(self):
        self.hidePopup() if self.foldout.expanded else self.showPopup()

    def showPopup(self):
        if not self.isEnabled():return
        self.header.setAccessibleDescription('点击收起语音合成引擎选项')
        self.foldout.animate(True)

    def hidePopup(self):
        self.header.setAccessibleDescription('点击展开语音合成引擎选项')
        self.foldout.animate(False)

    def choose(self,index):
        self.setCurrentIndex(index);self.hidePopup();self.header.setFocus()


class TTSNextFoldout(ModelFoldout):
    def __init__(self, save):
        form = QWidget()
        super().__init__(form, None)
        fields = QVBoxLayout(form); fields.setContentsMargins(0,4,0,6); fields.setSpacing(6)
        self.save = button('保存并使用语音引擎', save, 'primaryButton')
        fields.addWidget(note('使用 Qwen 分组的 API Key。')); fields.addWidget(self.save)


def group(rows):
    card = QWidget(); card.setObjectName('groupCard')
    layout = QVBoxLayout(card); layout.setContentsMargins(0, 0, 0, 0); layout.setSpacing(0)
    for index, row in enumerate(rows):
        if index:
            line = QFrame(); line.setFixedHeight(1); line.setStyleSheet(themed('background:$border;margin-left:46px;margin-right:16px;'))
            layout.addWidget(line)
        layout.addWidget(row)
    return card


class ChatAvatar(QWidget):
    def __init__(self, main, own=False, size=34, animated=False):
        super().__init__(); self.main=main; self.own=own; self.animated=animated
        self.setObjectName('userAvatar' if own else 'ronovaAvatar')
        self.setAccessibleName('你的头像' if own else '若娜瓦头像')
        self.setFixedSize(size,size)

    def paintEvent(self,event):
        painter=QPainter(self); painter.setRenderHint(QPainter.RenderHint.Antialiasing)
        painter.setRenderHint(QPainter.RenderHint.SmoothPixmapTransform)
        rect=QRectF(self.rect()).adjusted(1,1,-1,-1)
        painter.setPen(Qt.PenStyle.NoPen)
        if self.own:
            painter.setBrush(QColor(COLORS['elevated'])); painter.drawRoundedRect(rect,11,11)
            painter.setBrush(Qt.BrushStyle.NoBrush)
            painter.setPen(QPen(QColor(COLORS['gray']),1.6,Qt.PenStyle.SolidLine,Qt.PenCapStyle.RoundCap))
            scale=self.width()/34; painter.scale(scale,scale)
            painter.drawEllipse(QRectF(12,7,10,10))
            painter.drawArc(QRectF(7,19,20,17),0,180*16)
        else:
            target=rect.adjusted(1,1,-1,-1) if self.animated else rect
            transform=painter.deviceTransform()
            scale=max(math.hypot(transform.m11(),transform.m12()),
                      math.hypot(transform.m21(),transform.m22()))
            # Include proxy-view zoom, monitor DPR and the speaking pulse.
            pixels=target.width()*scale*(1.09 if self.animated else 1)
            avatar=self.main.assets.avatar_pixmap(pixels)
            if self.animated:
                self.main.speaking_motion.paint(painter,avatar,target)
            else:
                radius=self.width()*.3
                clip=QPainterPath(); clip.addRoundedRect(rect,radius,radius); painter.setClipPath(clip)
                painter.drawPixmap(rect,avatar,QRectF(avatar.rect()))


class ReplyActionButton(MotionButton):
    """Compact, accessible icons under the reply they operate on."""
    labels = {'retry':'重试回复','regenerate':'重新生成回复','copy':'复制消息','replay':'播放语音','stop':'停止语音'}

    def __init__(self, action, record_id, callback):
        super().__init__('', shape='none')
        self.action = action
        self.message = None
        self.phase = 0
        self.setObjectName('replyActionButton')
        self.setProperty('recordId',record_id); self.setProperty('replyAction',action)
        self.setFixedSize(28,28)
        self.setAccessibleName(self.labels[action]); self.setToolTip(self.labels[action])
        self.setCursor(Qt.CursorShape.PointingHandCursor)
        self.clicked.connect(callback)

    def focusInEvent(self, event):
        super().focusInEvent(event)
        if self.message is not None: self.message.reveal(True)

    def focusOutEvent(self, event):
        super().focusOutEvent(event)
        if self.message is not None:
            QTimer.singleShot(0,self.message,self.message.restore_visibility)

    def paintEvent(self, event):
        if self.action in ('copy','regenerate') and self.message is not None and not (
                self.message.revealed or self.hasFocus() or self.underMouse()):
            return
        painter=QPainter(self); painter.setRenderHint(QPainter.RenderHint.Antialiasing)
        if self.isEnabled() and (self.underMouse() or self.hasFocus() or self.feedback>.001):
            painter.setPen(Qt.PenStyle.NoPen)
            painter.setBrush(QColor(COLORS['selection'] if self.feedback>.001 else COLORS['elevated']))
            painter.drawRoundedRect(QRectF(self.rect()).adjusted(1,1,-1,-1),6,6)
        painter.translate(self.width()/2,self.height()/2)
        color=QColor(COLORS['muted'] if self.isEnabled() else COLORS['disabled'])
        painter.setPen(QPen(color,1.5,Qt.PenStyle.SolidLine,
                           Qt.PenCapStyle.RoundCap,Qt.PenJoinStyle.RoundJoin))
        painter.setBrush(Qt.BrushStyle.NoBrush)
        if self.action=='copy':
            painter.drawRoundedRect(QRectF(-3,-3,10,11),2,2)
            painter.drawPolyline([QPointF(-3,4),QPointF(-7,4),QPointF(-7,-7),QPointF(3,-7),QPointF(3,-3)])
        elif self.action in ('retry','regenerate'):
            painter.drawArc(QRectF(-7,-7,14,14),40*16,295*16)
            path=QPainterPath(); path.moveTo(2,-7); path.lineTo(7,-7); path.lineTo(7,-2)
            painter.drawPath(path)
        elif self.action=='replay':
            # The speaker spans x=-7..14; center those bounds inside 28px.
            # The old translation put the outer wave on the clipping edge.
            painter.translate(-3.5,0)
            path=QPainterPath(); path.moveTo(-7,-3); path.lineTo(-3,-3)
            path.lineTo(1,-7); path.lineTo(1,7); path.lineTo(-3,3)
            path.lineTo(-7,3); path.closeSubpath(); painter.drawPath(path)
            painter.drawArc(QRectF(0,-5,9,10),-65*16,130*16)
            painter.drawArc(QRectF(0,-8,14,16),-60*16,120*16)
        else:
            for index in range(4):
                height = 3+5*(.5+.5*math.sin(self.phase*.55+index*1.1))
                x = -9+index*4
                painter.drawLine(QPointF(x,-height),QPointF(x,height))
            painter.setPen(Qt.PenStyle.NoPen); painter.setBrush(color)
            painter.drawRoundedRect(QRectF(8,-3,5,6),1,1)


class MessageHistory(QScrollArea):
    def __init__(self, main):
        super().__init__(); self.main=main; self.setWidgetResizable(True)
        self.setHorizontalScrollBarPolicy(Qt.ScrollBarPolicy.ScrollBarAlwaysOff)
        compact_scroll(self)
        self.content = QWidget(); self.setWidget(self.content)
        self.rows = QVBoxLayout(self.content); self.rows.setContentsMargins(12, 8, 12, 8); self.rows.setSpacing(0)
        self.last = None; self.plain_text = ''; self.active_avatar=None
        self.phase = 0
        self.activity = QTimer(self,interval=120)
        self.activity.timeout.connect(self.advance_activity)
        self.pending_labels = []
        self.action_buttons = {}
        self.reply_avatars = {}
        self._messages = {}; self._empty_mode = None
        self._scroll_target = None; self._restoring_scroll = False
        self._scroll_timer = QTimer(self); self._scroll_timer.setSingleShot(True)
        self._scroll_timer.timeout.connect(self.restore_scroll)
        self.verticalScrollBar().rangeChanged.connect(lambda *_:self._scroll_timer.start(0))
        self.verticalScrollBar().valueChanged.connect(self.remember_scroll)
        self.viewport().installEventFilter(self)

    def toPlainText(self): return self.plain_text

    def remember_scroll(self, value):
        if self._restoring_scroll or self._scroll_timer.isActive(): return
        self._scroll_target = None if value >= self.verticalScrollBar().maximum()-15 else value

    def restore_scroll(self):
        scrollbar = self.verticalScrollBar()
        self._restoring_scroll = True
        try:
            scrollbar.setValue(scrollbar.maximum() if self._scroll_target is None else self._scroll_target)
        finally: self._restoring_scroll = False

    def refresh(self, records):
        signature = tuple((row['id'],row['user'],row['assistant'],row['state'],row.get('created'),row.get('updated'),row.get('source')) for row in records)
        if signature == self.last:
            self.sync_actions(records)
            if self.active_avatar: self.active_avatar.update()
            return
        latest_changed = self.last is None or signature[-1:] != self.last[-1:]
        self.last = signature
        scrollbar = self.verticalScrollBar()
        at_bottom = scrollbar.value() >= scrollbar.maximum()-15
        self._scroll_target = None if latest_changed or at_bottom else scrollbar.value()
        # Bubble wrapping can update the range after this refresh. Follow that
        # settled range too, so a growing reply stays at the newest line.
        self._scroll_timer.start(0)
        self.viewport().setUpdatesEnabled(False)
        try:
            empty_mode=not records
            if self._empty_mode!=empty_mode:
                while self.rows.count():
                    item=self.rows.takeAt(0)
                    if item.widget():item.widget().hide();item.widget().deleteLater()
                self._messages.clear();self._empty_mode=empty_mode
                if empty_mode:
                    empty=note('凡人，想说什么就写下来。')
                    empty.setAlignment(Qt.AlignmentFlag.AlignCenter)
                    self.rows.addStretch(1);self.rows.addWidget(empty);self.rows.addStretch(2)
                else:self.rows.addStretch(1)
            desired=[(row['id'],own) for row in records for own in (True,False) if not own or row['user']]
            retained=set(desired)
            for key in list(self._messages):
                if key not in retained:
                    message=self._messages.pop(key)['widget']
                    self.rows.removeWidget(message);message.hide();message.deleteLater()
            self.plain_text='';position=0
            labels={'pending':'回应中…','failed':'回复失败 · 可重试','cancelled':'已中断','interrupted':'已中断','completed':''}
            previous_sender = None; previous_time = None
            for row in records:
                empty_reply = ('没能完成这次回复。' if row['state']=='failed' else
                               '本次回应已停止。' if row['state'] in ('cancelled','interrupted') else '…')
                for own,text in ((True,row['user']),(False,row['assistant'] or empty_reply)):
                    if own and not text:continue
                    key=(row['id'],own)
                    if key not in self._messages:self._messages[key]=self.build_message(row,own,text)
                    item=self._messages[key];message=item['widget']
                    if self.rows.indexOf(message)!=position:
                        self.rows.removeWidget(message);self.rows.insertWidget(position,message)
                    position+=1
                    if item['bubble'].text()!=text:item['bubble'].setText(text)
                    stamp = row.get('created') if own else row.get('updated',row.get('created'))
                    valid_time = isinstance(stamp,(int,float)) and math.isfinite(stamp)
                    separated = valid_time and (previous_time is None or abs(stamp-previous_time)>=300)
                    grouped = own == previous_sender and not separated
                    item['name'].setVisible(not own and not grouped)
                    item['avatar'].setVisible(not grouped)
                    item['time'].setVisible(separated)
                    if separated:
                        when = datetime.fromtimestamp(stamp,SHANGHAI)
                        pattern = '%H:%M' if when.date() == datetime.now(SHANGHAI).date() else '%m月%d日 %H:%M'
                        item['time'].setText(when.strftime(pattern))
                    message.layout().setContentsMargins(0,0 if position==1 else 6 if grouped else 16,0,0)
                    previous_sender = own
                    if valid_time: previous_time = stamp
                    if not own:
                        status='来电开场未完成' if row.get('source')=='incoming' and row['state']=='failed' else labels[row['state']]
                        label=item['status']
                        if label.text()!=status:
                            failed=row['state']=='failed'
                            label.setText(status)
                            label.setObjectName('replyFailed' if failed else 'noteLabel')
                            label.setFont(emphasis_font() if failed else QFont())
                            label.style().unpolish(label)
                            label.style().polish(label)
                        item['status'].setVisible(bool(status))
                    self.plain_text+=('你' if own else '若娜瓦')+'\n'+text+'\n'
            self.action_buttons={key[0]:item['buttons'] for key,item in self._messages.items() if not key[1]}
            self.reply_avatars={key[0]:item['avatar'] for key,item in self._messages.items() if not key[1]}
            self.fit_messages()
            self.rows.activate()
            self.restore_scroll()
        finally:self.viewport().setUpdatesEnabled(True)
        self.sync_actions(records)

    def eventFilter(self, watched, event):
        if watched is self.viewport() and event.type()==QEvent.Type.Resize and hasattr(self,'_messages'):
            self.fit_messages()
        return super().eventFilter(watched,event)

    def fit_messages(self):
        available = max(80,self.viewport().width()-24)
        width = max(44,min(round(available*.8),available-40))
        for item in self._messages.values():
            item['wrapper'].setMaximumWidth(width)
            bubble = item['bubble']
            text = bubble.text()
            metrics = bubble.fontMetrics()
            content_width = metrics.horizontalAdvance(text)
            inner = max(1,width-28)
            cjk = sum('\u4e00' <= char <= '\u9fff' for char in text)
            balanced = ('\n' not in text and cjk > len(text)/2 and inner < content_width < inner*1.45)
            target = min(width,math.ceil(content_width/2)+28+metrics.horizontalAdvance('我')) if balanced else width
            bubble.setMaximumWidth(target)

    def resizeEvent(self, event):
        super().resizeEvent(event)
        if hasattr(self,'_messages'):
            self.fit_messages()

    def hideEvent(self, event):
        self.activity.stop()
        super().hideEvent(event)

    def advance_activity(self):
        self.phase += 1
        for label in self.pending_labels:
            label.setText('回应中'+'.'*((self.phase//3)%4))
        for buttons in self.action_buttons.values():
            if buttons['stop'].isVisible():
                buttons['stop'].phase = self.phase
                buttons['stop'].update()

    def build_message(self,row,own,text):
        message = ChatMessage()
        outer = QVBoxLayout(message); outer.setContentsMargins(0,0,0,0); outer.setSpacing(6)
        timestamp = QLabel(); timestamp.setObjectName('chatTime')
        timestamp.setAlignment(Qt.AlignmentFlag.AlignCenter)
        timestamp.hide(); outer.addWidget(timestamp)
        horizontal = QHBoxLayout(); horizontal.setContentsMargins(0,0,0,0); horizontal.setSpacing(8)
        outer.addLayout(horizontal)
        wrapper=QWidget();vertical=QVBoxLayout(wrapper)
        vertical.setContentsMargins(0,0,0,0);vertical.setSpacing(4)
        name=QLabel('你' if own else '若娜瓦');name.setObjectName('chatAuthor')
        name.setAlignment(Qt.AlignmentFlag.AlignRight if own else Qt.AlignmentFlag.AlignLeft)
        vertical.addWidget(name)
        bubble=ChatBubble(text)
        bubble.setObjectName('userBubble' if own else 'assistantBubble');bubble.setProperty('recordId',row['id'])
        bubble.setSizePolicy(QSizePolicy.Policy.Preferred,QSizePolicy.Policy.Preferred)
        line=QHBoxLayout();line.setContentsMargins(0,0,0,0)
        if own:line.addStretch(1)
        line.addWidget(bubble)
        if not own:line.addStretch(1)
        vertical.addLayout(line)
        status=None;buttons={}
        actions=QWidget();actions.setObjectName('replyActions');actions.setProperty('recordId',row['id'])
        tools=QHBoxLayout(actions);tools.setContentsMargins(0,0,0,0);tools.setSpacing(3)
        operations = []
        if not own:
            operations.extend((('replay',self.main.controller.replay),('stop',self.main.controller.stop_playback),
                               ('retry',self.main.controller.retry_failed),('regenerate',self.main.controller.regenerate)))
        operations.append(('copy',lambda _:QApplication.clipboard().setText(bubble.text())))
        if own: tools.addStretch(1)
        for action,callback in operations:
            item=ReplyActionButton(action,row['id'],lambda _checked=False,record_id=row['id'],operation=callback:
                self.main.safe(lambda:operation(record_id)))
            item.message = message
            if action == 'regenerate': item.setToolTip('重新生成一条回复，保留原来的聊天记录')
            tools.addWidget(item);buttons[action]=item
        if not own:
            status=note(''); status.setWordWrap(False)
            tools.addWidget(status,1); tools.addStretch(1)
        vertical.addWidget(actions)
        avatar_slot=QWidget();avatar_slot.setFixedSize(32,32)
        avatar=ChatAvatar(self.main,own,size=32,animated=not own);avatar.setParent(avatar_slot)
        if not own:horizontal.addWidget(avatar_slot,0,Qt.AlignmentFlag.AlignTop)
        else:horizontal.addStretch(1)
        horizontal.addWidget(wrapper)
        if own:horizontal.addWidget(avatar_slot,0,Qt.AlignmentFlag.AlignTop)
        else:horizontal.addStretch(1)
        return {'widget':message,'bubble':bubble,'status':status,'buttons':buttons,'avatar':avatar,
                'wrapper':wrapper,'name':name,'time':timestamp}

    def sync_actions(self, records):
        state=self.main.state
        ready=not (state.get('busy') or state.get('responding') or state.get('oath_active'))
        selected=self.main.controller.router.selected
        playing=state.get('playing',False)
        owner=state.get('playback_record_id')
        active_id=owner if playing else records[-1]['id'] if records else None
        self.active_avatar=self.reply_avatars.get(active_id)
        for record_id,avatar in self.reply_avatars.items():
            animated=record_id==active_id
            if avatar.animated!=animated:
                avatar.animated=animated; avatar.update()
        self.pending_labels = []
        for row in records:
            buttons=self.action_buttons.get(row['id'])
            if not buttons: continue
            current_backend=row.get('backend',selected)==selected
            completed = row['state']=='completed' and bool(row['assistant'].strip())
            failed = row['state'] in ('failed','cancelled','interrupted') and row.get('source')!='incoming'
            active_audio = playing and owner==row['id']
            buttons['copy'].setVisible(bool(row['assistant']))
            buttons['retry'].setVisible(failed)
            buttons['retry'].setEnabled(ready and current_backend and failed)
            buttons['regenerate'].setVisible(completed and bool(row['user']) and row.get('source')!='incoming')
            buttons['regenerate'].setEnabled(ready and current_backend and completed)
            buttons['replay'].setVisible(completed and not active_audio)
            buttons['replay'].setEnabled(ready and current_backend and completed)
            buttons['stop'].setVisible(active_audio)
            buttons['stop'].setEnabled(active_audio and not state.get('busy'))
            if row['state'] == 'pending':
                self.pending_labels.append(self._messages[(row['id'],False)]['status'])
        if self.isVisible() and (self.pending_labels or playing and owner in self.action_buttons):
            if not self.activity.isActive(): self.activity.start()
        else: self.activity.stop()


class SendButton(MotionButton):
    def __init__(self, callback, *, arrow=False):
        super().__init__('', shape='circle')
        self.arrow = arrow
        self.setObjectName('sendButton'); self.setFixedSize(34,34)
        if arrow:
            self.setStyleSheet(themed('''
                QPushButton { background:$primary; color:$surface; border:0; border-radius:17px; padding:0; }
                QPushButton:disabled { background:$border; color:$muted; }
            '''))
        self.setCursor(Qt.CursorShape.PointingHandCursor)
        self.setAccessibleName('发送消息'); self.setToolTip('Enter 发送 · Shift+Enter 换行')
        self.clicked.connect(callback)

    def paintEvent(self, event):
        super().paintEvent(event)
        painter = QPainter(self); painter.setRenderHint(QPainter.RenderHint.Antialiasing)
        painter.translate(QRectF(self.rect()).center() if self.arrow else self.rect().center())
        painter.scale(self.width()/34,self.height()/34)
        painter.setPen(QPen(self.palette().color(self.foregroundRole()),2,
            Qt.PenStyle.SolidLine,Qt.PenCapStyle.RoundCap,Qt.PenJoinStyle.RoundJoin))
        path = QPainterPath()
        if self.arrow:
            path.moveTo(0,7); path.lineTo(0,-7)
            path.moveTo(-6,-1); path.lineTo(0,-7); path.lineTo(6,-1)
        else:
            path.moveTo(7,-6); path.lineTo(7,4); path.lineTo(-7,4)
            path.moveTo(-2,-1); path.lineTo(-7,4); path.lineTo(-2,9)
        painter.drawPath(path)


class CallIcon(MotionButton):
    def __init__(self, kind, label, size):
        super().__init__('', shape='circle')
        self.kind = kind
        self.setFixedSize(size, size)
        self.setAccessibleName(label); self.setToolTip(label)
        self.setCursor(Qt.CursorShape.PointingHandCursor)
        background = COLORS['alertBackground' if kind == 'oath' else 'elevated']
        self.setStyleSheet(themed(f'QPushButton{{background:{background};border-radius:{size//2}px;}}'
                                  'QPushButton:disabled{background:$elevated;}'))

    def paintEvent(self, event):
        super().paintEvent(event)
        painter = QPainter(self)
        painter.setRenderHint(QPainter.RenderHint.Antialiasing)
        painter.translate(self.width()/2-12, self.height()/2-12)
        color = COLORS['primary' if self.kind == 'oath' else 'muted']
        painter.setPen(QPen(QColor(color if self.isEnabled() else COLORS['disabled']), 1.7,
                            Qt.PenStyle.SolidLine, Qt.PenCapStyle.RoundCap,
                            Qt.PenJoinStyle.RoundJoin))
        path = QPainterPath()
        if self.kind == 'plus':
            path.moveTo(6,12); path.lineTo(18,12)
            path.moveTo(12,6); path.lineTo(12,18)
        elif self.kind == 'stop':
            painter.setBrush(QColor(color)); painter.setPen(Qt.PenStyle.NoPen)
            painter.drawRoundedRect(QRectF(7,7,10,10),2,2)
        elif self.kind == 'video':
            painter.drawRoundedRect(QRectF(3,6,12,12), 3, 3)
            path.moveTo(15,10); path.lineTo(21,6); path.lineTo(21,18); path.lineTo(15,14)
        elif self.kind == 'oath':
            painter.drawArc(QRectF(6,8.6,12,12.4), 120*16, 300*16)
            path.moveTo(8,6); path.lineTo(10,3); path.lineTo(14,3)
            path.lineTo(16,6); path.lineTo(12,11); path.closeSubpath()
        else:
            path.moveTo(7,3); path.lineTo(4,3); path.cubicTo(3,13.4,10.6,21,20,21)
            path.quadTo(21,21,21,20); path.lineTo(21,17)
            for x,y in ((16,15),(14,17),(9,13),(7,10),(9,8),(7,3)):
                path.lineTo(x,y)
        painter.drawPath(path)


class CallOptions(QFrame):
    def __init__(self, pane, plus_size):
        super().__init__(pane)
        self.setObjectName('callOptions')
        self.setStyleSheet(themed('QFrame#callOptions{background:$surface;border:1px solid $border;border-radius:16px;}'))
        self.setFixedSize(188,64)
        self.plus = CallIcon('plus', '展开陪伴选项', plus_size)
        self.voice = CallIcon('voice', '语音通话', 44)
        self.video = CallIcon('video', '视频通话', 44)
        self.oath = CallIcon('oath', '誓约', 44)
        self.oath.setEnabled(False)
        row = QHBoxLayout(self); row.setContentsMargins(12,10,12,10); row.setSpacing(16)
        for option in (self.voice, self.video, self.oath): row.addWidget(option)
        self.plus.clicked.connect(self.toggle)
        self.voice.clicked.connect(self.start_voice)
        self.video.clicked.connect(self.start_video)
        self.oath.clicked.connect(pane.main.open_oath)
        self.hide()
        QApplication.instance().installEventFilter(self)

    def toggle(self):
        if self.isVisible():
            self.hide()
            return
        pane = self.parentWidget()
        pane.main.sync_oath_entry()
        anchor = self.plus.mapTo(pane,QPoint(0,0))
        self.move(max(8,min(anchor.x(),pane.width()-self.width()-8)),max(0,anchor.y()-self.height()-8))
        self.show(); self.raise_()

    def start_voice(self):
        self.hide()
        self.parentWidget().main.start_phone_voice()

    def start_video(self):
        self.hide()
        self.parentWidget().main.start_phone_voice(video=True)

    def eventFilter(self, watched, event):
        if self.isVisible():
            if event.type() == QEvent.Type.KeyPress and event.key() == Qt.Key.Key_Escape:
                self.hide(); self.plus.setFocus(); return True
            if event.type() == QEvent.Type.MouseButtonPress:
                point = event.globalPosition().toPoint()
                if not any(widget.rect().contains(widget.mapFromGlobal(point)) for widget in (self, self.plus)):
                    self.hide()
        return super().eventFilter(watched, event)


class ChatInput(QPlainTextEdit):
    send_requested = Signal()

    def __init__(self):
        super().__init__(); self.composing = False
        self.setVerticalScrollBarPolicy(Qt.ScrollBarPolicy.ScrollBarAlwaysOff)
        self.empty_placeholder = '给若娜瓦发消息…'
        self.textChanged.connect(self.update_placeholder)
        self.update_placeholder()

    def update_placeholder(self):
        self.setPlaceholderText(self.empty_placeholder if self.document().isEmpty() and not self.composing else '')

    def inputMethodEvent(self,event):
        self.composing = bool(event.preeditString())
        # IME preedit text is visible before it becomes document text.
        self.update_placeholder()
        super().inputMethodEvent(event)
        self.update_placeholder()

    def keyPressEvent(self, event):
        if event.key() in (Qt.Key.Key_Return,Qt.Key.Key_Enter) and self.composing:
            event.accept()
            return
        if (event.key() in (Qt.Key.Key_Return,Qt.Key.Key_Enter)
                and not event.modifiers() & Qt.KeyboardModifier.ShiftModifier and not self.composing):
            event.accept()
            if not event.isAutoRepeat(): self.send_requested.emit()
        else: super().keyPressEvent(event)


class CompanionInput(ChatInput):
    def __init__(self):
        super().__init__()
        self.setStyleSheet('font-size:15px;padding:3px;')
        self.document().setDocumentMargin(0)
        self.setSizePolicy(QSizePolicy.Policy.Expanding,QSizePolicy.Policy.Fixed)
        self.textChanged.connect(self.fit_content)
        self.document().documentLayout().documentSizeChanged.connect(self.fit_content)
        typography().changed.connect(self.fit_content)
        self.fit_content()

    def fit_content(self, *_):
        lines = self.document().documentLayout().documentSize().height()
        height = max(34,min(144,round(lines*self.fontMetrics().lineSpacing())+6))
        if self.height() != height:
            self.setFixedHeight(height)
        self.setVerticalScrollBarPolicy(Qt.ScrollBarPolicy.ScrollBarAsNeeded if height>=144 else Qt.ScrollBarPolicy.ScrollBarAlwaysOff)

    def resizeEvent(self, event):
        super().resizeEvent(event)
        self.fit_content()


class TextPane(QWidget):
    def __init__(self, main):
        super().__init__(); self.main = main; self.setObjectName('chatPage')
        outer = QVBoxLayout(self); outer.setContentsMargins(0, 0, 0, 0); outer.setSpacing(0)
        settings = button('设置', main.settings); settings.setStyleSheet(themed('color:$muted;text-align:right;'))
        self.avatar=ChatAvatar(main,size=26,animated=True)
        self.call_button=button('通话', main.open_call)
        self.call_button.setAccessibleName('进入通话界面')
        self.call_button.setToolTip('进入手机通话界面')
        desktop = getattr(main, 'desktop', False)
        if desktop:
            self.call_button.setParent(self); self.call_button.hide()
            header = navigation('', '若娜瓦', None, avatar=self.avatar, leading=QWidget())
            header.layout().setContentsMargins(12,0,12,0)
            header.layout().itemAt(0).widget().setFixedWidth(34)
            header.layout().itemAt(header.layout().count()-1).widget().setFixedWidth(34)
            outer.addWidget(header)
        else:
            header = navigation('通话', '若娜瓦', main.open_call, settings,avatar=self.avatar,leading=self.call_button)
            self.call_button.setFixedWidth(60); settings.setFixedWidth(60)
            outer.addWidget(header)
        self.history = MessageHistory(main); outer.addWidget(self.history, 1)
        self.composer = composer = QWidget(); composer.setObjectName('composer')
        entry = QHBoxLayout(composer); entry.setContentsMargins(6,5,6,5); entry.setSpacing(6)
        self.input = CompanionInput()
        self.input.installEventFilter(self)
        self.input.setAccessibleName('消息内容')
        self.input.setTabChangesFocus(True)
        self.send = SendButton(self.submit, arrow=True)
        self.call_options = CallOptions(self,self.send.width()) if desktop else None
        self.plus = self.call_options.plus if self.call_options else CallIcon('plus','更多陪伴选项',34)
        if not self.call_options:
            self.plus.clicked.connect(self.open_options)
        entry.addWidget(self.plus,0,Qt.AlignmentFlag.AlignBottom)
        entry.addWidget(self.input,1)
        self.stop = CallIcon('stop','停止生成',34)
        self.stop.setObjectName('chatStop')
        self.stop.clicked.connect(self.stop_current)
        entry.addWidget(self.stop,0,Qt.AlignmentFlag.AlignBottom)
        entry.addWidget(self.send,0,Qt.AlignmentFlag.AlignBottom)
        bottom = QHBoxLayout()
        bottom.setContentsMargins(CHAT_COMPOSER_INSET, 0, CHAT_COMPOSER_INSET, CHAT_COMPOSER_INSET - CHAT_BOTTOM_MARGIN)
        bottom.addWidget(composer)
        outer.addLayout(bottom)
        self.input.send_requested.connect(self.submit)
        self.input.textChanged.connect(self.update_send)
        self.refresh()

    def eventFilter(self, watched, event):
        if watched is getattr(self,'input',None) and event.type() in (QEvent.Type.FocusIn,QEvent.Type.FocusOut):
            self.composer.setProperty('editing',event.type()==QEvent.Type.FocusIn)
            self.composer.style().unpolish(self.composer); self.composer.style().polish(self.composer)
        return super().eventFilter(watched,event)

    def open_options(self):
        from client_controls import PopupMenu
        menu = PopupMenu(self.plus)
        menu.addAction('通话',self.main.open_call)
        menu.addAction('设置',self.main.settings)
        menu.exec(self.plus.mapToGlobal(QPoint(0,0))-QPoint(0,menu.sizeHint().height()))

    def stop_current(self):
        operation = self.main.controller.cancel if self.main.state.get('responding') else self.main.controller.stop_playback
        self.main.safe(operation)

    def update_send(self):
        has_text = bool(self.input.toPlainText().strip())
        state = self.main.state
        active = state.get('responding') or state.get('playing')
        self.send.setEnabled(has_text and not state.get('busy') and not state.get('oath_active'))
        self.send.setVisible(not active or has_text)
        self.stop.setVisible(bool(active))
        self.stop.setEnabled(not state.get('busy'))
        label = '停止生成' if state.get('responding') else '停止播放'
        self.stop.setAccessibleName(label); self.stop.setToolTip(label)

    def submit(self):
        text = self.input.toPlainText().strip()
        submit = self.main.submit_phone_text if self.call_options else self.main.controller.submit
        if text and self.main.safe(lambda:submit(text)):
            self.input.clear()

    def refresh(self):
        self.avatar.update()
        self.call_button.setText('通话中' if self.main.state['call_requested'] else '通话')
        state = self.main.state
        if self.call_options:
            ready = state.get('voice_ready', True)
            for control, name in ((self.call_options.voice,'语音通话'),(self.call_options.video,'视频通话')):
                control.setEnabled(ready and not (state['busy'] or state['oath_active']))
                control.setToolTip(name if ready else '正在准备语音' if state.get('voice_preparing')
                                   else '语音未就绪，请在设置中加载声音')
        rows = self.main.controller.records(); self.history.refresh(rows)
        self.update_send()


class SettingsPane(QWidget):
    def __init__(self, main):
        super().__init__(); self.main = main; self.setObjectName('settingsPage')
        self.pending = None; self.pending_preference = None; self.queued_changes = {}; self.selection_buttons = []; self.selection_field = None
        self.model_fields = {}; self.model_save_buttons = {}; self.pending_model = False
        self.pending_tts_key = None
        self.pending_provider = None
        self.tts_next_drafts = set(); self.tts_next_forms = {}
        self.model_tts_combos = {}; self.provider_key_links = {}
        self.provider_key_fields = {}
        self.model_details = {}; self.expanded_model = None
        self.queued_model=None; self.device_future=None
        self.queued_reasoning = None
        self.reasoning_sliders = {}
        self.values = replace(main.controller.preferences)
        desktop = getattr(main, 'desktop', False)
        self.mics, self.speakers = [(None,'系统默认')], [(None,'系统默认')]
        self.font_timer = QTimer(self); self.font_timer.setSingleShot(True)
        self.font_timer.timeout.connect(self.save_font_size)
        self.queued_font = None
        outer = QVBoxLayout(self); outer.setContentsMargins(0, 0, 0, 0); outer.setSpacing(0)
        self.stack = AnimatedStack(); outer.addWidget(self.stack)
        self.root = QWidget(); self.stack.addWidget(self.root)
        layout = QVBoxLayout(self.root); layout.setContentsMargins(0, 0, 0, 0); layout.setSpacing(0)
        if not desktop: layout.addWidget(navigation('‹ 返回', '设置', self.leave))
        scroll = QScrollArea(); scroll.setWidgetResizable(True)
        scroll.setHorizontalScrollBarPolicy(Qt.ScrollBarPolicy.ScrollBarAlwaysOff)
        self.home_scroll = scroll
        body = QWidget(); scroll.setWidget(body); layout.addWidget(scroll, 1)
        compact_scroll(scroll)
        body_layout = QVBoxLayout(body); body_layout.setContentsMargins(16, 4, 16, 24); body_layout.setSpacing(16)
        profile = QWidget(); profile.setObjectName('profileCard')
        profile_layout = QHBoxLayout(profile); profile_layout.setContentsMargins(4, 8, 4, 12); profile_layout.setSpacing(13)
        avatar = ChatAvatar(main,size=48)
        avatar.setObjectName('profileAvatar')
        profile_layout.addWidget(avatar)
        identity = QVBoxLayout(); identity.setSpacing(3)
        name = QLabel('若娜瓦'); name.setStyleSheet('font-size:18px;')
        name.setFont(emphasis_font())
        self.profile_status=note(''); self.profile_status.setObjectName('ronovaStatus')
        self.profile_status.setStyleSheet(themed('color:$muted;font-size:13px;'))
        identity.addWidget(name); identity.addWidget(self.profile_status)
        profile_layout.addLayout(identity, 1); body_layout.addWidget(profile)
        self.start_on_login = Switch(self.values.start_on_login)
        self.start_on_login.setAccessibleName('开机自动启动')
        self.start_on_login.toggled.connect(lambda checked:self.apply_change('start_on_login',checked))
        self.start_on_login_row = SettingsRow('开机自动启动',icon='startup',toggle=self.start_on_login)
        self.desktop_pin = None
        self.organizer_switches = {}
        if desktop:
            self.desktop_pin = Switch(self.values.desktop_pinned)
            self.desktop_pin.setAccessibleName('桌面头像置顶')
            self.desktop_pin.toggled.connect(lambda checked:self.apply_change('desktop_pinned',checked))
            pin_row = SettingsRow('桌面头像置顶',icon='pin',toggle=self.desktop_pin)
            organizer_page = QWidget()
            self.stack.addWidget(organizer_page)
            organizer_layout = QVBoxLayout(organizer_page)
            organizer_layout.setContentsMargins(0,0,0,0)
            organizer_layout.addWidget(navigation('‹ 设置','桌面管理',lambda:self.stack.setCurrentWidget(self.root)))
            organizer_scroll = QScrollArea()
            organizer_scroll.setWidgetResizable(True)
            compact_scroll(organizer_scroll)
            organizer_layout.addWidget(organizer_scroll)
            organizer_body = QWidget()
            organizer_scroll.setWidget(organizer_body)
            options = QVBoxLayout(organizer_body)
            rows = []
            for field, title in (('organizer_start','启动时开启桌面整理'), ('organizer_sort','自动归类新文件'),
                                 ('organizer_create','自动创建分区'), ('organizer_align','分区自动靠左对齐'),
                                 ('organizer_cloud','千问辅助归类')):
                switch = Switch(getattr(self.values,field))
                switch.setAccessibleName(title)
                switch.toggled.connect(lambda checked, name=field:self.apply_change(name,checked))
                self.organizer_switches[field] = switch
                rows.append(SettingsRow(title,toggle=switch))
            options.addWidget(group(rows))
            options.addWidget(note('开启整理或增删分区时，分区会从屏幕左上角向下排列，放不下时换到右侧一列。'))
            options.addWidget(note('在桌面分区菜单中新建或重命名分区。整理会参考分区名称和已有图标，保留手动归类及移到框外的项目。'))
            options.addWidget(note('开启千问辅助后，难以判断的文件名和分区名会发送给千问，可能产生费用。文件内容仅保留在本机。'))
            options.addWidget(button('立即整理',main.organize_now,'primaryButton'))
            options.addWidget(button('分区靠左对齐',main.align_desktop,'secondaryButton'))
            options.addStretch()
            organizer_row = SettingsRow('桌面管理',icon='desktop',callback=lambda:self.stack.setCurrentWidget(organizer_page))
            self.add_section(body_layout,'通用',group([self.start_on_login_row,pin_row,organizer_row]))
        self.cooling_page = None
        if desktop:
            from client_cooling_panel import CoolingPanel
            cooling_header = navigation('‹ 设置','散热控制',lambda:self.stack.setCurrentWidget(self.root))
            self.cooling_page = CoolingPanel(main.controller.root,cooling_header)
            self.stack.addWidget(self.cooling_page)
        self.engine = SettingsRow('大模型', icon='engine', callback=lambda:self.choose('engine','大模型'))
        self.engine.setMinimumHeight(50)
        self.engine.title.setSizePolicy(QSizePolicy.Policy.Expanding,QSizePolicy.Policy.Preferred)
        self.engine.layout().setStretch(1,1); self.engine.layout().setStretch(2,0)
        self.engine.value.show()
        self.engine.value.setMaximumWidth(176)
        self.add_section(body_layout,'模型与服务',group([self.engine]))

        self.mic = SettingsRow('麦克风', icon='mic', callback=lambda:self.choose('microphone','麦克风'))
        self.speaker = SettingsRow('播放设备', icon='speaker', callback=lambda:self.choose('speaker','播放设备'))
        self.autoplay = Switch(self.values.autoplay)
        self.autoplay.toggled.connect(lambda checked:self.apply_change('autoplay',checked))
        autoplay_row = SettingsRow('自动播放回复', icon='autoplay', toggle=self.autoplay)
        audio_rows = [self.mic,self.speaker,autoplay_row]
        self.voice_retry = None
        if desktop:
            self.voice_retry = SettingsRow('重新加载语音',icon='speaker', callback=lambda:main.safe(main.controller.retry_voice_prepare))
            audio_rows.insert(0,self.voice_retry)
        volume_card = QWidget(); volume_layout = QHBoxLayout(volume_card)
        volume_layout.setContentsMargins(13,10,13,10); volume_layout.setSpacing(9)
        volume_layout.addWidget(SettingsIcon('speaker')); volume_layout.addWidget(QLabel('音量'))
        self.volume_slider = FontSizeSlider(Qt.Orientation.Horizontal)
        self.volume_slider.setRange(0,100); self.volume_slider.setAccessibleName('播放音量')
        self.volume_slider.setMinimumWidth(70)
        self.volume_value = note('')
        self.volume_slider.valueChanged.connect(lambda value:self.volume_value.setText(f'{value}%'))
        self.volume_slider.sliderReleased.connect(lambda:self.apply_change('volume',self.volume_slider.value()/100))
        volume_layout.addWidget(self.volume_slider,1); volume_layout.addWidget(self.volume_value)
        self.add_section(body_layout, '声音与通话',group([*audio_rows,volume_card]))
        if not desktop: self.add_section(body_layout,'通用',group([self.start_on_login_row]))
        font_card = QWidget(); font_layout = QVBoxLayout(font_card)
        font_layout.setContentsMargins(13, 9, 13, 12); font_layout.setSpacing(10)
        font_header = QHBoxLayout(); font_header.setSpacing(9)
        font_header.addWidget(SettingsIcon('fontSize'))
        font_header.addWidget(QLabel('文字字号')); font_header.addStretch()
        self.font_label = note(''); font_header.addWidget(self.font_label); font_layout.addLayout(font_header)
        self.font_slider = FontSizeSlider(Qt.Orientation.Horizontal)
        self.font_slider.setMinimumHeight(23)
        self.font_slider.setRange(80, 130); self.font_slider.setSingleStep(5); self.font_slider.setPageStep(10)
        self.font_slider.setTracking(False)
        self.font_slider.setAccessibleName('文字字号')
        self.font_slider.sliderMoved.connect(lambda value:self.font_label.setText(f'{value}%'))
        self.font_slider.valueChanged.connect(self.font_size_changed)
        self.font_slider.sliderReleased.connect(lambda:QTimer.singleShot(0, self.save_font_size))
        font_layout.addWidget(self.font_slider)
        self.font_slider.setTracking(True)
        self.font_slider.sliderMoved.connect(self.preview_font_size)
        self.appearance_page = build_appearance(self,font_card)
        self.appearance_row = SettingsRow('界面外观',icon='appearance',callback=lambda:self.stack.setCurrentWidget(self.appearance_page))
        self.font_row = SettingsRow('文字字号',icon='fontSize',callback=lambda:self.stack.setCurrentWidget(self.appearance_page))
        self.add_section(body_layout,'界面',group([self.appearance_row,self.font_row]))
        self.proactive_row=SettingsRow('主动回应',icon='mode',callback=self.open_call_settings)
        if not desktop: self.add_section(body_layout,'陪伴',group([self.proactive_row]))
        self.call_page=QWidget(); self.stack.addWidget(self.call_page)
        call_layout=QVBoxLayout(self.call_page); call_layout.setContentsMargins(0,0,0,0); call_layout.setSpacing(0)
        call_layout.addWidget(navigation('‹ 设置','主动回应',lambda:self.stack.setCurrentWidget(self.root)))
        call_scroll=QScrollArea(); call_scroll.setWidgetResizable(True)
        call_scroll.setHorizontalScrollBarPolicy(Qt.ScrollBarPolicy.ScrollBarAlwaysOff)
        compact_scroll(call_scroll)
        call_body=QWidget(); call_scroll.setWidget(call_body); call_layout.addWidget(call_scroll,1)
        call_content=QVBoxLayout(call_body); call_content.setContentsMargins(14,8,14,14); call_content.setSpacing(12)
        self.proactive_text = Switch(self.values.proactive_text)
        self.proactive_text.setAccessibleName('主动文字')
        self.proactive_text.toggled.connect(lambda checked:self.apply_change('proactive_text',checked))
        self.proactive_calls = Switch(self.values.proactive_calls)
        self.proactive_calls.setAccessibleName('主动来电')
        self.proactive_calls.toggled.connect(lambda checked:self.apply_change('proactive_calls',checked))
        call_content.addWidget(group([SettingsRow('主动文字',icon='records',toggle=self.proactive_text),
                                      SettingsRow('主动来电',icon='mode',toggle=self.proactive_calls)]))
        call_content.addWidget(note('主动回应会额外调用模型，并使用相关聊天上下文、记忆和知识库。频繁触发可能消耗大量 Token，请谨慎开启。'))
        call_content.addStretch(1)
        self.memory_row = SettingsRow('记忆与关系',icon='memory',callback=self.open_memory)
        if desktop:
            self.add_section(body_layout, '陪伴', group([self.memory_row,self.proactive_row]))
        else:
            self.add_section(body_layout, '记忆', group([self.memory_row]))
        clear = SettingsRow('清除聊天记录', icon='records', callback=self.confirm_clear)
        clear.title.setStyleSheet(themed('color:$error;'))
        if desktop:
            self.add_section(body_layout,'硬件',group([
                SettingsRow('散热控制',icon='cooling',callback=lambda:self.stack.setCurrentWidget(self.cooling_page))]))
        self.add_section(body_layout,'其他',group([clear,SettingsRow('关于 Ronova',icon='about',
            callback=lambda:self.stack.setCurrentWidget(self.about_page))]))
        footer=self.model_footer=note('')
        footer.setAlignment(Qt.AlignmentFlag.AlignCenter); body_layout.addWidget(footer)
        body_layout.addStretch(1)
        self.selector = QWidget(); self.stack.addWidget(self.selector)
        self.choice_page=self.selector
        self.model_page=QWidget(); self.stack.addWidget(self.model_page)
        self.model_rows=[]
        self.confirmation = QWidget(); self.stack.addWidget(self.confirmation)
        from client_memory_panel import MemoryPane
        self.memory_page = MemoryPane(main,lambda:self.stack.setCurrentWidget(self.root))
        self.stack.addWidget(self.memory_page); self.memory_revision=-1
        self.status_label = SettingsStatus(); self.status_label.setAlignment(Qt.AlignmentFlag.AlignCenter)
        self.status_label.setMinimumHeight(28)
        outer.addWidget(self.status_label)
        build_about(self)
        self.refresh_values()
        self.build_models()

    def set_theme_choice(self, name):
        if name == self.values.theme:
            self.refresh_values()
        else:
            self.apply_change('theme',name)

    def preview_font_size(self, value):
        if hasattr(self,'font_preview'):
            font = QFont(self.font_preview.font())
            font.setPixelSize(round(15*value/100))
            self.font_preview.setFont(font)
            self.font_label.setText(f'{value}%')

    def change_artwork(self, preference):
        if preference not in ('auto','always','hidden') or preference == read_artwork(self):
            return
        try:
            write_artwork(self,preference)
            self.status_label.setText('工作区插画已保存')
        except (OSError,ValueError,AttributeError):
            self.status_label.setText('工作区插画保存失败，请检查工作区配置文件')

    def toggle_codex_provider(self):
        self.codex_detail.animate(not self.codex_detail.expanded)

    def open_provider(self, provider):
        self.choose_models()
        if provider == 'codex':
            if hasattr(self,'codex_detail') and not self.codex_detail.expanded:
                self.toggle_codex_provider()
            target = self.codex_provider_row
        else:
            if not self.provider_details[provider].expanded:
                self.toggle_provider(provider)
            target = self.provider_rows[provider]
        self.models_scroll.ensureWidgetVisible(target,0,8)

    def refresh_provider_summaries(self):
        profiles = self.main.controller.models.snapshot()
        engine = self.values.engine
        server = getattr(self.main,'codex',None)
        if hasattr(self,'codex_provider_row'):
            self.codex_provider_row.value.setText('使用中' if engine=='codex' and server.signed_in else ('已登录' if server.signed_in else '未登录'))
            from client_workspace import EFFORT_NAMES
            label = model_name(self.values.codex_model)
            effort = EFFORT_NAMES.get(self.values.codex_effort,self.values.codex_effort)
            self.codex_provider_row.subtitle.setText(label+(' · '+effort if effort else ''))
        for provider,row in getattr(self,'provider_rows',{}).items():
            members = [profile for key,profile in profiles.items()
                       if (provider=='qwen' and uses_shared_qwen_key(key,profile)) or (provider=='deepseek' and key=='deepseek')]
            active = engine=='deepseek' if provider=='deepseek' else engine in profiles and uses_shared_qwen_key(engine,profiles[engine])
            ready = any(profile.api_key for profile in members)
            row.value.setText('使用中' if active and ready else '已配置' if ready else '未配置')
            selected = profiles.get(engine) if active else next(iter(members),None)
            row.subtitle.setText(model_name(selected.model) if selected else '配置模型与密钥')
    def add_section(self, layout, title, card):
        if getattr(self.main, 'desktop', False):
            heading = QLabel(title)
            heading.setStyleSheet(themed('color:$muted;font-size:12px;padding-left:6px;'))
            heading.setFont(emphasis_font())
            layout.addWidget(heading)
        layout.addWidget(card)

    def prepare(self):
        if self.pending and not self.pending.done(): return
        self.values = replace(self.main.controller.preferences)
        if self.device_future is None:
            # A driver query must block neither the GUI nor the operation queue.
            # This worker touches no widgets and never starts audio capture.
            future=self.device_future=Future(); scan=self.scan_devices
            def discover():
                try: future.set_result(scan())
                except Exception as exc: future.set_exception(exc)
            Thread(target=discover,name='Ronova-device-list',daemon=True).start()
        self.stack.setCurrentWidget(self.root); self.refresh_values()

    @staticmethod
    def scan_devices():
        return ([(None,'系统默认')]+[(d['id'],d['name']) for d in input_devices()],
                [(None,'系统默认')]+[(d['id'],d['name']) for d in output_devices()])

    def options(self, field):
        return {'engine':[('qwen','千问 3.1'),('qwen_flash','千问实时 Flash'),('deepseek','DeepSeek'),
                          ('gpt','千问'),('qwen_max','千问'),('qwen4_max','千问')],
                'call_mode':[('speakers-aec','扬声器'),('headphones','耳机')],
                'microphone':self.mics,'speaker':self.speakers}[field]

    def refresh_values(self):
        prefs = self.values
        profile = self.main.controller.models.snapshot().get(prefs.engine)
        model = profile.model if profile else prefs.codex_model
        connection = ('与工作区共用 ChatGPT 登录' if prefs.engine=='codex' else
                      '模型密钥已配置' if profile.api_key else '当前模型需要密钥，也可改选 ChatGPT 账号模型')
        self.model_footer.setText('聊天记录保存在本机 · '+connection)
        self.engine.title.setText('大模型')
        self.engine.title.setWordWrap(True)
        display = model_name(model)
        if prefs.engine == 'codex':
            from client_workspace import EFFORT_NAMES
            effort = EFFORT_NAMES.get(prefs.codex_effort,prefs.codex_effort)
            display += ' · '+effort if effort else ''
        self.engine.value.setText(display)
        self.engine.setToolTip(model)
        for field, row in [('microphone',self.mic),('speaker',self.speaker)]:
            row.value.setText(dict(self.options(field)).get(getattr(prefs,field),'系统默认'))
            row.setToolTip(row.value.text())
        self.autoplay.sync(prefs.autoplay)
        self.start_on_login.sync(prefs.start_on_login)
        for name,choice in self.theme_choices.items():
            choice.setChecked(name == prefs.theme)
        self.system_theme.sync(prefs.theme == 'system')
        for picker,value in ((self.avatar_choice,prefs.avatar_size),(self.artwork_choice,read_artwork(self))):
            picker.blockSignals(True); picker.setCurrentIndex(picker.findData(value)); picker.blockSignals(False)
        if not self.volume_slider.isSliderDown():
            self.volume_slider.blockSignals(True); self.volume_slider.setValue(round(prefs.volume*100)); self.volume_slider.blockSignals(False)
            self.volume_value.setText(f'{round(prefs.volume*100)}%')
        self.appearance_row.value.setText({'dark':'深色','light':'浅色','system':'跟随系统'}[prefs.theme])
        self.font_row.value.setText(f'{prefs.font_scale}%')
        self.refresh_provider_summaries()
        if self.desktop_pin: self.desktop_pin.sync(prefs.desktop_pinned)
        for field, switch in self.organizer_switches.items():
            switch.sync(getattr(prefs,field))
        self.proactive_text.sync(prefs.proactive_text)
        self.proactive_calls.sync(prefs.proactive_calls)
        self.proactive_row.value.setText('已开启' if prefs.proactive_text or prefs.proactive_calls else '已关闭')
        self.profile_status.setText(ronova_status(self.main.state,self.main.controller.memory.profile()))
        if not self.font_slider.isSliderDown() and self.queued_font is None and not self.font_timer.isActive():
            self.font_slider.blockSignals(True); self.font_slider.setValue(prefs.font_scale); self.font_slider.blockSignals(False)
            self.font_label.setText(f'{prefs.font_scale}%')
            typography().set_scale(prefs.font_scale)
        self.preview_font_size(self.font_slider.value())
        if hasattr(self,'chat_model'): self.refresh_chat_model_label()
        self.refresh_model_voices()

    def refresh_model_voices(self):
        for engine,(slider,label,choices) in self.reasoning_sliders.items():
            profile = self.main.controller.models.snapshot()[engine]
            supported = engine != 'gpt' or profile.model == 'qwen3.8-flash'
            slider.setEnabled(supported and self.pending is None)
            slider.setToolTip('' if supported else '自定义模型的推理参数未知')
            if not slider.isSliderDown() and self.queued_reasoning is None:
                selected = getattr(self.values,engine+'_effort')
                index = next((i for i,(key,_) in enumerate(choices) if key==selected),0)
                slider.blockSignals(True); slider.setValue(index); slider.blockSignals(False)
                label.setText(choices[index][1] if supported else '不支持')
        for engine,combo in self.model_tts_combos.items():
            selected = TTS_NEXT if engine in self.tts_next_drafts else getattr(self.values,engine+'_tts_engine')
            combo.blockSignals(True)
            combo.setCurrentIndex(combo.findData(selected))
            combo.blockSignals(False)
            combo.setEnabled(self.pending is None)
            form = self.tts_next_forms[engine]
            form.save.setEnabled(self.pending is None)
            form.animate(selected==TTS_NEXT)
        for provider in self.provider_key_fields:
            self.provider_key_fields[provider].setEnabled(self.pending is None)
            self.provider_key_buttons[provider].setEnabled(self.pending is None)
        if self.provider_key_fields:
            self.qwen_key_choices.setEnabled(self.pending is None)

    @staticmethod
    def empty_page(page):
        old = page.layout()
        if old:
            while old.count():
                item = old.takeAt(0)
                if item.widget():
                    # Deferred deletion happens after the incoming frame is
                    # captured; hide the old controls before rebuilding.
                    item.widget().hide(); item.widget().deleteLater()
            QWidget().setLayout(old)

    def choose(self, field, title):
        if self.pending and not self.pending.done(): return
        self.save_font_size()
        if field=='engine':
            self.choose_models(); return
        self.selector=self.choice_page
        self.empty_page(self.selector)
        layout = QVBoxLayout(self.selector); layout.setContentsMargins(0,0,0,0); layout.setSpacing(8)
        layout.addWidget(navigation('‹ 设置', title, lambda:self.stack.setCurrentWidget(self.root)))
        scroll = QScrollArea(); scroll.setWidgetResizable(True)
        scroll.setHorizontalScrollBarPolicy(Qt.ScrollBarPolicy.ScrollBarAlwaysOff)
        body = QWidget(); content = QVBoxLayout(body); content.setContentsMargins(16,12,16,12); content.setSpacing(10)
        compact_scroll(scroll)
        self.selection_buttons = []; self.selection_field = field
        choices=[]
        for value, label in self.options(field):
            row = SettingsRow(label, '✓' if value==getattr(self.values,field) else '',
                              callback=lambda selected=value:self.apply_change(field,selected),disclosure=False)
            row.title.setWordWrap(True); row.setMinimumHeight(54)
            row.value.setStyleSheet(themed('color:$muted;font-size:19px;'))
            row.setProperty('choice',value)
            self.selection_buttons.append(row); choices.append(row)
        content.addWidget(group(choices))
        if field=='call_mode':
            content.addWidget(note('扬声器：处理播放回声，确认你开口后中断回复。\n耳机：确认你开口后中断回复。'))
        content.addStretch(1); scroll.setWidget(body); layout.addWidget(scroll,1)
        self.stack.setCurrentWidget(self.selector)

    def choose_models(self):
        # Build these persistent forms at startup, not inside a click handler.
        # Each visit still starts collapsed and uses the saved configurations.
        if hasattr(self,'codex_detail'):
            self.codex_detail.animation.stop()
            self.codex_detail.expanded = False
            self.codex_detail.set_reveal(0)
            self.codex_detail.finish()
        self.selector=self.model_page; self.selection_field='engine'
        self.selection_buttons=self.model_rows; self.expanded_model=None
        profiles=self.main.controller.models.snapshot()
        self.tts_next_drafts.clear()
        self.reload_provider_keys()
        for provider,detail in self.provider_details.items():
            detail.animation.stop(); detail.expanded=False; detail.set_reveal(0)
            detail.finish()
            self.provider_rows[provider].setAccessibleDescription('点击展开模型和 API Key')
        for engine,detail in self.model_details.items():
            if engine in self.model_tts_combos:self.model_tts_combos[engine].hidePopup()
            detail.animation.stop(); detail.expanded=False; detail.set_reveal(0)
            detail.setEnabled(False); detail.hide()
            if engine in self.model_fields:
                self.refresh_custom_model_key(engine,profiles[engine])
        for row in self.model_rows:
            row.value.setText('✓' if row.property('choice')==self.values.engine else '')
            engine = row.property('choice')
            row.title.setText(profiles[engine].model)
            row.setAccessibleDescription('点击选择模型并展开配置')
        self.stack.setCurrentWidget(self.selector)
        self.refresh_model_voices()
        codex = getattr(self.main,'codex',None)
        if codex is not None:
            codex.start()
            if codex.signed_in:
                self.load_chat_catalog()

    def build_models(self):
        layout = QVBoxLayout(self.model_page); layout.setContentsMargins(0,0,0,0); layout.setSpacing(8)
        layout.addWidget(navigation('‹ 设置','大模型',lambda:self.stack.setCurrentWidget(self.root)))
        scroll = QScrollArea(); scroll.setWidgetResizable(True)
        self.models_scroll = scroll
        scroll.setHorizontalScrollBarPolicy(Qt.ScrollBarPolicy.ScrollBarAlwaysOff)
        body = QWidget(); content = QVBoxLayout(body)
        compact_scroll(scroll)
        content.setContentsMargins(14,8,14,16); content.setSpacing(14)
        self.model_fields = {}; self.model_save_buttons = {}
        self.model_details = {}; self.expanded_model = None
        codex = getattr(self.main,'codex',None)
        if codex is not None:
            self.codex_account_status = note('')
            self.codex_account_status.setTextFormat(Qt.TextFormat.PlainText)
            self.codex_account_status.setWordWrap(True)
            self.codex_login_button = button('使用 ChatGPT 登录',self.codex_login_action,'primaryButton')
            self.codex_login_button.setMinimumHeight(39)
            account_card = group([])
            account_layout = account_card.layout()
            account_layout.setContentsMargins(13,12,13,12)
            account_layout.setSpacing(8)
            title = QLabel('Codex · ChatGPT 账号')
            title.setFont(emphasis_font())
            account_layout.addWidget(title)
            account_layout.addWidget(self.codex_account_status)
            account_layout.addWidget(self.codex_login_button)
            self.chat_catalog = {}
            self.catalog_generation = 0
            from client_workspace_controls import MenuButton
            account_layout.addWidget(note('聊天模型'))
            self.chat_model = MenuButton('workModel','选择聊天模型与推理强度',self.chat_model_menu)
            self.chat_model.setMinimumHeight(36)
            self.chat_model.setSizePolicy(QSizePolicy.Policy.Expanding,QSizePolicy.Policy.Fixed)
            self.chat_model.setText(self.values.codex_model)
            self.chat_model.setStyleSheet(themed('''
                QToolButton#workModel { color:$text; background:$elevated; border:0; border-radius:8px; padding:8px 30px 8px 12px; }
                QToolButton#workModel::menu-indicator { subcontrol-origin:padding; subcontrol-position:center right; right:12px; }
                QMenu { background:$surface; color:$text; border:1px solid $border; }
                QWidget#workModelPicker, QListWidget#workModelList { background:$surface; color:$text; }
                QListWidget#workModelList { border:0; }
                QListWidget#workModelList::item:selected { background:$elevated; color:$text; }
                QToolButton { color:$text; background:transparent; border:0; padding:5px; }
                QLabel { color:$text; }
            '''))
            account_layout.addWidget(self.chat_model)
            self.chat_model_id = note('')
            account_layout.addWidget(self.chat_model_id)
            account_layout.addWidget(note('与工作区共用登录；聊天、记忆与主动联系消耗 Codex 额度。'))
            account_card.setObjectName('providerBody')
            self.codex_provider_row = SettingsRow('ChatGPT',subtitle='与工作区共用账号',disclosure=False,
                callback=self.toggle_codex_provider)
            self.codex_provider_row.layout().insertWidget(0,ProviderMark('codex'))
            self.codex_provider_row.setMinimumHeight(76)
            self.codex_provider_row.title.setFont(emphasis_font())
            chevron = FoldoutChevron(); self.codex_provider_row.layout().addWidget(chevron)
            self.codex_detail = ModelFoldout(account_card,chevron)
            account_layout.addWidget(note('回复语音 · 本地 IndexTTS-2.5'))
            card = group([self.codex_provider_row]); card.layout().addWidget(self.codex_detail)
            content.addWidget(card)
            codex.account_changed.connect(self.refresh_codex_account)
            self.refresh_codex_account()
        provider_layouts = self.build_provider_groups(content)
        profiles = self.main.controller.models.snapshot()
        for engine,title in self.options('engine'):
            profile = profiles[engine]
            row = SettingsRow(profile.model,'✓' if engine==self.values.engine else '',
                              callback=lambda selected=engine:self.select_model(selected),disclosure=False)
            row.title.setWordWrap(True); row.setMinimumHeight(62); row.setProperty('choice',engine)
            row.title.setSizePolicy(QSizePolicy.Policy.Expanding,QSizePolicy.Policy.Preferred)
            row.layout().setStretch(0,1); row.layout().setStretch(1,0)
            row.value.setFixedWidth(22)
            row.value.setStyleSheet(themed('color:$muted;font-size:19px;'))
            self.model_rows.append(row)
            chevron = FoldoutChevron(); row.layout().addWidget(chevron)
            row.setAccessibleDescription('点击选择模型并展开配置')
            form = QWidget(); fields = QVBoxLayout(form)
            fields.setContentsMargins(13,6,13,13); fields.setSpacing(6)
            description = note('千问 3.1 原生语音，文字与语音均由千问生成。' if engine in REALTIME_ENGINES else
                               title+' 生成文字回复。\nIndexTTS-2.5 需要 NVIDIA 独立显卡及兼容驱动。')
            description.setObjectName('modelDescription'); fields.addWidget(description)
            if engine in ('gpt','qwen_max','qwen4_max','deepseek'):
                from client_workspace_controls import EffortSlider
                choices = (('none','关闭'),('low','低'),('high','高'),('max','最高')) if engine=='deepseek' else (
                    (('none','关闭'),('low','低'),('high','高'),('xhigh','极高')) if engine=='qwen4_max' else
                    (('none','关闭'),('low','低'),('medium','中'),('xhigh','极高')))
                slider = EffortSlider(); slider.setAccessibleName(profile.model+' · 推理强度')
                slider.setRange(0,len(choices)-1)
                slider.setValue(next((i for i,(key,_) in enumerate(choices) if key==getattr(self.values,engine+'_effort')),0))
                value = note(choices[slider.value()][1])
                line = QHBoxLayout(); line.addWidget(note('推理强度')); line.addWidget(slider,1); line.addWidget(value)
                fields.addLayout(line)
                self.reasoning_sliders[engine] = (slider,value,choices)
                slider.valueChanged.connect(lambda index,selected=engine:self.model_effort_changed(selected,index))
                slider.sliderReleased.connect(lambda selected=engine:self.save_model_effort(selected))
            if engine in VOICE_SETTINGS_ENGINES:
                fields.addSpacing(12)
                caption = note('语音合成引擎'); fields.addWidget(caption)
                combo = InlineChoicePicker(); combo.setMinimumHeight(40)
                combo.addItem('IndexTTS-2.5','indextts-2.5')
                combo.addItem(TTS_NEXT, TTS_NEXT)
                combo.setCurrentIndex(combo.findData(getattr(self.values,engine+'_tts_engine')))
                combo.setAccessibleName(title+' · 语音合成引擎'); caption.setBuddy(combo)
                combo.currentIndexChanged.connect(lambda _index,selected=engine:self.change_model_voice(selected))
                fields.addWidget(combo); self.model_tts_combos[engine] = combo
                tts_form = TTSNextFoldout(lambda _checked=False,selected=engine:self.save_tts_next(selected))
                tts_form.animation.finished.connect(
                    lambda selected=engine, form=tts_form: self.scroll_to_tts_form(scroll, selected, form))
                fields.addWidget(tts_form); self.tts_next_forms[engine] = tts_form
            if engine in ('qwen','gpt'):
                edit = api_key_input(title+' · API Key')
                edit.setPlaceholderText('自定义接口 API Key')
                fields.addWidget(edit); self.model_fields[engine] = {'api_key':edit}
                save = button('保存并使用',lambda _checked=False,selected=engine:self.save_model(selected),'primaryButton')
                save.setMinimumHeight(39); fields.addWidget(save); self.model_save_buttons[engine] = save
                self.refresh_custom_model_key(engine,profile)
            detail = ModelFoldout(form,chevron); self.model_details[engine] = detail
            card = group([row]); card.layout().addWidget(detail)
            provider = 'qwen' if uses_shared_qwen_key(engine,profile) else engine
            provider_layouts.get(provider,content).addWidget(card)
        synthesis = note(TTS_NEXT+'\n语音合成 · 可在文字模型的语音引擎中选择')
        synthesis.setContentsMargins(13,7,13,8)
        provider_layouts['qwen'].addWidget(synthesis)
        content.addStretch(1); scroll.setWidget(body); layout.addWidget(scroll,1)
        self.refresh_model_voices()
        self.refresh_provider_summaries()
        if hasattr(self,"chat_model"):
            self.refresh_chat_model_label()

    def refresh_custom_model_key(self, engine, profile):
        custom = not uses_shared_qwen_key(engine,profile)
        edit = self.model_fields[engine]['api_key']
        edit.setText(profile.api_key if custom else ''); edit.setCursorPosition(0)
        edit.setVisible(custom); self.model_save_buttons[engine].setVisible(custom)

    def build_provider_groups(self, content):
        self.provider_key_fields = {}; self.provider_key_buttons = {}; self.provider_key_status = {}
        self.provider_rows = {}; self.provider_details = {}
        provider_layouts = {}
        for provider,label,url in (('qwen','千问','https://platform.qianwenai.com/home/api-keys'),
                                   ('deepseek','DeepSeek','https://platform.deepseek.com/api_keys')):
            row = SettingsRow('Qwen' if provider=='qwen' else label,subtitle='配置模型与密钥',
                              callback=lambda name=provider:self.toggle_provider(name),disclosure=False)
            row.layout().insertWidget(0,ProviderMark(provider))
            row.setMinimumHeight(76)
            row.title.setFont(emphasis_font())
            row.setAccessibleDescription('点击展开模型和 API Key')
            chevron = FoldoutChevron(); row.layout().addWidget(chevron)
            form = QWidget(); layout = QVBoxLayout(form)
            layout.setContentsMargins(8,0,8,8); layout.setSpacing(6)
            key_form = QWidget(); fields = QVBoxLayout(key_form)
            fields.setContentsMargins(13,12,13,12); fields.setSpacing(8)
            caption = QLabel('API Key')
            fields.addWidget(caption)
            if provider=='qwen':
                self.qwen_key_choices = QComboBox()
                self.qwen_key_choices.setSizeAdjustPolicy(QComboBox.SizeAdjustPolicy.AdjustToMinimumContentsLengthWithIcon)
                self.qwen_key_choices.setMinimumContentsLength(12)
                self.qwen_key_choices.setAccessibleName('选择要共用的已有千问 API Key')
                self.qwen_key_choices.currentIndexChanged.connect(self.choose_existing_qwen_key)
                fields.addWidget(self.qwen_key_choices)
            edit = api_key_input(label+' API Key'); caption.setBuddy(edit)
            edit.setPlaceholderText('输入'+label+' API Key')
            fields.addWidget(edit); self.provider_key_fields[provider] = edit
            controls = QHBoxLayout(); controls.setSpacing(8)
            link = button('获取密钥',lambda _checked=False,target=url:QDesktopServices.openUrl(QUrl(target)))
            link.setAccessibleName('获取 '+label+' API Key')
            link.setStyleSheet('text-align:right;padding:0;')
            link.setMinimumHeight(39); self.provider_key_links[provider] = link
            save = button('保存',
                          lambda _checked=False,name=provider:self.save_provider_key(name),'primaryButton')
            save.setAccessibleName('保存 '+label+' API Key')
            save.setStyleSheet('padding:6px 16px;')
            save.setMinimumHeight(39); self.provider_key_buttons[provider] = save
            controls.addWidget(save); controls.addStretch(1); controls.addWidget(link)
            fields.addLayout(controls)
            status = note(''); status.setWordWrap(True)
            fields.addWidget(status); self.provider_key_status[provider] = status
            edit.returnPressed.connect(lambda name=provider:self.save_provider_key(name))
            layout.addWidget(key_form)
            detail = ModelFoldout(form,chevron)
            card = group([row]); card.layout().addWidget(detail)
            self.provider_rows[provider] = row; self.provider_details[provider] = detail
            provider_layouts[provider] = layout
            content.addWidget(card)
        self.reload_provider_keys()
        return provider_layouts

    def toggle_provider(self, provider):
        detail = self.provider_details[provider]
        row = self.provider_rows[provider]
        expanded = not detail.expanded
        focus = QApplication.focusWidget()
        if not expanded and focus and detail.isAncestorOf(focus):
            row.setFocus()
        detail.animate(expanded)
        row.setAccessibleDescription('点击收起模型和 API Key' if expanded else '点击展开模型和 API Key')

    def reload_provider_keys(self, provider=None):
        models = self.main.controller.models
        profiles = models.snapshot()
        if provider in (None,'qwen'):
            key,choices = models.qwen_credentials()
            picker = self.qwen_key_choices
            picker.blockSignals(True); picker.clear()
            if choices:
                picker.addItem('选择已有密钥，或输入新密钥',None)
                for engine in choices:
                    picker.addItem(profiles[engine].model,engine)
            picker.setVisible(bool(choices)); picker.blockSignals(False)
            edit = self.provider_key_fields['qwen']
            edit.setText(key); edit.setCursorPosition(0)
            status = self.provider_key_status['qwen']
            status.setText('请选择哪把已有密钥供所有千问模型共用。' if choices else '')
            status.setVisible(bool(choices))
        if provider in (None,'deepseek'):
            edit = self.provider_key_fields['deepseek']
            edit.setText(profiles['deepseek'].api_key); edit.setCursorPosition(0)
            self.provider_key_status['deepseek'].hide()

    def choose_existing_qwen_key(self, _index):
        engine = self.qwen_key_choices.currentData()
        if engine:
            key = self.main.controller.models.snapshot()[engine].api_key
            edit = self.provider_key_fields['qwen']
            edit.setText(key); edit.setCursorPosition(0)

    def save_provider_key(self, provider):
        if self.pending is not None: return
        status = self.provider_key_status[provider]
        try:
            key = self.provider_key_fields[provider].text()
            self.pending = self.main.controller.configure_provider_key(provider,key)
        except (ValueError,RuntimeError) as exc:
            status.setText(str(exc)); status.show()
            return
        self.pending_model = True; self.pending_provider = provider
        status.setText('正在保存…'); status.show()
        self.refresh_model_voices()

    def load_chat_catalog(self):
        from client_workspace_controls import codex_model_sort_key
        server = self.main.codex
        self.catalog_generation += 1
        generation = self.catalog_generation
        models, seen = {}, set()
        def page(cursor=None):
            seen.add(cursor)
            params = dict(limit=40,includeHidden=False,modelProvider='openai')
            if cursor:
                params['cursor'] = cursor
            server.call('model/list',params,loaded,disconnect_on_timeout=False,timeout_error='读取聊天模型超时')
        def loaded(data,error):
            if generation!=self.catalog_generation or not server.signed_in:
                return
            for entry in data.get('data',[]):
                if entry.get('model') and not entry.get('hidden'):
                    models[entry['model']] = entry
            cursor = data.get('nextCursor')
            if cursor and cursor not in seen and not error:
                page(cursor)
                return
            self.chat_catalog = models if not error else {}
            self.refresh_chat_model_label()
            if not self.chat_catalog:
                self.codex_account_status.setText(error or '账号暂无可用模型，请重新打开大模型设置。')
        page()

    def refresh_chat_model_label(self):
        from client_workspace import EFFORT_NAMES
        entry = self.chat_catalog.get(self.values.codex_model,{})
        label = entry.get('displayName') or model_name(self.values.codex_model)
        self.chat_model.setToolTip(self.values.codex_model)
        self.chat_model_id.setText('模型 ID · '+self.values.codex_model)
        effort = EFFORT_NAMES.get(self.values.codex_effort,self.values.codex_effort)
        self.chat_model.setText(label + (' · ' + effort if effort else ''))

    def chat_model_menu(self, menu):
        from client_workspace import EFFORT_NAMES
        from client_workspace_controls import ModelPicker, mount_panel
        if not self.chat_catalog:
            menu.addAction('请先登录 ChatGPT' if not self.main.codex.signed_in else '正在读取可用模型…').setEnabled(False)
            return
        picker = ModelPicker(self.chat_catalog,self.values.codex_model,self.values.codex_effort,
                             EFFORT_NAMES,self.choose_chat_model,self.chat_model.screen().availableGeometry())
        mount_panel(menu,picker)

    def choose_chat_model(self, model, effort):
        if self.main.codex.signed_in and model in self.chat_catalog:
            self.queue_reasoning('engine','codex',codex_model=model,codex_effort=effort or '')

    def model_effort_changed(self, engine, index):
        slider,label,choices = self.reasoning_sliders[engine]
        label.setText(choices[index][1])
        if not slider.isSliderDown(): self.save_model_effort(engine)

    def save_model_effort(self, engine):
        slider,_,choices = self.reasoning_sliders[engine]
        self.queue_reasoning(engine+'_effort',choices[slider.value()][0])

    def queue_reasoning(self, field, value, **extra):
        if self.pending is not None:
            self.queued_reasoning = (field,value,extra)
        else:
            self.apply_change(field,value,**extra)

    def codex_login_action(self):
        codex = self.main.codex
        if codex.login_id:
            codex.cancel_login()
        else:
            codex.login()

    def refresh_codex_account(self):
        codex = self.main.codex
        login = self.codex_login_button
        signed_in = codex.signed_in and not codex.login_busy
        login.setEnabled(not codex.connecting and (not codex.login_busy or bool(codex.login_id)))
        if codex.login_busy:
            status = '请在浏览器完成登录。'
            login.setText('取消登录')
        elif signed_in:
            email = codex.account.get('email')
            status = '已登录' + (f' · {email}' if email else '')
            login.setText('已登录')
            login.setEnabled(False)
        elif codex.connecting:
            status = '正在准备 ChatGPT 登录…'
            login.setText('使用 ChatGPT 登录')
        else:
            status = codex.message or '登录后可在聊天和工作区使用 Codex。'
            login.setText('使用 ChatGPT 登录')
        if login.property('codexSignedIn') != signed_in:
            login.setProperty('codexSignedIn', signed_in)
            login.style().unpolish(login)
            login.style().polish(login)
            login.update()
        self.codex_account_status.setText(status)
        self.chat_model.setEnabled(signed_in)
        self.refresh_provider_summaries()
        if signed_in:
            self.load_chat_catalog()
        else:
            self.catalog_generation += 1
            self.chat_catalog.clear()

    def scroll_to_tts_form(self, scroll, engine, form):
        if self.expanded_model==engine and form.expanded and form.isVisible():
            scroll.ensureWidgetVisible(form, 0, 8)

    def select_model(self, engine):
        selected = None if self.expanded_model==engine else engine
        self.expanded_model = selected
        # Apply the choice before starting the first animation tick so the
        # synchronous settings refresh does not skip the first part of it.
        if selected:
            profile = self.main.controller.models.snapshot()[selected]
            if profile.api_key:
                if self.pending is not None: self.queued_model=selected
                else: self.use_model(selected)
            else:
                self.status_label.setText('请先配置该供应商的 API Key')
        for row in self.model_rows:
            choice = row.property('choice'); expanded = choice==selected
            detail = self.model_details[choice]
            focus = QApplication.focusWidget()
            if not expanded and focus and detail.isAncestorOf(focus): row.setFocus()
            detail.animate(expanded)
            row.setAccessibleDescription('点击收起配置' if expanded else '点击选择模型并展开配置')

    def use_model(self, engine):
        profile = self.main.controller.models.snapshot()[engine]
        if not profile.api_key:
            self.status_label.setText('请先在供应商详情中配置 API Key')
            return
        if engine in REALTIME_ENGINES and uses_shared_qwen_key(engine,profile) and not profile.voice:
            try:
                self.pending = self.main.controller.configure_model(engine,profile.model,profile.url,profile.api_key)
                self.pending_model = True
                self.refresh_model_voices()
            except (ValueError,RuntimeError) as exc:
                self.main.show_error(exc)
        else:
            self.apply_change('engine',engine)

    def save_model(self, engine):
        if self.pending and not self.pending.done(): return
        try:
            key = self.model_fields[engine]['api_key'].text()
            profile = self.main.controller.models.snapshot()[engine]
            self.pending = self.main.controller.configure_model(engine,profile.model,profile.url,key)
            self.pending_model = True
            self.refresh_model_voices()
            self.model_save_buttons[engine].setEnabled(False)
            self.status_label.setText('正在保存模型配置…')
        except Exception as exc: self.main.show_error(exc)

    def save_tts_next(self, engine):
        if self.pending is not None: return
        try:
            self.pending = self.main.controller.set_tts_engine(engine,TTS_NEXT)
            self.pending_model = True
            self.pending_tts_key = engine
            self.refresh_model_voices()
            self.status_label.setText('正在保存语音引擎…')
        except Exception as exc: self.main.show_error(exc)

    def change_model_voice(self, engine):
        if self.pending is not None: return
        tts = self.model_tts_combos[engine].currentData()
        if tts==TTS_NEXT:
            self.tts_next_drafts.add(engine)
            self.refresh_model_voices()
            return
        self.tts_next_drafts.discard(engine)
        if tts==getattr(self.main.controller.preferences,engine+'_tts_engine'):
            self.refresh_model_voices()
            return
        try:
            self.pending = self.main.controller.set_tts_engine(engine,tts)
            self.pending_model = True
            self.values = replace(self.values,**{engine+'_tts_engine':tts})
            self.status_label.setText('正在切换语音引擎…')
            self.refresh_model_voices()
        except Exception as exc:
            self.main.show_error(exc); self.refresh_model_voices()

    def apply_change(self, field, value, **extra):
        if self.pending is not None:
            self.queued_changes[field] = (value,extra)
            return
        proposed = replace(self.values, **{field:value}, **extra)
        if proposed == self.main.controller.preferences: return
        try:
            proposed.validate()
            self.pending = self.main.controller.apply_preferences(proposed)
            self.pending_preference = proposed
            self.values = proposed; self.refresh_values()
            self.status_label.setText('正在保存…')
        except Exception as exc:
            self.main.show_error(exc); self.values = replace(self.main.controller.preferences); self.refresh_values()

    def font_size_changed(self, value):
        self.font_label.setText(f'{value}%')
        typography().set_scale(value)
        self.preview_font_size(value)
        if not self.font_slider.isSliderDown():
            self.font_timer.start(220)

    def save_font_size(self):
        self.font_timer.stop()
        if self.font_slider.isSliderDown():
            return
        value = self.font_slider.value()
        if self.pending is not None:
            self.queued_font = value
            return
        self.queued_font = None
        self.apply_change('font_scale', value)

    def refresh(self):
        status=ronova_status(self.main.state,self.main.controller.memory.profile())
        if status!=self.profile_status.text(): self.profile_status.setText(status)
        if self.voice_retry is not None:
            state = self.main.state
            preparing = state.get('voice_preparing',False)
            self.voice_retry.setVisible(not state.get('voice_ready',True))
            self.voice_retry.setEnabled(not preparing and not state['busy'])
            self.voice_retry.value.setText('加载中' if preparing else '未就绪')
        self.memory_page.refresh()
        if self.memory_revision!=self.main.controller.memory.revision:
            from client_memory import STAGES
            profile=self.main.controller.memory.snapshot()
            self.memory_row.value.setText(STAGES[profile['stage']] + (' · 已保存' if profile['memories'] else ''))
            self.memory_revision=profile['revision']
        if self.device_future and self.device_future.done():
            future=self.device_future; self.device_future=None
            try:
                self.mics,self.speakers=future.result(); self.refresh_values()
                if (self.stack.currentWidget() is self.selector and
                        self.selection_field in ('microphone','speaker')):
                    self.choose(self.selection_field,'麦克风' if self.selection_field=='microphone' else '播放设备')
            except Exception:
                self.status_label.setText('设备列表暂时不可用')
        if self.pending and self.pending.done():
            error = ''
            try:
                result = self.pending.result()
                saved = bool(result) if self.pending_model else self.pending_preference in (None,self.main.controller.preferences)
            except Exception as exc:
                saved = False
                error = str(exc)
            self.pending = None
            self.pending_preference = None
            if saved and self.pending_tts_key is not None:
                self.tts_next_drafts.discard(self.pending_tts_key)
            self.pending_tts_key = None
            if self.pending_provider is not None:
                provider, self.pending_provider = self.pending_provider, None
                if saved:
                    self.reload_provider_keys(provider)
                status = self.provider_key_status[provider]
                status.setText('已保存' if saved else '保存失败，请检查 API Key 和模型权限。')
                status.show()
            self.values = replace(self.main.controller.preferences); self.refresh_values()
            if hasattr(self.main, 'apply_theme'):
                self.main.apply_theme(self.values.theme)
            for save in self.model_save_buttons.values(): save.setEnabled(True)
            self.status_label.setText('已保存' if saved else '保存失败：'+(error or '请检查配置与服务权限'))
            self.pending_model = False
            for row in self.selection_buttons:
                row.value.setText('✓' if row.property('choice')==getattr(self.values,self.selection_field) else '')
                if self.selection_field=='engine':
                    row.title.setText(self.main.controller.models.snapshot()[row.property('choice')].model)
            if self.queued_changes:
                field,(value,extra) = self.queued_changes.popitem()
                self.apply_change(field,value,**extra)
            queued,self.queued_model=self.queued_model,None
            if queued: self.use_model(queued)
            if self.queued_reasoning is not None and self.pending is None:
                (field,value,extra),self.queued_reasoning = self.queued_reasoning,None
                self.apply_change(field,value,**extra)
            if self.queued_font is not None and self.pending is None:
                value,self.queued_font=self.queued_font,None
                self.apply_change('font_scale',value)

    def leave(self):
        self.save_font_size(); self.main.close_phone()

    def open_memory(self):
        self.save_font_size(); self.memory_page.open(); self.stack.setCurrentWidget(self.memory_page)

    def open_call_settings(self):
        self.save_font_size(); self.refresh_values(); self.stack.setCurrentWidget(self.call_page)

    def confirm_clear(self):
        self.empty_page(self.confirmation)
        layout = QVBoxLayout(self.confirmation); layout.setContentsMargins(16,0,16,16); layout.setSpacing(15)
        layout.addWidget(navigation('‹ 设置','',lambda:self.stack.setCurrentWidget(self.root)))
        layout.addStretch(1)
        title = QLabel('清除聊天记录？'); title.setStyleSheet('font-size:20px;')
        title.setFont(emphasis_font())
        title.setAlignment(Qt.AlignmentFlag.AlignCenter); layout.addWidget(title)
        detail = note('本机保存的聊天文字及当前对话上下文将被清除。')
        detail.setAlignment(Qt.AlignmentFlag.AlignCenter); layout.addWidget(detail)
        self.clear_memory_switch=Switch(False)
        self.clear_memory_switch.setAccessibleName('同时清除长期记忆')
        layout.addWidget(group([SettingsRow('同时清除记忆',icon='memory',toggle=self.clear_memory_switch)]))
        layout.addWidget(note('开启后也会清除全部长期记忆，好感度、关系状态与誓约仍保留。'))
        layout.addSpacing(12)
        self.clear_confirm = button('清除记录', self.clear_history, 'dangerButton'); layout.addWidget(self.clear_confirm)
        layout.addWidget(button('保留记录',lambda:self.stack.setCurrentWidget(self.root),'secondaryButton'))
        layout.addStretch(2); self.stack.setCurrentWidget(self.confirmation)

    def clear_history(self):
        if self.main.safe(lambda:self.main.controller.clear_history(include_memory=self.clear_memory_switch.isChecked())):
            self.stack.setCurrentWidget(self.root); self.main.notify('正在清除聊天记录…')


class PhoneSurface(QWidget):
    def __init__(self, main):
        super().__init__(); self.main = main
        self.setObjectName('phoneSurface'); self.setFixedSize(328,697)
        self.mode='settings'
        self.artwork_scale = (1.,1.)
        self.setStyleSheet(phone_css())
        layout = QVBoxLayout(self); layout.setContentsMargins(0,49,0,29); layout.setSpacing(0)
        self.pages = AnimatedStack(); layout.addWidget(self.pages)
        self.text = TextPane(main); self.settings = SettingsPane(main)
        self.pages.addWidget(self.text)
        if not getattr(main, 'desktop', False):
            self.pages.addWidget(self.settings)
        from client_feedback import FeedbackLabel
        self.toast = FeedbackLabel(self); self.toast.setWordWrap(True)
        self.toast.setAlignment(Qt.AlignmentFlag.AlignCenter)

        self.toast.setGeometry(16,88,296,76); self.toast.hide()
        self.toast_timer = QTimer(self); self.toast_timer.setSingleShot(True)
        self.toast_timer.timeout.connect(self.toast.hide)

    def configure(self, name, width, height):
        self.mode=name
        _,_,base_width,base_height = CHAT_PANEL if name=='text' else PHONE_SCREEN
        sx,sy = width/base_width,height/base_height
        self.artwork_scale = (sx,sy)
        self.setFixedSize(width,height)
        self.layout().setContentsMargins(0,round(49*sy),0,round((CHAT_BOTTOM_MARGIN if name=='text' else 29)*sy))
        margin = round(16*sx)
        self.toast.setGeometry(margin,round((70 if name=='text' else 88)*sy),width-2*margin,76)

    def paintEvent(self, event):
        painter = QPainter(self); painter.setRenderHint(QPainter.RenderHint.Antialiasing)
        painter.setRenderHint(QPainter.RenderHint.TextAntialiasing)
        painter.setPen(Qt.PenStyle.NoPen); painter.setBrush(QColor(COLORS['surface']))
        radius=CHAT_PANEL_RADIUS if self.mode=='text' else PHONE_SCREEN_RADIUS
        sx,sy = self.artwork_scale
        painter.drawRoundedRect(QRectF(self.rect()),radius*sx,radius*sy)
        painter.save(); painter.scale(sx,sy); painter.translate(-PHONE_SCREEN[0],-PHONE_SCREEN[1])
        self.main.assets.paint_phone_header(painter,light=COLORS['surface'] == LIGHT_COLORS['surface'])
        if self.mode!='text':
            painter.setPen(Qt.PenStyle.NoPen); painter.setBrush(QColor(COLORS['text']))
            painter.drawRoundedRect(QRectF(927,763,86,4),2,2)
        painter.restore()


class PhoneOverlay(QGraphicsView):
    """Lay out live phone controls at their final size, with a rounded alpha mask."""
    def __init__(self, main):
        super().__init__(main); self.main = main
        self.setFrameShape(QFrame.Shape.NoFrame)
        self.setHorizontalScrollBarPolicy(Qt.ScrollBarPolicy.ScrollBarAlwaysOff)
        self.setVerticalScrollBarPolicy(Qt.ScrollBarPolicy.ScrollBarAlwaysOff)
        self.setAlignment(Qt.AlignmentFlag.AlignLeft|Qt.AlignmentFlag.AlignTop)
        self.setStyleSheet('QGraphicsView{background:transparent;border:0;padding:0}')
        self.setRenderHint(QPainter.RenderHint.Antialiasing)
        self.setRenderHint(QPainter.RenderHint.TextAntialiasing)
        self.setRenderHint(QPainter.RenderHint.SmoothPixmapTransform)
        self.scene = QGraphicsScene(self); self.setScene(self.scene)
        self.surface = PhoneSurface(main)
        self.proxy = self.scene.addWidget(self.surface)
        self.setSceneRect(0,0,328,697)
        self.effect = QGraphicsOpacityEffect(self); self.setGraphicsEffect(self.effect)
        # One compositor covers the painted call screen and both widget pages.
        # Capturing before any layout/model changes avoids a one-frame jump.
        translucent = main.testAttribute(Qt.WidgetAttribute.WA_TranslucentBackground)
        self.transition = PageTransition(main, translucent=translucent)
        self.animation = self.transition.animation
        self.animation.finished.connect(self.finished)
        self.phase = 'hidden'; self.page = None; self.target = None
        self.effect.setOpacity(0); self.hide()
        self._clock=phone_clock()

    def event(self,event):
        if event.type()==QEvent.Type.DevicePixelRatioChange and hasattr(self,'phase'):
            QTimer.singleShot(0,self,self.place)
        return super().event(event)

    def place(self):
        self.cancel_subpages()
        if self.transition.snapshot is not None:
            self.transition.cancel(); self.finished()
        x,y,w,h = CHAT_PANEL if self.page=='text' else PHONE_SCREEN
        scale=self.main.scale
        self.setGeometry(round(self.main.offset_x+x*scale),round(self.main.offset_y+y*scale),round(w*scale),round(h*scale))
        width,height = self.contentsRect().width(),self.contentsRect().height()
        self.setSceneRect(0,0,width,height)
        # Keep the view transform at identity. Qt rasterizes text at the screen DPR.
        self.surface.configure(self.page or 'settings',width,height)
        self.proxy.setMinimumSize(width,height); self.proxy.setMaximumSize(width,height)
        self.proxy.resize(width,height)
        sx,sy = self.surface.artwork_scale
        # A QWidget/QRegion mask has only on/off pixels. Composite an alpha
        # mask after rendering the whole page, including child backgrounds.
        dpr=self.devicePixelRatioF()
        mask=QImage(math.ceil(self.width()*dpr),math.ceil(self.height()*dpr),QImage.Format.Format_ARGB32_Premultiplied)
        mask.setDevicePixelRatio(dpr); mask.fill(Qt.GlobalColor.transparent)
        painter=QPainter(mask); painter.setRenderHint(QPainter.RenderHint.Antialiasing)
        painter.setPen(Qt.PenStyle.NoPen); painter.setBrush(Qt.GlobalColor.white)
        radius=CHAT_PANEL_RADIUS if self.page=='text' else PHONE_SCREEN_RADIUS
        painter.drawRoundedRect(QRectF(self.rect()),radius*sx,radius*sy)
        painter.end(); self.effect.setOpacityMask(QBrush(QPixmap.fromImage(mask)))
        self.corner_mask=mask

    def navigation_bounds(self):
        x,y,w,h=PHONE_BODY; scale=self.main.scale
        bounds=QRectF(self.main.offset_x+(x-12)*scale,self.main.offset_y+(y-12)*scale,
                      (w+24)*scale,(h+24)*scale)
        return self.aligned_bounds(bounds)

    def aligned_bounds(self,bounds):
        # Fractional Windows scaling needs both ends on device pixels. Otherwise
        # a 733px crop at 150% becomes 1100 pixels and gets resampled on replay.
        grid=Fraction(self.devicePixelRatioF()).limit_denominator(64).denominator
        left=math.floor(bounds.left()/grid)*grid; top=math.floor(bounds.top()/grid)*grid
        right=math.ceil(bounds.right()/grid)*grid; bottom=math.ceil(bounds.bottom()/grid)*grid
        return QRectF(left,top,right-left,bottom-top).toRect().intersected(self.main.rect())

    def stack_context(self,stack):
        origin=stack.mapTo(self.surface,QPoint(0,0))
        content=self.viewportTransform().mapRect(QRectF(QPointF(origin),stack.size()))
        content.translate(QPointF(self.viewport().mapTo(self.main,QPoint(0,0))))
        # Keep the entire graphics view in the capture. Cropping the view at a
        # child boundary changes Qt's opacity-effect raster origin at 150%.
        bounds=self.navigation_bounds()
        return bounds,content.translated(-bounds.x(),-bounds.y())

    def cancel_subpages(self):
        for stack in self.surface.findChildren(AnimatedStack): stack.transition.cancel()

    def capture_navigation(self):
        bounds=self.navigation_bounds()
        # grab() includes an unfinished compositor, so reversing starts at the
        # actual displayed frame instead of either page's original endpoint.
        snapshot=self.main.grab(bounds) if self.main.isVisible() else None
        self.cancel_subpages()
        self.transition.cancel()
        return bounds,snapshot

    def animate_navigation(self, bounds, snapshot):
        if snapshot is None:
            self.finished(); return
        incoming=self.main.grab(bounds)
        self.transition.start(snapshot,incoming,bounds=bounds)

    def open_page(self, name):
        if name not in ('text','settings'): raise ValueError('界面不存在')
        if self.target==name and self.phase in ('in','shown'):
            if self.phase=='shown': self.focus_page()
            return
        bounds,snapshot=self.capture_navigation()
        self.target = name
        self.install_page(name); self.place()
        self.effect.setOpacity(1); self.show(); self.raise_()
        self.main.raise_phone_chrome()
        self.main.phone_controls(False); self.phase='in'
        self.animate_navigation(bounds,snapshot)

    def install_page(self, name):
        self.main.set_screen('home' if name=='text' else 'call')
        self.page=name
        if name=='settings': self.surface.settings.prepare()
        else: self.surface.text.refresh()
        self.surface.pages.setCurrentWidget(getattr(self.surface,name),animate=False)
        # Preparation may reset a nested settings page. The outer compositor
        # already contains that change; do not run another animation beneath it.
        self.cancel_subpages()
        self.surface.setEnabled(True)

    def close_page(self):
        if self.phase in ('hidden','out'):
            self.main.set_screen('call'); return
        bounds,snapshot=self.capture_navigation()
        self.target=None; self.phase='out'; self.surface.setEnabled(False)
        self.hide(); self.effect.setOpacity(0); self.main.set_screen('call')
        self.main.phone_controls(True)
        self.animate_navigation(bounds,snapshot)

    def finished(self):
        if self.phase=='out':
            self.page=None; self.phase='hidden'
            self.main.phone_controls(True); self.main.setFocus()
            self.main.update()
        elif self.phase=='in':
            self.phase='shown'; self.focus_page()

    def focus_page(self):
        self.setFocus()
        if self.page=='text': self.surface.text.input.setFocus()

    def notify(self, message):
        if self.target is None: self.main.text()
        self.surface.toast.setText(message[:400]); self.surface.toast.show(); self.surface.toast.raise_()
        self.surface.toast_timer.start(5000)

    def refresh(self):
        if self.page=='text': self.surface.text.refresh()
        self.surface.settings.refresh()
        clock=phone_clock()
        if clock!=self._clock:
            self._clock=clock
            self.surface.update(0,0,self.surface.width(),self.surface.layout().contentsMargins().top())
