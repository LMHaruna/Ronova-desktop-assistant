"""Interaction checks for the shared settings and workspace controls."""
import unittest
from PySide6.QtCore import QPoint, Qt
from PySide6.QtTest import QTest
from PySide6.QtWidgets import QApplication, QScrollArea, QWidget
from client_controls import PopupMenu, compact_scroll
from client_panels import Switch


class SharedControls(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.app = QApplication.instance() or QApplication([])

    def test_switch_drag_click_and_keyboard_emit_once(self):
        switch = Switch()
        switch.show()
        self.addCleanup(switch.close)
        changes = []
        switch.toggled.connect(changes.append)
        for start,end in [(6,37),(37,6),(6,15)]:
            QTest.mousePress(switch,Qt.LeftButton,pos=QPoint(start,15))
            QTest.mouseMove(switch,QPoint(end,15))
            QTest.mouseRelease(switch,Qt.LeftButton,pos=QPoint(end,15))
        self.assertEqual(changes,[True,False])
        QTest.mouseClick(switch,Qt.LeftButton,pos=QPoint(2,2))
        QTest.keyClick(switch,Qt.Key_Space)
        self.assertEqual(changes,[True,False,True,False])

    def test_long_popup_stays_on_screen(self):
        menu = PopupMenu()
        self.addCleanup(menu.close)
        for index in range(100):
            menu.addAction(str(index))
        area = self.app.primaryScreen().availableGeometry()
        menu.popup(area.bottomRight()-QPoint(4,4))
        self.app.processEvents()
        self.assertTrue(area.contains(menu.geometry()),menu.geometry())
        QTest.keyClick(menu,Qt.Key_End)
        self.assertEqual(menu.activeAction().text(),'99')

    def test_scroll_feedback_keeps_viewport_stable(self):
        area = QScrollArea()
        self.addCleanup(area.close)
        compact_scroll(area)
        body = QWidget()
        body.resize(100,2000)
        area.setWidget(body)
        area.show()
        self.app.processEvents()
        width = area.viewport().width()
        bar = area.verticalScrollBar()
        bar.setValue(300)
        self.assertTrue(bar.property('scrolling'))
        QTest.qWait(850)
        self.assertFalse(bar.property('scrolling'))
        self.assertEqual(area.viewport().width(),width)
        self.assertEqual(bar.value(),300)
