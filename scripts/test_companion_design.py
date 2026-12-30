"""Companion chat layout and per-message actions with offline services."""
from tempfile import TemporaryDirectory
import time
import unittest
from unittest.mock import patch

from PySide6.QtCore import Qt
from PySide6.QtGui import QInputMethodEvent, QTextDocument
from PySide6.QtTest import QTest, QSignalSpy
from PySide6.QtWidgets import QApplication, QLabel

from client_app import ClientWindow
from client_controller import DesktopController
from client_fixtures import FakeCall, fake_router
from client_panels import PHONE_CSS_TEMPLATE


class CompanionDesign(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.app = QApplication.instance() or QApplication([])
        cls.app.setQuitOnLastWindowClosed(False)

    def setUp(self):
        self.directory = TemporaryDirectory()
        self.guards = [patch('client_models.environment',return_value='offline-fixture'),
                       patch('requests.sessions.Session.request',side_effect=AssertionError('No network')),
                       patch('voice_input.LiveMicrophone.start',side_effect=AssertionError('No microphone'))]
        for guard in self.guards: guard.start()
        router,self.chat,self.voice = fake_router()
        self.controller = DesktopController(self.directory.name,router=router,call_factory=FakeCall)
        self.window = ClientWindow(self.controller,desktop=True)
        self.window.timer.stop(); self.window.motion_timer.stop()
        self.window.show(); self.window.text()
        QTest.qWait(270)
        self.pane = self.window.text_pane
        self.history = self.pane.history

    def tearDown(self):
        self.controller.close().result(5)
        self.window.close()
        self.app.processEvents()
        self.directory.cleanup()
        for guard in reversed(self.guards): guard.stop()

    def render(self, rows):
        self.controller.records = lambda:rows
        self.pane.refresh()
        self.app.processEvents()
        QTest.qWait(30)

    def test_bubble_width_line_height_and_copy_keep_the_exact_text(self):
        text = 'Architecture_Structure_Detail_Review_2026_12_29.pdf\n<不要当作HTML>  保留两个空格'
        self.render([dict(id='long',user='检查文件',assistant=text,state='completed')])
        bubble = self.history._messages[('long',False)]['bubble']
        self.assertEqual(bubble.text(),text)
        maximum = round((self.history.viewport().width()-24)*.8)
        self.assertLessEqual(bubble.width(),maximum)
        self.assertGreater(bubble.maximumWidth(),217)
        document = QTextDocument()
        document.setHtml(QLabel.text(bubble))
        self.assertEqual(document.firstBlock().blockFormat().lineHeight(),155)
        self.assertIn('\u200b',document.toPlainText())
        bubble.setSelection(0,document.characterCount()-1)
        QTest.keyClick(bubble,Qt.Key.Key_C,Qt.KeyboardModifier.ControlModifier)
        self.assertEqual(QApplication.clipboard().text(),text)
        self.history.action_buttons['long']['copy'].click()
        self.assertEqual(QApplication.clipboard().text(),text)
        self.assertIn('border:0; font-size:15px',PHONE_CSS_TEMPLATE)
        for width,height in ((248,460),(620,1000)):
            self.window.resize(width,height)
            self.app.processEvents(); QTest.qWait(30)
            start = bubble.mapTo(self.history.viewport(),bubble.rect().topLeft())
            self.assertGreaterEqual(start.x(),0)
            self.assertLessEqual(start.x()+bubble.width(),self.history.viewport().width())

    def test_adjacent_messages_share_identity_and_long_gaps_show_time(self):
        now = time.time()-900
        rows = [dict(id=str(i),user='',assistant='第 %d 条消息' % i,state='completed',source='proactive',
                     created=now+delta,updated=now+delta) for i,delta in enumerate((0,30,630))]
        self.render(rows)
        first,second,third = (self.history._messages[(str(i),False)] for i in range(3))
        self.assertTrue(first['avatar'].isVisible())
        self.assertFalse(second['avatar'].isVisible())
        self.assertFalse(second['name'].isVisible())
        self.assertTrue(third['avatar'].isVisible())
        self.assertTrue(first['time'].isVisible())
        self.assertFalse(second['time'].isVisible())
        self.assertTrue(third['time'].isVisible())
        self.assertEqual(second['widget'].layout().contentsMargins().top(),6)
        self.assertEqual(first['avatar'].width(),32)

    def test_input_grows_scrolls_and_preserves_ime_commit(self):
        p = self.pane
        self.app.processEvents()
        self.assertGreaterEqual(p.composer.height(),44)
        self.assertLessEqual(p.composer.height(),48)
        self.assertLess(p.plus.x(),p.input.x())
        self.assertLess(p.input.geometry().right(),p.send.x())
        p.input.setPlainText('\n'.join('多行输入 %d' % i for i in range(20)))
        self.app.processEvents()
        self.assertEqual(p.input.height(),144)
        self.assertGreater(p.input.verticalScrollBar().maximum(),0)
        p.input.clear()
        p.input.setFocus()
        event = QInputMethodEvent('输入法候选',[])
        QApplication.sendEvent(p.input,event)
        sent = QSignalSpy(p.input.send_requested)
        QTest.keyClick(p.input,Qt.Key.Key_Return)
        self.assertEqual(sent.count(),0)
        commit = QInputMethodEvent(); commit.setCommitString('已确认')
        QApplication.sendEvent(p.input,commit)
        self.assertEqual(p.input.toPlainText(),'已确认')
        with patch.object(self.window,'submit_phone_text') as submit:
            QTest.keyClick(p.input,Qt.Key.Key_Return)
            submit.assert_called_once_with('已确认')
        self.assertEqual(sent.count(),1)
        self.app.processEvents()
        self.assertLessEqual(p.composer.height(),48)

    def test_actions_reveal_for_keyboard_and_stop_tracks_playback_owner(self):
        self.render([dict(id='one',user='问题',assistant='回答',state='completed')])
        message = self.history._messages[('one',False)]['widget']
        copy = self.history.action_buttons['one']['copy']
        message.reveal(False)
        self.window.activateWindow()
        copy.setFocus(Qt.FocusReason.TabFocusReason)
        self.app.processEvents()
        self.assertTrue(message.revealed)
        self.assertFalse(self.history.action_buttons['one']['stop'].isVisible())
        self.window.state.update(playing=True,playback_record_id='one',busy=False)
        self.history.sync_actions(self.controller.records())
        self.assertTrue(self.history.action_buttons['one']['stop'].isVisible())
        self.assertFalse(self.history.action_buttons['one']['replay'].isVisible())
        self.assertTrue(self.history.activity.isActive())
        button = self.history.action_buttons['one']['stop']
        QTest.qWait(150)
        self.assertGreater(button.phase,0)
        self.window.state.update(playing=False,playback_record_id=None)
        self.history.sync_actions(self.controller.records())
        self.assertFalse(self.history.activity.isActive())

    def test_pending_status_and_composer_stop_do_not_start_audio(self):
        self.render([dict(id='run',user='问题',assistant='',state='pending')])
        status = self.history._messages[('run',False)]['status']
        before = status.text()
        QTest.qWait(400)
        self.assertNotEqual(status.text(),before)
        self.window.state.update(responding=True,busy=False)
        self.pane.update_send()
        self.assertTrue(self.pane.stop.isVisible())
        self.assertFalse(self.pane.send.isVisible())
        with patch.object(self.controller,'cancel') as cancel:
            self.pane.stop.click()
            cancel.assert_called_once()
        self.assertEqual(self.chat.calls,0)
        self.assertFalse(self.voice.replayed)

    def test_regenerate_adds_a_new_reply_without_overwriting_the_original(self):
        # Restore the real store-backed records method after synthetic UI fixtures.
        self.controller.store.begin('original','qwen','原来的问题')
        self.controller.store.update('original','保留这条原回复','completed')
        self.controller.regenerate('original').result(3)
        self.assertTrue(self.controller.pipeline.wait_finished(3))
        self.controller.poll()
        rows = self.controller.records()
        self.assertEqual(len(rows),2)
        self.assertEqual(rows[0]['assistant'],'保留这条原回复')
        self.assertEqual(rows[1]['user'],'原来的问题')
        self.assertNotEqual(rows[0]['id'],rows[1]['id'])
        with self.assertRaises(ValueError): self.controller.regenerate('missing')
        self.assertEqual(self.chat.calls,1)


if __name__ == '__main__':
    unittest.main()
