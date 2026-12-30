"""Workspace transcript with native message bubbles and folded execution details."""
from math import ceil
from pathlib import PureWindowsPath
import re

from PySide6.QtCore import QEvent, QObject, QPoint, QPointF, QSize, Qt, QTimer, QUrl, Signal
from PySide6.QtGui import (QColor, QDesktopServices, QFont, QFontMetrics, QGuiApplication, QTextBlockFormat, QTextCharFormat,
                           QPainter, QPen, QTextCursor, QTextDocument, QTextOption, QTextTable, QTextLength, QTextFrameFormat, QTextFormat)
from PySide6.QtWidgets import (QApplication, QFrame, QHBoxLayout, QLabel, QLayout, QLineEdit, QPlainTextEdit, QPushButton,
                               QScrollArea, QSizePolicy, QTextBrowser, QToolButton, QVBoxLayout, QWidget)

from client_fonts import code_font, scaled_size, typography
from client_controls import compact_scroll
from client_theme import COLORS, LIGHT_COLORS, themed, TYPE
from client_workspace_controls import PicturePreview, tool_icon
from client_workspace_preview import CODE_PATH, PROGRAM_TYPES, local_file_reference


PATH_TOKEN = re.compile(r'(?:[A-Za-z]:[/\\])?[\w./\\-]+\.[A-Za-z0-9]{1,12}')


class FileReferenceInteraction(QObject):
    def __init__(self, editor, find_reference, notify, activate):
        super().__init__(editor)
        self.find_reference = find_reference
        self.notify = notify
        self.activate = activate
        self.reference = None
        editor.viewport().setMouseTracking(True)
        editor.viewport().installEventFilter(self)

    def eventFilter(self, watched, event):
        if event.type() == QEvent.Type.MouseButtonDblClick and event.button() == Qt.MouseButton.LeftButton:
            reference = self.find_reference(event.position().toPoint())
            if local_file_reference(reference) is not None:
                self.activate(reference)
                return True
        elif event.type() == QEvent.Type.MouseMove:
            reference = self.find_reference(event.position().toPoint())
            if reference != self.reference:
                self.reference = reference
                self.notify(reference,event.globalPosition().toPoint())
        elif event.type() in (QEvent.Type.Leave,QEvent.Type.Hide) and self.reference is not None:
            self.reference = None
            self.notify(None,QPoint())
        return super().eventFilter(watched,event)


class FileActionPopup(QWidget):
    open_requested = Signal(bool)

    def __init__(self, parent):
        super().__init__(parent,Qt.WindowType.Tool | Qt.WindowType.FramelessWindowHint)
        self.setWindowTitle('文件操作')
        self.setAttribute(Qt.WidgetAttribute.WA_ShowWithoutActivating)
        self.setAttribute(Qt.WidgetAttribute.WA_TranslucentBackground)
        self.turn = self.path = None
        outer = QVBoxLayout(self)
        outer.setContentsMargins(0,0,0,0)
        card = QFrame()
        card.setObjectName('workFilePopup')
        outer.addWidget(card)
        column = QVBoxLayout(card)
        column.setContentsMargins(9,6,9,6)
        column.setSpacing(6)
        self.path_field = QLineEdit(readOnly=True)
        self.path_field.setAccessibleName('文件路径')
        column.addWidget(self.path_field)
        buttons = QHBoxLayout()
        buttons.setSpacing(6)
        column.addLayout(buttons)
        buttons.addStretch()
        self.folder_button = self.add_action(buttons,'打开文件夹',
            '<path d="M3 7V5h7l2 2h8v12H3z"/>',True)
        self.file_button = self.add_action(buttons,'打开文件',
            '<path d="M6 3h8l4 4v14H6zM14 3v5h4M9 12h6m-6 4h6"/>',False)
        self.dismiss = QTimer(self,singleShot=True,interval=260)
        self.dismiss.timeout.connect(self.dismiss_if_outside)

    def add_action(self, layout, text, glyph, folder):
        button = QPushButton(text)
        button.setProperty('fileGlyph',glyph)
        button.setCursor(Qt.CursorShape.PointingHandCursor)
        button.setIconSize(QSize(16,16))
        button.clicked.connect(lambda: self.open_requested.emit(folder))
        layout.addWidget(button)
        return button

    def show_path(self, turn, path, anchor):
        self.dismiss.stop()
        if self.isVisible() and self.turn is turn and self.path == path:
            return
        self.turn,self.path = turn,path
        self.setStyleSheet(themed('''
            QFrame#workFilePopup { background:$surface; border:1px solid $border; border-radius:10px; }
            QLineEdit { color:$text; background:transparent; border:0; padding:3px 2px; font-size:12px; }
            QPushButton { color:$text; background:$elevated; border:0; border-radius:5px; padding:5px 8px; }
            QPushButton:hover { background:$selection; }
            QPushButton:disabled { color:$disabled; }
        '''))
        for button in (self.folder_button,self.file_button):
            button.setIcon(tool_icon(button.property('fileGlyph'),COLORS['muted']))
        self.file_button.setEnabled(path.suffix.lower() not in PROGRAM_TYPES)
        self.path_field.setText(str(path))
        self.path_field.setCursorPosition(0)
        self.path_field.setToolTip(str(path))
        area = (QGuiApplication.screenAt(anchor) or self.screen()).availableGeometry()
        width = self.path_field.fontMetrics().horizontalAdvance(str(path))+26
        self.setFixedWidth(min(area.width()-8,max(240,min(480,width))))
        self.adjustSize()
        workspace = area.intersected(self.parentWidget().window().frameGeometry())
        horizontal = workspace if workspace.width() >= self.width()+8 else area
        x = max(horizontal.left()+4,min(anchor.x()-8,horizontal.right()-self.width()-3))
        y = anchor.y()+12
        if y+self.height()>area.bottom()-4:
            y = max(area.top()+4,anchor.y()-self.height()-12)
        self.move(x,y)
        self.show()
        self.raise_()

    def enterEvent(self, event):
        self.dismiss.stop()
        super().enterEvent(event)

    def leaveEvent(self, event):
        self.dismiss.start()
        super().leaveEvent(event)

    def dismiss_if_outside(self):
        if not self.underMouse():
            self.hide()

    def hideEvent(self, event):
        self.dismiss.stop()
        self.turn = self.path = None
        super().hideEvent(event)


class MessageText(QTextBrowser):
    local_link_clicked = Signal(QUrl)

    def __init__(self, *, line_height=155):
        super().__init__()
        self.line_height = line_height
        self.setObjectName('workMessageText')
        self.setFrameShape(QFrame.Shape.NoFrame)
        self.setSizePolicy(QSizePolicy.Policy.Expanding,QSizePolicy.Policy.Fixed)
        self.setVerticalScrollBarPolicy(Qt.ScrollBarPolicy.ScrollBarAlwaysOff)
        self.setHorizontalScrollBarPolicy(Qt.ScrollBarPolicy.ScrollBarAlwaysOff)
        self.setOpenLinks(False)
        self.anchorClicked.connect(self.open_link)
        self.apply_document_font()
        self.setWordWrapMode(QTextOption.WrapMode.WrapAtWordBoundaryOrAnywhere)
        self.source = None
        self.markdown = False
        typography().changed.connect(self.update_typography)

    def apply_document_font(self):
        font = QFont(self.font())
        font.setPixelSize(scaled_size(TYPE['bodySize']))
        self.document().setDefaultFont(font)
        self.document().setDocumentMargin(scaled_size(3))

    def update_typography(self, scale):
        self.apply_document_font()
        if self.source is not None:
            text, markdown = self.source, self.markdown
            self.source = None
            self.show_text(text, markdown=markdown)
        else:
            self.fit_height()

    def loadResource(self, kind, url):
        # Replies can contain untrusted Markdown. Rendering must not read
        # arbitrary local files or fetch images from a remote server.
        return None

    def open_link(self, url):
        if url.scheme() in ('https','http') and url.host():
            QDesktopServices.openUrl(url)
        else:
            self.local_link_clicked.emit(url)

    def show_text(self, text, *, markdown=False):
        if text == self.source:
            return
        self.source = text
        self.markdown = markdown
        document = self.document()
        if markdown:
            flags = QTextDocument.MarkdownFeature
            document.setMarkdown(text,flags.MarkdownDialectGitHub | flags.MarkdownNoHTML)
        else:
            document.setPlainText(text)
        if markdown:
            for frame in document.rootFrame().childFrames():
                if not isinstance(frame,QTextTable):
                    continue
                table_format = frame.format()
                table_format.setCellPadding(8)
                table_format.setCellSpacing(0)
                table_format.setBorder(1)
                table_format.setBorderStyle(QTextFrameFormat.BorderStyle.BorderStyle_Solid)
                table_format.setBorderBrush(QColor(COLORS['border']))
                table_format.setBorderCollapse(True)
                table_format.setWidth(QTextLength(QTextLength.Type.PercentageLength,100))
                frame.setFormat(table_format)
                for column in range(frame.columns()):
                    header_cursor = frame.cellAt(0,column).firstCursorPosition()
                    header_cursor.setPosition(frame.cellAt(0,column).lastCursorPosition().position(),QTextCursor.MoveMode.KeepAnchor)
                    header_char = QTextCharFormat()
                    header_char.setFontWeight(QFont.Weight.DemiBold)
                    header_cursor.mergeCharFormat(header_char)
                first = frame.cellAt(0,0)
                leading = first.firstCursorPosition()
                if not leading.block().text() and leading.block().next().position() < first.lastCursorPosition().position():
                    leading.deleteChar()
        cursor = QTextCursor(document)
        block = document.begin()
        cursor.beginEditBlock()
        while block.isValid():
            cursor.setPosition(block.position())
            fmt = block.blockFormat()
            fmt.setLineHeight(self.line_height,QTextBlockFormat.LineHeightTypes.ProportionalHeight.value)
            if markdown:
                if level := fmt.headingLevel():
                    fmt.setTopMargin(scaled_size(14))
                    heading = QTextCharFormat()
                    heading_font = QFont(document.defaultFont())
                    heading_font.setPixelSize(scaled_size({1:23,2:20,3:17}.get(level,15)))
                    heading_font.setWeight(QFont.Weight.DemiBold)
                    heading.setFont(heading_font)
                    cursor.select(QTextCursor.SelectionType.BlockUnderCursor)
                    cursor.mergeCharFormat(heading)
                if not fmt.nonBreakableLines():
                    fmt.setTopMargin(scaled_size(14) if fmt.headingLevel() else 0)
                    fmt.setBottomMargin(scaled_size(4 if block.textList() else 10))
                fmt.setNonBreakableLines(False)
            if fmt.property(QTextFormat.Property.BlockQuoteLevel):
                fmt.setLeftMargin(scaled_size(16))
                fmt.setRightMargin(scaled_size(12))
                fmt.setBackground(QColor(COLORS['elevated']))
            if cursor.currentTable() is not None:
                fmt.setTopMargin(0)
                fmt.setBottomMargin(0)
                fmt.setLineHeight(135,QTextBlockFormat.LineHeightTypes.ProportionalHeight.value)
            cursor.setBlockFormat(fmt)
            block = block.next()
        cursor.endEditBlock()
        self.refresh_theme()
        self.fit_height()

    def refresh_theme(self):
        """Recolor Markdown links without replacing their destinations or formatting."""
        document = self.document()
        for frame in document.rootFrame().childFrames():
            if isinstance(frame,QTextTable):
                table_format = frame.format()
                table_format.setBorderBrush(QColor(COLORS['border']))
                frame.setFormat(table_format)
        ranges = []
        code_ranges = []
        block = document.begin()
        while block.isValid():
            iterator = block.begin()
            while not iterator.atEnd():
                fragment = iterator.fragment()
                if fragment.isValid() and fragment.charFormat().isAnchor():
                    ranges.append((fragment.position(), fragment.length()))
                if fragment.isValid():
                    char = fragment.charFormat()
                    if char.fontFixedPitch() or set(char.fontFamilies() or ()).intersection(('monospace','Consolas')):
                        code_ranges.append((fragment.position(),fragment.length()))
                iterator += 1
            block = block.next()
        if not ranges and not code_ranges:
            return
        fmt = QTextCharFormat()
        fmt.setForeground(QColor(COLORS['link']))
        cursor = QTextCursor(document)
        cursor.beginEditBlock()
        for position, length in ranges:
            cursor.setPosition(position)
            cursor.setPosition(position + length, QTextCursor.MoveMode.KeepAnchor)
            cursor.mergeCharFormat(fmt)
        code = QTextCharFormat()
        code.setFont(code_font())
        code.setForeground(QColor(COLORS['text']))
        code.setBackground(QColor(COLORS['elevated']))
        for position,length in code_ranges:
            cursor.setPosition(position)
            cursor.setPosition(position+length,QTextCursor.MoveMode.KeepAnchor)
            cursor.mergeCharFormat(code)
        cursor.endEditBlock()

    def fit_height(self):
        document = self.document()
        width = max(1,self.viewport().width())
        if document.textWidth() != width:
            document.setTextWidth(width)
        # Include the widget frame and the document's top and bottom padding.
        height = ceil(document.size().height()) + 2 * self.frameWidth()
        if self.height() != height:
            self.setFixedHeight(height)

    def resizeEvent(self, event):
        super().resizeEvent(event)
        self.fit_height()

    def wheelEvent(self, event):
        event.ignore()

    def sizeHint(self):
        return QSize(0,self.height())

    def minimumSizeHint(self):
        return self.sizeHint()


class TranscriptFoldout(QWidget):
    def __init__(self, accessible_name):
        super().__init__()
        layout = QVBoxLayout(self)
        layout.setContentsMargins(0,0,0,0)
        layout.setSpacing(9)
        self.button = QToolButton()
        self.button.setObjectName('workTrace')
        self.button.setCheckable(True)
        self.button.setToolButtonStyle(Qt.ToolButtonStyle.ToolButtonTextBesideIcon)
        self.button.toggled.connect(self.toggle)
        layout.addWidget(self.button,0,Qt.AlignmentFlag.AlignLeft)
        self.detail = QPlainTextEdit(readOnly=True)
        self.detail.setObjectName('workTraceDetail')
        self.detail.setFont(code_font())
        self.detail.setProperty('_ronova_code_font', True)
        self.detail.setAccessibleName(accessible_name)
        compact_scroll(self.detail)
        self.detail.setFixedHeight(170)
        layout.addWidget(self.detail)
        self.content = ''
        self.state_glyph = ''
        self.toggle(False)

    def set_content(self, title, content):
        self.content = content
        self.button.setText(title)
        self.setVisible(bool(content))
        self.toggle(self.button.isChecked())

    def toggle(self, expanded):
        if self.state_glyph:
            chevron = '<path d="m2 10 3 3 3-3"/>' if expanded else '<path d="m3 8 3 4-3 4"/>'
            self.button.setArrowType(Qt.ArrowType.NoArrow)
            self.button.setIcon(tool_icon(chevron+self.state_glyph,COLORS['muted']))
        else:
            self.button.setArrowType(Qt.ArrowType.DownArrow if expanded else Qt.ArrowType.RightArrow)
        self.detail.setVisible(expanded and bool(self.content))
        if expanded and self.detail.toPlainText() != self.content:
            scroll = self.detail.verticalScrollBar()
            position = scroll.value()
            self.detail.setPlainText(self.content)
            scroll.setValue(position)


class ActionButton(QToolButton):
    def paintEvent(self, event):
        bar = self.parentWidget()
        if not isinstance(bar,HoverActions) or bar.revealed or self.hasFocus():
            super().paintEvent(event)

    def focusInEvent(self, event):
        super().focusInEvent(event)
        self.parentWidget().reveal(True)

    def focusOutEvent(self, event):
        super().focusOutEvent(event)
        bar = self.parentWidget()
        bar.reveal(bar.owner.underMouse())


class HoverActions(QWidget):
    """Keep geometry and keyboard access without a nested graphics effect."""
    def __init__(self, owner):
        super().__init__(owner)
        self.owner = owner
        self.revealed = False
        self.setFixedHeight(28)
        owner.installEventFilter(self)

    def reveal(self, active):
        self.revealed = active
        for button in self.findChildren(ActionButton):
            button.update()

    def eventFilter(self, watched, event):
        if event.type() == QEvent.Type.Enter:
            self.reveal(True)
        elif event.type() == QEvent.Type.Leave:
            current = QApplication.focusWidget()
            self.reveal(current is not None and self.owner.isAncestorOf(current))
        return super().eventFilter(watched,event)


class TurnView(QWidget):
    def __init__(self, turn, select_picture, reply_icons, play_reply, open_preview, hover_file, open_file, edit_message):
        super().__init__()
        self.turn = turn
        self.rerun = lambda selected: None
        self.last_state = None
        self.file_paths = []
        self.file_labels = {}
        self.inline_paths = ()
        self.reference_line = None
        self.reference_spans = []
        self.user_bubbles = []
        layout = QVBoxLayout(self)
        layout.setContentsMargins(0,0,0,0)
        layout.setSpacing(9)
        self.user_rows = QVBoxLayout()
        self.user_rows.setSpacing(6)
        self.select_picture = select_picture
        self.edit_message = edit_message
        self.bubble,self.question = self.add_user_message(turn,'你的消息')
        layout.addLayout(self.user_rows)
        layout.addSpacing(3)

        self.answer = MessageText()
        self.answer.setAccessibleName('Codex 回复')
        self.answer.local_link_clicked.connect(lambda url: open_preview(turn,url))
        answer_layout = QVBoxLayout()
        answer_layout.setSpacing(1)
        answer_layout.addWidget(self.answer)
        layout.addLayout(answer_layout)
        self.reply_actions = HoverActions(self)
        reply_row = QHBoxLayout(self.reply_actions)
        reply_row.setContentsMargins(0,0,0,0)
        copy_reply = ActionButton()
        copy_reply.setText('复制')
        copy_reply.setAccessibleName('复制回复')
        copy_reply.clicked.connect(lambda: QApplication.clipboard().setText(self.answer.toPlainText()))
        reply_row.addWidget(copy_reply)
        self.regenerate = ActionButton()
        self.regenerate.setText('重新生成')
        self.regenerate.setAccessibleName('在新对话中重新生成这条回复')
        self.regenerate.setToolTip('从这轮消息之前建立新对话并重新执行；保留原对话，磁盘上的文件改动不会回滚')
        self.regenerate.clicked.connect(lambda: self.rerun(turn))
        reply_row.addWidget(self.regenerate)
        reply_row.addStretch()
        self.reply_icons = reply_icons
        self.speaker = None
        if reply_icons is not None:
            self.speaker = QPushButton()
            self.speaker.setObjectName('workSpeaker')
            self.speaker.setIconSize(QSize(20,20))
            self.speaker.setFixedSize(28,28)
            self.speaker.setCursor(Qt.CursorShape.PointingHandCursor)
            self.speaker.clicked.connect(lambda: play_reply(turn, self.answer.toPlainText()))
            self.set_playing(False)
            answer_layout.addWidget(self.speaker,0,Qt.AlignmentFlag.AlignLeft)
        answer_layout.addWidget(self.reply_actions)
        self.task_details = TranscriptFoldout('任务执行详情')
        layout.addWidget(self.task_details)
        self.status = QLabel()
        self.status.setObjectName('workHint')
        self.changed_files = TranscriptFoldout('本轮修改的文件')
        self.changed_files.detail.setLineWrapMode(QPlainTextEdit.LineWrapMode.NoWrap)
        layout.addWidget(self.changed_files)
        for editor, reference in ((self.answer,self.reply_reference_at),
                                  (self.changed_files.detail,self.changed_file_at)):
            FileReferenceInteraction(editor,reference,lambda value,point: hover_file(turn,value,point),
                                     lambda value: open_file(turn,value))
        layout.addWidget(self.status)
        self.progress_phase = 0
        self.progress_timer = QTimer(self, interval=450)
        self.progress_timer.timeout.connect(self.advance_progress)

    def add_user_message(self, message, label):
        row = QHBoxLayout()
        row.addStretch(1)
        bubble = QFrame()
        bubble.setObjectName('workUserBubble')
        bubble._ronova_fixed_theme = True
        user = QVBoxLayout(bubble)
        user.setContentsMargins(14,9,14,9)
        user.setSpacing(6)
        question = MessageText(line_height=155)
        question.setAccessibleName(label)
        question.show_text(message.question)
        user.addWidget(question,0,Qt.AlignmentFlag.AlignVCenter)
        picture_width = 0
        for picture in message.pictures:
            image = PicturePreview()
            image.setObjectName('workHistoryImage')
            image.set_image(picture.preview)
            image.setAccessibleName('查看或标记这条消息的截图')
            image.clicked.connect(lambda checked=False, selected=picture: self.select_picture(selected))
            user.addWidget(image,0,Qt.AlignmentFlag.AlignLeft)
            picture_width = max(picture_width,image.width())
        row.addWidget(bubble)
        self.user_rows.addLayout(row)
        action_bar = HoverActions(self)
        actions = QHBoxLayout(action_bar)
        actions.setContentsMargins(0,0,0,0)
        actions.addStretch(1)
        copy = ActionButton()
        copy.setIcon(tool_icon('<rect x="8" y="8" width="11" height="11" rx="2"/><path d="M16 8V6a2 2 0 0 0-2-2H6a2 2 0 0 0-2 2v8a2 2 0 0 0 2 2h2"/>',COLORS['muted']))
        copy.setToolTip('复制消息')
        copy.setAccessibleName('复制消息')
        copy.clicked.connect(lambda: QApplication.clipboard().setText(message.question))
        edit = ActionButton()
        edit.setIcon(tool_icon('<path d="m4 15 11-11 5 5L9 20H4v-5zm9-9 5 5"/>',COLORS['muted']))
        edit.setToolTip('修改消息')
        edit.setAccessibleName('修改消息')
        actions.addWidget(copy)
        actions.addWidget(edit)
        self.user_rows.addWidget(action_bar)
        editor = QPlainTextEdit()
        editor.setPlainText(message.question)
        editor.setAccessibleName('修改已发送的消息')
        editor.setMaximumHeight(160)
        self.user_rows.addWidget(editor)
        controls = QHBoxLayout()
        controls.addStretch(1)
        cancel = QPushButton('取消')
        send = QPushButton('发送')
        controls.addWidget(cancel)
        controls.addWidget(send)
        self.user_rows.addLayout(controls)
        def editing(active):
            bubble.setVisible(not active)
            copy.setVisible(not active)
            edit.setVisible(not active)
            editor.setVisible(active)
            cancel.setVisible(active)
            send.setVisible(active)
            if active:
                editor.setPlainText(message.question)
                editor.setFocus()
        def submit_edit():
            text = editor.toPlainText().strip()
            if text and self.edit_message(self.turn,message,text):
                editing(False)
        edit.clicked.connect(lambda: editing(True))
        cancel.clicked.connect(lambda: editing(False))
        send.clicked.connect(submit_edit)
        editing(False)
        self.user_bubbles.append((bubble,question,message.question,picture_width))
        self.refresh_bubble_theme()
        return bubble,question

    def sync_supplements(self):
        remaining = self.turn.supplements[len(self.user_bubbles)-1:]
        for message in remaining:
            self.add_user_message(message,'补充要求')
        return bool(remaining)

    def refresh_bubble_theme(self):
        style = '' if COLORS['surface'] == LIGHT_COLORS['surface'] else themed('''
            QFrame#workUserBubble { background:$bubble; border-radius:16px; }
            QFrame#workUserBubble QTextBrowser { color:$text; }
        ''')
        for bubble,_,_,_ in self.user_bubbles:
            bubble.setStyleSheet(style)

    def advance_progress(self):
        self.progress_phase = (self.progress_phase + 1) % 4
        self.status.setText('正在执行任务中' + '.' * self.progress_phase)

    def set_playing(self, playing):
        if self.speaker is not None:
            label = '停止播放这条回复' if playing else '播放这条回复'
            self.speaker.setIcon(self.reply_icons[playing])
            self.speaker.setToolTip(label)
            self.speaker.setAccessibleName(label)

    def fit_bubble(self, available):
        for bubble,question,text,picture_width in self.user_bubbles:
            metrics = QFontMetrics(question.document().defaultFont())
            content = max((metrics.horizontalAdvance(line) for line in text.splitlines()),default=0)
            text_width = content + ceil(2 * question.document().documentMargin()) + 2 * question.frameWidth() + 2
            margins = bubble.layout().contentsMargins()
            width = max(text_width,picture_width) + margins.left() + margins.right()
            bubble.setFixedWidth(max(44,min(width,round(available * .75),620)))

    def refresh(self):
        self.last_state = self.turn.state
        replies, notes = [], []
        files = {}
        for item in self.turn.items.values():
            kind = item['type']
            if kind == 'agentMessage' and item.get('text'):
                messages = notes if item.get('phase') == 'commentary' else replies
                messages.append(item['text'])
            elif kind == 'plan' and item.get('text'):
                replies.append('**计划**\n\n' + item['text'])
            elif kind == 'fileChange':
                changes = item.get('changes',[])
                if item.get('status') == 'completed':
                    for change in changes:
                        if path := change.get('path'):
                            kind = change.get('kind') or {}
                            destination = kind.get('move_path') or kind.get('movePath')
                            if destination:
                                files.pop(PureWindowsPath(path),None)
                                files[PureWindowsPath(destination)] = f'{path} → {destination}'
                            else:
                                files.setdefault(PureWindowsPath(path),path)
        visible_replies = replies
        reply = '\n\n'.join(visible_replies)
        self.inline_paths = tuple(dict.fromkeys(CODE_PATH.findall(reply)))
        self.file_paths = [str(path) for path in files]
        self.reference_line = None
        self.file_labels = {}
        for path in files:
            canonical = str(path)
            for label in (canonical, path.as_posix(), path.name):
                key = label.casefold()
                if self.file_labels.setdefault(key,canonical) != canonical:
                    self.file_labels[key] = None
        commands = [item for item in self.turn.items.values() if item['type'] == 'commandExecution']
        details = '\n\n'.join(self.command_log(item) for item in commands)
        if notes:
            details = '\n\n'.join(filter(None,[details,*notes]))
        completed = all(item.get('status') == 'completed' for item in commands)
        failed = any(item.get('status') == 'failed' for item in commands)
        self.task_details.state_glyph = ('<path d="m12 8 8 8m0-8-8 8"/>' if failed else
            '<path d="m11 12 3 3 7-7"/>' if completed and self.turn.state != 'pending' else
            '<circle cx="16" cy="12" r="3"/>')
        state = '失败 · ' if failed else ''
        title = f'{state}执行记录 · {len(commands)} 项操作' if commands else '工作记录'
        self.task_details.set_content(title,details)
        self.reply_actions.setVisible(bool(reply))
        self.regenerate.setVisible(self.turn.state != 'pending' and bool(self.turn.codex_id))
        self.answer.show_text(reply,markdown=True)
        self.answer.setVisible(bool(visible_replies))
        if self.speaker is not None:
            self.speaker.setVisible(self.turn.state == 'done' and bool(replies))
        status = {'pending':'正在执行任务中','failed':'回复失败','stopped':'已停止','done':''}[self.turn.state]
        if self.turn.state == 'pending':
            if not self.progress_timer.isActive():
                self.progress_phase = 0
                self.status.setText(status)
                self.progress_timer.start()
        else:
            self.progress_timer.stop()
            self.status.setText(status)
        self.status.setVisible(bool(status))
        self.status.setStyleSheet(themed('color:$error;' if self.turn.state == 'failed' else 'color:$muted;'))
        self.changed_files.detail.setFixedHeight(min(170,30 + self.changed_files.detail.fontMetrics().lineSpacing()*len(files)))
        self.changed_files.set_content(f'修改的文件（{len(files)}）','\n'.join(files.values()))

    @staticmethod
    def reference_length(text):
        return len(text.encode('utf-16-le',errors='surrogatepass'))//2

    def reply_reference_at(self, point):
        if anchor := self.answer.anchorAt(point):
            return QUrl(anchor)
        cursor = self.answer.cursorForPosition(point)
        offset = cursor.positionInBlock()
        line = cursor.block().text()
        if self.reference_line != line:
            self.reference_line = line
            self.reference_spans = self.reply_reference_spans(line)
        return next((reference for start,end,reference in self.reference_spans if start <= offset < end),None)

    def reply_reference_spans(self, line):
        spans = []
        for value in sorted(set(self.inline_paths).union(self.file_labels),key=len,reverse=True):
            for match in re.finditer(re.escape(value),line,re.IGNORECASE):
                reference = self.file_labels.get(value.casefold(),value)
                spans.append((self.reference_length(line[:match.start()]),self.reference_length(line[:match.end()]),reference))
        for match in PATH_TOKEN.finditer(line):
            reference = self.file_labels.get(match[0].casefold(),match[0])
            spans.append((self.reference_length(line[:match.start()]),self.reference_length(line[:match.end()]),reference))
        return spans

    def changed_file_at(self, point):
        editor = self.changed_files.detail
        cursor = editor.cursorForPosition(point)
        row = cursor.blockNumber()
        if 0 <= row < len(self.file_paths):
            cursor.movePosition(QTextCursor.MoveOperation.EndOfBlock)
            end = editor.cursorRect(cursor)
            if end.top() <= point.y() <= end.bottom() and point.x() <= end.right():
                return self.file_paths[row]
        return None

    @staticmethod
    def item_status(item):
        return {'inProgress':'进行中','completed':'完成','failed':'失败','declined':'已拒绝',
                'cancelled':'已取消'}.get(item.get('status'),'')

    @classmethod
    def command_log(cls, item):
        lines = ['命令 ' + cls.item_status(item),item.get('command') or '',item.get('cwd') or '']
        if isinstance(item.get('exitCode'),int):
            lines.append(f"退出码 {item['exitCode']}")
        lines.append((item.get('aggregatedOutput') or '')[-16000:])
        return '\n'.join(line for line in lines if line)


class TurnNavigator(QWidget):
    def __init__(self, history):
        super().__init__(history)
        self.history = history
        self.hovered_index = None
        self.setMouseTracking(True)
        self.setAccessibleName('对话轮次导航')
        self.setCursor(Qt.CursorShape.PointingHandCursor)
        self.preview = QLabel(history, Qt.WindowType.ToolTip | Qt.WindowType.FramelessWindowHint)
        self.preview.setAttribute(Qt.WidgetAttribute.WA_TransparentForMouseEvents)
        self.preview.setTextFormat(Qt.TextFormat.PlainText)
        self.preview.setAccessibleName('对话内容预览')

    def turns(self):
        return [self.history.column.itemAt(i).widget() for i in range(self.history.column.count()-1)]

    def position(self, index, count):
        span = min(220,count*10,max(0,self.height()-20))
        return round((self.height()-span)/2 + span * (index + .5) / count)

    def nearest(self, y):
        count = self.history.column.count()-1
        if not count:
            return None
        index = min(range(count), key=lambda i: abs(self.position(i,count)-y))
        if abs(self.position(index,count)-y) <= 6:
            return index

    def paintEvent(self, event):
        rows = self.turns()
        if not rows:
            return
        scroll = self.history.verticalScrollBar().value()
        active = min(range(len(rows)), key=lambda i: abs(rows[i].y()-scroll))
        painter = QPainter(self)
        painter.setRenderHint(QPainter.RenderHint.Antialiasing)
        dark = QColor(COLORS['surface']).lightness() < 128
        idle_color = '#494547' if dark else '#686468'
        active_color = '#736D70' if dark else '#4D494C'
        for i in range(len(rows)):
            color = active_color if i == active else idle_color
            length = 7 if i == active else 5
            if i == self.hovered_index:
                color = COLORS['text']
                length = 11
            elif self.hovered_index is not None and abs(i-self.hovered_index) == 1:
                length += 2
            pen = QPen(QColor(color))
            pen.setWidthF(1.8 if i == self.hovered_index else 1.5)
            pen.setCapStyle(Qt.PenCapStyle.RoundCap)
            painter.setPen(pen)
            y = self.position(i,len(rows))
            painter.drawLine(QPointF(3,y+.5),QPointF(3+length,y+.5))

    def mouseMoveEvent(self, event):
        index = self.nearest(event.position().y())
        if index == self.hovered_index and self.preview.isVisible():
            return
        if index != self.hovered_index:
            self.hovered_index = index
            self.update()
        if index is None:
            self.preview.hide()
            return
        rows = self.turns()
        row = rows[index]
        preview = ' '.join((row.turn.question or row.answer.toPlainText() or '图片消息').split())
        self.preview.setStyleSheet('background:%s;color:%s;border:1px solid %s;'
                                   'border-radius:10px;padding:7px 9px;' %
                                   (COLORS['elevated'], COLORS['text'], COLORS['border']))
        self.preview.setText(self.preview.fontMetrics().elidedText(preview,Qt.TextElideMode.ElideRight,170))
        self.preview.adjustSize()
        anchor = self.mapToGlobal(QPoint(self.width()+2,self.position(index,len(rows))))
        screen = QGuiApplication.screenAt(anchor) or self.screen()
        area = screen.availableGeometry()
        x = min(max(area.left(),anchor.x()),area.right()-self.preview.width()+1)
        y = min(max(area.top(),anchor.y()-self.preview.height()//2),area.bottom()-self.preview.height()+1)
        self.preview.move(x,y)
        self.preview.show()

    def leaveEvent(self, event):
        self.clear_hover()
        super().leaveEvent(event)

    def clear_hover(self):
        self.hovered_index = None
        self.preview.hide()
        self.update()

    def mousePressEvent(self, event):
        if event.button() == Qt.MouseButton.LeftButton:
            index = self.nearest(event.position().y())
            if index is not None:
                self.history.scroll_timer.stop()
                self.history.verticalScrollBar().setValue(self.turns()[index].y())
                self.preview.hide()

    def wheelEvent(self, event):
        QApplication.sendEvent(self.history.viewport(),event)


class WorkspaceHistory(QScrollArea):
    play_requested = Signal(object, str)
    preview_requested = Signal(object, QUrl)
    file_hovered = Signal(object,object,QPoint)
    file_activated = Signal(object,object)
    edit_requested = Signal(object,object,str)
    rerun_requested = Signal(object)

    def __init__(self, select_picture, reply_icons=None):
        super().__init__()
        self.setObjectName('workHistory')
        compact_scroll(self)
        self.setAccessibleName('工作区对话')
        self.setFrameShape(QFrame.Shape.NoFrame)
        self.setViewportMargins(16,0,0,0)
        self.setHorizontalScrollBarPolicy(Qt.ScrollBarPolicy.ScrollBarAlwaysOff)
        self.setWidgetResizable(True)
        self.body = QWidget()
        self.body.setObjectName('workHistoryBody')
        self.column = QVBoxLayout(self.body)
        self.column.setContentsMargins(10,14,10,13)
        self.column.setSpacing(28)
        self.column.setSizeConstraint(QLayout.SizeConstraint.SetMinimumSize)
        self.column.addStretch(1)
        self.setWidget(self.body)
        self.select_picture = select_picture
        self.reply_icons = reply_icons
        self.rows = {}
        self.navigator = TurnNavigator(self)
        self.navigator.show()
        self.file_popup = FileActionPopup(self)
        self.verticalScrollBar().valueChanged.connect(self.file_popup.hide)
        self.verticalScrollBar().valueChanged.connect(self.navigator.preview.hide)
        self.verticalScrollBar().valueChanged.connect(self.navigator.update)
        self.verticalScrollBar().rangeChanged.connect(self.navigator.update)
        self.scroll_target = None
        self.scroll_timer = QTimer(self,singleShot=True,interval=0)
        self.scroll_timer.timeout.connect(self.apply_scroll)
        self.viewport().installEventFilter(self)
        typography().changed.connect(lambda _: QTimer.singleShot(0,self.refit_bubbles))

    def refit_bubbles(self):
        inset = max(10,(self.viewport().width()-780)//2)
        self.column.setContentsMargins(inset,16,inset,16)
        for row in self.rows.values():
            row.fit_bubble(self.viewport().width() - 2*self.column.contentsMargins().left())

    def eventFilter(self, watched, event):
        if watched is self.viewport() and event.type() == QEvent.Type.Resize:
            self.refit_bubbles()
        return super().eventFilter(watched,event)

    def resizeEvent(self, event):
        super().resizeEvent(event)
        self.navigator.setGeometry(0,self.viewport().y(),16,self.viewport().height())

    def render(self, turns, force_bottom=False):
        self.navigator.clear_hover()
        bar = self.verticalScrollBar()
        self.scroll_target = None if force_bottom or bar.value() >= bar.maximum() - 6 else bar.value()
        active = set(turns)
        if self.file_popup.turn not in active:
            self.file_popup.hide()
        for turn in tuple(self.rows):
            if turn not in active:
                row = self.rows.pop(turn)
                self.column.removeWidget(row)
                row.hide()
                row.deleteLater()
        for index,turn in enumerate(turns):
            new = turn not in self.rows
            if new:
                self.rows[turn] = TurnView(turn,self.select_picture,self.reply_icons,self.play_requested.emit,
                                           self.preview_requested.emit,self.file_hovered.emit,self.file_activated.emit,
                                           self.request_edit)
            row = self.rows[turn]
            row.rerun = self.rerun_requested.emit
            if self.column.indexOf(row) != index:
                self.column.removeWidget(row)
                self.column.insertWidget(index,row)
            if row.sync_supplements() or new:
                row.fit_bubble(self.viewport().width() - 2*self.column.contentsMargins().left())
            if new:
                row.show()
            if row.last_state != turn.state or turn.state == 'pending':
                row.refresh()
        self.scroll_timer.start()
        self.navigator.update()

    def hideEvent(self, event):
        self.file_popup.hide()
        self.navigator.clear_hover()
        super().hideEvent(event)

    def apply_scroll(self):
        bar = self.verticalScrollBar()
        bar.setValue(bar.maximum() if self.scroll_target is None else self.scroll_target)

    def toPlainText(self):
        """Return the transcript text displayed by this view."""
        text = []
        for index in range(self.column.count()-1):
            row = self.column.itemAt(index).widget()
            text.extend(question.toPlainText() for _,question,_,_ in row.user_bubbles)
            text.append(row.answer.toPlainText())
            for foldout in (row.changed_files,):
                if foldout.button.isChecked() and foldout.content:
                    text.append(foldout.content)
        return '\n'.join(text)

    def request_edit(self, turn, message, text):
        self.edit_requested.emit(turn,message,text)
        # Keep the draft available if the asynchronous fork fails.
        return False
