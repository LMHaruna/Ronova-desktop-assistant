"""Read-only source preview with a line gutter and lightweight syntax colours."""
import re

from PySide6.QtCore import QEvent, QRect, QSize, Qt
from PySide6.QtGui import QColor, QPainter, QSyntaxHighlighter, QTextCharFormat
from PySide6.QtWidgets import QPlainTextEdit, QWidget

from client_controls import compact_scroll
from client_fonts import code_font
from client_theme import COLORS, themed


class SourceHighlight(QSyntaxHighlighter):
    def __init__(self, document):
        super().__init__(document)
        self.suffix = ''

    def highlightBlock(self, text):
        if self.suffix not in {'.py', '.pyw', '.js', '.ts', '.jsx', '.tsx', '.mjs', '.cjs',
                               '.json', '.css', '.html', '.xml', '.svg', '.sh', '.ps1', '.rb',
                               '.c', '.cpp', '.h', '.cs', '.java', '.go', '.rs', '.toml', '.yaml', '.yml'}:
            return
        rules = [(r'\b(?:class|def|return|if|else|elif|for|while|import|from|as|try|except|with|'
                  r'async|await|const|let|var|function|new|export|default|public|private|static|'
                  r'true|false|null|None|True|False|in|and|or|not|pass|raise|break|continue)\b', 'primary'),
                 (r'\b\d+(?:\.\d+)?\b', 'link'),
                 (r'"(?:\\.|[^"\\])*"|\'(?:\\.|[^\'\\])*\'', 'success')]
        for expression, colour in rules:
            fmt = QTextCharFormat()
            fmt.setForeground(QColor(COLORS[colour]))
            for match in re.finditer(expression, text):
                self.setFormat(len(text[:match.start()].encode('utf-16-le'))//2,
                               len(match[0].encode('utf-16-le'))//2, fmt)
        # Avoid treating comment delimiters inside strings as comments.
        delimiter = '#' if self.suffix in {'.py', '.pyw', '.sh', '.ps1', '.rb', '.toml', '.yaml', '.yml'} else '//'
        position = text.find(delimiter)
        if position >= 0 and not self.format(len(text[:position].encode('utf-16-le'))//2).foreground().color() == QColor(COLORS['success']):
            fmt = QTextCharFormat()
            fmt.setForeground(QColor(COLORS['muted']))
            self.setFormat(len(text[:position].encode('utf-16-le'))//2,
                           len(text[position:].encode('utf-16-le'))//2, fmt)


class LineGutter(QWidget):
    def __init__(self, editor):
        super().__init__(editor)
        self.editor = editor
        self.setAttribute(Qt.WidgetAttribute.WA_TransparentForMouseEvents)

    def sizeHint(self):
        return QSize(self.editor.gutter_width(), 0)

    def paintEvent(self, event):
        editor = self.editor
        painter = QPainter(self)
        painter.fillRect(event.rect(), QColor(COLORS['surface']))
        painter.setPen(QColor(COLORS['gray']))
        painter.setFont(editor.font())
        block = editor.firstVisibleBlock()
        while block.isValid():
            rect = editor.blockBoundingGeometry(block).translated(editor.contentOffset())
            if rect.top() > event.rect().bottom():
                break
            if block.isVisible() and rect.bottom() >= event.rect().top():
                painter.drawText(0, round(rect.top()), self.width()-10, editor.fontMetrics().height(),
                                 Qt.AlignmentFlag.AlignRight, str(block.blockNumber()+1))
            block = block.next()


class CodePreview(QPlainTextEdit):
    def __init__(self):
        super().__init__(readOnly=True)
        self.setFont(code_font())
        self.setProperty('_ronova_code_font', True)
        self.setLineWrapMode(QPlainTextEdit.LineWrapMode.NoWrap)
        self.gutter = LineGutter(self)
        self.highlight = SourceHighlight(self.document())
        self.blockCountChanged.connect(self.update_gutter)
        self.updateRequest.connect(self.scroll_gutter)
        compact_scroll(self)
        compact_scroll(self, horizontal=True)
        self.update_gutter()

    def gutter_width(self):
        return 18 + self.fontMetrics().horizontalAdvance('9') * max(2, len(str(self.blockCount())))

    def update_gutter(self, *_):
        self.setViewportMargins(self.gutter_width(), 0, 0, 0)
        rect = self.contentsRect()
        self.gutter.setGeometry(QRect(rect.left(),rect.top(),self.gutter_width(),rect.height()))
        self.gutter.update()

    def changeEvent(self, event):
        super().changeEvent(event)
        if event.type() == QEvent.Type.FontChange and hasattr(self,'gutter'):
            self.update_gutter()

    def scroll_gutter(self, rect, dy):
        if dy:
            self.gutter.scroll(0, dy)
        else:
            self.gutter.update(0, rect.y(), self.gutter.width(), rect.height())

    def resizeEvent(self, event):
        super().resizeEvent(event)
        rect = self.contentsRect()
        self.gutter.setGeometry(QRect(rect.left(), rect.top(), self.gutter_width(), rect.height()))

    def refresh_theme(self):
        self.setStyleSheet(themed('QPlainTextEdit {background:$surface;color:$text;border:0;selection-background-color:$selection;}'))
        self.highlight.rehighlight()
        self.gutter.update()
