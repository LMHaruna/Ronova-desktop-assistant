"""Exercise the desktop chat route without logging in or consuming quota."""
from pathlib import Path
from tempfile import TemporaryDirectory
import unittest
from unittest.mock import patch

from PySide6.QtWidgets import QApplication
from PySide6.QtTest import QTest
from client_app import ClientWindow
from client_controller import DesktopController
from client_store import Preferences
from client_calls import CallPlanner
from client_companion import SemanticAnalyzer
from client_codex_chat import CodexChat
from client_fixtures import FakeCall, FakeAnalyzer
from test_model_providers import SynthFixture


class StartupRouteTests(unittest.TestCase):
    def test_workspace_login_without_qwen_key_after_reset(self):
        with TemporaryDirectory() as tmp, patch('client_models.environment',return_value=''), \
                patch('client_controller.LocalVoice',return_value=SynthFixture()):
            home = Path(tmp)/'data/codex'
            home.mkdir(parents=True)
            (home/'auth.json').write_text('{}')
            for expected in ('codex','qwen'):
                controller = DesktopController(Path(tmp),call_factory=FakeCall,analysis_factory=lambda *_:FakeAnalyzer())
                try:
                    self.assertEqual(controller.router.selected,expected)
                    self.assertEqual(controller.preferences.engine,expected)
                finally:
                    controller.close().result(5)
                Preferences(engine='qwen').save(controller.preferences_path)


class CodexChatTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.app = QApplication.instance() or QApplication([])

    def setUp(self):
        tmp = TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.synth = SynthFixture()
        self.enterContext(patch('client_controller.LocalVoice',return_value=self.synth))
        self.http = self.enterContext(patch('requests.Session.post',side_effect=AssertionError('API fallback')))
        self.enterContext(patch('client_models.environment',return_value='fixture'))
        self.c = DesktopController(Path(tmp.name),call_factory=FakeCall,analysis_factory=lambda *_:FakeAnalyzer())
        self.window = ClientWindow(self.c,desktop=True)
        self.window.show()
        self.app.processEvents()
        self.server = self.window.codex
        self.pane = self.window.settings_pane
        self.server.connected = True
        self.server.account = {'type':'chatgpt'}
        self.calls = []
        self.server.call = self.rpc
        self.server.account_changed.emit()
        self.pane.choose_chat_model('other-model','low')
        self.pane.pending.result(4)
        self.pane.refresh()
        self.pane.choose_chat_model('other-model','high')
        self.pane.pending.result(4)
        self.pane.refresh()
        self.assertEqual(self.c.router.selected,'codex')

    def tearDown(self):
        self.c.close().result(5)
        self.window.close()
        self.app.processEvents()
        self.http.assert_not_called()

    def rpc(self, method, params, callback, **kwargs):
        self.calls.append((method,params))
        if method=='model/list':
            second = 'cursor' in params
            entry = dict(model='other-model' if second else 'gpt-6.2-sol',
                         supportedReasoningEfforts=[dict(reasoningEffort=e) for e in ('low','high')])
            callback(dict(data=[entry],nextCursor=None if second else 'next'),'')
        elif method=='thread/start':
            callback(dict(thread=dict(id='chat')),'')
        elif method=='turn/start':
            callback(dict(turn=dict(id='turn')),'')
        else:
            callback({},'')

    def wait(self, condition):
        for _ in range(200):
            if condition():
                return
            QTest.qWait(10)
        self.fail('timeout')

    def start_turn(self):
        turn = self.c.submit('你好').result(3)
        self.wait(lambda:'turn/start' in dict(self.calls))
        return turn

    def test_shared_login_and_final_only_local_speech(self):
        self.assertIs(self.c.codex_bridge.server,self.server)
        saved = Preferences.load(self.c.preferences_path)
        self.assertEqual((saved.engine,saved.codex_model,saved.codex_effort),('codex','other-model','high'))
        turn = self.start_turn()
        params = dict(self.calls)
        self.assertTrue(params['thread/start']['ephemeral'])
        self.assertEqual(params['turn/start']['effort'],'high')
        self.assertEqual(params['turn/start']['model'],'other-model')
        for thread,phase,text in [('work','final_answer','工作区内容'),('chat','commentary','过程'),
                                  ('chat','final_answer','凡人，先歇一会儿。')]:
            self.server.event.emit('item/completed',dict(threadId=thread,item=dict(type='agentMessage',phase=phase,text=text)))
        self.server.event.emit('turn/completed',dict(threadId='chat',turn=dict(status='completed')))
        self.wait(turn.done.is_set)
        self.assertEqual(''.join(self.synth.spoken),'凡人，先歇一会儿。')
        self.assertEqual(self.c.records()[-1]['backend'],'codex')
        self.assertIn('thread/unsubscribe',dict(self.calls))
        for helper in (CallPlanner,SemanticAnalyzer):
            client = helper('codex',self.c.chat_config('codex'))
            self.assertIsInstance(client.client,CodexChat)
            client.close()

    def test_provider_slider_updates_saved_request_configuration(self):
        slider,_,choices = self.pane.reasoning_sliders['deepseek']
        slider.setValue(next(i for i,(key,_) in enumerate(choices) if key=='max'))
        self.pane.pending.result(4)
        self.pane.refresh()
        self.assertEqual(Preferences.load(self.c.preferences_path).deepseek_effort,'max')
        self.assertEqual(self.c.chat_config('deepseek').generation_options(512)['reasoning_effort'],'max')

    def test_chat_picker_contains_workspace_reasoning_slider(self):
        from PySide6.QtWidgets import QMenu
        from client_workspace_controls import ModelPicker
        menu = QMenu(self.pane)
        self.pane.chat_model_menu(menu)
        picker = menu.actions()[0].defaultWidget()
        self.assertIsInstance(picker,ModelPicker)
        self.assertEqual(picker.selected,'other-model')
        picker.slider.setValue(0)
        self.pane.pending.result(4)
        self.pane.refresh()
        self.assertEqual(self.c.preferences.codex_effort,'low')

    def test_login_continues_after_cold_start(self):
        from client_codex import CodexAppServer
        with TemporaryDirectory() as directory:
            server = CodexAppServer(Path(directory))
            with patch.object(server,'start') as start:
                server.login()
                start.assert_called_once()
                self.assertTrue(server.login_requested)
            with patch.object(server,'send',return_value=True), patch.object(server,'read_account'), patch.object(server,'call') as call:
                server.initialized({},'')
                self.assertEqual(call.call_args.args[:2],('account/login/start',{'type':'chatgpt'}))
                self.assertFalse(server.login_requested)
                self.assertTrue(server.login_busy)

    def test_cancel_only_own_turn(self):
        turn = self.start_turn()
        self.c.pipeline.cancel()
        self.wait(lambda:'turn/interrupt' in dict(self.calls))
        self.assertEqual(dict(self.calls)['turn/interrupt'],dict(threadId='chat',turnId='turn'))
        self.assertTrue(turn.cancel.is_set())
        self.assertFalse(self.synth.spoken)

    def test_disconnect_preserves_existing_history(self):
        chat = self.c.router.backends['codex'][0]
        before = list(chat.history)
        turn = self.start_turn()
        self.server.disconnected.emit('连接中断')
        self.wait(turn.done.is_set)
        self.assertEqual(turn.error,'连接中断')
        self.assertEqual(chat.history,before)
        self.assertFalse(self.synth.spoken)

    def test_provider_error_has_no_fallback_or_speech(self):
        turn = self.start_turn()
        self.server.event.emit('turn/completed',dict(threadId='chat',
                               turn=dict(status='failed',error=dict(message='额度不足'))))
        self.wait(turn.done.is_set)
        self.assertEqual(turn.error,'额度不足')
        self.assertFalse(self.synth.spoken)

    def test_reject_api_key_account(self):
        self.server.account = {'type':'apiKey'}
        self.server.account_changed.emit()
        turn = self.c.submit('你好').result(3)
        self.wait(turn.done.is_set)
        self.assertIn('ChatGPT',turn.error)
        self.assertNotIn('thread/start',dict(self.calls))
