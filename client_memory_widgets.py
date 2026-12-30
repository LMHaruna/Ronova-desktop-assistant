"""Memory cards with keyboard-accessible actions and stable layout."""
from PySide6.QtCore import Qt
from PySide6.QtWidgets import QHBoxLayout, QLabel, QVBoxLayout, QWidget
from client_motion import MotionButton
from client_theme import themed


class MemoryAction(MotionButton):
    def __init__(self, text, card, callback):
        super().__init__(text,card)
        self.card = card
        self.setFixedSize(42,28)
        self.setAccessibleName(text+'这条记忆')
        self.setCursor(Qt.CursorShape.PointingHandCursor)
        self.setStyleSheet(themed('QPushButton{background:transparent;color:$muted;border:0;border-radius:6px;padding:0;}'
                                 'QPushButton:hover,QPushButton:focus{background:$hover;color:$text;}'))
        self.clicked.connect(callback)

    def paintEvent(self, event):
        if self.card.revealed or self.hasFocus(): super().paintEvent(event)

    def enterEvent(self, event):
        self.card.reveal(True)
        super().enterEvent(event)

    def focusInEvent(self, event):
        self.card.reveal(True)
        super().focusInEvent(event)

    def focusOutEvent(self, event):
        super().focusOutEvent(event)
        self.card.restore_visibility()


class MemoryCard(QWidget):
    def __init__(self, record, category, source, edit, delete):
        super().__init__()
        self.record_id = record['id']
        self.revealed = False
        self.setObjectName('groupCard')
        self.setAttribute(Qt.WidgetAttribute.WA_StyledBackground)
        column = QVBoxLayout(self)
        column.setContentsMargins(14,10,14,14); column.setSpacing(6)
        top = QHBoxLayout(); top.setSpacing(4)
        meta = QLabel(category+' · '+source)
        meta.setTextFormat(Qt.TextFormat.PlainText)
        meta.setObjectName('noteLabel')
        top.addWidget(meta,1)
        self.edit_button = MemoryAction('编辑',self,edit)
        self.delete_button = MemoryAction('删除',self,delete)
        for action in (self.edit_button,self.delete_button): top.addWidget(action)
        column.addLayout(top)
        self.content = QLabel(record['content'])
        self.content.setTextFormat(Qt.TextFormat.PlainText)
        self.content.setWordWrap(True)
        self.content.setTextInteractionFlags(Qt.TextInteractionFlag.TextSelectableByMouse)
        self.content.setStyleSheet('font-size:15px;')
        column.addWidget(self.content)

    def reveal(self, active):
        self.revealed = active
        self.edit_button.update(); self.delete_button.update()

    def restore_visibility(self):
        self.reveal(self.underMouse() or self.edit_button.hasFocus() or self.delete_button.hasFocus())

    def enterEvent(self, event):
        self.reveal(True)
        super().enterEvent(event)

    def leaveEvent(self, event):
        self.restore_visibility()
        super().leaveEvent(event)
