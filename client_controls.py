"""Shared native popups and compact scrollbars for desktop and phone panels."""
from client_motion import start_motion
from PySide6.QtCore import QEasingCurve, QPropertyAnimation, Qt, QTimer
from PySide6.QtWidgets import QApplication, QMenu
from client_theme import themed


class PopupMenu(QMenu):
    def __init__(self, parent=None):
        super().__init__(parent)
        self.setAttribute(Qt.WidgetAttribute.WA_TranslucentBackground)
        self.fade = QPropertyAnimation(self, b'windowOpacity', self)
        self.fade.setDuration(160)
        self.fade.setEasingCurve(QEasingCurve.Type.OutCubic)
        self.fade.setStartValue(.55)
        self.fade.setEndValue(1.)
        self.refresh_theme()

    def refresh_theme(self):
        self.setStyleSheet(themed('''
            QMenu { background:$popup; color:$text; border:1px solid $border;
                    border-radius:14px; padding:5px; menu-scrollable:1; }
            QMenu::item { padding:7px 24px 7px 12px; border-radius:8px; }
            QMenu::item:selected { background:$hover; color:$text; }
            QMenu::item:disabled { color:$disabled; }
            QMenu::separator { height:1px; margin:4px 9px; background:$border; }
        '''))

    def showEvent(self, event):
        super().showEvent(event)
        QTimer.singleShot(0,self,self.fit_screen)
        if QApplication.platformName() != 'offscreen':
            self.fade.stop()
            start_motion(self.fade)

    def fit_screen(self):
        if not self.isVisible():
            return
        area = self.screen().availableGeometry().adjusted(4,4,-4,-4)
        bounds = self.geometry()
        if not area.contains(bounds):
            bounds.setSize(bounds.size().boundedTo(area.size()))
            bounds.moveLeft(max(area.left(),min(bounds.left(),area.right()-bounds.width()+1)))
            bounds.moveTop(max(area.top(),min(bounds.top(),area.bottom()-bounds.height()+1)))
            self.setGeometry(bounds)


def compact_scroll(area, *, horizontal=False):
    """Keep the native scrollbar and its geometry stable while the thumb fades."""
    bar = area.horizontalScrollBar() if horizontal else area.verticalScrollBar()
    if hasattr(bar, '_idle_timer'):
        return
    bar.setStyleSheet(themed('''
        QScrollBar { background:transparent; margin:0; border:0; }
        QScrollBar:vertical { width:6px; }
        QScrollBar:horizontal { height:6px; }
        QScrollBar::handle { border-radius:3px; background:$border; }
        QScrollBar::handle:vertical { min-height:26px; }
        QScrollBar::handle:horizontal { min-width:26px; }
        QScrollBar[scrolling="true"]::handle, QScrollBar::handle:hover { background:$gray; }
        QScrollBar::handle:pressed { background:$muted; }
        QScrollBar::add-line, QScrollBar::sub-line { width:0; height:0; }
        QScrollBar::add-page, QScrollBar::sub-page { background:transparent; }
    '''))
    timer = bar._idle_timer = QTimer(bar, interval=750, singleShot=True)

    def highlight(active):
        if bar.property('scrolling') != active:
            bar.setProperty('scrolling',active)
            bar.style().unpolish(bar)
            bar.style().polish(bar)
            bar.update()
        if active:
            timer.start()

    bar.valueChanged.connect(lambda _:highlight(True))
    timer.timeout.connect(lambda:highlight(False))
