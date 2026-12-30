"""Offline persistence, navigation and appearance settings regressions."""
from dataclasses import replace
import json
from pathlib import Path
from tempfile import TemporaryDirectory
import unittest
from unittest.mock import patch

from PySide6.QtCore import Qt, QVariantAnimation
from PySide6.QtGui import QGuiApplication
from PySide6.QtTest import QTest
from PySide6.QtWidgets import QApplication, QLineEdit

from client_app import ClientWindow
from client_controller import DesktopController
from client_fixtures import FakeCall, fake_router
from client_motion import set_motion_enabled, start_motion
from client_settings_views import artwork_path
from client_store import Preferences


class SettingsPreferences(unittest.TestCase):
    def test_old_configuration_and_new_fields_round_trip(self):
        with TemporaryDirectory() as folder:
            path = Path(folder)/'preferences.json'
            path.write_text('{"theme":"dark","volume":0.3,"game_overlay":false}',encoding='utf-8')
            old = Preferences.load(path)
            self.assertTrue(old.animations)
            self.assertFalse(hasattr(old,"game_overlay"))
            self.assertEqual(old.avatar_size,164)
            updated = replace(old,theme='system',animations=False,avatar_size=196)
            updated.save(path)
            self.assertEqual(Preferences.load(path),updated)
            for field,value in (('avatar_size',999),('animations',1),('theme','unknown')):
                with self.assertRaises(ValueError):
                    replace(old,**{field:value}).validate()


class SettingsDesign(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.app = QApplication.instance() or QApplication([])
        cls.app.setQuitOnLastWindowClosed(False)

    def setUp(self):
        self.directory = TemporaryDirectory()
        self.keys = patch('client_models.environment',return_value='fixture-key')
        self.keys.start()
        self.controller = DesktopController(self.directory.name,router=fake_router()[0],call_factory=FakeCall)
        self.window = ClientWindow(self.controller,desktop=True)
        self.window.codex.start = lambda:None
        self.pane = self.window.settings_pane
        self.window.settings_window.show()
        self.app.processEvents()

    def tearDown(self):
        if self.window.workspace_voice is not None:
            self.window.workspace_voice.close()
        self.controller.close().result(5)
        self.window.close()
        self.window.settings_window.hide()
        self.keys.stop()
        self.directory.cleanup()
        set_motion_enabled(True)

    def wait_saved(self):
        for _ in range(100):
            self.pane.refresh()
            self.window.apply_interface_preferences()
            if self.pane.pending is None and not self.pane.queued_changes:
                return
            QTest.qWait(10)
        self.fail('settings did not finish saving')

    def test_theme_cards_system_changes_and_manual_override(self):
        hints = QGuiApplication.instance().styleHints()
        with patch.object(hints,'colorScheme',return_value=Qt.ColorScheme.Light):
            self.pane.set_theme_choice('system')
            self.wait_saved()
            self.assertEqual(self.window._theme,'light')
            self.assertTrue(self.pane.system_theme.isChecked())
        with patch.object(hints,'colorScheme',return_value=Qt.ColorScheme.Dark):
            self.window.system_theme_changed(Qt.ColorScheme.Dark)
            self.assertEqual(self.window._theme,'dark')
        self.pane.theme_choices['light'].click()
        self.wait_saved()
        self.assertFalse(self.pane.system_theme.isChecked())
        self.assertEqual(Preferences.load(self.controller.preferences_path).theme,'light')
        self.window.system_theme_changed(Qt.ColorScheme.Dark)
        self.assertEqual(self.window._theme,'light')

    def test_root_scroll_and_unified_model_entry_are_preserved(self):
        p = self.pane
        p.home_scroll.verticalScrollBar().setValue(230)
        before = p.home_scroll.verticalScrollBar().value()
        self.assertGreater(before,0)
        p.stack.setCurrentWidget(p.appearance_page)
        QTest.qWait(260)
        p.stack.setCurrentWidget(p.root)
        QTest.qWait(260)
        self.assertEqual(p.home_scroll.verticalScrollBar().value(),before)
        from client_panels import SettingsRow
        titles = [row.title.text() for row in p.root.findChildren(SettingsRow)]
        self.assertEqual(titles.count('大模型'),1)
        self.assertNotIn('账号与密钥',titles)
        self.assertNotIn('游戏性能显示',titles)
        self.assertFalse(hasattr(p,'credentials_page'))
        self.assertFalse(hasattr(p,'game_page'))
        p.open_provider('qwen')
        self.assertTrue(p.provider_details['qwen'].expanded)
        for field in p.provider_key_fields.values():
            self.assertEqual(field.echoMode(),QLineEdit.EchoMode.Password)

    def test_artwork_reuses_workspace_file_and_updates_open_workspace(self):
        p = self.pane
        path = artwork_path(p)
        path.parent.mkdir(parents=True,exist_ok=True)
        path.write_text(json.dumps({'names':{'project':'保留项目'},'project_order':['project']}),encoding='utf-8')
        p.change_artwork('hidden')
        data = json.loads(path.read_text(encoding='utf-8'))
        self.assertEqual(data['names'],{'project':'保留项目'})
        self.assertEqual(data['artwork'],'hidden')
        workspace = self.window.ensure_workspace()
        self.assertEqual(workspace.artwork_preference,'hidden')
        p.change_artwork('always')
        self.assertEqual(workspace.artwork_preference,'always')
        workspace.set_artwork_preference('auto')
        p.refresh_values()
        self.assertEqual(p.artwork_choice.currentData(),'auto')

    def test_appearance_choices_keep_keyboard_selection_without_animation_row(self):
        from client_panels import SettingsRow
        from client_settings_views import AppearanceChoice
        p = self.pane
        p.stack.setCurrentWidget(p.appearance_page)
        QTest.qWait(260)
        titles = [row.title.text() for row in p.appearance_page.findChildren(SettingsRow)]
        self.assertNotIn('界面动画',titles)
        self.assertFalse(hasattr(p,'animation_switch'))
        for picker in (p.artwork_choice,p.avatar_choice):
            self.assertIsInstance(picker,AppearanceChoice)
            self.assertGreaterEqual(picker.sizeHint().height(),34)
        p.avatar_choice.setFocus()
        QTest.keyClick(p.avatar_choice,Qt.Key.Key_End)
        self.wait_saved()
        self.assertEqual(Preferences.load(self.controller.preferences_path).avatar_size,196)
        p.artwork_choice.setFocus()
        QTest.keyClick(p.artwork_choice,Qt.Key.Key_End)
        self.assertEqual(p.artwork_choice.currentData(),'hidden')
        self.assertEqual(json.loads(artwork_path(p).read_text(encoding='utf-8'))['artwork'],'hidden')

    def test_quick_changes_persist_and_avatar_keeps_its_center(self):
        p = self.pane
        launcher = self.window.launcher
        center = launcher.mapToGlobal(launcher.avatar.geometry().center())
        p.apply_change('animations',False)
        p.apply_change('avatar_size',196)
        self.wait_saved()
        saved = Preferences.load(self.controller.preferences_path)
        self.assertFalse(saved.animations)
        self.assertEqual(saved.avatar_size,196)
        self.assertEqual(launcher.avatar.width(),196)
        self.assertLessEqual((launcher.mapToGlobal(launcher.avatar.geometry().center())-center).manhattanLength(),2)
        p.stack.setCurrentWidget(p.appearance_page)
        self.assertTrue(p.stack.transition.isHidden())
        p.open_provider('qwen')
        self.assertTrue(p.provider_details['qwen'].form.isVisible())
        self.assertEqual(p.provider_details['qwen'].get_reveal(),1.)
        from types import SimpleNamespace
        from client_hardware import HardwareReading
        launcher.avatar.sampler = SimpleNamespace(reading=HardwareReading(game_active=True),stop=lambda:None)
        try:
            launcher.refresh_game_mode()
            self.assertTrue(launcher.game_mode)
            self.assertTrue(launcher.game_overlay.isVisible())
        finally:
            launcher.avatar.sampler = None
            launcher.hide()
        animation = QVariantAnimation(p,startValue=0.,endValue=1.,duration=180)
        start_motion(animation)
        self.assertEqual(animation.duration(),0)
        set_motion_enabled(True)
        start_motion(animation)
        self.assertEqual(animation.duration(),180)

    def test_font_preview_volume_and_failure_feedback(self):
        p = self.pane
        p.font_slider.setValue(120)
        self.assertEqual(p.font_preview.font().pixelSize(),18)
        p.save_font_size()
        self.wait_saved()
        self.assertEqual(Preferences.load(self.controller.preferences_path).font_scale,120)
        p.volume_slider.setValue(37)
        p.volume_slider.sliderReleased.emit()
        self.wait_saved()
        self.assertAlmostEqual(self.controller.preferences.volume,.37)
        from concurrent.futures import Future
        failure = Future(); failure.set_exception(OSError('模拟保存失败'))
        p.pending = failure
        p.refresh()
        self.assertIn('保存失败',p.status_label.text())
        self.assertTrue(p.status_label.isVisible())
        rejected = Future(); rejected.set_result(None)
        with patch.object(self.controller,'apply_preferences',return_value=rejected):
            p.apply_change('volume',.67)
            p.refresh()
        self.assertAlmostEqual(self.controller.preferences.volume,.37)
        self.assertIn('保存失败',p.status_label.text())


if __name__ == '__main__':
    unittest.main()
