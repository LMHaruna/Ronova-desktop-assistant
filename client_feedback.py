"""Theme-aware, selectable status messages with actionable failure details."""
from PySide6.QtCore import Qt
from PySide6.QtWidgets import QLabel
from client_theme import themed


def recovery_hint(text):
    lowered=text.lower()
    if any(word in lowered for word in ('timeout','timed out','超时','connection','连接失败','网络中断','dns')):
        return '检查网络与代理连接后重试。'
    if any(word in lowered for word in ('401','unauthorized','密钥无效','登录过期')):
        return '前往「大模型」检查登录或密钥，然后重试。'
    if any(word in lowered for word in ('429','rate limit','额度不足')):
        return '检查账户额度，稍后重试或选择可用模型。'
    if any(word in lowered for word in ('model not found','模型不可用')):
        return '前往「大模型」选择当前账户可用的模型。'
    return ''


class FeedbackLabel(QLabel):
    def __init__(self,parent=None):
        super().__init__(parent)
        self.setWordWrap(True)
        self.setTextFormat(Qt.TextFormat.PlainText)
        self.setTextInteractionFlags(Qt.TextInteractionFlag.TextSelectableByMouse)
        self.setAccessibleName('操作提示')
        self.hide()

    def setText(self,text):
        hint=recovery_hint(text)
        detail=text+('\n'+hint if hint and hint not in text else '')
        super().setText(detail)
        self.setToolTip(detail)
        failure=bool(hint) or any(word in text for word in ('失败','错误','不可用','未完成'))
        self.setProperty('feedbackKind','error' if failure else 'progress' if '正在' in text else 'status')
        style=themed('background:$alertBackground;color:$error;border:1px solid $alertBorder;border-radius:12px;padding:10px;font-size:13px;'
                     if failure else 'background:$popup;color:$text;border:1px solid $border;border-radius:12px;padding:10px;font-size:13px;')
        if self.property('_ronova_feedback_style')!=style:
            self.setProperty('_ronova_feedback_style',style)
            self.setStyleSheet(style)
        self.setVisible(bool(text))

    def clear(self):
        self.setText('')
