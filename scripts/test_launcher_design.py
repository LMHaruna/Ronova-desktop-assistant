"""Launcher interaction and simulated screen geometry, without real sampling."""
from pathlib import Path
from types import SimpleNamespace
import itertools
import threading
import unittest
from unittest.mock import patch, Mock

from PySide6.QtCore import QEvent, QPoint, QPointF, QRect, Qt
from PySide6.QtGui import QMouseEvent
from PySide6.QtTest import QSignalSpy, QTest
from PySide6.QtWidgets import QApplication, QWidget
from client_fonts import load_fonts
from client_hardware import HardwareReading
from client_scene import SceneAssets
from client_shell import DesktopLauncher, PanelTransitions
from client_theme import set_theme

ROOT=Path(__file__).resolve().parents[1]
KEYS=('companion','screenshot','workspace','desktop-organizer','settings')


class LauncherDesign(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.app=QApplication.instance() or QApplication([])
        cls.app.setQuitOnLastWindowClosed(False)
        load_fonts()
        cls.assets=SceneAssets(ROOT)

    def setUp(self):
        self.area=QRect(0,0,1280,900)
        self.sample=SimpleNamespace(reading=HardwareReading(),hardware_visible=threading.Event(),stop=Mock())
        self.patches=[patch('client_shell.HardwareSampler',return_value=self.sample),
                      patch('client_shell.available_at',side_effect=lambda point:self.area)]
        for item in self.patches: item.start()
        self.calls=[]
        self.launcher=DesktopLauncher(self.assets,ROOT/'design/desktop-assistant-icons',
            tuple((key,key,lambda name=key:self.calls.append(name)) for key in KEYS))
        self.launcher.show(); self.app.processEvents()
        self.launcher.game_watch.stop()
        self.cursor=patch('client_shell.QCursor.pos',side_effect=lambda:self.launcher.mapToGlobal(self.launcher.center))
        self.cursor.start()

    def tearDown(self):
        self.launcher.close(); self.app.processEvents()
        self.cursor.stop()
        for item in reversed(self.patches): item.stop()
        set_theme('dark')

    def test_all_five_entries_stay_inside_each_screen_corner_at_three_sizes(self):
        l=self.launcher
        for self.area in (QRect(0,0,1280,900),QRect(-1920,-120,1920,1080),QRect(600,-900,1440,900)):
            for size in (132,164,196):
                l.set_avatar_size(size)
                for left,top in itertools.product((True,False),repeat=2):
                    corner=QPoint(self.area.left() if left else self.area.right()-size+1,
                                  self.area.top() if top else self.area.bottom()-size+1)
                    l.move(corner-l.avatar.pos()); l.place_buttons(600)
                    centers=[]
                    for button in l.buttons:
                        bounds=QRect(l.mapToGlobal(button.pos()),button.size())
                        self.assertTrue(self.area.contains(bounds),(size,self.area,bounds))
                        centers.append(bounds.center())
                    for a,b in itertools.combinations(centers,2):
                        self.assertGreaterEqual((a-b).x()**2+(a-b).y()**2,50**2)

    def test_animation_durations_reverse_without_jump_and_keyboard_escape_closes(self):
        l=self.launcher
        l.expand(True); self.assertEqual(l.animation.duration(),300)
        QTest.qWait(340)
        self.assertTrue(all(button.isVisible() for button in l.buttons))
        l.expand(False); self.assertEqual(l.animation.duration(),220)
        QTest.qWait(70); before=l.animation.currentValue()
        l.expand(True); self.assertAlmostEqual(l.animation.currentValue(),before,delta=.01)
        QTest.qWait(240)
        l.buttons[0].setFocus(); self.app.processEvents()
        self.assertTrue(l.buttons[0].hasFocus())
        QTest.keyClick(l.buttons[0],Qt.Key.Key_Escape); QTest.qWait(260)
        self.assertFalse(l.expanded)
        self.assertTrue(all(button.isHidden() for button in l.buttons))
        self.assertFalse(l.watch.isActive())
        l.avatar.setFocus(); self.app.processEvents()
        self.assertTrue(l.expanded)

    def test_panel_and_external_selections_preserve_callback_targets(self):
        l=self.launcher
        l.set_panel_key('workspace'); l.set_external_keys({'desktop-organizer'})
        self.assertEqual({key for key,button in zip(l.keys,l.buttons) if button.isChecked()},
                         {'workspace','desktop-organizer'})
        for button in l.buttons:
            self.assertTrue(button.toolTip()); button.click()
        self.assertEqual(self.calls,list(KEYS))
        transition=PanelTransitions(l)
        panel=QWidget(); panel.resize(180,120); panel.move(600,400)
        try:
            transition.open('companion',panel,panel.hide,panel.show)
            self.assertTrue(l.buttons[0].isChecked())
            self.assertFalse(l.buttons[2].isChecked())
            QTest.qWait(380)
            transition.close(panel)
            self.assertFalse(l.buttons[0].isChecked())
            self.assertTrue(l.buttons[3].isChecked())
            QTest.qWait(260)
        finally:
            transition.stop(); panel.close()

    def test_hardware_click_refresh_and_automatic_restore_keep_sampling(self):
        l=self.launcher
        self.sample.reading=HardwareReading(cpu_load=23,gpu_load=None,gpu_temperature=None,memory_load=61)
        l.avatar.refresh_reading()
        self.assertIn('23%',l.avatar.accessibleDescription())
        self.assertIn('—',l.avatar.accessibleDescription())
        l.avatar.click(); QTest.qWait(310)
        self.assertEqual(l.avatar.animation.currentValue(),1.)
        self.assertTrue(l.avatar.hold.isActive()); self.assertTrue(self.sample.hardware_visible.is_set())
        l.avatar.hold.timeout.emit(); QTest.qWait(310)
        self.assertEqual(l.avatar.animation.currentValue(),0.)
        self.assertFalse(self.sample.hardware_visible.is_set())
        self.sample.stop.assert_not_called()

    def test_drag_has_feedback_clamps_to_screen_and_does_not_click_avatar(self):
        l=self.launcher
        clicks=QSignalSpy(l.avatar.clicked)
        origin=l.avatar.mapToGlobal(l.avatar.rect().center())
        def send(kind,global_point,button,buttons):
            local=l.avatar.mapFromGlobal(global_point)
            self.app.sendEvent(l.avatar,QMouseEvent(kind,QPointF(local),QPointF(global_point),button,buttons,Qt.KeyboardModifier.NoModifier))
        send(QEvent.Type.MouseButtonPress,origin,Qt.MouseButton.LeftButton,Qt.MouseButton.LeftButton)
        far=origin+QPoint(1800,1300)
        send(QEvent.Type.MouseMove,far,Qt.MouseButton.NoButton,Qt.MouseButton.LeftButton)
        self.assertTrue(l.avatar.dragging)
        self.assertEqual(l.avatar.cursor().shape(),Qt.CursorShape.ClosedHandCursor)
        self.assertTrue(self.area.contains(l.avatar.geometry().translated(l.pos())))
        send(QEvent.Type.MouseButtonRelease,far,Qt.MouseButton.LeftButton,Qt.MouseButton.NoButton)
        self.assertFalse(l.avatar.dragging)
        self.assertEqual(clicks.count(),0)
        self.assertFalse(l.avatar.hitButton(QPoint(0,0)))
        self.assertFalse(l.buttons[0].hitButton(QPoint(0,0)))

    def test_removed_screen_home_is_bounded_before_workspace_restore(self):
        l=self.launcher
        l.move(QPoint(-1700,-100)); l.avatar_home=QPoint(-1700,-100)
        self.area=QRect(0,0,1024,768)
        l.recover_screen_position(); QTest.qWait(300)
        self.assertTrue(self.area.contains(l.avatar.geometry().translated(l.pos())))
        l.avoid_workspace(QRect(),QRect()); QTest.qWait(300)
        self.assertTrue(self.area.contains(l.avatar.geometry().translated(l.pos())))
        self.assertIsNone(l.avatar_home)

    def test_workspace_uses_available_side_and_restores_resized_avatar_center(self):
        l=self.launcher
        l.move(QPoint(260,260)-l.avatar.pos()); home=QPoint(l.pos())
        center=l.mapToGlobal(l.avatar.geometry().center())
        l.set_avatar_size(196)
        self.assertLessEqual((l.mapToGlobal(l.avatar.geometry().center())-center).manhattanLength(),2)
        home=QPoint(l.pos())
        panel=QRect(0,0,600,900)
        l.avoid_workspace(panel,self.area); QTest.qWait(300)
        self.assertFalse(l.avatar.geometry().translated(l.pos()).intersects(panel))
        self.assertTrue(self.area.contains(l.avatar.geometry().translated(l.pos())))
        l.avoid_workspace(QRect(),QRect()); QTest.qWait(300)
        self.assertEqual(l.pos(),home)

    def test_themed_icons_and_partial_readings_render_at_all_sizes(self):
        l=self.launcher
        for theme in ('dark','light'):
            set_theme(theme)
            l.place_buttons(600)
            for button in l.buttons:
                self.assertFalse(button.grab().isNull())
                self.assertTrue(button.renderer.isValid())
            for size in (132,164,196):
                l.set_avatar_size(size)
                for reading in (HardwareReading(),HardwareReading(cpu_load=0,gpu_load=100,memory_load=61,gpu_temperature=56,game_fps=60)):
                    self.sample.reading=reading; l.avatar.refresh_reading()
                    l.avatar.show_hardware(); l.avatar.animation.stop()
                    l.avatar.animation.setCurrentTime(l.avatar.animation.duration())
                    self.assertFalse(l.avatar.grab().isNull())


if __name__=='__main__': unittest.main()
