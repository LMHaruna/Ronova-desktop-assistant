"""Native chat text and action visibility without graphics-effect snapshots."""
from html import escape
import re

from PySide6.QtCore import QSize, Qt
from PySide6.QtGui import QKeySequence
from client_controls import PopupMenu
from PySide6.QtWidgets import QApplication, QAbstractButton, QLabel, QWidget


class ChatBubble(QLabel):
    """Keep plain-text access and selection while giving paragraphs a real line height."""
    def __init__(self, text):
        super().__init__()
        self._plain = ''
        self.setTextFormat(Qt.TextFormat.RichText)
        self.setWordWrap(True)
        self.setMinimumWidth(0)
        self.setTextInteractionFlags(Qt.TextInteractionFlag.TextSelectableByMouse |
                                     Qt.TextInteractionFlag.TextSelectableByKeyboard)
        self.setText(text)

    def text(self):
        return self._plain

    def setText(self, text):
        self._plain = text
        self.setAccessibleDescription(text)
        display = re.sub(r'[A-Za-z0-9_./\\-]{12,}',lambda match:'\u200b'.join(match[0]),text)
        body = escape(display).replace('\n','<br/>')
        QLabel.setText(self,'<p style="margin:0;line-height:155%;white-space:pre-wrap;">'+body+'</p>')

    def selectedText(self):
        return QLabel.selectedText(self).replace('\u200b','').replace('\u2028','\n').replace('\u2029','\n')

    def keyPressEvent(self, event):
        if event.matches(QKeySequence.StandardKey.Copy):
            QApplication.clipboard().setText(self.selectedText())
            event.accept()
        else:
            super().keyPressEvent(event)

    def contextMenuEvent(self, event):
        menu = PopupMenu(self)
        selected = self.selectedText()
        copy = menu.addAction('复制所选文字',lambda:QApplication.clipboard().setText(selected))
        copy.setEnabled(bool(selected))
        menu.addAction('复制消息',lambda:QApplication.clipboard().setText(self.text()))
        menu.exec(event.globalPos())

    def minimumSizeHint(self):
        return QSize(0,self.fontMetrics().height()+20)


class ChatMessage(QWidget):
    def __init__(self):
        super().__init__()
        self.revealed = False

    def reveal(self, active):
        if self.revealed != active:
            self.revealed = active
            for button in self.findChildren(QAbstractButton):
                button.update()

    def restore_visibility(self):
        focus = QApplication.focusWidget()
        self.reveal(self.underMouse() or focus is not None and self.isAncestorOf(focus))

    def enterEvent(self, event):
        self.reveal(True)
        super().enterEvent(event)

    def leaveEvent(self, event):
        focus = QApplication.focusWidget()
        self.reveal(focus is not None and self.isAncestorOf(focus))
        super().leaveEvent(event)
