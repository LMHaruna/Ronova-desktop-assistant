"""Small controls for the workspace sidebar and Codex composer."""
from client_motion import start_motion
from math import isfinite
from pathlib import Path
import re
from string import Template

from PySide6.QtCore import (QByteArray, QDateTime, QEasingCurve, QEvent, QModelIndex, QPersistentModelIndex,
                            QPoint, QPointF, QRect, QRectF, QSignalBlocker, QSize, Qt, QTimer, QUrl, Signal, QVariantAnimation)
from PySide6.QtGui import (QBrush, QColor, QDesktopServices, QGuiApplication, QIcon, QLinearGradient, QPainter,
                           QPainterPath, QPen, QPixmap, QTransform)
from PySide6.QtSvg import QSvgRenderer
from PySide6.QtWidgets import (QApplication, QBoxLayout, QFrame, QHBoxLayout, QLabel, QListWidget, QListWidgetItem, QMenu, QProgressBar, QPushButton, QSizePolicy, QSlider, QStyle,
                               QStyleOptionViewItem, QStyleOptionToolButton, QToolButton, QTreeWidget, QVBoxLayout, QWidget,
                               QWidgetAction)
from client_fonts import emphasis_font, typography
from client_panels import ModelFoldout
from client_controls import PopupMenu, compact_scroll
from client_theme import COLORS, LIGHT_COLORS, themed


def sidebar_colors():
    return {**COLORS, 'background': COLORS['sidebar'], 'surface': COLORS['card']}


def tool_icon(glyph, color=None):
    color = color or COLORS['gray']
    icon = QIcon()
    for mode, stroke in ((QIcon.Mode.Normal, color), (QIcon.Mode.Disabled, COLORS['disabled'])):
        svg = (f'<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 24 24">'
               f'<g fill="none" stroke="{stroke}" stroke-width="1.7" stroke-linecap="round" '
               f'stroke-linejoin="round">{glyph}</g></svg>')
        pixmap = QPixmap(72, 72)
        pixmap.setDevicePixelRatio(3)
        pixmap.fill(Qt.GlobalColor.transparent)
        painter = QPainter(pixmap)
        QSvgRenderer(QByteArray(svg.encode())).render(painter, QRectF(0, 0, 24, 24))
        painter.end()
        icon.addPixmap(pixmap, mode)
    return icon


def tinted_svg_icon(path, replacements):
    try:
        svg = Path(path).read_text(encoding='utf-8')
    except OSError:
        return QIcon(str(path))
    for old, new in replacements.items():
        svg = svg.replace(old, new)
    pixmap = QPixmap(72, 72)
    pixmap.setDevicePixelRatio(3)
    pixmap.fill(Qt.GlobalColor.transparent)
    painter = QPainter(pixmap)
    QSvgRenderer(QByteArray(svg.encode())).render(painter, QRectF(0, 0, 24, 24))
    painter.end()
    return QIcon(pixmap)


class LibrarySection(QFrame):
    def __init__(self, title, glyph, *, select=None):
        super().__init__()
        self.setObjectName('workLibrary')
        self.entries = None
        self.glyph = glyph
        self.icon = tool_icon(glyph,sidebar_colors()['muted'])
        layout = QVBoxLayout(self)
        layout.setContentsMargins(3,3,3,3)
        layout.setSpacing(0)
        self.header = QPushButton(self.icon, title)
        self.header.setObjectName('workLibraryHeader')
        self.header.setIconSize(QSize(16,16))
        self.header.setFont(emphasis_font())
        self.header.setCheckable(True)
        self.header.setCursor(Qt.CursorShape.PointingHandCursor)
        self.header.setMinimumHeight(34)

        body = QWidget()
        body.setProperty('transparentFoldoutSnapshot', True)
        contents = QVBoxLayout(body)
        contents.setContentsMargins(3,0,3,2)
        self.items = QListWidget()
        self.items.setObjectName('workLibraryItems')
        self.items.setAccessibleName(title)
        if select is None:
            self.items.setSelectionMode(QListWidget.SelectionMode.NoSelection)
        else:
            self.items.itemClicked.connect(lambda item: select(item.text()))
            self.items.itemActivated.connect(lambda item: select(item.text()))
            self.items.viewport().setCursor(Qt.CursorShape.PointingHandCursor)
        self.items.setUniformItemSizes(True)
        self.items.setHorizontalScrollBarPolicy(Qt.ScrollBarPolicy.ScrollBarAlwaysOff)
        self.items.setIconSize(QSize(18,18))
        contents.addWidget(self.items)
        self.empty = QLabel('本机未发现可列出的项目')
        self.empty.setObjectName('workHint')
        self.empty.setContentsMargins(6,5,6,5)
        contents.addWidget(self.empty)
        self.items.hide()
        typography().changed.connect(self.fit_items)

        foldout = ModelFoldout(body,None)
        self.header.toggled.connect(foldout.animate)
        self.header.toggled.connect(self.setVisible)
        layout.addWidget(foldout)
        self.hide()

    def refresh_sidebar_theme(self):
        color = sidebar_colors()['muted']
        self.icon = tool_icon(self.glyph, color)
        self.header.setIcon(self.icon)
        for index in range(self.items.count()):
            self.items.item(index).setIcon(self.icon)

    def set_entries(self, entries):
        if entries == self.entries:
            return
        self.entries = entries
        scroll = self.items.verticalScrollBar()
        position = scroll.value()
        self.items.clear()
        for entry in entries:
            item = QListWidgetItem(self.icon,entry.name,self.items)
            item.setToolTip(f'{entry.name}\n{entry.source}')
        self.fit_items()
        self.items.setVisible(bool(entries))
        self.empty.setVisible(not entries)
        self.items.doItemsLayout()
        scroll.setValue(position)

    def fit_items(self):
        count = min(4, self.items.count())
        height = sum(max(25, self.items.sizeHintForRow(row)) for row in range(count))
        self.items.setFixedHeight(height + 2 * self.items.frameWidth())


class CodexQuota(QWidget):
    def __init__(self, codex):
        super().__init__()
        self.setObjectName('workQuota')
        self.codex = codex
        self.account = None
        self.snapshot = {}
        self.pending = None
        self.updates_during_read = {}
        self.error = ''
        self.rows = {}
        self.row_labels = {}
        self.column = QVBoxLayout(self)
        self.title = QLabel('Codex 剩余额度')
        self.title.setObjectName('workQuotaTitle')
        self.column.addWidget(self.title)
        self.windows = QBoxLayout(QBoxLayout.Direction.TopToBottom)
        self.column.addLayout(self.windows)
        for minutes,name in ((300,'5 小时'),(10080,'一周')):
            row = QHBoxLayout()
            row.setSpacing(6)
            label = QLabel(name)
            label.setObjectName('workQuotaTitle')
            label.setFixedWidth(35)
            bar = QProgressBar()
            bar.setObjectName('workQuotaBar')
            bar.setAccessibleName(name + '额度剩余')
            bar.setRange(0,1000)
            bar.setTextVisible(False)
            bar.setFixedHeight(6)
            value = QLabel()
            value.setObjectName('workQuotaValue')
            value.setFixedWidth(42)
            value.setAlignment(Qt.AlignmentFlag.AlignRight | Qt.AlignmentFlag.AlignVCenter)
            row.addWidget(label)
            row.addWidget(bar,1)
            row.addWidget(value)
            self.windows.addLayout(row,1)
            self.rows[minutes] = (bar,value)
            self.row_labels[minutes] = (row,label)
            for widget in (label,bar,value):
                widget.installEventFilter(self)
        self.reset_popup = QWidget(self, Qt.WindowType.ToolTip | Qt.WindowType.FramelessWindowHint |
                                   Qt.WindowType.WindowTransparentForInput)
        self.reset_popup.setAttribute(Qt.WidgetAttribute.WA_TranslucentBackground)
        self.reset_popup.setAttribute(Qt.WidgetAttribute.WA_ShowWithoutActivating)
        shell = QVBoxLayout(self.reset_popup)
        shell.setContentsMargins(0,0,0,0)
        card = QFrame()
        card.setObjectName('workQuotaReset')
        card.setAttribute(Qt.WidgetAttribute.WA_StyledBackground)
        shell.addWidget(card)
        popup_layout = QVBoxLayout(card)
        popup_layout.setContentsMargins(12,8,12,8)
        popup_layout.setSpacing(3)
        self.reset_heading = QLabel()
        self.reset_heading.setFont(emphasis_font())
        self.reset_time = QLabel()
        for label in (self.reset_heading,self.reset_time):
            label.setTextFormat(Qt.TextFormat.PlainText)
            popup_layout.addWidget(label)
        self.set_compact(False)
        self.poll = QTimer(self,interval=60000)
        self.poll.timeout.connect(self.refresh)
        codex.account_changed.connect(self.account_changed)
        codex.event.connect(self.receive)
        self.account_changed()

    def showEvent(self, event):
        super().showEvent(event)
        self.poll.start()
        self.refresh()

    def hideEvent(self, event):
        self.poll.stop()
        self.reset_popup.hide()
        super().hideEvent(event)

    def set_compact(self, compact):
        self.compact = compact
        self.arrange_windows()

    def resizeEvent(self, event):
        super().resizeEvent(event)
        if hasattr(self, 'compact'):
            self.arrange_windows()

    def arrange_windows(self):
        compact = self.compact
        horizontal = compact and self.width() >= 260
        self.windows.setDirection(QBoxLayout.Direction.LeftToRight if horizontal else QBoxLayout.Direction.TopToBottom)
        self.windows.setSpacing(12 if horizontal else 2 if compact else 3)
        self.column.setSpacing(0 if compact else 3)
        margins = (2,0,2,0) if compact else (2,6,2,3)
        self.column.setContentsMargins(*margins)
        for minutes,(row,label) in self.row_labels.items():
            bar,value = self.rows[minutes]
            if compact:
                for text_widget in (label,value):
                    text_widget.setMinimumWidth(0)
                    text_widget.setMaximumWidth(16777215)
                    text_widget.setSizePolicy(QSizePolicy.Policy.Fixed,QSizePolicy.Policy.Preferred)
            else:
                label.setFixedWidth(35)
                value.setFixedWidth(42)
            bar.setMaximumWidth(90 if horizontal else 16777215)
            bar.setFixedHeight(4 if compact else 6)
            bar.setSizePolicy(QSizePolicy.Policy.Ignored if compact else QSizePolicy.Policy.Expanding,QSizePolicy.Policy.Fixed)
            row.setSpacing(4 if compact else 6)

    def eventFilter(self, watched, event):
        if event.type() == QEvent.Type.ToolTip and watched.toolTip():
            heading, _, time = watched.toolTip().partition('\n')
            self.reset_heading.setText(heading)
            self.reset_time.setText(time)
            self.reset_time.setVisible(bool(time))
            self.reset_popup.setStyleSheet(themed('''
                QFrame#workQuotaReset { background:$elevated; border:1px solid $border; border-radius:12px; }
                QLabel { background:transparent; color:$text; }
            '''))
            self.reset_popup.adjustSize()
            global_top = watched.mapToGlobal(QPoint())
            screen = QGuiApplication.screenAt(global_top) or self.screen()
            area = screen.availableGeometry()
            x = max(area.left(), min(global_top.x(), area.right() - self.reset_popup.width() + 1))
            y = global_top.y() - self.reset_popup.height() - 6
            if y < area.top():
                y = global_top.y() + watched.height() + 6
            self.reset_popup.move(x,y)
            self.reset_popup.show()
            return True
        if event.type() in (QEvent.Type.Leave, QEvent.Type.Hide):
            self.reset_popup.hide()
        return super().eventFilter(watched,event)

    def account_changed(self):
        account = self.codex.account if self.codex.signed_in else None
        if account != self.account:
            self.account = account
            self.snapshot = {}
            self.pending = None
            self.error = ''
            if self.isVisible():
                self.refresh()
        self.render()

    @staticmethod
    def bucket(payload):
        buckets = payload.get('rateLimitsByLimitId') or {}
        snapshot = buckets.get('codex') or payload.get('rateLimits') or {}
        return snapshot if snapshot.get('limitId') in (None,'codex') else {}

    @staticmethod
    def merge(snapshot, update):
        result = {}
        for slot in ('primary','secondary'):
            previous = snapshot.get(slot) or {}
            latest = update.get(slot) or {}
            result[slot] = {**previous, **{key:value for key,value in latest.items() if value is not None}}
        return result

    def refresh(self):
        if not self.account or not self.codex.connected or self.pending is not None:
            return
        token = self.pending = object()
        self.updates_during_read = {}
        self.codex.call('account/rateLimits/read',{},lambda result,error: self.received(token,result,error),
                        disconnect_on_timeout=False)

    def received(self, token, result, error):
        if token is not self.pending:
            return
        self.pending = None
        self.error = error if not self.updates_during_read else ''
        if not error:
            self.snapshot = self.merge(self.bucket(result),self.updates_during_read)
        self.render()

    def receive(self, method, params):
        if method != 'account/rateLimits/updated' or not self.account:
            return
        update = self.bucket(params)
        if not any(update.get(slot) for slot in ('primary','secondary')):
            return
        self.snapshot = self.merge(self.snapshot,update)
        if self.pending is not None:
            self.updates_during_read = self.merge(self.updates_during_read,update)
        self.error = ''
        self.render()

    def render(self):
        by_duration = {}
        for window in self.snapshot.values():
            used = window.get('usedPercent')
            if isinstance(used,(int,float)) and isfinite(used):
                by_duration[window.get('windowDurationMins')] = (max(0,min(100,100-used)), window.get('resetsAt'))
        status = 'ChatGPT 登录后显示额度' if not self.account else self.error or '暂未收到额度刷新时间'
        for minutes,(bar,value) in self.rows.items():
            remaining, resets_at = by_duration.get(minutes, (None, None))
            if remaining is None:
                bar.reset()
                value.setText('—')
            else:
                bar.setValue(round(remaining*10))
                value.setText(f'{round(remaining,1):g}%')
            tooltip = status
            if type(resets_at) is int and 0 < resets_at <= 253402300799:
                reset = QDateTime.fromSecsSinceEpoch(resets_at).toLocalTime()
                tooltip = reset.toString('额度刷新时间\nM月d日 HH:mm（本机时间）')
            bar.setToolTip(tooltip)
            value.setToolTip(tooltip)
            self.row_labels[minutes][1].setToolTip(tooltip)
        self.title.setText('Codex 剩余额度 · 更新失败' if self.error else 'Codex 剩余额度')
        self.setToolTip(status)


class PicturePreview(QPushButton):
    double_clicked = Signal()

    def __init__(self):
        super().__init__()
        self.picture = QPixmap()
        self.setCursor(Qt.CursorShape.PointingHandCursor)

    def set_image(self, image):
        self.picture = QPixmap.fromImage(image)
        if not image.isNull():
            size = image.size().scaled(QSize(114, 66), Qt.AspectRatioMode.KeepAspectRatio)
            self.setFixedSize(size.expandedTo(QSize(22, 22)))
        self.update()

    def mouseDoubleClickEvent(self, event):
        if event.button() == Qt.MouseButton.LeftButton:
            event.accept()
            self.double_clicked.emit()
        else:
            super().mouseDoubleClickEvent(event)

    def paintEvent(self, event):
        if self.picture.isNull():
            return
        painter = QPainter(self)
        painter.setRenderHint(QPainter.RenderHint.Antialiasing)
        painter.setRenderHint(QPainter.RenderHint.SmoothPixmapTransform)
        source = self.picture.deviceIndependentSize()
        scale = min(self.width() / source.width(), self.height() / source.height())
        target = QRectF(0, 0, source.width() * scale, source.height() * scale)
        target.moveCenter(QRectF(self.rect()).center())
        brush = QBrush(self.picture)
        brush.setTransform(QTransform().translate(target.x(), target.y()).scale(scale, scale))
        painter.setBrush(brush)
        painter.setPen(QPen(QColor(COLORS['gray']), 1) if self.hasFocus() else Qt.PenStyle.NoPen)
        painter.drawRoundedRect(target, 6, 6)


class ProjectSidebar(QFrame):
    folders_dropped = Signal(list)

    def __init__(self):
        super().__init__()
        self.setObjectName('workSidebar')
        self._ronova_fixed_theme = True
        self.refresh_sidebar_theme()
        self.setAcceptDrops(True)

    def refresh_sidebar_theme(self):
        self.setStyleSheet(Template('''
            QFrame#workSidebar { background:$background; border:0; border-radius:0; }
            QFrame#workSidebar[folderDropActive="true"] { background:$selection; border-color:$gray; }
            QFrame#workLibrary { background:$surface; border:1px solid $border; border-radius:12px; }
            QPushButton#workLibraryHeader { color:$text; background:transparent; border:0;
                border-radius:10px; text-align:center; padding:5px 6px; }
            QPushButton#workLibraryHeader:hover, QPushButton#workLibraryHeader:checked { background:$selection; }
            QListWidget#workLibraryItems { background:transparent; color:$text; border:0; outline:0; font-size:13px; }
            QListWidget#workLibraryItems::item { color:$text; min-height:25px; padding-left:5px; }
            QListWidget#workLibraryItems::item:hover, QListWidget#workLibraryItems::item:selected { background:$selection; }
            QTreeWidget { background:transparent; color:$text; border:0; outline:0; }
            QTreeWidget::item { color:$text; min-height:30px; padding:2px 5px; }
            QTreeWidget::item:selected { background:transparent; color:$text; }
            QLabel#workSection, QLabel#workHint, QLabel#workQuotaTitle { color:$muted; }
            QLabel#workQuotaValue { color:$text; }
            QPushButton#workNewChat { background:transparent; color:$text; text-align:left; }
            QPushButton#workNewChat:hover { background:$selection; }
            QPushButton#workAddProject { color:$muted; background:transparent; }
            QPushButton#workAddProject:hover { background:$selection; }
            QWidget#workQuota { border-top:1px solid $border; }
            QProgressBar#workQuotaBar { background:$border; border:0; border-radius:3px; }
            QProgressBar#workQuotaBar::chunk { background:$primary; border-radius:3px; }
        ''').substitute(sidebar_colors()))

    @staticmethod
    def folders(mime):
        paths = []
        for url in mime.urls():
            if not url.isLocalFile():
                continue
            path = Path(url.toLocalFile())
            try:
                if path.is_absolute() and path.is_dir():
                    paths.append(path)
            except OSError:
                continue
        return list(dict.fromkeys(paths))

    @staticmethod
    def accept_folder_drop(event):
        for action in (Qt.DropAction.LinkAction,Qt.DropAction.CopyAction):
            if event.possibleActions() & action:
                event.setDropAction(action)
                event.accept()
                return True
        event.ignore()
        return False

    def highlight_drop(self, active):
        if bool(self.property('folderDropActive')) != active:
            self.setProperty('folderDropActive',active)
            self.style().unpolish(self)
            self.style().polish(self)
            self.update()

    def dragEnterEvent(self, event):
        if self.folders(event.mimeData()):
            self.highlight_drop(self.accept_folder_drop(event))
        else:
            event.ignore()

    def dragMoveEvent(self, event):
        self.accept_folder_drop(event)

    def dragLeaveEvent(self, event):
        self.highlight_drop(False)
        event.accept()

    def dropEvent(self, event):
        self.highlight_drop(False)
        folders = self.folders(event.mimeData())
        if folders and self.accept_folder_drop(event):
            self.folders_dropped.emit(folders)
        else:
            event.ignore()


class DeleteGlass(QWidget):
    INSET = 1

    def __init__(self, sidebar, *, corner_radius=20):
        super().__init__(sidebar)
        self.corner_radius = corner_radius
        self.setAttribute(Qt.WidgetAttribute.WA_TransparentForMouseEvents)
        self.progress = 0.
        self.frost = QPixmap()
        self.hide()

    def reveal(self, progress):
        self.progress = progress
        if progress <= 0.:
            self.hide()
            return
        self.prepare()
        if self.isHidden():
            self.show()
            self.raise_()
        self.update()

    def prepare(self, *, refresh=False):
        bounds = self.glass_bounds()
        if not refresh and not self.frost.isNull() and self.geometry() == bounds:
            return
        self.hide()
        self.setGeometry(bounds)
        source = self.parentWidget().grab(bounds)
        size = source.size()
        soft = source.scaled(max(1,size.width()//7),max(1,size.height()//7),
                             Qt.AspectRatioMode.IgnoreAspectRatio,Qt.TransformationMode.SmoothTransformation)
        backdrop = soft.scaled(size,Qt.AspectRatioMode.IgnoreAspectRatio,Qt.TransformationMode.SmoothTransformation)
        backdrop.setDevicePixelRatio(source.devicePixelRatio())
        edge = self.width()

        self.frost = QPixmap(size)
        self.frost.setDevicePixelRatio(source.devicePixelRatio())
        self.frost.fill(Qt.GlobalColor.transparent)
        with QPainter(self.frost) as painter:
            painter.setRenderHint(QPainter.RenderHint.Antialiasing)
            painter.setClipPath(self.glass_shape())
            painter.drawPixmap(0,0,backdrop)
            painter.fillRect(self.rect(),QColor(255,255,255,66 if COLORS['surface'] == LIGHT_COLORS['surface'] else 55))
            painter.setClipping(False)
            fade = QLinearGradient(0,0,max(1.,edge),0)
            fade.setColorAt(0,QColor(255,255,255,77))
            fade.setColorAt(1,QColor(255,255,255,242))
            painter.setCompositionMode(QPainter.CompositionMode.CompositionMode_DestinationIn)
            painter.fillRect(self.rect(),fade)

    def paintEvent(self, event):
        if self.frost.isNull():
            return
        interior = QRectF(self.parentWidget().rect()).adjusted(1.5,1.5,-1.5,-1.5)
        interior.translate(-self.x(),-self.y())
        clip = QPainterPath()
        radius = self.corner_radius-1.5
        clip.addRoundedRect(interior,radius,radius)
        with QPainter(self) as painter:
            painter.setRenderHint(QPainter.RenderHint.Antialiasing)
            painter.setRenderHint(QPainter.RenderHint.SmoothPixmapTransform)
            painter.setClipPath(clip)
            painter.setOpacity(self.progress)
            painter.drawPixmap(QPointF(0,0),self.frost)


class SidebarDeleteGlass(DeleteGlass):
    CENTER = .45
    WIDTH = 40

    def glass_bounds(self):
        interior = self.parentWidget().rect().adjusted(self.INSET,self.INSET,-self.INSET,-self.INSET)
        interior.setWidth(min(self.WIDTH,interior.width()))
        return interior

    def glass_shape(self):
        width,height = self.width(),self.height()
        center = height*self.CENTER
        edge = width-.5
        # The curve widens near the trash icon and tapers into the sidebar edge.
        shape = QPainterPath(QPointF(0,0))
        shape.lineTo(2,0)
        shape.cubicTo(3,center*.44,7,center*.68,edge*.55,center*.82)
        shape.cubicTo(edge*.80,center*.90,edge,center*.94,edge,center)
        shape.cubicTo(edge,center*1.06,edge*.80,center*1.10,edge*.55,center*1.20)
        shape.cubicTo(8,center*1.39,3,height*.82,2,height)
        shape.lineTo(0,height)
        shape.closeSubpath()
        return shape


class DockDeleteGlass(DeleteGlass):
    SIZE = 36

    def glass_bounds(self):
        side = max(1,min(self.SIZE,self.parentWidget().height()-2*self.INSET))
        return QRect(self.INSET,max(self.INSET,(self.parentWidget().height()-side)//2),side,side)

    def glass_shape(self):
        shape = QPainterPath()
        shape.addRoundedRect(QRectF(self.rect()).adjusted(.5,.5,-.5,-.5),8,8)
        return shape


class WorkspaceTree(QTreeWidget):
    delete_requested = Signal(object)
    order_changed = Signal(object)
    more_requested = Signal(object,object)

    def __init__(self, sidebar, can_delete):
        super().__init__()
        self.sidebar = sidebar
        self.can_delete = can_delete
        self.press_position = None
        self.drag_index = QPersistentModelIndex()
        self.drop_index = QPersistentModelIndex()
        self.drop_after = False
        self.drag_offset = QPoint()
        self.drag_scroll_direction = 0
        self.drag_preview = QLabel(sidebar)
        self.drag_preview.setAttribute(Qt.WidgetAttribute.WA_TransparentForMouseEvents)
        self.drag_preview.hide()
        self.delete_glass = SidebarDeleteGlass(sidebar)
        self.delete_button = QToolButton(sidebar)
        self.delete_button.setObjectName('workSwipeDelete')
        self.delete_button.setAccessibleName('拖到此处删除')
        self.delete_button.setAttribute(Qt.WidgetAttribute.WA_TransparentForMouseEvents)
        self.delete_button.setFocusPolicy(Qt.FocusPolicy.NoFocus)
        self.refresh_delete_icon()
        self.delete_button.setIconSize(QSize(16,16))
        self.delete_button.setFixedSize(29,26)
        self.delete_button.hide()
        self.glass_motion = QVariantAnimation(self,duration=130)
        self.glass_motion.setEasingCurve(QEasingCurve.Type.OutCubic)
        self.glass_motion.valueChanged.connect(self.draw_delete_target)
        self.drag_scroll = QTimer(self,interval=65)
        self.drag_scroll.timeout.connect(self.scroll_during_drag)
        self.more_item = None
        self.row_more = QToolButton(self.viewport())
        self.row_more.setText('···')
        self.row_more.setFixedSize(24,24)
        self.row_more.setAccessibleName('项目或对话更多操作')
        self.row_more.setToolTip('更多操作')
        self.row_more.hide()
        self.row_more.clicked.connect(lambda: self.more_requested.emit(self.more_item,self.row_more))
        self.verticalScrollBar().valueChanged.connect(self.row_more.hide)


    def leaveEvent(self, event):
        self.row_more.hide()
        super().leaveEvent(event)

    def refresh_delete_icon(self):
        self.delete_button.setIcon(tool_icon(
            '<path d="M4 7h16M9 7V4h6v3M6 7l1 13h10l1-13M10 10v7m4-7v7"/>', sidebar_colors()['text']))

    def hideEvent(self, event):
        self.clear_drag()
        self.glass_motion.stop()
        self.draw_delete_target(0.)
        super().hideEvent(event)

    def keyPressEvent(self, event):
        if event.key() == Qt.Key.Key_Escape and self.press_position is not None:
            self.clear_drag()
            return
        super().keyPressEvent(event)

    def viewportEvent(self, event):
        if event.type() == QEvent.Type.UngrabMouse and self.press_position is not None:
            self.clear_drag()
        return super().viewportEvent(event)

    def row_index_at(self, position):
        index = self.indexAt(position)
        if index.isValid() and position.x() >= self.visualRect(index).left():
            return index
        return QModelIndex()

    def mousePressEvent(self, event):
        if event.button() == Qt.MouseButton.LeftButton:
            position = event.position().toPoint()
            index = self.row_index_at(position)
            if index.isValid():
                self.press_position = position
                self.drag_index = QPersistentModelIndex(index)
                self.setFocus(Qt.FocusReason.MouseFocusReason)
                event.accept()
                return
        super().mousePressEvent(event)

    def mouseDoubleClickEvent(self, event):
        index = self.row_index_at(event.position().toPoint())
        if event.button() == Qt.MouseButton.LeftButton and index.isValid():
            self.clear_drag()
            self.setCurrentIndex(index)
            self.itemDoubleClicked.emit(self.itemFromIndex(index),0)
            event.accept()
            return
        super().mouseDoubleClickEvent(event)

    def mouseMoveEvent(self, event):
        if not event.buttons():
            index = self.indexAt(event.position().toPoint())
            self.more_item = self.itemFromIndex(index) if index.isValid() else None
            self.row_more.setVisible(self.more_item is not None)
            if self.more_item is not None:
                rect = self.visualRect(index)
                self.row_more.move(self.viewport().width()-26,rect.center().y()-12)
                self.row_more.raise_()
        if self.press_position is not None and self.drag_index.isValid() and event.buttons() & Qt.MouseButton.LeftButton:
            position = event.position().toPoint()
            if not self.drag_preview.isVisible():
                if (position-self.press_position).manhattanLength() < QApplication.startDragDistance():
                    return
                self.start_drag()
            self.update_drag(position)
            return
        super().mouseMoveEvent(event)

    def mouseReleaseEvent(self, event):
        if event.button() != Qt.MouseButton.LeftButton or self.press_position is None:
            super().mouseReleaseEvent(event)
            return
        position = event.position().toPoint()
        index = QModelIndex(self.drag_index)
        if self.drag_preview.isVisible() and index.isValid():
            self.update_drag(position)
            item = self.itemFromIndex(index)
            delete = self.over_delete(position) and self.can_delete(item)
            target = self.itemFromIndex(QModelIndex(self.drop_index)) if self.drop_index.isValid() else None
            after = self.drop_after
            self.clear_drag()
            if delete:
                self.delete_requested.emit(item)
            elif target is not None:
                self.reorder_item(item,target,after)
        else:
            self.clear_drag()
            if index.isValid() and index == self.row_index_at(position):
                self.setCurrentIndex(index)
                self.itemClicked.emit(self.itemFromIndex(index),0)
        event.accept()

    def start_drag(self):
        index = QModelIndex(self.drag_index)
        rect = self.visualRect(index).adjusted(0,2,-1,-2)
        self.drag_offset = self.press_position-rect.topLeft()
        self.viewport().update(rect)
        source = self.viewport().grab(rect)
        preview = QPixmap(source.size())
        preview.setDevicePixelRatio(source.devicePixelRatio())
        preview.fill(Qt.GlobalColor.transparent)
        with QPainter(preview) as painter:
            painter.setRenderHint(QPainter.RenderHint.Antialiasing)
            outline = QPainterPath()
            outline.addRoundedRect(QRectF(0,0,rect.width(),rect.height()),9,9)
            painter.setClipPath(outline)
            painter.drawPixmap(0,0,source)
        self.drag_preview.setPixmap(preview)
        self.drag_preview.setFixedSize(rect.size())
        self.drag_preview.move(self.viewport().mapTo(self.sidebar,rect.topLeft()))
        if self.can_delete(self.itemFromIndex(index)):
            self.delete_glass.prepare(refresh=True)
            self.animate_delete_target(1.)
        self.drag_preview.show()
        self.viewport().update(rect)

    def over_delete(self, position):
        return (self.delete_button.isVisible()
                and self.delete_button.geometry().contains(self.viewport().mapTo(self.sidebar,position)))

    def update_drag(self, position):
        self.drag_preview.move(self.viewport().mapTo(self.sidebar,position-self.drag_offset))
        if self.delete_button.isVisible():
            size = QSize(20,20) if self.over_delete(position) else QSize(16,16)
            if size != self.delete_button.iconSize():
                self.delete_button.setIconSize(size)
        area = self.viewport().rect()
        self.drag_scroll_direction = 0
        if area.contains(position):
            if position.y() < 18:
                self.drag_scroll_direction = -1
            elif position.y() > area.bottom()-18:
                self.drag_scroll_direction = 1
        if self.drag_scroll_direction and not self.drag_scroll.isActive():
            self.drag_scroll.start()
        elif not self.drag_scroll_direction:
            self.drag_scroll.stop()
        previous_index, previous_after = self.drop_index,self.drop_after
        index = self.indexAt(QPoint(self.viewport().width()-2, position.y()))
        if (self.over_delete(position) or not self.viewport().rect().contains(position)
                or not index.isValid() or index == QModelIndex(self.drag_index) or index.parent() != self.drag_index.parent()):
            self.drop_index = QPersistentModelIndex()
        else:
            self.drop_index = QPersistentModelIndex(index)
            self.drop_after = position.y() >= self.visualRect(index).center().y()
        if self.drop_index != previous_index or self.drop_after != previous_after:
            self.viewport().update()

    def scroll_during_drag(self):
        scroll = self.verticalScrollBar()
        previous = scroll.value()
        scroll.setValue(previous+self.drag_scroll_direction*scroll.singleStep())
        if scroll.value() != previous:
            point = self.drag_preview.pos()+self.drag_offset
            self.update_drag(self.viewport().mapFrom(self.sidebar,point))

    def clear_drag(self):
        self.press_position = None
        self.drag_index = QPersistentModelIndex()
        self.drop_index = QPersistentModelIndex()
        self.drag_scroll.stop()
        self.drag_preview.hide()
        self.animate_delete_target(0.)
        self.viewport().update()

    def animate_delete_target(self, target):
        self.glass_motion.stop()
        if self.delete_glass.progress != target:
            self.glass_motion.setStartValue(self.delete_glass.progress)
            self.glass_motion.setEndValue(target)
            start_motion(self.glass_motion)

    def draw_delete_target(self, progress):
        self.delete_glass.reveal(progress)
        if progress > 0.:
            x = round(-9 + 15*progress)
            y = self.delete_glass.y()+round(self.delete_glass.height()*self.delete_glass.CENTER - self.delete_button.height()/2)
            self.delete_button.move(x,y)
            self.delete_button.show()
            self.delete_button.raise_()
        else:
            self.delete_button.hide()

    def reorder_item(self, item, target, after):
        parent = item.parent()
        if target is item or target.parent() is not parent:
            return
        if parent is None:
            index_of, take, insert = self.indexOfTopLevelItem,self.takeTopLevelItem,self.insertTopLevelItem
        else:
            index_of, take, insert = parent.indexOfChild,parent.takeChild,parent.insertChild
        row = index_of(item)
        destination = index_of(target) + int(after)
        destination -= int(row < destination)
        if destination == row:
            return
        current = self.currentItem()
        expanded = item.isExpanded()
        with QSignalBlocker(self):
            take(row)
            insert(destination,item)
            item.setExpanded(expanded)
            self.setCurrentItem(current)
        self.order_changed.emit(parent)

    def paint_project_arrow(self, painter, rect, index):
        x = rect.left() - self.indentation()/2
        y = QRectF(rect).center().y()
        painter.save()
        painter.setRenderHint(QPainter.RenderHint.Antialiasing)
        painter.setPen(QPen(QColor(sidebar_colors()['muted']),1.25,Qt.PenStyle.SolidLine,Qt.PenCapStyle.RoundCap))
        if self.isExpanded(index):
            painter.drawPolyline([QPointF(x-3,y-1),QPointF(x,y+2),QPointF(x+3,y-1)])
        else:
            painter.drawPolyline([QPointF(x-1,y-3),QPointF(x+2,y),QPointF(x-1,y+3)])
        painter.restore()

    def drawRow(self, painter, option, index):
        text_rect = self.visualRect(index)
        dragged = index == QModelIndex(self.drag_index)
        if dragged and self.drag_preview.isVisible():
            return
        state = QStyle.StateFlag
        selected = self.selectionModel().isSelected(index.siblingAtColumn(0))
        hovered = bool(option.state & state.State_MouseOver)
        if selected or hovered or dragged:
            painter.save()
            painter.setRenderHint(QPainter.RenderHint.Antialiasing)
            painter.setPen(Qt.PenStyle.NoPen)
            painter.setBrush(QColor(sidebar_colors()['selection' if selected or dragged else 'elevated']))
            highlight = QRectF(option.rect).adjusted(1,2,-1,-2)
            highlight.setLeft(text_rect.left())
            painter.drawRoundedRect(highlight,9,9)
            painter.restore()
        item = QStyleOptionViewItem(option)
        item.state &= ~(state.State_Selected | state.State_MouseOver | state.State_HasFocus)
        item.rect = text_rect
        self.itemDelegateForIndex(index).paint(painter,item,index)
        if not index.parent().isValid() and self.model().hasChildren(index):
            self.paint_project_arrow(painter,text_rect,index)
        if index == QModelIndex(self.drop_index):
            painter.save()
            painter.setPen(QPen(QColor(COLORS['primaryHover']),2))
            y = text_rect.bottom()-1 if self.drop_after else text_rect.top()+1
            painter.drawLine(text_rect.left()+3,y,text_rect.right()-3,y)
            painter.restore()


class MenuButton(QToolButton):
    def __init__(self, name, accessible, populate):
        super().__init__()
        self.setObjectName(name)
        self.setAccessibleName(accessible)
        self.setPopupMode(QToolButton.ToolButtonPopupMode.InstantPopup)
        self.setToolButtonStyle(Qt.ToolButtonStyle.ToolButtonTextBesideIcon)
        self.setCursor(Qt.CursorShape.PointingHandCursor)
        menu = PopupMenu(self)
        menu.aboutToShow.connect(lambda: self.fill(menu,populate))
        self.setMenu(menu)

    @staticmethod
    def fill(menu, populate):
        menu.clear()
        populate(menu)


class DockPicker(MenuButton):
    rename_requested = Signal()
    drag_started = Signal()
    drag_moved = Signal(int)
    drag_finished = Signal(QPoint)
    drag_cancelled = Signal()

    def __init__(self, name, accessible, populate):
        super().__init__(name,accessible,populate)
        self.press = None
        self.dragging = False
        self.preview_active = False
        self.menu_timer = QTimer(self,singleShot=True)
        self.menu_timer.timeout.connect(self.showMenu)

    def mousePressEvent(self, event):
        if event.button() != Qt.MouseButton.LeftButton:
            super().mousePressEvent(event)
            return
        self.press = event.globalPosition().toPoint()
        event.accept()

    def mouseMoveEvent(self, event):
        if self.press is None:
            super().mouseMoveEvent(event)
            return
        delta = event.globalPosition().toPoint()-self.press
        if not self.dragging and -delta.x() >= max(QApplication.startDragDistance(),abs(delta.y())):
            self.menu_timer.stop()
            self.dragging = True
            self.drag_started.emit()
        if self.dragging:
            self.drag_moved.emit(max(0,-delta.x()))

    def paintEvent(self, event):
        if self.preview_active:
            return
        option = QStyleOptionToolButton()
        self.initStyleOption(option)
        option.text = ''
        painter = QPainter(self)
        self.style().drawComplexControl(QStyle.ComplexControl.CC_ToolButton,option,painter,self)
        painter.setPen(QColor(COLORS['text']))
        painter.drawText(self.rect().adjusted(8,0,-24,0),
                         Qt.AlignmentFlag.AlignLeft | Qt.AlignmentFlag.AlignVCenter,self.text())
        painter.setRenderHint(QPainter.RenderHint.Antialiasing)
        painter.setPen(QPen(QColor(COLORS['muted']),1.25,Qt.PenStyle.SolidLine,Qt.PenCapStyle.RoundCap))
        x,y = self.width()-13,self.height()/2
        painter.drawPolyline([QPointF(x-3,y-1.5),QPointF(x,y+1.5),QPointF(x+3,y-1.5)])

    def mouseReleaseEvent(self, event):
        if event.button() != Qt.MouseButton.LeftButton:
            super().mouseReleaseEvent(event)
            return
        pressed = self.press is not None
        click = pressed and (event.globalPosition().toPoint()-self.press).manhattanLength() < QApplication.startDragDistance()
        self.press = None
        if self.dragging:
            self.dragging = False
            self.drag_finished.emit(event.globalPosition().toPoint())
        elif click and self.rect().contains(event.position().toPoint()):
            self.menu_timer.start(QApplication.doubleClickInterval())
        event.accept()

    def mouseDoubleClickEvent(self, event):
        if event.button() == Qt.MouseButton.LeftButton:
            self.menu_timer.stop()
            self.press = None
            self.rename_requested.emit()
            event.accept()
        else:
            super().mouseDoubleClickEvent(event)

    def event(self, event):
        if event.type() in (QEvent.Type.Hide,QEvent.Type.UngrabMouse) and hasattr(self,'menu_timer'):
            if event.type() == QEvent.Type.Hide:
                self.menu_timer.stop()
            self.press = None
            if self.dragging:
                self.dragging = False
                self.drag_cancelled.emit()
        return super().event(event)


def mount_panel(menu, panel):
    menu.setObjectName('workControlMenu')
    action = QWidgetAction(menu)
    action.setDefaultWidget(panel)
    menu.addAction(action)


class PermissionPicker(QWidget):
    def __init__(self, permissions, selected, icons, choose, dismiss):
        super().__init__()
        self.setObjectName('workPermissionPicker')
        self.setAttribute(Qt.WidgetAttribute.WA_StyledBackground)
        self.setMinimumWidth(306)
        content = QVBoxLayout(self)
        content.setContentsMargins(8,7,8,7)
        content.setSpacing(2)
        header = QHBoxLayout()
        header.setContentsMargins(6,0,4,4)
        title = QLabel('应如何批准 ChatGPT 操作？')
        title.setObjectName('workPopupHint')
        header.addWidget(title,1)
        more = QPushButton('了解更多')
        more.setObjectName('workPermissionHelp')
        more.clicked.connect(self.open_help)
        header.addWidget(more)
        content.addLayout(header)
        for mode,(title,description) in permissions.items():
            row = QPushButton()
            row.setObjectName('workPermissionRow')
            row.setProperty('permission',mode)
            row.setProperty('chosen',mode == selected)
            row.setAccessibleName(title)
            row.setAccessibleDescription(description)
            row.setMinimumHeight(48)
            row.setCursor(Qt.CursorShape.PointingHandCursor)
            line = QHBoxLayout(row)
            line.setContentsMargins(8,6,8,6)
            line.setSpacing(9)
            icon = QLabel()
            icon.setPixmap(icons[mode].pixmap(QSize(17,17)))
            icon.setFixedWidth(18)
            line.addWidget(icon)
            words = QVBoxLayout()
            words.setSpacing(2)
            name = QLabel(title)
            name.setObjectName('workPermissionName')
            name.setFont(emphasis_font())
            hint = QLabel(description)
            hint.setObjectName('workPopupHint')
            words.addWidget(name)
            words.addWidget(hint)
            line.addLayout(words,1)
            check = QLabel('✓' if mode == selected else '')
            check.setObjectName('workPermissionCheck')
            check.setFixedWidth(16)
            line.addWidget(check)
            for label in (icon,name,hint,check):
                label.setAttribute(Qt.WidgetAttribute.WA_TransparentForMouseEvents)
            row.clicked.connect(lambda _checked,key=mode: self.select(key,choose,dismiss))
            content.addWidget(row)

    @staticmethod
    def select(mode, choose, dismiss):
        choose(mode)
        dismiss()

    @staticmethod
    def open_help():
        QDesktopServices.openUrl(QUrl('https://learn.chatgpt.com/docs/permissions'))


class EffortSlider(QSlider):
    INSET = 14

    def __init__(self):
        super().__init__(Qt.Orientation.Horizontal)
        self.setObjectName('workEffortSlider')
        self.setAccessibleName('推理强度')
        self.setFocusPolicy(Qt.FocusPolicy.StrongFocus)
        self.setFixedHeight(36)
        self.setCursor(Qt.CursorShape.PointingHandCursor)
        self.valueChanged.connect(self.update)
        self.rangeChanged.connect(self.update)

    def paintEvent(self, event):
        painter = QPainter(self)
        painter.setRenderHint(QPainter.RenderHint.Antialiasing)
        middle = self.height() / 2
        steps = self.maximum() - self.minimum()
        travel = max(1,self.width() - 2 * self.INSET)
        offset = self.value() - self.minimum()
        position = self.INSET + (travel * offset / steps if steps else 0)
        painter.setPen(Qt.PenStyle.NoPen)
        painter.setBrush(QColor(COLORS['border']))
        painter.drawRoundedRect(QRectF(1,middle-11,self.width()-2,22),11,11)
        painter.setBrush(QColor(COLORS['primary']))
        painter.drawRoundedRect(QRectF(1,middle-11,position + 11,22),11,11)
        for index in range(steps + 1):
            x = self.INSET + (travel * index / steps if steps else 0)
            painter.setBrush(QColor(COLORS['elevated'] if index <= offset else COLORS['disabled']))
            painter.drawEllipse(QRectF(x-1.8,middle-1.8,3.6,3.6))
        painter.setPen(QPen(QColor(COLORS['gray'] if self.hasFocus() else COLORS['border']),1))
        painter.setBrush(QColor(COLORS['surface']))
        painter.drawEllipse(QRectF(position-13,middle-13,26,26))

    def seek(self, event):
        x = round(event.position().x() - self.INSET)
        span = max(1,self.width() - 2 * self.INSET)
        self.setValue(QStyle.sliderValueFromPosition(self.minimum(),self.maximum(),x,span))

    def mousePressEvent(self, event):
        if event.button() != Qt.MouseButton.LeftButton:
            super().mousePressEvent(event)
            return
        self.setFocus(Qt.FocusReason.MouseFocusReason)
        self.setSliderDown(True)
        self.seek(event)
        event.accept()

    def mouseMoveEvent(self, event):
        if self.isSliderDown():
            self.seek(event)
            event.accept()
        else:
            super().mouseMoveEvent(event)

    def mouseReleaseEvent(self, event):
        if event.button() == Qt.MouseButton.LeftButton and self.isSliderDown():
            self.seek(event)
            self.setSliderDown(False)
            event.accept()
        else:
            super().mouseReleaseEvent(event)


def codex_model_sort_key(slug):
    """Rank recognized model families by generation; keep unknowns in server order."""
    match = re.fullmatch(r'gpt-(\d+)(?:\.(\d+))?-(astra|sol|terra|luna)', slug, re.I)
    if not match:
        return (1, 0, 0, 0)
    family = {'astra': 0, 'sol': 1, 'terra': 2, 'luna': 3}[match.group(3).lower()]
    return (0, -int(match.group(1)), -int(match.group(2) or 0), family)


class ModelPicker(QWidget):
    def __init__(self, catalog, selected, effort, effort_names, choose, available_geometry):
        super().__init__()
        self.setObjectName('workModelPicker')
        self.setAttribute(Qt.WidgetAttribute.WA_StyledBackground)
        self.setMinimumWidth(min(268,max(180,available_geometry.width()-24)))
        self.available_geometry = available_geometry
        self.catalog = catalog
        self.effort_names = effort_names
        self.choose = choose
        self.selected = selected if selected in catalog else next(iter(catalog))
        layout = QVBoxLayout(self)
        layout.setContentsMargins(9,7,9,6)
        layout.setSpacing(3)
        self.heading = QWidget()
        heading = QHBoxLayout(self.heading)
        heading.setContentsMargins(0,0,0,0)
        hint = QLabel('推理强度')
        hint.setObjectName('workPopupHint')
        heading.addWidget(hint,1)
        self.effort_label = QLabel()
        self.effort_label.setObjectName('workCurrentEffort')
        self.effort_label.setFont(emphasis_font())
        self.effort_label.setAlignment(Qt.AlignmentFlag.AlignCenter)
        heading.addWidget(self.effort_label,1)
        self.reset = QToolButton()
        self.reset.setObjectName('workEffortReset')
        self.reset.setIcon(tool_icon('<path d="M4 11a8 8 0 1 1 2 6M4 5v6h6"/>',COLORS['muted']))
        self.reset.setIconSize(QSize(18,18))
        self.reset.setAccessibleName('恢复模型默认推理强度')
        self.reset.setToolTip('恢复模型默认推理强度')
        self.reset.setFixedSize(26,26)
        self.reset.clicked.connect(self.reset_effort)
        reset_area = QHBoxLayout()
        reset_area.addStretch()
        reset_area.addWidget(self.reset)
        heading.addLayout(reset_area,1)
        layout.addWidget(self.heading)

        self.model_button = QToolButton()
        self.model_button.setObjectName('workModelChoice')
        self.model_button.setAccessibleName('选择 Codex 模型')
        self.model_button.setMaximumWidth(available_geometry.width() - 36)
        self.model_button.setPopupMode(QToolButton.ToolButtonPopupMode.InstantPopup)
        self.model_menu = PopupMenu(self.model_button)
        self.model_button.setMenu(self.model_menu)
        layout.addWidget(self.model_button,0,Qt.AlignmentFlag.AlignHCenter)
        self.models = QListWidget()
        compact_scroll(self.models)
        self.models.setObjectName('workModelList')
        self.models.setAccessibleName('可用 Codex 模型')
        self.models.setTextElideMode(Qt.TextElideMode.ElideRight)
        self.models.setVerticalScrollMode(QListWidget.ScrollMode.ScrollPerPixel)
        metrics = self.models.fontMetrics()
        row_height = max(28, metrics.height() + 12)
        width = 0
        ordered = sorted(catalog, key=codex_model_sort_key)
        for slug in ordered:
            name = catalog[slug].get('displayName') or slug
            item = QListWidgetItem(name, self.models)
            item.setData(Qt.ItemDataRole.UserRole, slug)
            item.setToolTip(name)
            row_width = metrics.horizontalAdvance(name) + 44
            item.setSizeHint(QSize(row_width, row_height))
            width = max(width, row_width)
            if slug == self.selected:
                self.selected_item = item
        scrollbar = self.models.style().pixelMetric(QStyle.PixelMetric.PM_ScrollBarExtent)
        self.models.setMinimumWidth(min(width + scrollbar + 4, available_geometry.width() - 36))
        height = min(len(catalog) * row_height + 4, max(row_height, available_geometry.height() - 160))
        self.models.setFixedHeight(height)
        self.selected_item.setIcon(tool_icon('<path d="m5 12 4 4L19 6"/>',COLORS["text"]))
        self.models.itemClicked.connect(self.select_model)
        self.models.itemActivated.connect(self.select_model)
        mount_panel(self.model_menu, self.models)
        self.model_menu.setObjectName('workModelMenu')
        self.model_menu.aboutToShow.connect(self.focus_model_list)
        self.slider = EffortSlider()
        layout.addWidget(self.slider)
        self.slider.valueChanged.connect(self.effort_changed)
        self.sync_effort(effort if self.selected == selected else None)
        self.sync_model_button()

    def sync_effort(self, effort=None):
        model = self.catalog[self.selected]
        self.efforts = [entry['reasoningEffort'] for entry in model.get('supportedReasoningEfforts') or []]
        default = model.get('defaultReasoningEffort')
        self.default_index = self.efforts.index(default) if default in self.efforts else 0
        index = self.efforts.index(effort) if effort in self.efforts else self.default_index
        with QSignalBlocker(self.slider):
            self.slider.setRange(0,max(0,len(self.efforts)-1))
            self.slider.setValue(index)
        self.slider.setEnabled(len(self.efforts) > 1)
        self.show_effort(index)

    def focus_model_list(self):
        QTimer.singleShot(0, self.models, self.activate_model_list)

    def activate_model_list(self):
        if self.model_menu.isVisible():
            self.models.setCurrentItem(self.selected_item)
            self.models.setFocus(Qt.FocusReason.PopupFocusReason)

    def sync_model_button(self):
        name = self.catalog[self.selected].get('displayName') or self.selected
        self.model_button.setText(name)
        self.model_button.setIcon(tool_icon('<path d="m7 10 5 5 5-5"/>',COLORS['muted']))
        self.model_button.setToolButtonStyle(Qt.ToolButtonStyle.ToolButtonTextBesideIcon)
        self.model_button.setToolTip(name)
        self.slider.setVisible(bool(self.efforts))

    def fit_menu(self):
        menu = self.parentWidget()
        if not isinstance(menu, QMenu) or not menu.isVisible():
            return
        self.updateGeometry()
        menu.adjustSize()
        bounds = self.available_geometry
        x = max(bounds.left(), min(menu.x(), bounds.right() - menu.width() + 1))
        y = max(bounds.top(), min(menu.y(), bounds.bottom() - menu.height() + 1))
        menu.move(x, y)

    def show_effort(self, index):
        value = self.efforts[index] if self.efforts else None
        self.effort_label.setText(self.effort_names.get(value,value) if value else '默认')
        self.slider.setAccessibleDescription(self.effort_label.text())
        self.reset.setEnabled(bool(self.efforts) and index != self.default_index)
        self.slider.update()

    def select_model(self, item):
        self.model_menu.close()
        model = item.data(Qt.ItemDataRole.UserRole)
        if model == self.selected:
            return
        self.selected_item.setIcon(QIcon())
        item.setIcon(tool_icon('<path d="m5 12 4 4L19 6"/>',COLORS["text"]))
        self.selected = model
        self.selected_item = item
        self.sync_effort()
        self.sync_model_button()
        effort = self.efforts[self.slider.value()] if self.efforts else None
        self.choose(model, effort)
        self.fit_menu()

    def effort_changed(self, index):
        if self.efforts:
            self.show_effort(index)
            self.choose(self.selected,self.efforts[index])

    def reset_effort(self):
        self.slider.setValue(self.default_index)


def usage_percent(used, limit):
    return f'{round(used * 100 / limit,1):g}%'


class ContextButton(MenuButton):
    def __init__(self, populate):
        super().__init__('workContext','上下文容量',populate)
        self.setToolButtonStyle(Qt.ToolButtonStyle.ToolButtonIconOnly)
        self.setFixedSize(28,30)
        self.setIconSize(QSize(14,14))
        self.usage = None

    def show_usage(self, usage):
        if usage == self.usage and not self.icon().isNull():
            return
        self.usage = usage
        hint = '发送消息后显示上下文用量'
        if usage is not None:
            used, limit = usage
            hint = f'已占用 {usage_percent(used,limit)}' if limit else f'已用 {used:,} tokens'
        self.setToolTip(hint)
        icon = QPixmap(32,32)
        icon.setDevicePixelRatio(2)
        icon.fill(Qt.GlobalColor.transparent)
        painter = QPainter(icon)
        painter.setRenderHint(QPainter.RenderHint.Antialiasing)
        rect = QRectF(2.5,2.5,11,11)
        painter.setPen(QPen(QColor(COLORS['border']),2.2))
        painter.drawEllipse(rect)
        if usage is not None:
            used, limit = usage
            if limit:
                painter.setPen(QPen(QColor(COLORS['primary']),2.2,Qt.PenStyle.SolidLine,Qt.PenCapStyle.RoundCap))
                painter.drawArc(rect,90*16,-round(360*16*min(1,used/limit)))
        painter.end()
        self.setIcon(QIcon(icon))
