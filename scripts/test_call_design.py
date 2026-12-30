"""Offline regressions for call state, controls, and memory card actions."""
from dataclasses import replace
import tempfile
import unittest
from unittest.mock import patch

from PySide6.QtCore import Qt
from PySide6.QtTest import QTest
from PySide6.QtWidgets import QApplication, QScrollArea
from client_app import ClientWindow
from client_call_ui import call_presentation
from client_controller import DesktopController
from client_fixtures import FakeCall, fake_router
from client_oath_panel import OathDialog, OathStatus


class CallDesign(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.app = QApplication.instance() or QApplication([])
        cls.app.setQuitOnLastWindowClosed(False)

    def setUp(self):
        self.folder = tempfile.TemporaryDirectory()
        self.controller = DesktopController(self.folder.name,router=fake_router()[0],call_factory=FakeCall)
        self.window = ClientWindow(self.controller,desktop=True)
        self.window.timer.stop(); self.window.motion_timer.stop()
        self.window.codex.start = lambda:None
        self.pane = self.window.settings_pane.memory_page

    def tearDown(self):
        self.controller.close().result(5)
        self.window.settings_window.hide(); self.window.close()
        self.app.processEvents()
        self.folder.cleanup()

    def test_state_priority_timer_and_independent_mutes(self):
        state = {**self.window.state,'call_requested':True,'active':True,'muted':False,'speaker_muted':True}
        view = call_presentation(state,125)
        self.assertEqual(view['timer'],'02:05')
        self.assertEqual(view['voice'],'麦克风开')
        self.assertEqual(view['text'],'扬声器关')
        view = call_presentation({**state,'muted':True},125)
        self.assertEqual(view['status'],'麦克风已静音')
        view = call_presentation({**state,'incoming':{'reason':'休息一下'},'voice_preparing':True})
        self.assertEqual((view['status'],view['timer'],view['detail']),('语音来电','等待接听','休息一下'))
        view = call_presentation({**state,'microphone_error':'设备丢失','muted':False})
        self.assertEqual(view['status'],'麦克风不可用')
        self.assertIn('权限',view['detail'])

    def test_call_controls_report_audio_state_and_video_speaker_routes_correctly(self):
        self.controller.start_call().result(3)
        self.window.state = self.controller.snapshot()
        self.window.refresh_call_controls()
        self.assertEqual(self.window.voice_button.accessibleName(),'静音')
        self.assertEqual(self.window.text_button.accessibleName(),'静音扬声器')
        self.window.video_call = True
        with patch.object(self.window,'desktop',False),patch.object(self.window,'text') as navigate:
            self.window.text_or_later()
            self.controller.executor.submit(lambda:None).result(3)
            navigate.assert_not_called()
        self.assertTrue(self.controller.snapshot()['speaker_muted'])
        self.assertFalse(self.controller.snapshot()['muted'])
        self.window.state = self.controller.snapshot(); self.window.refresh_call_controls()
        self.assertEqual(self.window.text_button.accessibleName(),'恢复扬声器')

    def test_memory_cards_keep_actions_targeted_and_delete_requires_confirmation(self):
        self.controller.memory.save('我喜欢热茶。','preference')
        self.controller.memory.save('<b>只按普通文本显示</b>','fact')
        self.pane.refresh(force=True)
        self.assertEqual(len(self.pane.memory_cards),2)
        card = self.pane.memory_cards[0]
        self.assertEqual(card.content.textFormat(),Qt.TextFormat.PlainText)
        self.assertFalse(card.revealed)
        card.edit_button.setFocus(); card.reveal(True)
        card.edit_button.click()
        self.assertEqual(self.pane.edit_id,card.record_id)
        self.assertIs(self.pane.stack.currentWidget(),self.pane.editor)
        card.delete_button.click()
        self.assertEqual(self.pane.delete_id,card.record_id)
        self.assertIs(self.pane.stack.currentWidget(),self.pane.confirmation)
        self.assertEqual(len(self.controller.memory.snapshot()['memories']),2)
        self.pane.delete_confirmed()
        self.pane.pending.result(3); self.pane.refresh()
        self.assertEqual(len(self.controller.memory.snapshot()['memories']),1)
        self.assertNotEqual(self.pane.memory_cards[0].record_id,card.record_id)

    def test_card_limit_preserves_all_records_and_pending_disables_actions(self):
        for i in range(7): self.controller.memory.save(f'记忆条目 {i}','fact')
        self.pane.refresh(force=True)
        self.assertEqual(len(self.pane.memory_cards),5)
        self.assertIn('7',self.pane.count_label.text())
        self.pane.run(lambda:self.controller.configure_memory(auto_memory=False))
        self.assertTrue(all(not card.edit_button.isEnabled() for card in self.pane.memory_cards))
        self.pane.pending.result(3); self.pane.refresh()
        self.assertEqual(len(self.controller.memory.snapshot()['memories']),7)
        self.pane.manage_records()
        self.assertIn('7',self.pane.record_position.text())
        self.pane.status_label.clear()
        self.assertTrue(self.pane.status_label.isHidden())

    def test_layout_and_focus_at_minimum_size_in_both_themes(self):
        for theme in ('light','dark'):
            self.window.apply_theme(theme)
            self.window.open_call(); QTest.qWait(260)
            self.window.resize(248,460); self.window.show(); self.app.processEvents()
            for control in (self.window.voice_button,self.window.end_button,self.window.text_button):
                self.assertTrue(self.window.rect().contains(control.geometry()))
            self.assertFalse(self.window.grab().isNull())
        self.controller.memory.save('测试记忆','fact'); self.pane.refresh(force=True)
        self.window.settings_window.show()
        self.window.settings_pane.stack.setCurrentWidget(self.pane)
        self.pane.show_home(); QTest.qWait(260)
        card=self.pane.memory_cards[0]
        self.pane.home.findChild(QScrollArea).ensureWidgetVisible(card)
        card.edit_button.setFocus(); self.app.processEvents()
        self.assertTrue(card.revealed)
        self.assertTrue(card.rect().contains(card.edit_button.geometry()))
        self.assertTrue(card.rect().contains(card.delete_button.geometry()))

    def test_oath_status_is_hidden_when_empty_and_readable_on_video(self):
        status = OathStatus()
        status.setText('保存失败，请重试')
        self.assertFalse(status.isHidden())
        status.setText('')
        self.assertTrue(status.isHidden())
        status.close()
        dialog=OathDialog(self.window)
        dialog.timer.stop(); dialog.open_animation.stop()
        original=dialog.styleSheet()
        for theme in ('light','dark'):
            self.window.apply_theme(theme)
            self.assertEqual(dialog.styleSheet(),original)
            self.assertIn('color:#FFFFFF',dialog.status.styleSheet())
        dialog.reject()


if __name__=='__main__': unittest.main()
