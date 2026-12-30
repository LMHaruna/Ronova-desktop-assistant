"""Settings subpages and small theme previews, with no model or device calls."""
import json
from pathlib import Path
import re

from PySide6.QtCore import QPointF, QRectF, QSize, Qt
from PySide6.QtGui import QColor, QFont, QPainter, QPen, QPolygonF
from PySide6.QtWidgets import (QComboBox, QHBoxLayout, QLabel,
                               QScrollArea, QVBoxLayout, QWidget)

from client_controls import compact_scroll
from client_fonts import emphasis_font
from client_motion import MotionButton
from client_theme import COLORS, DARK_COLORS, LIGHT_COLORS


from client_feedback import FeedbackLabel


class SettingsStatus(FeedbackLabel):
    def __init__(self):
        super().__init__()
        self.setObjectName('noteLabel')
        self.setWordWrap(True)
        self.hide()



class AppearanceChoice(QComboBox):
    """Native keyboard/popup behaviour with a theme-aware, flat button face."""
    def __init__(self):
        super().__init__()
        self.setMinimumHeight(34)
        self.setCursor(Qt.CursorShape.PointingHandCursor)

    def sizeHint(self):
        native = super().sizeHint()
        return QSize(max(80,native.width()+12),max(34,native.height()))

    def paintEvent(self, event):
        painter = QPainter(self)
        painter.setRenderHint(QPainter.RenderHint.Antialiasing)
        painter.setBrush(QColor(COLORS['hover'] if self.underMouse() else COLORS['elevated']))
        painter.setPen(QPen(QColor(COLORS['focus'] if self.hasFocus() else COLORS['border']),1))
        painter.drawRoundedRect(QRectF(self.rect()).adjusted(.5,.5,-.5,-.5),8,8)
        painter.setFont(self.font())
        painter.setPen(QColor(COLORS['text'] if self.isEnabled() else COLORS['muted']))
        label_rect = self.rect().adjusted(11,0,-30,0)
        text = self.fontMetrics().elidedText(self.currentText(),Qt.TextElideMode.ElideRight,label_rect.width())
        painter.drawText(label_rect,Qt.AlignmentFlag.AlignLeft|Qt.AlignmentFlag.AlignVCenter,text)
        painter.setPen(QPen(QColor(COLORS['muted']),1.5,Qt.PenStyle.SolidLine,
                            Qt.PenCapStyle.RoundCap,Qt.PenJoinStyle.RoundJoin))
        x,y = self.width()-17,self.height()/2
        painter.drawPolyline(QPolygonF([QPointF(x-4,y-2),QPointF(x,y+2),QPointF(x+4,y-2)]))

    def enterEvent(self, event):
        super().enterEvent(event)
        self.update()

    def leaveEvent(self, event):
        super().leaveEvent(event)
        self.update()


def model_name(value):
    match = re.fullmatch(r'gpt-(\d+(?:\.\d+)?)-([a-z]+)',value or '',re.I)
    if match:
        return f'GPT-{match[1]} {match[2].title()}'
    if value.startswith('qwen-audio-3.1-realtime'):
        return '千问 3.1 · 实时 Flash' if value.endswith('flash') else '千问 3.1 · 原生语音'
    if value.startswith('qwen'):
        return 'Qwen'+value[4:]
    if value.startswith('deepseek'):
        return 'DeepSeek'+value[8:]
    return value


class ProviderMark(QWidget):
    def __init__(self, provider):
        super().__init__()
        self.provider = provider
        self.setFixedSize(26,26)
        self.setAttribute(Qt.WidgetAttribute.WA_TransparentForMouseEvents)

    def paintEvent(self, event):
        painter = QPainter(self)
        painter.setRenderHint(QPainter.RenderHint.Antialiasing)
        painter.setPen(QPen(QColor(COLORS['muted']),1.3))
        painter.drawRoundedRect(QRectF(3,3,20,20),6,6)
        font = QFont(self.font()); font.setPixelSize(13); font.setWeight(QFont.Weight.DemiBold)
        painter.setFont(font)
        painter.drawText(self.rect(),Qt.AlignmentFlag.AlignCenter,
                         {'codex':'G','qwen':'Q','deepseek':'D'}[self.provider])


class ThemePreview(MotionButton):
    def __init__(self, theme, choose):
        super().__init__()
        self.theme = theme
        self.setCheckable(True)
        self.setMinimumSize(120,110)
        self.setAccessibleName('浅色外观' if theme=='light' else '深色外观')
        self.clicked.connect(lambda:choose(theme))

    def paintEvent(self, event):
        painter = QPainter(self)
        painter.setRenderHint(QPainter.RenderHint.Antialiasing)
        colours = LIGHT_COLORS if self.theme=='light' else DARK_COLORS
        outer = QRectF(self.rect()).adjusted(2,2,-2,-30)
        painter.setBrush(QColor(colours['surface']))
        painter.setPen(QPen(QColor(COLORS['primary'] if self.isChecked() or self.hasFocus() else COLORS['border']),
                            2 if self.isChecked() or self.hasFocus() else 1))
        painter.drawRoundedRect(outer,12,12)
        painter.setPen(Qt.PenStyle.NoPen)
        painter.setBrush(QColor(colours['sidebar']))
        painter.drawRoundedRect(QRectF(outer.left()+7,outer.top()+7,outer.width()*.24,outer.height()-14),5,5)
        x = outer.left()+outer.width()*.35
        painter.setBrush(QColor(colours['muted']))
        for y,amount in ((18,.50),(31,.36),(44,.45)):
            painter.drawRoundedRect(QRectF(x,outer.top()+y,outer.width()*amount,3),1.5,1.5)
        painter.setBrush(QColor(colours['input']))
        painter.drawRoundedRect(QRectF(x,outer.bottom()-20,outer.width()*.53,11),4,4)
        painter.setPen(QColor(COLORS['text']))
        painter.drawText(self.rect().adjusted(0,self.height()-27,0,0),Qt.AlignmentFlag.AlignCenter,
                         '浅色' if self.theme=='light' else '深色')


def page(pane, title, *, back=None):
    from client_panels import navigation
    root = QWidget()
    column = QVBoxLayout(root); column.setContentsMargins(0,0,0,0); column.setSpacing(0)
    column.addWidget(navigation('‹ 设置',title,back or (lambda:pane.stack.setCurrentWidget(pane.root))))
    scroll = QScrollArea(); scroll.setWidgetResizable(True)
    scroll.setHorizontalScrollBarPolicy(Qt.ScrollBarPolicy.ScrollBarAlwaysOff)
    compact_scroll(scroll)
    column.addWidget(scroll,1)
    body = QWidget(); scroll.setWidget(body)
    content = QVBoxLayout(body); content.setContentsMargins(16,12,16,24); content.setSpacing(16)
    pane.stack.addWidget(root)
    return root,content,scroll


def build_appearance(pane, font_card):
    from client_panels import SettingsRow, Switch, group, note
    root,content,scroll = page(pane,'界面外观')
    previews = QWidget(); pair = QHBoxLayout(previews); pair.setContentsMargins(0,0,0,0); pair.setSpacing(12)
    pane.theme_choices = {}
    for theme in ('light','dark'):
        preview = ThemePreview(theme,pane.set_theme_choice)
        pane.theme_choices[theme] = preview; pair.addWidget(preview,1)
    content.addWidget(previews)
    pane.system_theme = Switch()
    pane.system_theme.setAccessibleName('跟随系统外观')
    pane.system_theme.toggled.connect(lambda active:pane.set_theme_choice('system' if active else pane.main._theme))
    content.addWidget(group([SettingsRow('跟随系统',icon='appearance',toggle=pane.system_theme)]))
    content.addWidget(group([font_card]))
    pane.font_preview = QLabel('和若娜瓦一起工作\nAa 123 · 图纸与灵感')
    pane.font_preview.setWordWrap(True)
    pane.font_preview.setObjectName('fontPreview')
    pane.font_preview.setContentsMargins(14,12,14,12)
    content.addWidget(group([pane.font_preview]))
    pane.artwork_choice = AppearanceChoice()
    pane.artwork_choice.setAccessibleName('工作区背景插画')
    for label,value in (('自动隐藏','auto'),('始终显示','always'),('始终隐藏','hidden')):
        pane.artwork_choice.addItem(label,value)
    pane.artwork_choice.currentIndexChanged.connect(lambda _:pane.change_artwork(pane.artwork_choice.currentData()))
    illustration = SettingsRow('工作区插画',icon='appearance',disclosure=False)
    illustration.layout().addWidget(pane.artwork_choice)
    pane.avatar_choice = AppearanceChoice()
    pane.avatar_choice.setAccessibleName('桌面头像尺寸')
    for label,size in (('小',132),('中',164),('大',196)):
        pane.avatar_choice.addItem(label,size)
    pane.avatar_choice.currentIndexChanged.connect(lambda _:pane.apply_change('avatar_size',pane.avatar_choice.currentData()))
    avatar = SettingsRow('头像尺寸',icon='avatar',disclosure=False)
    avatar.layout().addWidget(pane.avatar_choice)
    content.addWidget(group([illustration,avatar]))
    content.addWidget(note('外观与字号立即预览并自动保存。工作区插画与加班区的更多菜单共用设置。'))
    content.addStretch()
    return root


def build_about(pane):
    from client_panels import group, note
    pane.about_page,content,_ = page(pane,'关于 Ronova')
    title = QLabel('Ronova'); title.setFont(emphasis_font()); title.setStyleSheet('font-size:24px;')
    content.addWidget(title)
    content.addWidget(note('若娜瓦桌面助手\n陪伴聊天、工作区与桌面整理。'))
    privacy = note('聊天记录和个人设置保存在本机。\nChatGPT 路线共享 Codex 登录与额度；回复经本地语音合成播放。\nQwen、DeepSeek 及可选云语音按各自服务配置运行。')
    privacy.setContentsMargins(14,12,14,12)
    content.addWidget(group([privacy]))
    from client_panels import button
    def show_file(name):
        from PySide6.QtCore import QUrl
        from PySide6.QtGui import QDesktopServices
        target = Path(__file__).resolve().parent/name
        QDesktopServices.openUrl(QUrl.fromLocalFile(str(target)))
    for label,name in (('使用说明','README.md'),('更新记录','RELEASE_NOTES.md'),('第三方声明','THIRD_PARTY_NOTICES.md')):
        content.addWidget(button(label,lambda checked=False,n=name:show_file(n),'secondaryButton'))
    content.addStretch()


def artwork_path(pane):
    server = getattr(pane.main,'codex',None)
    return (server.home if server else pane.main.controller.root/'data/codex')/'ronova-projects.json'


def read_artwork(pane):
    workspace = getattr(pane.main,'workspace',None)
    if workspace is not None:
        return workspace.artwork_preference
    try:
        data = json.loads(artwork_path(pane).read_text(encoding='utf-8'))
        return data.get('artwork','auto') if data.get('artwork') in ('auto','always','hidden') else 'auto'
    except (OSError,ValueError,AttributeError):
        return 'auto'


def write_artwork(pane, preference):
    workspace = getattr(pane.main,'workspace',None)
    if workspace is not None:
        workspace.set_artwork_preference(preference)
        return
    path = artwork_path(pane)
    data = json.loads(path.read_text(encoding='utf-8')) if path.exists() else {}
    if not isinstance(data,dict):
        raise ValueError('工作区设置无法读取')
    data['artwork'] = preference
    path.parent.mkdir(parents=True,exist_ok=True)
    temporary = path.with_suffix('.tmp')
    temporary.write_text(json.dumps(data,ensure_ascii=False),encoding='utf-8')
    temporary.replace(path)
