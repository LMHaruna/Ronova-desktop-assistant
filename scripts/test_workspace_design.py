"""Workspace layout, accessibility and file-reading regressions without services."""
import json
from pathlib import Path
from tempfile import TemporaryDirectory
import unittest
from unittest.mock import patch

from PySide6.QtCore import QPoint, Qt
from PySide6.QtGui import QPixmap
from PySide6.QtTest import QTest
from PySide6.QtWidgets import QApplication, QTabBar

from client_codex import CodexAppServer
from client_theme import set_theme
from client_workspace import WorkspacePane, WorkspaceTurn, WorkspaceMessage
from client_workspace_code import CodePreview
from client_workspace_history import ActionButton
from client_workspace_window import WorkspaceWindow


class WorkspaceDesign(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.app = QApplication.instance() or QApplication([])

    def setUp(self):
        self.directory = TemporaryDirectory()
        self.addCleanup(self.directory.cleanup)
        self.server = CodexAppServer(Path(self.directory.name)/'codex')
        self.addCleanup(self.server.close)
        self.pane = WorkspacePane(QPixmap(), '', lambda: None, self.server, lambda: None)
        self.pane.resize(920,700)
        self.pane.show()
        self.addCleanup(self.pane.close)
        self.app.processEvents()

    def test_auto_artwork_and_explicit_preference_survive_restart(self):
        p = self.pane
        QTest.qWait(250)
        self.assertGreater(p.backdrop.opacity,0)
        p.input.setPlainText('草稿')
        QTest.qWait(250)
        self.assertLess(p.backdrop.opacity,.10)
        p.active_chat.turns.append(WorkspaceTurn('阅读代码',state='done'))
        p.render_history()
        QTest.qWait(250)
        self.assertAlmostEqual(p.backdrop.opacity,0,places=2)
        p.set_artwork_preference('always')
        QTest.qWait(250)
        self.assertGreater(p.backdrop.opacity,0)
        self.assertEqual(json.loads(p.project_preferences.read_text(encoding='utf-8'))['artwork'],'always')
        second = WorkspacePane(QPixmap(), '', lambda: None, self.server, lambda: None)
        self.addCleanup(second.close)
        self.assertEqual(second.artwork_preference,'always')
        p.set_artwork_preference('hidden')
        QTest.qWait(250)
        self.assertAlmostEqual(p.backdrop.opacity,0,places=2)

    def test_composer_grows_shrinks_and_keeps_the_same_origin(self):
        p = self.pane
        p.input.clear()
        self.app.processEvents()
        empty_height = p.composer.height()
        self.assertLessEqual(empty_height,100)
        origin = p.input.pos()
        p.input.setPlainText('\n'.join('第 %d 行' % i for i in range(30)))
        self.app.processEvents()
        self.assertEqual(p.input.height(),180)
        self.assertGreater(p.input.verticalScrollBar().maximum(),0)
        p.input.clear()
        self.app.processEvents()
        self.assertEqual(p.composer.height(),empty_height)
        p.set_docked(True)
        p.resize(360,700)
        self.app.processEvents()
        self.assertEqual(p.input.pos(),origin)
        self.assertLessEqual(p.composer.height(),100)
        p.input.setFocus()
        self.app.processEvents()
        self.assertTrue(p.composer.property('editing'))

    def test_tasks_fold_and_actions_remain_keyboard_accessible(self):
        turn = WorkspaceTurn('检查文件',state='failed',items={
            'command':{'type':'commandExecution','command':'example command','status':'failed',
                       'exitCode':1,'aggregatedOutput':'Failure details'},
            'answer':{'type':'agentMessage','text':'请检查文件路径。'}})
        self.pane.active_chat.turns.append(turn)
        self.pane.render_history()
        self.app.processEvents()
        row = self.pane.history.rows[turn]
        self.assertFalse(row.task_details.detail.isVisible())
        self.assertIn('失败',row.task_details.button.text())
        row.task_details.button.click()
        self.assertIn('Failure details',row.task_details.detail.toPlainText())
        button = row.reply_actions.findChild(ActionButton)
        self.pane.activateWindow()
        button.setFocus(Qt.FocusReason.TabFocusReason)
        self.app.processEvents()
        self.assertTrue(row.reply_actions.revealed)
        button.click()
        self.assertEqual(QApplication.clipboard().text(),'请检查文件路径。')

    def test_code_preview_scrolls_and_closes_without_changing_chat(self):
        path = Path(self.directory.name)/'带有较长名称的项目源文件.py'
        path.write_text('import json\n'+'\n'.join('print("中文", %d)' % i for i in range(130)),encoding='utf-8')
        p = self.pane
        chat = p.active_chat
        p.input.setPlainText('保留草稿')
        self.assertTrue(p.preview.open_file(path))
        p.preview_motion.setCurrentTime(p.preview_motion.duration())
        QTest.qWait(70)
        page = p.preview.currentWidget()
        self.assertIsInstance(page.text,CodePreview)
        self.assertGreater(page.text.verticalScrollBar().maximum(),0)
        self.assertTrue(p.split.handle(1).isEnabled())
        for theme in ('light','dark','light'):
            set_theme(theme)
            p.refresh_workspace_theme()
            self.app.processEvents()
            self.assertEqual(page.text.blockCount(),131)
        self.assertGreater(len(page.text.document().firstBlock().layout().formats()),0)
        button = p.preview.tabBar().tabButton(0,QTabBar.ButtonPosition.RightSide)
        button.click()
        self.app.processEvents()
        self.assertFalse(p.preview.isVisible())
        self.assertIs(p.active_chat,chat)
        self.assertEqual(p.input.toPlainText(),'保留草稿')

    def test_regenerate_forks_and_preserves_original_draft_and_supplements(self):
        p = self.pane
        original = p.active_chat
        original.thread_id = 'original'
        turn = WorkspaceTurn('原问题',state='done',codex_id='target',
                             supplements=[WorkspaceMessage('补充要求')],items={
                                 'reply':{'type':'agentMessage','text':'原回复'}})
        original.turns.append(turn)
        p.input.setPlainText('未发送的草稿')
        p.render_history()
        self.app.processEvents()
        with patch.object(self.server,'call') as call, patch.object(p,'start_codex',return_value=True) as start:
            p.history.rows[turn].regenerate.click()
            method,params,callback = call.call_args.args
            self.assertEqual((method,params['threadId'],params['beforeTurnId']),
                             ('thread/fork','original','target'))
            callback({'thread':{'id':'new-branch'}},None)
            self.assertEqual(original.turns,[turn])
            self.assertEqual(original.draft,'未发送的草稿')
            self.assertEqual(start.call_args.args[0].question,'原问题\n\n补充要求')
            self.assertEqual(p.active_chat.thread_id,'new-branch')
            self.assertTrue(p.active_chat.item.toolTip(0).endswith('（重新生成）'))

    def test_wide_reading_width_and_invisible_resize_grip(self):
        p = self.pane
        turn = WorkspaceTurn('长问题 '*80,state='done',items={'reply':{'type':'agentMessage','text':'回复 '*80}})
        p.active_chat.turns.append(turn)
        p.resize(1600,900)
        p.render_history()
        QTest.qWait(50)
        row = p.history.rows[turn]
        self.assertLessEqual(row.width(),790)
        self.assertLessEqual(row.bubble.width(),round(row.width()*.75))
        window = WorkspaceWindow(p,lambda panel: panel.hide())
        self.addCleanup(window.hide)
        window.show()
        self.app.processEvents()
        self.assertFalse(window.grip.isVisible())
        self.assertTrue(window.resize_edges(QPoint(window.width()-2,window.height()-2)))
        window.toggle_maximized()
        self.assertTrue(window.isMaximized())
        window.toggle_maximized()
        self.assertFalse(window.isMaximized())


if __name__ == '__main__':
    unittest.main()
