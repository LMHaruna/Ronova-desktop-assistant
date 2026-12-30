"""Show referenced files in the workspace preview tabs."""
from client_motion import start_motion
from codecs import getincrementaldecoder
import os
from pathlib import Path, PureWindowsPath
import re
from shutil import copyfile, which
import sys
from tempfile import TemporaryDirectory

from PySide6.QtCore import QEasingCurve, QEvent, QProcess, QRect, QSize, Qt, QTimer, QUrl, Signal, QVariantAnimation
from PySide6.QtGui import QDesktopServices, QImage, QImageReader, QPainter, QTextDocument
from PySide6.QtWidgets import (QFrame, QHBoxLayout, QLabel, QPushButton, QSizePolicy,
                               QTabWidget, QTabBar, QTextBrowser, QToolButton, QVBoxLayout, QWidget)

from client_theme import COLORS, themed
from client_controls import compact_scroll
from client_workspace_code import CodePreview
from client_workspace_controls import tool_icon


IMAGE_TYPES = frozenset('.png .jpg .jpeg .bmp .gif .webp .ico .tif .tiff'.split())
SOURCE_TYPES = frozenset('.bat .cmd .ps1 .psm1 .psd1 .py .pyw .js .mjs .cjs .sh .vbs .vbe .wsf .wsh .reg .hta .rb .pl .php'.split())
PROGRAM_TYPES = frozenset('.exe .com .scr .pif .cpl .msi .msp .msix .appx .msixbundle .appxbundle .dll .sys .jar .lnk .url .scf .website .application .appref-ms .search-ms .library-ms'.split())
TEXT_PREVIEW_LIMIT = 256 * 1024
DOCUMENT_TYPES = frozenset('.pdf .doc .docx .xls .xlsx .ppt .pptx'.split())
MARKDOWN_TYPES = frozenset(('.md','.markdown'))
APP_ROOT = Path(__file__).resolve().parent
PDF_RENDERER = APP_ROOT/'scripts'/'render-pdf-preview.ps1'
DOCX_RENDERER = APP_ROOT/'client_docx_preview.py'
PREVIEW_NAME = re.compile(r'preview|thumbnail|预览|縮略圖|缩略图',re.IGNORECASE)
MARKDOWN_LINK = re.compile(r'\[([^\]\r\n]*)\]\(\s*(?:<([^>\r\n]+)>|([^\s)]+))\s*\)')
CODE_PATH = re.compile(r'\x60([^\x60\r\n]+)\x60')
PREVIEW_LINE = re.compile(r'^\s*(?:[-*]\s*)?(?:已(?:生成|制作|导出|渲染|输出)了?\s*)?'
                          r'\*{0,2}(?:预览图|缩略图|preview(?: image)?)\*{0,2}(?=\s|[:：])\s*[:：]?',
                          re.IGNORECASE)


def local_file_reference(value):
    if isinstance(value,QUrl):
        scheme = value.scheme()
        if not value.isValid() or value.host() or (scheme not in ('','file','sandbox') and not re.fullmatch('[a-zA-Z]',scheme)):
            return None
        if value.isLocalFile():
            value = value.toLocalFile()
        else:
            path = value.path(QUrl.ComponentFormattingOption.FullyDecoded)
            value = f'{scheme}:{path}' if len(scheme)==1 else path
    elif isinstance(value,str) and value.startswith(('file:','sandbox:')):
        return local_file_reference(QUrl(value))
    if not isinstance(value,str) or not value or len(value)>4096 or any(ord(char)<32 for char in value):
        return None
    if re.match(r'^/[A-Za-z]:[/\\]',value):
        value = value[1:]
    windows = PureWindowsPath(value)
    if (windows.drive.startswith('\\') or (windows.drive and not windows.is_absolute())
            or ':' in value[len(windows.drive):] or value.startswith('//')):
        return None
    return value


def project_file(value, root, *, follow_links=True):
    value = local_file_reference(value)
    if value is None:
        return None
    try:
        root = root.resolve()
        lexical = Path(os.path.abspath(root/value))
        if not lexical.is_relative_to(root):
            return None
        path = lexical.resolve()
        if not follow_links and path != lexical:
            return None
        if path.is_relative_to(root) and path.is_file():
            return path
    except (OSError, RuntimeError, ValueError):
        pass
    return None


def image_file(value, root, *, labeled=False):
    if not isinstance(value,str) or not value:
        return None
    reference = local_file_reference(QUrl(value) if '%' in value else value)
    if reference is None:
        return None
    windows = PureWindowsPath(reference)
    if windows.suffix.lower() not in IMAGE_TYPES or (not labeled and not PREVIEW_NAME.search(windows.stem)):
        return None
    path = project_file(reference,root)
    return path if path and path.suffix.lower() in IMAGE_TYPES else None


def open_artifact(path, *, folder):
    if folder:
        return QDesktopServices.openUrl(QUrl.fromLocalFile(str(path.parent)))
    suffix = path.suffix.lower()
    if suffix in PROGRAM_TYPES:
        return False
    if suffix in SOURCE_TYPES:
        editor = Path(os.environ.get('SystemRoot',r'C:\Windows'))/'System32/notepad.exe'
        started, _pid = QProcess.startDetached(str(editor),[str(path)])
        return started
    return QDesktopServices.openUrl(QUrl.fromLocalFile(str(path)))


def preview_candidates(turn):
    items = tuple(reversed(tuple(turn.items.values())))
    for item in items:
        if item.get('type') != 'agentMessage' or item.get('phase') == 'commentary':
            continue
        for line in (item.get('text') or '').splitlines():
            prefix = PREVIEW_LINE.match(line)
            for label, first, second in MARKDOWN_LINK.findall(line):
                yield first or second, bool(prefix or PREVIEW_NAME.search(label))
            for value in CODE_PATH.findall(line):
                yield value, bool(prefix)
            if len(line) < 260:
                yield (line[prefix.end():] if prefix else line).strip(' \t-*'), bool(prefix)
    for item in items:
        if item.get('type') == 'fileChange' and item.get('status') == 'completed':
            for change in item.get('changes',[]):
                kind = change.get('kind') or {}
                if kind.get('type') in ('add','update'):
                    yield kind.get('move_path') or kind.get('movePath') or change.get('path'),False


def read_image(path):
    reader = QImageReader(str(path))
    reader.setAutoTransform(True)
    size = reader.size()
    if size.isValid() and max(size.width(),size.height()) > 4096:
        reader.setScaledSize(size.scaled(QSize(4096,4096),Qt.AspectRatioMode.KeepAspectRatio))
    return reader.read()


def office_converter():
    candidates = [APP_ROOT/'runtime'/'libreoffice'/'program'/'soffice.com']
    for variable in ('ProgramW6432','ProgramFiles','ProgramFiles(x86)'):
        if root := os.environ.get(variable):
            candidates.append(Path(root)/'LibreOffice'/'program'/'soffice.com')
    for candidate in candidates:
        if candidate.is_file():
            return str(candidate)
    return which('soffice.com') or which('soffice')


def read_text_preview(path):
    try:
        with path.open('rb') as stream:
            data = stream.read(TEXT_PREVIEW_LIMIT+1)
    except OSError:
        return None
    encoding = 'utf-16' if data.startswith((b'\xff\xfe',b'\xfe\xff')) else 'utf-8-sig'
    truncated = len(data) > TEXT_PREVIEW_LIMIT
    # A prefix may end in the middle of a character.
    try:
        content = getincrementaldecoder(encoding)().decode(data[:TEXT_PREVIEW_LIMIT],final=not truncated)
    except UnicodeDecodeError:
        return None
    if any(ord(character) < 32 and character not in '\r\n\t\f' for character in content) or data.startswith(b'%PDF-'):
        return None
    return content + '\n\n…' if truncated else content


def latest_preview(turns, cwd):
    turn = next((turn for turn in reversed(turns) if turn.state == 'done'),None)
    if turn is None:
        return None,QImage()
    try:
        root = cwd.resolve()
    except (OSError, RuntimeError):
        return None,QImage()
    for value,labeled in preview_candidates(turn):
        if path := image_file(value,root,labeled=labeled):
            image = read_image(path)
            if not image.isNull():
                return path,image
    return None,QImage()


class MarkdownPreview(QTextBrowser):
    def __init__(self, path):
        super().__init__()
        self.path = path
        self.setOpenLinks(False)

    def loadResource(self, kind, url):
        if kind == QTextDocument.ResourceType.ImageResource:
            path = project_file(url,self.path.parent)
            if path is not None and path.suffix.lower() in IMAGE_TYPES:
                return read_image(path)
        return None


class PreviewPage(QFrame):
    edit_requested = Signal()

    def __init__(self):
        super().__init__()
        self.image = QImage()
        self.previous_image = QImage()
        self.image_transition = QVariantAnimation(self,startValue=0.,endValue=1.,duration=160)
        self.image_transition.setEasingCurve(QEasingCurve.Type.InOutSine)
        self.image_transition.valueChanged.connect(lambda _progress: self.update())
        self.image_transition.finished.connect(self.finish_image_transition)
        self.setAccessibleName('文件预览')
        self.setFocusPolicy(Qt.FocusPolicy.StrongFocus)
        self.layout_box = QVBoxLayout(self)
        self.layout_box.setContentsMargins(12,12,12,12)
        self.text = CodePreview()
        self.markdown = None
        self.document_path = None
        self.cache = None
        self.process = None
        self.text.setSizePolicy(QSizePolicy.Policy.Ignored,QSizePolicy.Policy.Ignored)
        self.text.setAccessibleName('文件内容预览')
        self.text.setHorizontalScrollBarPolicy(Qt.ScrollBarPolicy.ScrollBarAsNeeded)
        self.text.setVerticalScrollBarPolicy(Qt.ScrollBarPolicy.ScrollBarAsNeeded)
        self.layout_box.addWidget(self.text,1)
        self.text.hide()
        self.refresh_theme()

    def refresh_theme(self):
        self.text.refresh_theme()
        if self.markdown is not None:
            self.markdown.setStyleSheet(themed('QTextBrowser {background:$surface;color:$text;border:0;padding:6px;}'))
            self.markdown.document().setDefaultStyleSheet(themed('a {color:$link;}'))

    def open_file(self, path):
        suffix = path.suffix.lower()
        if suffix in PROGRAM_TYPES:
            return False
        if suffix in DOCUMENT_TYPES:
            self.open_document(path)
            return True
        if suffix in IMAGE_TYPES:
            image = read_image(path)
            if image.isNull():
                return False
            self.set_image(path,image)
        else:
            content = read_text_preview(path)
            if content is None:
                return False
            self.set_image(None,QImage())
            if suffix in MARKDOWN_TYPES:
                self.markdown = MarkdownPreview(path)
                self.markdown.setSizePolicy(QSizePolicy.Policy.Ignored,QSizePolicy.Policy.Ignored)
                self.markdown.setHorizontalScrollBarPolicy(Qt.ScrollBarPolicy.ScrollBarAlwaysOff)
                compact_scroll(self.markdown)
                self.markdown.document().setMarkdown(content, QTextDocument.MarkdownFeature.MarkdownDialectGitHub |
                                                     QTextDocument.MarkdownFeature.MarkdownNoHTML)
                self.layout_box.insertWidget(0,self.markdown,1)
                self.refresh_theme()
            else:
                self.text.highlight.suffix = suffix
                self.text.setPlainText(content)
                self.text.highlight.rehighlight()
                self.text.show()
        return True

    def open_document(self, path):
        self.document_path = path
        self.page_index = 0
        self.page_count = 0
        self.layout_box.addStretch()
        controls = QHBoxLayout()
        self.previous = QPushButton('‹')
        self.previous.setAccessibleName('上一页')
        self.next = QPushButton('›')
        self.next.setAccessibleName('下一页')
        self.page_label = QLabel()
        self.page_label.setAlignment(Qt.AlignmentFlag.AlignCenter)
        self.page_label.setWordWrap(True)
        controls.addWidget(self.previous)
        controls.addWidget(self.page_label,1)
        controls.addWidget(self.next)
        self.layout_box.addLayout(controls)
        self.open_original = QPushButton('打开原文件')
        self.open_original.clicked.connect(lambda: open_artifact(path,folder=False))
        self.layout_box.addWidget(self.open_original,alignment=Qt.AlignmentFlag.AlignHCenter)
        self.open_original.hide()
        self.previous.clicked.connect(lambda: self.render_page(self.page_index-1))
        self.next.clicked.connect(lambda: self.render_page(self.page_index+1))
        self.previous.setEnabled(False)
        self.next.setEnabled(False)
        suffix = path.suffix.lower()
        is_pdf = suffix == '.pdf'
        is_docx = suffix == '.docx'
        converter = None if is_pdf or is_docx else office_converter()
        if not (is_pdf or is_docx) and converter is None:
            self.show_document_error('安装 LibreOffice 后可在此预览')
            return
        try:
            self.cache = TemporaryDirectory(prefix='ronova-preview-',ignore_cleanup_errors=True)
            directory = Path(self.cache.name)
            snapshot = directory/('snapshot' + suffix)
            copyfile(path,snapshot)
            self.preview_pdf = directory/'snapshot.pdf'
            if converter is not None:
                profile = directory/'profile'
                (profile/'user').mkdir(parents=True)
                (profile/'user'/'registrymodifications.xcu').write_text(
                    '<?xml version="1.0" encoding="UTF-8"?>'
                    '<oor:items xmlns:oor="http://openoffice.org/2001/registry">'
                    '<item oor:path="/org.openoffice.Office.Common/Security/Scripting">'
                    '<prop oor:name="MacroSecurityLevel" oor:op="fuse"><value>3</value></prop>'
                    '</item></oor:items>',encoding='utf-8')
        except OSError:
            self.show_document_error('无法读取文件以生成预览')
            return
        self.process = QProcess(self)
        self.process.finished.connect(self.document_finished)
        self.process.errorOccurred.connect(self.document_error)
        self.timeout = QTimer(self,singleShot=True,interval=45000)
        self.timeout.timeout.connect(self.process.kill)
        self.converting = not is_pdf
        if self.converting:
            self.page_label.setText('正在生成预览…')
            self.timeout.start()
            if is_docx:
                self.process.start(sys.executable,[str(DOCX_RENDERER),str(snapshot),str(self.preview_pdf)])
            else:
                self.process.start(converter,[f'-env:UserInstallation={profile.as_uri()}',
                                              '--headless','--norestore','--convert-to','pdf',
                                              '--outdir',str(directory),str(snapshot)])
        else:
            self.render_page(0)

    def render_page(self, index):
        self.page_index = index
        self.page_label.setText('正在生成预览…')
        self.previous.setEnabled(False)
        self.next.setEnabled(False)
        self.timeout.start()
        self.process.start('powershell.exe',['-NoProfile','-NonInteractive','-WindowStyle','Hidden',
                                             '-File',str(PDF_RENDERER),str(self.preview_pdf),
                                             self.cache.name,str(index)])

    def document_error(self, error):
        if error == QProcess.ProcessError.FailedToStart:
            self.document_finished(-1)

    def document_finished(self, code):
        self.timeout.stop()
        output = bytes(self.process.readAllStandardOutput()).strip().splitlines()
        if self.converting:
            self.converting = False
            if code == 0 and self.preview_pdf.is_file():
                self.render_page(0)
            else:
                self.show_document_error('无法转换此文档')
            return
        if code == 0 and output and output[-1].isdigit():
            image = read_image(Path(self.cache.name)/'page.png')
            if not image.isNull():
                self.page_count = int(output[-1])
                self.set_image(None,image)
                self.page_label.setText(f'{self.page_index+1} / {self.page_count}')
                self.previous.setEnabled(self.page_index > 0)
                self.next.setEnabled(self.page_index+1 < self.page_count)
                return
        self.show_document_error('无法显示此页')

    def show_document_error(self, message):
        self.page_label.setText(message)
        self.open_original.show()

    def release(self):
        self.image_transition.stop()
        self.text.highlight.setDocument(None)
        if hasattr(self,'timeout'):
            self.timeout.stop()
        if self.cache is not None:
            self.cache.cleanup()
        self.deleteLater()

    def set_image(self, path, image):
        self.text.hide()
        self.text.clear()
        replace_visible_image = (self.isVisible() and not self.image.isNull() and not image.isNull()
                                 and image != self.image)
        self.image_transition.stop()
        self.previous_image = self.image if replace_visible_image else QImage()
        self.image = image
        self.setToolTip(f'{path.name}\n双击标记预览图' if path is not None else '')
        if replace_visible_image:
            start_motion(self.image_transition)
        self.update()

    def finish_image_transition(self):
        self.previous_image = QImage()
        self.update()

    def mouseDoubleClickEvent(self, event):
        if event.button() == Qt.MouseButton.LeftButton and self.document_path is None and not self.image.isNull():
            self.edit_requested.emit()
            event.accept()
            return
        super().mouseDoubleClickEvent(event)

    def keyPressEvent(self, event):
        if (event.key() in (Qt.Key.Key_Return,Qt.Key.Key_Enter,Qt.Key.Key_Space)
                and self.document_path is None and not self.image.isNull()):
            self.edit_requested.emit()
            event.accept()
            return
        super().keyPressEvent(event)

    def paintEvent(self, event):
        super().paintEvent(event)
        area = self.rect().adjusted(7,7,-7,-7)
        if self.document_path is not None:
            area.setBottom(area.bottom()-self.page_label.height()-8)
        if self.image.isNull() or area.isEmpty():
            return
        painter = QPainter(self)
        painter.setRenderHint(QPainter.RenderHint.SmoothPixmapTransform)
        if not self.previous_image.isNull():
            progress = self.image_transition.currentValue()
            painter.setOpacity(1.-progress)
            self.draw_image(painter,area,self.previous_image)
            painter.setOpacity(progress)
        self.draw_image(painter,area,self.image)

    @staticmethod
    def draw_image(painter, area, image):
        size = image.size().scaled(area.size(),Qt.AspectRatioMode.KeepAspectRatio)
        target = QRect(area.topLeft(),size)
        target.moveCenter(area.center())
        painter.drawImage(target,image)


class PreviewCloseButton(QToolButton):
    def paintEvent(self, event):
        if self.property('revealed') or self.hasFocus() or self.underMouse():
            super().paintEvent(event)


class WorkspacePreview(QTabWidget):
    edit_requested = Signal()
    content_changed = Signal()

    def __init__(self):
        super().__init__()
        self.chat = None
        self.auto_turn = None
        self.auto_page = None
        self.setObjectName('workPreview')
        self.setTabsClosable(False)
        self.tabBar().setMouseTracking(True)
        self.tabBar().installEventFilter(self)
        self.currentChanged.connect(self.update_tab_actions)
        self.setElideMode(Qt.TextElideMode.ElideMiddle)
        self.setUsesScrollButtons(True)
        self.setSizePolicy(QSizePolicy.Policy.Ignored,QSizePolicy.Policy.Ignored)
        self.tabCloseRequested.connect(self.close_tab)
        toolbar = QWidget()
        tools = QHBoxLayout(toolbar)
        tools.setContentsMargins(4,0,4,0)
        tools.setSpacing(2)
        self.open_button = QToolButton()
        self.folder_button = QToolButton()
        self.open_button.setAccessibleName('在系统应用中打开预览文件')
        self.folder_button.setAccessibleName('打开预览文件所在文件夹')
        self.open_button.setToolTip('在系统应用中打开')
        self.folder_button.setToolTip('打开所在文件夹')
        self.open_button.clicked.connect(lambda: self.open_current(False))
        self.folder_button.clicked.connect(lambda: self.open_current(True))
        for button in (self.open_button,self.folder_button):
            button.setFixedSize(26,28)
            tools.addWidget(button)
        self.setCornerWidget(toolbar)

        self.refresh_theme()

    @property
    def image(self):
        page = self.currentWidget()
        return page.image if page is not None and page.document_path is None else QImage()

    def refresh_theme(self):
        self.setStyleSheet(themed('''
            QTabWidget#workPreview::pane { background:$surface; border:0; border-left:1px solid $border; }
            QTabBar::tab { background:$surface; color:$muted; padding:8px 10px;max-width:190px; }
            QTabBar::tab:selected { background:$elevated; color:$text; border-top-left-radius:7px;
                                    border-top-right-radius:7px; }
            QTabBar::close-button { subcontrol-position:right; }
        '''))
        self.open_button.setIcon(tool_icon('<path d="M13 4h7v7m0-7L10 14M9 5H5v15h15v-4"/>',COLORS['muted']))
        self.folder_button.setIcon(tool_icon('<path d="M3 7V5h7l2 2h9v13H3z"/>',COLORS['muted']))
        for index in range(self.count()):
            self.widget(index).refresh_theme()

    def open_current(self, folder):
        page = self.currentWidget()
        if page is not None and page.path is not None:
            open_artifact(page.path,folder=folder)

    def eventFilter(self, watched, event):
        if watched is self.tabBar() and event.type() in (QEvent.Type.MouseMove,QEvent.Type.Leave):
            self.update_tab_actions(-1 if event.type() == QEvent.Type.Leave else self.tabBar().tabAt(event.position().toPoint()))
        return super().eventFilter(watched,event)

    def update_tab_actions(self, hovered=-1):
        for button in (self.open_button,self.folder_button):
            button.setEnabled(self.currentWidget() is not None)
        for index in range(self.count()):
            button = self.tabBar().tabButton(index,QTabBar.ButtonPosition.RightSide)
            if button is not None:
                button.setProperty('revealed',index == hovered or index == self.currentIndex())
                button.update()

    def has_content(self):
        return self.count() > 0

    def close_tab(self, index):
        page = self.widget(index)
        if page is None:
            return
        if page is self.auto_page:
            self.auto_page = None
        close = self.tabBar().tabButton(index,QTabBar.ButtonPosition.RightSide)
        if close is not None:
            close.clicked.disconnect()
            self.tabBar().setTabButton(index,QTabBar.ButtonPosition.RightSide,None)
            close.deleteLater()
        self.removeTab(index)
        # Let the renderer finish with the snapshot before releasing its directory.
        if page.process is not None and page.process.state() != QProcess.ProcessState.NotRunning:
            page.process.finished.disconnect(page.document_finished)
            page.process.finished.connect(page.release)
        else:
            page.release()
        self.content_changed.emit()

    def set_chat(self, chat, cwd):
        if chat is not self.chat:
            self.chat = chat
            self.auto_turn = None
            while self.count():
                self.close_tab(self.count()-1)
        turns = chat.turns if chat is not None else ()
        turn = next((turn for turn in reversed(turns) if turn.state == 'done'),None)
        if turn is self.auto_turn:
            return
        self.auto_turn = turn
        path,image = latest_preview(turns,cwd)
        previous = self.auto_page
        if previous is not None and path is not None and self.find_path(path) in (previous,None):
            previous.path = path
            previous.set_image(path,image)
            index = self.indexOf(previous)
            self.setTabText(index,path.name.replace('&','&&'))
            self.setTabToolTip(index,str(path))
            return
        if previous is not None:
            self.close_tab(self.indexOf(previous))
        if path is not None and self.find_path(path) is None:
            self.auto_page = PreviewPage()
            self.auto_page.set_image(path,image)
            self.add_page(path,self.auto_page,select=not self.count())

    def find_path(self, path):
        return next((self.widget(i) for i in range(self.count()) if self.widget(i).path == path),None)

    def add_page(self, path, page, *, select=True):
        page.path = path
        page.edit_requested.connect(self.edit_requested)
        index = self.addTab(page,path.name.replace('&','&&'))
        self.setTabToolTip(index,str(path))
        close = PreviewCloseButton()
        close.setText('×')
        close.setAccessibleName('关闭预览 ' + path.name)
        close.setToolTip('关闭预览')
        close.setFixedSize(20,20)
        close.clicked.connect(lambda: self.close_tab(self.indexOf(page)))
        self.tabBar().setTabButton(index,QTabBar.ButtonPosition.RightSide,close)
        self.update_tab_actions()
        if select:
            self.setCurrentIndex(index)
        self.content_changed.emit()

    def open_link(self, url, cwd):
        path = project_file(url,cwd)
        return path is not None and path.suffix.lower() in IMAGE_TYPES and self.open_file(path)

    def open_file(self, path):
        if existing := self.find_path(path):
            if existing is self.auto_page:
                self.auto_page = None
            self.setCurrentWidget(existing)
            if not existing.text.isHidden():
                content = read_text_preview(path)
                if content is not None and existing.text.toPlainText() != content:
                    existing.text.setPlainText(content)
            return True
        page = PreviewPage()
        if not page.open_file(path):
            page.deleteLater()
            return False
        self.add_page(path,page)
        return True
