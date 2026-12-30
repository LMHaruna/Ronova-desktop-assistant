"""Exercise the workspace against a local JSONL App Server fixture."""
import json
import os
from pathlib import Path
import sys
from tempfile import TemporaryDirectory
import time
import unittest
from unittest.mock import patch
from zipfile import ZipFile

from PySide6.QtCore import QDateTime, QEvent, QMimeData, QPoint, QPointF, QRect, Qt, QUrl
from PySide6.QtGui import QColor, QDragEnterEvent, QDragLeaveEvent, QDropEvent, QEnterEvent, QHelpEvent, QImage, QMouseEvent, QPixmap, QTextCursor
from PySide6.QtTest import QTest
from PySide6.QtWidgets import QApplication, QCheckBox, QComboBox, QDialog, QLineEdit, QMenu, QMessageBox, QPushButton

from client_codex import CodexAppServer
from client_markup import Mark
from client_tool_library import discover_library
from client_workspace import CodexQuestionChoices, CodexRun, Picture, USER_INPUT_REQUEST, WorkspacePane, WorkspaceTurn
from client_workspace_history import WorkspaceHistory
from client_workspace_preview import WorkspacePreview
from client_workspace_window import WorkspaceWindow
from client_shell import DesktopLauncher
from types import SimpleNamespace


SERVER = '''
import json, os, sys
from pathlib import Path

history = Path(os.environ['CODEX_HOME']) / 'fixture.json'
archived_history = history.with_name('fixture-archived.json')
signed_in = history.exists()
thread = {}
turns = []
counter = 0
mode = 'default'

def emit(**message):
    print(json.dumps(message), flush=True)

def event(method, **params):
    emit(method=method, params=params)

for line in sys.stdin:
    msg = json.loads(line)
    method, request = msg.get('method'), msg.get('id')
    params = msg.get('params', {})
    if request is None:
        continue
    result = {}
    if method == 'initialize':
        assert params['capabilities']['experimentalApi'] is True
    elif method == 'account/read':
        result = {'account': {'type':'chatgpt'} if signed_in else None}
    elif method == 'account/login/start':
        assert params == {'type':'chatgpt'}
        emit(id=request,result={'loginId':'test-login','authUrl':'https://auth.openai.com/fixture'})
        signed_in = True
        event('account/login/completed',loginId='test-login',success=True)
        continue
    elif method == 'account/rateLimits/read':
        assert signed_in
        result = {'rateLimits': {'limitId':'codex_other',
                                'primary':{'usedPercent':90,'windowDurationMins':300}},
                  'rateLimitsByLimitId': {'codex': {'limitId':'codex',
                      'primary':{'usedPercent':28,'windowDurationMins':300,'resetsAt':1795608000},
                      'secondary':{'usedPercent':40,'windowDurationMins':10080,'resetsAt':1796126400}}}}
    elif method == 'model/list':
        result = {'data':[
            {'model':'fixture-default','displayName':'Fixture Default','isDefault':True,
             'defaultReasoningEffort':'medium','supportedReasoningEfforts':[{'reasoningEffort':'medium'}]},
            {'model':'fixture-vision','displayName':'Fixture Vision','inputModalities':['text','image'],
             'defaultReasoningEffort':'high','supportedReasoningEfforts':[
                 {'reasoningEffort':'high'},{'reasoningEffort':'xhigh'}]}]}
    elif method == 'thread/list':
        data = []
        if params.get('archived'):
            if archived_history.exists():
                data.append(json.loads(archived_history.read_text(encoding='utf-8'))[0])
        elif history.exists():
            thread, turns = json.loads(history.read_text(encoding='utf-8'))
            data.append(thread)
        result = {'data':[record for record in data if not params.get('cwd') or params['cwd'] == record['cwd']]}
    elif method == 'thread/turns/list':
        assert params['itemsView'] == 'full'
        stored_turns = turns
        if archived_history.exists():
            archived_thread, archived_turns = json.loads(archived_history.read_text(encoding='utf-8'))
            if params['threadId'] == archived_thread['id']:
                stored_turns = archived_turns
        result = {'data':list(reversed(stored_turns))}
    elif method in ('thread/start','thread/resume'):
        assert signed_in and params['approvalPolicy'] == 'on-request'
        assert not {'baseInstructions', 'developerInstructions', 'personality'} & params.keys()
        if method == 'thread/start':
            thread = {'id':'thread-fixture','cwd':params['cwd'],'preview':'检查截图',
                      'model':params.get('model'),'approvalsReviewer':params['approvalsReviewer']}
        result = {'thread':thread}
    elif method == 'turn/start':
        assert params['cwd'] == thread['cwd']
        assert not {'baseInstructions', 'developerInstructions', 'personality'} & params.keys()
        assert params['sandboxPolicy']['networkAccess'] is False
        assert params['model'] == 'fixture-vision' and params['effort'] == 'xhigh'
        collaboration = params.get('collaborationMode')
        if collaboration:
            assert collaboration['settings'] == {'model':'fixture-vision','reasoning_effort':'xhigh',
                                                 'developer_instructions':None}
            mode = collaboration['mode']
        if params['input'][0]['text'] == '制定修改计划':
            assert mode == 'plan'
            assert params['approvalPolicy'] == 'never' and params['approvalsReviewer'] == 'user'
            assert params['sandboxPolicy']['type'] == 'readOnly'
            turn = {'id':'planning','status':'inProgress','items':[]}
            keys = {'threadId':thread['id'],'turnId':turn['id']}
            emit(id=request,result={'turn':turn})
            emit(id='questions',method='item/tool/requestUserInput',params={**keys,'itemId':'questions',
                 'questions':[{'id':'scope','header':'范围','question':'要处理哪个部分？',
                               'options':[{'label':'界面','description':'只处理界面'},
                                          {'label':'文档','description':'只处理文档'}]}]})
            continue
        assert mode == 'default'
        if params['approvalPolicy'] == 'never':
            assert params['sandboxPolicy']['type'] == 'readOnly'
            assert params['approvalsReviewer'] == 'user'
            turn = {'id':'read-only','status':'inProgress','items':[]}
            emit(id=request,result={'turn':turn})
            turn.update(status='completed',items=[{'type':'agentMessage','id':'read','text':'只读模式完成'}])
            event('turn/completed',threadId=thread['id'],turn=turn)
            continue
        assert params['sandboxPolicy']['writableRoots'] == [thread['cwd']]
        thread['reasoningEffort'] = params['effort']
        counter += 1
        turn = {'id':f'turn-{counter}','status':'inProgress',
                'items':[{'type':'userMessage','id':'input','content':params['input']}]}
        keys = {'threadId':thread['id'],'turnId':turn['id']}
        item = {'type':'commandExecution','id':'command','command':'Get-Location',
                'cwd':thread['cwd'],'status':'inProgress'}
        turn['items'].append(item)
        event('turn/started',threadId=thread['id'],turn=turn)
        emit(id=request,result={'turn':turn})
        event('item/started',**keys,item=item)
        emit(id='approval',method='item/commandExecution/requestApproval',
             params={**keys,'itemId':'command','command':item['command'],'cwd':item['cwd']})
        continue
    elif method == 'turn/steer':
        assert set(params) == {'threadId','expectedTurnId','input'}
        assert params['threadId'] == keys['threadId'] and params['expectedTurnId'] == keys['turnId']
        assert turn['status'] == 'inProgress'
        if params['input'][0]['text'] == '测试未送达':
            emit(id=request,error={'code':-32602,'message':'当前任务无法接收补充'})
            continue
        if params['input'][0]['text'] == '测试任务刚结束':
            turn['status'] = 'completed'
            event('turn/completed',threadId=thread['id'],turn=turn)
            emit(id=request,error={'code':-32602,'message':'无正在执行的任务'})
            continue
        message = {'type':'userMessage','id':f'supplement-{request}','content':params['input']}
        turn['items'].append(message)
        result = {'turnId':turn['id']}
    elif request == 'questions':
        assert msg['result'] == {'answers':{'scope':{'answers':['界面']}}}
        event('serverRequest/resolved',threadId=thread['id'],requestId=request)
        emit(id='multiple-question',method='item/tool/requestUserInput',params={**keys,'itemId':'multiple-question',
             'questions':[{'id':'checks','header':'检查','question':'要检查哪些内容？','multiSelect':True,
             'options':[{'label':'配色'},{'label':'快捷键'},{'label':'文档'}]}]})
        continue
    elif request == 'multiple-question':
        assert msg['result'] == {'answers':{'checks':{'answers':['配色','快捷键']}}}
        event('serverRequest/resolved',threadId=thread['id'],requestId=request)
        emit(id='text-question',method='item/tool/requestUserInput',params={**keys,'itemId':'text-question',
             'questions':[{'id':'details','header':'说明','question':'还有什么要求？','options':None}]})
        continue
    elif request == 'text-question':
        assert msg['result'] == {'answers':{'details':{'answers':['保留原有快捷键']}}}
        event('serverRequest/resolved',threadId=thread['id'],requestId=request)
        event('item/plan/delta',**keys,itemId='plan',delta='第一步')
        turn['items'] = [{'type':'plan','id':'plan','text':'第一步：检查界面'}]
        turn['status'] = 'completed'
        event('turn/completed',threadId=thread['id'],turn=turn)
        continue
    elif request == 'approval':
        decision = msg['result']['decision']
        if decision == 'cancel':
            continue
        assert decision in ('accept','decline')
        item['status'] = 'completed' if decision == 'accept' else 'declined'
        if decision == 'accept':
            event('item/commandExecution/outputDelta',**keys,itemId='command',delta='cwd result')
            item['exitCode'] = 0
            item['aggregatedOutput'] = 'cwd result'
        event('item/completed',**keys,item=item)
        if decision == 'accept':
            patches = (
                ('patch-one','completed',('src/main.py','docs/说明.md')),
                ('patch-two','completed',('src/main.py',)),
                ('patch-rejected','declined',('rejected.txt',)),
            )
            for patch_id, status, paths in patches:
                change = {'type':'fileChange','id':patch_id,'status':status,
                          'changes':[{'path':path,'kind':{'type':'update'},'diff':''} for path in paths]}
                turn['items'].append(change)
                event('item/completed',**keys,item=change)
        answer = '处理完成' if decision == 'accept' else '操作已拒绝'
        event('item/agentMessage/delta',**keys,itemId='reply',delta=answer)
        turn['items'].append({'type':'agentMessage','id':'reply','text':answer})
        turn['status'] = 'completed'
        turns.append(turn)
        history.write_text(json.dumps([thread,turns]),encoding='utf-8')
        event('thread/tokenUsage/updated',**keys,tokenUsage={
            'last':{'totalTokens':1200},'total':{'totalTokens':44000},'modelContextWindow':8000})
        event('turn/completed',threadId=thread['id'],turn=turn)
        continue
    elif method == 'thread/compact/start':
        assert params == {'threadId':thread['id']}
        emit(id=request,result={})
        event('thread/tokenUsage/updated',threadId=thread['id'],turnId='compact',
              tokenUsage={'last':{'totalTokens':200},'modelContextWindow':8000})
        event('turn/completed',threadId=thread['id'],turn={'id':'compact','status':'completed','items':[]})
        continue
    elif method == 'thread/name/set':
        assert params['threadId'] == thread['id']
        thread['name'] = params['name']
        if history.exists():
            history.write_text(json.dumps([thread,turns]),encoding='utf-8')
        event('thread/name/updated',threadId=thread['id'],threadName=thread['name'])
    elif method == 'thread/delete':
        assert params == {'threadId':thread['id']}
        history.unlink()
        event('thread/deleted',threadId=thread['id'])
    elif method == 'turn/interrupt':
        assert params == keys
        turn['status'] = 'interrupted'
        emit(id=request,result={})
        event('turn/completed',threadId=thread['id'],turn=turn)
        continue
    emit(id=request,result=result)
'''


class CodexWorkspaceTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.app = QApplication.instance() or QApplication([])

    def test_edit_message_forks_before_original_turn_and_preserves_original(self):
        with TemporaryDirectory() as directory:
            root = Path(directory)
            project = root/'project'
            project.mkdir()
            server = CodexAppServer(root/'codex')
            pane = WorkspacePane(QPixmap(), '', lambda: None, server, lambda: None)
            self.addCleanup(server.close)
            self.addCleanup(pane.close)
            pane.add_project(project)
            chat = pane.active_chat
            chat.thread_id = 'original'
            pane.codex_chats['original'] = chat
            previous = WorkspaceTurn('先前消息',state='done',codex_id='previous')
            turn = WorkspaceTurn('原消息',state='done',codex_id='target')
            chat.turns = [previous,turn]
            pane.render_history()
            with patch.object(server,'call') as call, patch.object(pane,'start_codex',return_value=True) as start:
                pane.edit_sent_message(turn,turn,'修改后的消息')
                method, params, callback = call.call_args.args
                self.assertEqual(method,'thread/fork')
                self.assertEqual(params['threadId'],'original')
                self.assertEqual(params['beforeTurnId'],'target')
                callback({'thread':{'id':'branch'}},None)
                self.assertEqual(chat.turns,[previous,turn])
                self.assertEqual(pane.active_chat.thread_id,'branch')
                self.assertEqual(pane.active_chat.turns,[previous])
                self.assertEqual(start.call_args.args[0].question,'修改后的消息')

    def wait(self, predicate):
        deadline = time.monotonic() + 6
        while not predicate() and time.monotonic() < deadline:
            QTest.qWait(10)
        self.assertTrue(predicate())

    @staticmethod
    def sidebar_mouse(viewport, kind, pos):
        left, none = Qt.MouseButton.LeftButton, Qt.MouseButton.NoButton
        button = none if kind == QEvent.Type.MouseMove else left
        buttons = none if kind == QEvent.Type.MouseButtonRelease else left
        QApplication.sendEvent(viewport,QMouseEvent(kind,QPointF(pos),QPointF(viewport.mapToGlobal(pos)),
                                                    button,buttons,Qt.KeyboardModifier.NoModifier))

    def test_workspace_drag_docks_folds_and_restores_the_same_chat(self):
        with TemporaryDirectory() as directory:
            server = CodexAppServer(Path(directory)/'codex')
            pane = WorkspacePane(QPixmap(),'',lambda: None,server,lambda: None)
            window = WorkspaceWindow(pane,lambda target: target.hide())
            window.show()
            self.addCleanup(window.hide)
            self.app.processEvents()
            area = window.screen().availableGeometry()
            window.resize(min(650,area.width()),min(550,area.height()))
            window.move(area.topLeft())
            floating_size = window.size()
            pane.input.setPlainText('保留正在编辑的草稿')
            project_path = Path(directory)/'second'
            project_path.mkdir()
            second = pane.add_project(project_path,select=False)

            def drag(offset, during=None):
                title = window.title_label
                origin = title.mapToGlobal(QPoint(30,15))
                for kind,global_position,button,buttons in (
                    (QEvent.Type.MouseButtonPress,origin,Qt.MouseButton.LeftButton,Qt.MouseButton.LeftButton),
                    (QEvent.Type.MouseMove,origin+offset,Qt.MouseButton.NoButton,Qt.MouseButton.LeftButton),
                    (QEvent.Type.MouseButtonRelease,origin+offset,Qt.MouseButton.LeftButton,Qt.MouseButton.NoButton),
                ):
                    event = QMouseEvent(kind,QPointF(title.mapFromGlobal(global_position)),QPointF(global_position),
                                        button,buttons,Qt.KeyboardModifier.NoModifier)
                    self.app.sendEvent(title,event)
                    if kind == QEvent.Type.MouseMove and during is not None:
                        during()
                self.app.processEvents()

            def check_outline():
                self.assertIsNone(window.docked_screen)
                self.assertTrue(window.dock_overlay.isVisible())
                self.assertIsNone(window.dock_overlay.frame)
                self.assertEqual(window.dock_overlay.geometry().topRight(),area.topRight())
                self.assertEqual(window.dock_overlay.geometry().bottomRight(),area.bottomRight())
                self.assertEqual(window.width(),floating_size.width())

            def wait_for_motion():
                self.assertIsNotNone(window.dock_overlay.frame)
                window.dock_motion.setCurrentTime(window.dock_motion.duration()//2)
                self.assertNotEqual(window.dock_overlay.frame_rect,window.dock_motion.startValue())
                self.assertNotEqual(window.dock_overlay.frame_rect,window.dock_motion.endValue())
                self.wait(lambda: not window.dock_overlay.isVisible())
                self.assertEqual(window.windowOpacity(),1.)

            drag(QPoint(max(30,area.width()-window.width()-10),0),check_outline)
            wait_for_motion()
            self.assertEqual(window.width(),area.width()//4)
            self.assertEqual(window.geometry().topRight(),area.topRight())
            self.assertEqual(window.geometry().bottomRight(),area.bottomRight())
            self.assertFalse(pane.preview.isVisible())
            self.assertLess(window.fold.geometry().right(),window.panel_rect().left())
            self.assertIsNone(window.findChild(QPushButton,'workDockProjects'))
            self.assertTrue(pane.project_picker.isVisible())
            self.assertFalse(pane.chat_picker.isVisible())
            self.assertFalse(pane.sidebar.isVisible())
            self.assertEqual(window.title_label.text(), '若娜瓦加班区')
            self.assertTrue(pane.quota.isVisible())
            self.assertGreater(pane.quota.mapToGlobal(QPoint()).y(), pane.composer.mapToGlobal(QPoint()).y() + pane.composer.height())
            self.assertEqual(pane.project_picker.toolTip(),'项目 · 未选项目')
            menu = pane.project_picker.menu()
            menu.aboutToShow.emit()
            next(action for action in menu.actions() if action.text() == 'second').trigger()
            self.assertIn('second',pane.project_picker.toolTip())
            self.assertTrue(pane.chat_picker.isVisible())
            self.assertIn('选择或新建聊天',pane.chat_picker.toolTip())
            self.assertFalse(pane.chat_title.isVisible())
            menu.aboutToShow.emit()
            self.assertTrue(next(action for action in menu.actions() if action.text() == 'second').isChecked())
            self.app.processEvents()
            alternate = pane.add_chat(second,'其他对话')
            chat_menu = pane.chat_picker.menu()
            chat_menu.aboutToShow.emit()
            next(action for action in chat_menu.actions() if action.text() == '其他对话').trigger()
            self.assertIs(pane.active_chat,alternate)
            self.assertIn('其他对话',pane.chat_picker.toolTip())
            pane.set_chat_title(alternate,'已更名对话')
            self.assertEqual(pane.chat_picker.toolTip(),'对话 · 已更名对话')
            menu.aboutToShow.emit()
            next(action for action in menu.actions() if action.text() == '未选项目').trigger()
            self.assertFalse(pane.chat_picker.isVisible())
            QTest.mouseClick(window.fold,Qt.MouseButton.LeftButton)
            self.assertTrue(window.collapsed)
            wait_for_motion()
            self.assertEqual(window.geometry().right(),area.right())
            self.assertEqual(window.size(),window.fold.size())
            self.assertFalse(pane.isVisible())
            QTest.mouseClick(window.fold,Qt.MouseButton.LeftButton)
            self.assertFalse(window.collapsed)
            wait_for_motion()
            self.assertEqual(pane.input.toPlainText(),'保留正在编辑的草稿')
            def check_floating_outline():
                self.assertIsNotNone(window.docked_screen)
                self.assertTrue(window.dock_overlay.isVisible())
                self.assertIsNone(window.dock_overlay.frame)
                self.assertEqual(window.dock_overlay.size(),floating_size)
                self.assertEqual(window.geometry().topRight(),area.topRight())

            drag(QPoint(-80,0),check_floating_outline)
            wait_for_motion()
            self.assertIsNone(window.docked_screen)
            self.assertEqual(window.size(),floating_size)
            self.assertFalse(pane.preview.isVisible())
            self.assertFalse(pane.project_picker.isVisible())
            self.assertFalse(pane.chat_picker.isVisible())
            self.assertIs(pane.quota.parentWidget(), pane.sidebar)

    def test_docked_pickers_rename_and_swipe_to_delete_within_the_selector(self):
        with TemporaryDirectory() as directory:
            root = Path(directory)
            server = CodexAppServer(root/'codex')
            pane = WorkspacePane(QPixmap(), '', lambda: None, server, lambda: None)
            window = WorkspaceWindow(pane,lambda target: target.hide())
            window.show()
            self.addCleanup(window.hide)
            self.addCleanup(server.close)
            project = pane.add_project(root/'project')
            first = pane.active_chat
            second = pane.add_chat(project,'另一个对话')
            window.dock(window.screen())
            self.app.processEvents()
            with patch.object(pane,'prompt_name',side_effect=['改名项目','改名对话']):
                for picker in (pane.project_picker,pane.chat_picker):
                    QTest.mouseDClick(picker,Qt.MouseButton.LeftButton,pos=picker.rect().center())
            self.assertEqual(project.text(0),'改名项目')
            self.assertEqual(first.item.text(0),'改名对话')
            picker = pane.chat_picker

            def start_drag():
                self.sidebar_mouse(picker,QEvent.Type.MouseButtonPress,picker.rect().center())
                self.sidebar_mouse(picker,QEvent.Type.MouseMove,picker.rect().center()+QPoint(0,25))
                self.assertFalse(pane.dock_trash.isVisible())
                self.sidebar_mouse(picker,QEvent.Type.MouseMove,picker.rect().center()+QPoint(-22,7))
                self.app.processEvents()
                self.assertTrue(pane.dock_trash.isVisible())
                self.assertTrue(pane.dock_context.rect().contains(pane.dock_trash.geometry()))
                self.assertTrue(pane.dock_delete_glass.isVisible())
                self.assertTrue(pane.dock_context.rect().contains(pane.dock_delete_glass.geometry()))
                self.assertEqual(pane.dock_delete_glass.width(),pane.dock_delete_glass.height())
                self.assertEqual(pane.dock_drag_preview.pos(),picker.pos()-QPoint(22,0))

            start_drag()
            self.sidebar_mouse(picker,QEvent.Type.MouseButtonRelease,picker.rect().center())
            self.assertEqual(project.childCount(),2)
            self.assertFalse(pane.dock_delete_glass.isVisible())
            self.assertFalse(picker.preview_active)
            start_drag()
            trash = pane.dock_trash.mapToGlobal(pane.dock_trash.rect().center())
            self.sidebar_mouse(picker,QEvent.Type.MouseButtonRelease,picker.mapFromGlobal(trash))
            self.assertIs(project.child(0),second.item)
            self.assertFalse(pane.dock_trash.isVisible())

    def test_docked_workspace_moves_avatar_left_and_restores_its_position(self):
        with TemporaryDirectory() as directory:
            server = CodexAppServer(Path(directory)/'codex')
            pane = WorkspacePane(QPixmap(), '', lambda: None, server, lambda: None)
            launcher = DesktopLauncher(SimpleNamespace(avatar=QPixmap()), Path('.'), ())
            window = WorkspaceWindow(pane, lambda target: target.hide(), launcher=launcher)
            try:
                window.show()
                launcher.show()
                screen = window.screen()
                area = screen.availableGeometry()
                avatar = launcher.avatar.geometry()
                overlap = QPoint(area.right() - avatar.right(), area.center().y() - avatar.center().y())
                launcher.move(overlap)
                window.dock(screen)
                self.assertEqual(pane.input.viewportMargins().top(),0)
                self.wait(lambda: launcher.avatar_motion.state() == launcher.avatar_motion.State.Running)
                self.wait(lambda: launcher.pos().x() < overlap.x() and
                          launcher.avatar_motion.state() == launcher.avatar_motion.State.Stopped)
                self.assertEqual(launcher.pos().y(), overlap.y())
                self.assertLess(launcher.avatar.geometry().translated(launcher.pos()).right(), window.geometry().left())
                launcher.move_avatar(overlap)
                self.assertFalse(launcher.avatar.geometry().translated(launcher.pos()).intersects(window.geometry()))
                window.set_collapsed(True)
                self.wait(lambda: launcher.workspace_panel.isNull())
                launcher.move_avatar(overlap)
                self.assertEqual(launcher.pos(), overlap)
                window.set_collapsed(False)
                self.wait(lambda: launcher.pos().x() < overlap.x())
                window.undock()
                self.wait(lambda: launcher.avatar_motion.state() == launcher.avatar_motion.State.Running)
                self.wait(lambda: launcher.pos() == overlap)
            finally:
                window.hide()
                launcher.close()
                server.close()

    def test_completed_project_outputs_update_the_docked_preview(self):
        with TemporaryDirectory() as directory:
            root = Path(directory)
            server = CodexAppServer(root/'codex')
            pane = WorkspacePane(QPixmap(),'',lambda: None,server,lambda: None)
            window = WorkspaceWindow(pane,lambda target: target.hide())
            window.show()
            self.addCleanup(window.hide)
            project = root/'project'
            project.mkdir()
            (project/'report.pdf').write_bytes(b'%PDF')
            report = project/'project summary.md'
            report.write_text('# 工作成果',encoding='utf-8')
            image = QImage(80,60,QImage.Format.Format_RGB32)
            image.fill(QColor('#ed2c53'))
            self.assertTrue(image.save(str(project/'result.png')))
            self.assertTrue(image.save(str(root/'outside-preview.png')))
            pane.add_project(project)
            window.dock(window.screen())
            self.app.processEvents()
            chat = pane.active_chat
            turn = WorkspaceTurn('生成预览',items={
                'reply':{'type':'agentMessage','text':'[外部预览图](../outside-preview.png) '
                                                     '[报告](project%20summary.md) [图片](result.png)'},
                'changes':{'type':'fileChange','status':'completed','changes':[
                    {'path':'result.png','kind':{'type':'add'}},
                    {'path':'deleted.txt','kind':{'type':'delete'}},
                ]},
            })
            chat.turns.append(turn)
            run = CodexRun(chat,turn,project,{})
            chat.request = run
            self.assertTrue(pane.preview.isHidden())
            self.assertFalse(pane.preview.findChildren(QComboBox))
            self.assertFalse(pane.preview.findChildren(QPushButton))
            pane.finish_codex(run,'done')
            self.assertTrue(pane.preview.isHidden())

            preview = WorkspaceTurn('制作预览图',items={
                'reply':{'type':'agentMessage','text':'**预览图**：[查看预览](result.png)'},
            })
            run = CodexRun(chat,preview,project,{})
            chat.turns.append(preview)
            chat.request = run
            pane.finish_codex(run,'done')
            self.app.processEvents()
            self.assertTrue(pane.preview.isVisible())
            self.assertEqual(pane.preview.image.pixelColor(0,0).name(),'#ed2c53')
            self.assertEqual(pane.preview_motion.state(),pane.preview_motion.State.Running)
            pane.preview_motion.setCurrentTime(60)
            self.assertGreater(pane.split.sizes()[1],0)
            self.assertLess(pane.split.sizes()[1],pane.split.height()//2)
            self.wait(lambda: pane.preview_motion.state() == pane.preview_motion.State.Stopped)
            upper,lower = pane.split.sizes()
            self.assertLessEqual(abs(upper-lower),max(5,upper//6))
            pane.input.setPlainText('保留聊天草稿')
            QTest.mouseDClick(pane.preview.currentWidget(),Qt.MouseButton.LeftButton)
            self.assertIs(pane.pages.currentWidget(),pane.editor)
            self.assertTrue(pane.preview.isHidden())
            self.assertFalse(pane.pictures)
            pane.editor.cancelled.emit()
            self.assertTrue(pane.preview.isVisible())
            self.assertFalse(pane.pictures)
            self.wait(lambda: pane.preview_motion.state() == pane.preview_motion.State.Stopped)

            QTest.mouseDClick(pane.preview.currentWidget(),Qt.MouseButton.LeftButton)
            self.app.processEvents()
            mark = Mark('line',((10,30),(70,30)))
            pane.editor.canvas.commit((mark,))
            done = pane.editor.done_button
            self.assertTrue(pane.editor.rect().contains(done.mapTo(pane.editor,done.rect().bottomRight())))
            QTest.mouseClick(done,Qt.MouseButton.LeftButton)
            self.assertIs(pane.pages.currentWidget(),pane.chat)
            self.assertTrue(pane.preview.isVisible())
            self.assertEqual(pane.input.toPlainText(),'保留聊天草稿')
            self.assertEqual(len(pane.pictures),1)
            self.assertEqual(pane.pictures[0].marks,(mark,))
            self.assertIsNone(chat.request)
            self.assertEqual(QImage(str(project/'result.png')).pixelColor(40,30).name(),'#ed2c53')

            image.fill(QColor('#2373b3'))
            self.assertTrue(image.save(str(project/'model-preview.png')))
            output = WorkspaceTurn('制作模型预览',items={
                'changes':{'type':'fileChange','status':'completed','changes':[
                    {'path':'model-preview.png','kind':{'type':'add'}},
                ]},
            })
            run = CodexRun(chat,output,project,{})
            chat.turns.append(output)
            chat.request = run
            pane.finish_codex(run,'done')
            self.assertTrue(pane.preview.isVisible())
            self.assertIn('model-preview.png',pane.preview.tabToolTip(pane.preview.currentIndex()))
            self.assertEqual(pane.preview.image.pixelColor(0,0).name(),'#2373b3')
            transition = pane.preview.currentWidget().image_transition
            self.assertEqual(transition.state(),transition.State.Running)

            later = WorkspaceTurn('生成 PDF',items={'reply':{'type':'agentMessage','text':'[预览](report.pdf)'}})
            run = CodexRun(chat,later,project,{})
            chat.turns.append(later)
            chat.request = run
            pane.finish_codex(run,'done')
            self.assertTrue(pane.preview.isHidden())
            self.assertTrue(pane.preview.image.isNull())

            bad_link = pane.history.rows[turn].answer
            bad_link.anchorClicked.emit(QUrl('../outside-preview.png'))
            self.assertTrue(pane.preview.isHidden())
            answer = pane.history.rows[preview].answer
            cursor = answer.document().find('查看预览')
            self.assertFalse(cursor.isNull())
            cursor.setPosition(cursor.selectionStart()+1)
            pane.history.ensureWidgetVisible(answer,0,10)
            self.app.processEvents()
            point = answer.cursorRect(cursor).center()
            self.assertEqual(answer.anchorAt(point),'result.png')
            QTest.mouseClick(answer.viewport(),Qt.MouseButton.LeftButton,pos=point)
            self.assertTrue(pane.preview.isVisible())
            self.assertEqual(pane.preview.image.pixelColor(0,0).name(),'#ed2c53')
            self.assertEqual(pane.preview_motion.state(),pane.preview_motion.State.Running)
            self.wait(lambda: pane.preview_motion.state() == pane.preview_motion.State.Stopped)
            window.undock()
            self.assertTrue(pane.preview.isVisible())
            self.assertEqual(pane.preview.image.pixelColor(0,0).name(),'#ed2c53')
            pane.new_chat(chat.item.parent())
            self.assertTrue(pane.preview.isHidden())

    def test_generated_file_hover_shows_path_and_opens_only_on_action(self):
        with TemporaryDirectory() as directory:
            root = Path(directory)
            project = root/'project'
            project.mkdir()
            report = project/'产物 1.pdf'
            report.write_bytes(b'%PDF')
            script = project/'工具.py'
            script.write_text('# 内容',encoding='utf-8')
            (root/'outside.pdf').write_bytes(b'%PDF')
            server = CodexAppServer(root/'codex')
            pane = WorkspacePane(QPixmap(), '', lambda: None, server, lambda: None)
            pane.resize(790,630)
            pane.show()
            self.addCleanup(server.close)
            self.addCleanup(pane.close)
            pane.add_project(project)
            turn = WorkspaceTurn('生成文件',state='done',items={
                'reply':{'type':'agentMessage','text':f'[查看报告]({report.as_uri()}#page=1) · '
                                                       f'[外部文件](../outside.pdf) · [源码]({script.as_uri()})'},
                'changes':{'type':'fileChange','status':'completed','changes':[
                    {'path':'旧工具.py','kind':{'type':'update','movePath':'工具.py'}},
                ]},
            })
            pane.active_chat.turns.append(turn)
            pane.render_history(force_bottom=True)
            QTest.qWait(50)
            row = pane.history.rows[turn]
            popup = pane.history.file_popup

            def reference_position(editor, text):
                cursor = editor.document().find(text)
                self.assertFalse(cursor.isNull())
                cursor.setPosition(cursor.selectionStart()+1)
                return editor.cursorRect(cursor).center()

            def hover(editor, text):
                QTest.mouseMove(editor.viewport(),reference_position(editor,text))

            with patch('client_workspace_preview.QDesktopServices.openUrl',return_value=True) as open_url:
                hover(row.answer,'查看报告')
                self.wait(popup.isVisible)
                self.assertEqual(popup.path_field.text(),str(report.resolve()))
                open_url.assert_not_called()
                QApplication.sendEvent(row.answer.viewport(),QEvent(QEvent.Type.Leave))
                self.assertTrue(popup.dismiss.isActive())
                point = popup.rect().center()
                QApplication.sendEvent(popup,QEnterEvent(QPointF(point),QPointF(point),QPointF(popup.mapToGlobal(point))))
                QTest.qWait(290)
                self.assertTrue(popup.isVisible())
                popup.folder_button.click()
                open_url.assert_called_once_with(QUrl.fromLocalFile(str(project.resolve())))
                self.assertFalse(popup.isVisible())
                hover(row.answer,'外部文件')
                self.assertFalse(popup.isVisible())
                hover(row.answer,'查看报告')
                self.wait(popup.isVisible)
                popup.file_button.click()
                self.assertEqual(open_url.call_args.args,(QUrl.fromLocalFile(str(report.resolve())),))

            row.changed_files.button.click()
            QTest.qWait(40)
            with patch('client_workspace_preview.QProcess.startDetached',return_value=(True,1)) as editor:
                hover(row.changed_files.detail, '工具.py')
                self.wait(popup.isVisible)
                self.assertEqual(popup.path_field.text(),str(script.resolve()))
                popup.file_button.click()
                self.assertEqual(editor.call_args.args[1],[str(script.resolve())])

            for docked, editor, label in ((False,row.answer,'源码'),(True,row.changed_files.detail,'工具.py')):
                source = '# 吸附预览' if docked else '# 内容'
                script.write_text(source,encoding='utf-8')
                pane.set_docked(docked)
                pane.resize(400 if docked else 790,630)
                self.app.processEvents()
                QTest.mouseDClick(editor.viewport(),Qt.MouseButton.LeftButton,
                                  pos=reference_position(editor,label))
                self.wait(lambda: pane.preview.isVisible() and pane.preview.currentWidget().text.height() > 20)
                self.assertEqual(pane.preview.currentWidget().text.toPlainText(),source)
            pane.refresh_preview()
            self.assertEqual(pane.preview.currentWidget().text.toPlainText(),'# 吸附预览')

    def test_preview_tabs_render_markdown_and_close_the_panel(self):
        with TemporaryDirectory() as directory:
            root = Path(directory)
            project = root/'project'
            project.mkdir()
            markdown = project/'说明.md'
            markdown.write_text('# 标题\n\n**强调**',encoding='utf-8')
            text_file = project/'记录.txt'
            text_file.write_text('文本预览',encoding='utf-8')
            server = CodexAppServer(root/'codex')
            self.addCleanup(server.close)
            pane = WorkspacePane(QPixmap(), '', lambda: None, server, lambda: None)
            self.addCleanup(pane.close)
            pane.resize(920,650)
            pane.show()
            pane.add_project(project)
            turn = WorkspaceTurn('生成文件',state='done')
            pane.active_chat.turns.append(turn)
            pane.open_file_preview(turn,str(markdown))
            page = pane.preview.currentWidget().markdown
            self.assertEqual(page.document().begin().blockFormat().headingLevel(),1)
            self.assertEqual(page.toPlainText(),'标题\n强调')
            self.assertEqual(page.verticalScrollBarPolicy(),Qt.ScrollBarPolicy.ScrollBarAsNeeded)
            pane.open_file_preview(turn,str(text_file))
            self.assertEqual(pane.preview.count(),2)
            self.assertEqual(pane.split.orientation(),Qt.Orientation.Horizontal)
            pane.set_docked(True)
            self.assertEqual(pane.split.orientation(),Qt.Orientation.Vertical)
            self.assertTrue(pane.split.handle(1).isEnabled())
            pane.open_file_preview(turn,str(markdown))
            self.assertEqual(pane.preview.count(),2)
            pane.preview.tabCloseRequested.emit(pane.preview.currentIndex())
            self.assertTrue(pane.preview.isVisible())
            self.assertEqual(pane.preview.currentWidget().text.toPlainText(),'文本预览')
            pane.preview.tabCloseRequested.emit(0)
            self.assertTrue(pane.preview.isHidden())
            pane.refresh_preview()
            self.assertTrue(pane.preview.isHidden())

    def test_office_preview_uses_an_isolated_snapshot_or_explicit_open(self):
        with TemporaryDirectory() as directory:
            path = Path(directory)/'项目表格.xlsx'
            original = b'fixture document'
            path.write_bytes(original)
            panel = WorkspacePreview()
            panel.show()
            self.addCleanup(panel.close)
            with patch('client_workspace_preview.office_converter',return_value=None), \
                    patch('client_workspace_preview.open_artifact',return_value=True) as external:
                self.assertTrue(panel.open_file(path))
                page = panel.currentWidget()
                self.assertIsNone(page.process)
                external.assert_not_called()
                page.open_original.click()
                external.assert_called_once_with(path,folder=False)
                panel.close_tab(0)

            with patch('client_workspace_preview.office_converter',return_value='soffice.com'), \
                    patch('client_workspace_preview.QProcess.start') as start:
                self.assertTrue(panel.open_file(path))
                program,args = start.call_args.args
                self.assertEqual(program,'soffice.com')
                self.assertTrue(args[0].startswith('-env:UserInstallation=file:'))
                self.assertIn('--headless',args)
                snapshot = Path(args[-1])
                self.assertNotEqual(snapshot.parent,path.parent)
                self.assertEqual(snapshot.read_bytes(),original)
                snapshot.write_bytes(b'changed temporary file')
                self.assertEqual(path.read_bytes(),original)
                panel.close_tab(0)

    @unittest.skipUnless(sys.platform == 'win32','Windows PDF renderer')
    def test_docx_preview_uses_built_in_renderer_and_independent_pages(self):
        with TemporaryDirectory() as directory:
            path = Path(directory)/'报告.docx'
            with ZipFile(path,'w') as archive:
                archive.writestr('word/document.xml','''
                    <w:document xmlns:w="http://schemas.openxmlformats.org/wordprocessingml/2006/main">
                      <w:body>
                        <w:p><w:r><w:rPr><w:b/><w:sz w:val="36"/></w:rPr><w:t>报告标题</w:t></w:r></w:p>
                        <w:tbl><w:tr><w:tc><w:p><w:r><w:t>表格内容</w:t></w:r></w:p></w:tc></w:tr></w:tbl>
                        <w:p><w:pPr><w:pageBreakBefore/></w:pPr><w:r><w:t>第二页</w:t></w:r></w:p>
                      </w:body>
                    </w:document>''')
            panel = WorkspacePreview()
            panel.show()
            self.addCleanup(panel.close)
            with patch('client_workspace_preview.office_converter') as converter:
                self.assertTrue(panel.open_file(path))
                converter.assert_not_called()
            page = panel.currentWidget()
            self.wait(lambda: page.page_count == 2)
            first_page = page.image.copy()
            self.assertFalse(first_page.isNull())
            path.rename(path.with_name('改名后的报告.docx'))
            page.next.click()
            self.wait(lambda: page.page_label.text() == '2 / 2')
            self.assertNotEqual(page.image,first_page)
            panel.close_tab(0)

    def test_progress_remains_below_reply_and_completion_notice_disappears(self):
        turn = WorkspaceTurn('测试', items={'message':{'type':'agentMessage','text':'处理中'}})
        history = WorkspaceHistory(lambda _: None)
        history.resize(500,400)
        history.show()
        history.render([turn])
        row = history.rows[turn]
        self.assertTrue(row.status.isVisible())
        self.assertTrue(row.status.text().startswith('正在执行任务中'))
        first = row.status.text()
        QTest.qWait(500)
        self.assertNotEqual(row.status.text(), first)
        turn.state = 'done'
        history.render([turn])
        self.assertFalse(row.status.isVisible())
        self.assertFalse(row.progress_timer.isActive())
        launcher = DesktopLauncher(SimpleNamespace(avatar=QPixmap()), Path('.'), ())
        launcher.show()
        launcher.show_task_completed('测试')
        self.assertTrue(launcher.task_notice.isVisible())
        self.assertEqual(launcher.task_notice.text(), '任务已完成\n测试')
        launcher.task_notice_timer.timeout.emit()
        self.assertFalse(launcher.task_notice.isVisible())
        launcher.close()
        history.close()

    def test_hidden_workspace_prompts_and_sends_all_answers(self):
        with TemporaryDirectory() as directory:
            server = CodexAppServer(Path(directory)/'codex')
            pane = WorkspacePane(QPixmap(), '', lambda: None, server, lambda: None)
            pane.show()
            chat = pane.active_chat
            run = CodexRun(chat, WorkspaceTurn('测试'), Path(directory), {})
            run.turn_id = 'turn'
            chat.request = run
            pane.codex_chats['thread'] = chat
            pane.hide()
            questions = [
                {'id':'scope','question':'选择范围','options':[{'label':'界面'}], 'isOther':True},
                {'id':'details','question':'补充说明'},
            ]
            completed = []
            pane.task_completed.connect(completed.append)
            with patch.object(server, 'answer_questions', return_value=True) as answer:
                pane.codex_approval('request', 'item/tool/requestUserInput',
                                    {'threadId':'thread','turnId':'turn','questions':questions})
                self.wait(lambda: pane.open_question is not None)
                dialog = pane.open_question
                self.assertTrue(dialog.isVisible())
                choices = dialog.findChild(CodexQuestionChoices)
                choices.other.click()
                choices.other_text.setText('其他范围')
                self.assertFalse(dialog.confirm.isEnabled())
                field = next(field for field in dialog.findChildren(QLineEdit)
                             if field.accessibleName() == '补充说明')
                field.setText('额外要求')
                dialog.confirm.click()
                answer.assert_called_once_with('request', {
                    'scope':{'answers':['其他范围']}, 'details':{'answers':['额外要求']}})
            pane.finish_codex(run, 'failed', '失败')
            self.assertEqual(completed, [])
            pane.close()
            server.close()

    def test_background_task_keeps_current_chat_and_reports_its_own_title(self):
        with TemporaryDirectory() as directory:
            server = CodexAppServer(Path(directory)/'codex')
            pane = WorkspacePane(QPixmap(), '', lambda: None, server, lambda: None)
            pane.show()
            background = pane.active_chat
            run = CodexRun(background, WorkspaceTurn('更新安装说明'), Path(directory), {},
                           turn_sent=True, turn_id='turn')
            background.thread_id = 'thread'
            background.request = run
            background.turns.append(run.turn)
            pane.codex_chats['thread'] = background
            other = pane.add_chat(background.item.parent(), '另一个对话')
            pane.tree.setCurrentItem(other.item)
            pane.input.setPlainText('继续编辑这条草稿')
            keys = {'threadId':'thread', 'turnId':'turn'}
            pane.codex_event('item/agentMessage/delta', dict(keys, itemId='message', delta='正在后台执行'))
            pane.codex_approval('question', USER_INPUT_REQUEST, dict(keys, questions=[
                {'id':'scope', 'question':'修改哪些文件？', 'options':[{'label':'安装说明'}]}]))
            QTest.qWait(60)
            self.assertIs(pane.active_chat, other)
            self.assertIsNone(pane.open_question)
            self.assertFalse(background.item.icon(0).isNull())
            self.assertEqual(background.item.icon(0).cacheKey(), pane.waiting_feedback_icon.cacheKey())
            pane.tree.setCurrentItem(background.item)
            self.wait(lambda: pane.open_question is not None)
            pane.open_question.reject()
            pane.tree.setCurrentItem(other.item)

            completed = []
            pane.task_completed.connect(completed.append)
            pane.codex_event('turn/completed', dict(keys, turn={'id':'turn', 'status':'completed'}))
            QTest.qWait(60)
            self.assertIs(pane.active_chat, other)
            self.assertIs(pane.tree.currentItem(), other.item)
            self.assertEqual(pane.input.toPlainText(), '继续编辑这条草稿')
            self.assertEqual(background.item.icon(0).cacheKey(), pane.task_finished_icon.cacheKey())
            self.assertEqual(completed, ['更新安装说明'])
            pane.close()
            server.close()

    def test_running_turn_accepts_supplements_and_preserves_unsent_draft(self):
        with TemporaryDirectory() as directory:
            root = Path(directory)
            project = root/'project'
            project.mkdir()
            server,pane = self.open_workspace(root/'codex')
            with patch('client_codex.QDesktopServices.openUrl',return_value=True):
                server.login()
                self.wait(lambda:server.signed_in)
            pane.add_project(project)
            chat = pane.active_chat
            chat.model,chat.effort = 'fixture-vision','xhigh'
            pane.input.setPlainText('原始要求')
            pane.submit()
            self.wait(pane.approval_card.isVisible)
            run = chat.request

            pane.input.setPlainText('附加说明一')
            image = QImage(24,24,QImage.Format.Format_RGB32)
            image.fill(QColor('#203060'))
            pane.attach_image(image)
            self.assertTrue(pane.send.isVisible() and pane.send.isEnabled() and pane.stop.isVisible())
            QTest.keyClick(pane.input,Qt.Key.Key_Return)
            self.wait(lambda:len(run.turn.supplements)==1)
            self.assertIs(chat.request,run)
            self.assertEqual(run.turn.state,'pending')
            self.assertTrue(pane.approval_card.isVisible())
            self.assertEqual(len(run.turn.supplements[0].pictures),1)
            self.assertIn('附加说明一',pane.history.toPlainText())

            pane.input.setPlainText('测试未送达')
            pane.send.click()
            other = pane.add_chat(chat.item.parent(),'另一个聊天')
            pane.tree.setCurrentItem(other.item)
            pane.input.setPlainText('另一个聊天的草稿')
            self.wait(lambda:not chat.steering)
            self.assertEqual(pane.input.toPlainText(),'另一个聊天的草稿')
            self.assertEqual(chat.draft,'测试未送达')
            self.assertIs(chat.request,run)
            pane.tree.setCurrentItem(chat.item)
            pane.input.setPlainText('附加说明二')
            pane.send.click()
            self.wait(lambda:len(run.turn.supplements)==2)
            pane.allow.click()
            self.wait(lambda:chat.request is None)
            self.assertEqual(run.turn.state,'done')
            self.assertEqual(len(chat.turns),1)

            pane.input.setPlainText('另一个任务')
            pane.submit()
            self.wait(pane.approval_card.isVisible)
            pane.input.setPlainText('测试任务刚结束')
            pane.send.click()
            self.wait(lambda:chat.request is None and not chat.steering)
            self.assertEqual(pane.input.toPlainText(),'测试任务刚结束')
            self.assertEqual([turn.state for turn in chat.turns],['done','done'])

            server.close()
            restored_server,restored = self.open_workspace(root/'codex')
            imported = restored.codex_chats[chat.thread_id]
            restored.tree.setCurrentItem(imported.item)
            self.wait(lambda:imported.history_loaded)
            self.assertEqual(imported.turns[0].question,'原始要求')
            self.assertEqual([item.question for item in imported.turns[0].supplements],['附加说明一','附加说明二'])
            self.assertEqual(len(imported.turns[0].supplements[0].pictures),1)
            restored_server.close()

    def test_library_lists_only_project_extensions_and_refreshes_while_open(self):
        with TemporaryDirectory() as directory:
            root = Path(directory)
            project = root/'project'
            profile = root/'profile'
            server = CodexAppServer(root/'codex')

            external_skill = profile/'.codex/skills/.system/built-in/SKILL.md'
            external_skill.parent.mkdir(parents=True)
            external_skill.write_text('---\nname: built-in\n---\n',encoding='utf-8')
            cache = profile/'.codex/plugins/cache/market/figma/1.0'
            cache.mkdir(parents=True)
            (cache/'.mcp.json').write_text('{"mcpServers":{"figma":{}}}',encoding='utf-8')
            (cache.parent/'.codex-remote-plugin-install.json').touch()
            server.home.mkdir()
            (server.home/'config.toml').write_text('[mcp_servers.node_repl]\ncommand="node"\n',encoding='utf-8')

            with (patch('client_tool_library.Path.home',return_value=profile),
                  patch.dict(os.environ,{'CODEX_HOME':str(profile/'.codex'),'APPDATA':str(profile)}),
                  patch('client_workspace.discover_library',
                        side_effect=lambda _: discover_library(project))):
                pane = WorkspacePane(QPixmap(),'',lambda: None,server,lambda: None)
                self.addCleanup(server.close)
                self.addCleanup(pane.close)
                pane.resize(920,700)
                pane.show()
                pane.library_timer.setInterval(25)
                mcp, skills = pane.library_sections
                self.assertEqual(mcp.header.y(),skills.header.y())
                self.assertLess(mcp.header.x(),skills.header.x())
                mcp.header.click()
                self.assertTrue(mcp.isVisible())
                self.assertTrue(skills.isHidden())
                skills.header.click()
                self.assertTrue(mcp.isHidden())
                self.assertEqual((mcp.items.count(),skills.items.count()),(0,0))

                package = project/'Extensions/MCP/local-editor'
                package.mkdir(parents=True)
                entry_point = package/'server.mjs'
                entry_point.touch()
                skill = project/'Extensions/Skills/draft/SKILL.md'
                skill.parent.mkdir(parents=True)
                skill.write_text('---\nname: draft-skill\n---\n',encoding='utf-8')
                self.wait(lambda: mcp.items.count()==1 and skills.items.count()==1)
                self.assertEqual(mcp.items.item(0).text(),'local-editor')
                self.assertEqual(skills.items.item(0).text(),'draft-skill')
                self.assertIn(str(skill),skills.items.item(0).toolTip())
                self.wait(skills.items.isEnabled)
                pane.input.setPlainText('现有草稿')
                pane.input.moveCursor(QTextCursor.MoveOperation.End)
                item = skills.items.item(0)
                QTest.mouseClick(skills.items.viewport(),Qt.MouseButton.LeftButton,
                                 pos=skills.items.visualItemRect(item).center())
                self.assertEqual(pane.input.toPlainText(),'现有草稿 $draft-skill ')
                self.assertIsNone(pane.request)

                entry_point.unlink()
                package.rmdir()
                skill.unlink()
                self.wait(lambda: mcp.items.count()==0 and skills.items.count()==0)
                self.assertTrue(skills.header.isChecked())
                self.assertFalse(mcp.header.isChecked())

                pane.hide()
                self.assertFalse(pane.library_timer.isActive())
                package.mkdir()
                entry_point.touch()
                pane.show()
                self.assertEqual(mcp.items.item(0).text(),'local-editor')
                pane.close()


    def test_project_sidebar_accepts_folder_drops(self):
        with TemporaryDirectory() as directory:
            root = Path(directory)
            folders = [root/'项目 A',root/'项目 B']
            for folder in folders:
                folder.mkdir()
            file = root/'笔记.txt'
            file.touch()
            server = CodexAppServer(root/'codex')
            pane = WorkspacePane(QPixmap(),'',lambda: None,server,lambda: None)
            self.addCleanup(server.close)
            self.addCleanup(pane.close)
            pane.resize(920,700)
            pane.show()
            QTest.qWait(15)
            viewport = pane.tree.viewport()
            position = viewport.mapTo(pane,viewport.rect().center())
            mime = QMimeData()
            allowed = Qt.DropAction.CopyAction | Qt.DropAction.MoveAction
            left = Qt.MouseButton.LeftButton
            modifiers = Qt.KeyboardModifier.NoModifier

            def enter():
                event = QDragEnterEvent(position,allowed,mime,left,modifiers)
                self.app.sendEvent(pane.windowHandle(),event)
                return event

            def drop():
                event = QDropEvent(QPointF(position),allowed,mime,left,modifiers)
                self.app.sendEvent(pane.windowHandle(),event)
                self.assertTrue(event.isAccepted())
                self.assertEqual(event.dropAction(),Qt.DropAction.CopyAction)

            mime.setUrls([QUrl.fromLocalFile(str(file)),QUrl('https://example.invalid/project')])
            self.assertFalse(enter().isAccepted())
            self.assertEqual(list(pane.projects),[None])
            mime.setUrls([QUrl.fromLocalFile(str(path)) for path in (*folders,file,folders[-1])])
            self.assertTrue(enter().isAccepted())
            self.assertTrue(pane.sidebar.property('folderDropActive'))
            self.app.sendEvent(pane.windowHandle(),QDragLeaveEvent())
            self.assertFalse(pane.sidebar.property('folderDropActive'))
            self.assertEqual(list(pane.projects),[None])
            self.assertTrue(enter().isAccepted())
            drop()
            self.assertEqual(list(pane.projects),[None,*folders])
            self.assertFalse(pane.sidebar.property('folderDropActive'))
            self.assertIs(pane.current_project(),pane.projects[folders[-1]])
            pane.input.setPlainText('保留草稿')
            mime.setUrls([QUrl.fromLocalFile(str(folders[-1]))])
            self.assertTrue(enter().isAccepted())
            drop()
            self.assertEqual(pane.projects[folders[-1]].childCount(),1)
            self.assertEqual(pane.input.toPlainText(),'保留草稿')

    def open_workspace(self, home):
        server = CodexAppServer(home)
        self.addCleanup(server.close)
        pane = WorkspacePane(QPixmap(),'',lambda: None,server,lambda: None)
        self.addCleanup(pane.hide)
        pane.show()
        start = server.process.start
        def launch(*_):
            start(sys.executable,['-X','utf8','-u','-c',SERVER])

        with (patch('client_codex.codex_executable',return_value=sys.executable),
              patch.object(server.process,'start',side_effect=launch)):
            server.start()
        self.wait(lambda:server.connected and not server.pending)
        return server, pane

    def test_new_chat_uses_explicitly_selected_project_or_creates_managed_project(self):
        with TemporaryDirectory() as directory:
            root = Path(directory)
            desktop = root/'Desktop'
            desktop.mkdir()
            existing = desktop/'Ronova 新聊天'
            existing.write_text('existing file',encoding='utf-8')
            chosen = root/'selected'
            chosen.mkdir()
            server = CodexAppServer(root/'codex')
            self.addCleanup(server.close)
            pane = WorkspacePane(QPixmap(),'',lambda: None,server,lambda: None)
            self.addCleanup(pane.close)
            new = pane.findChild(QPushButton,'workNewChat')
            project = pane.add_project(chosen)
            pane.tree.setCurrentItem(project)
            new.click()
            self.assertEqual(pane.chat_cwd(pane.active_chat),chosen)
            self.assertEqual(project.childCount(),2)

            new.click()
            created = server.home/'projects'/'新项目'
            self.assertTrue(created.is_dir())
            self.assertEqual(pane.chat_cwd(pane.active_chat),created)
            new.click()
            second = created.with_name('新项目 (2)')
            self.assertEqual(pane.chat_cwd(pane.active_chat),second)
            self.assertEqual(project.childCount(),2)
            self.assertEqual(list(desktop.iterdir()),[existing])
            self.assertEqual(existing.read_text(encoding='utf-8'),'existing file')
            reopened = WorkspacePane(QPixmap(),'',lambda: None,server,lambda: None)
            self.addCleanup(reopened.close)
            self.assertIn(created,reopened.projects)
            self.assertIn(second,reopened.projects)

    def test_sidebar_double_click_rename_and_drop_to_delete(self):
        with TemporaryDirectory() as directory:
            root = Path(directory)
            workspace = root/'project'
            workspace.mkdir()
            server = CodexAppServer(root/'codex')
            pane = WorkspacePane(QPixmap(), '', lambda: None, server, lambda: None)
            project = pane.add_project(workspace)
            chat = pane.active_chat
            tree = pane.tree
            viewport = tree.viewport()
            pane.resize(820,600)
            pane.show()
            self.addCleanup(server.close)
            self.addCleanup(pane.close)
            self.app.processEvents()

            def double_click(item):
                pos = tree.visualItemRect(item).topLeft() + QPoint(62,15)
                QTest.mouseClick(viewport, Qt.MouseButton.LeftButton, pos=pos)
                QTest.mouseDClick(viewport, Qt.MouseButton.LeftButton, pos=pos)

            def rename(dialog):
                field = dialog.findChild(QLineEdit)
                self.assertEqual(dialog.confirm.text(),'确定')
                field.setText('安装项目' if field.accessibleName() == '项目名称' else '安装说明')
                return QDialog.DialogCode.Accepted

            with patch('client_workspace.ProjectDialog.exec', new=rename):
                double_click(project)
            self.assertEqual(project.text(0),'安装项目')
            with patch('client_workspace.ProjectDialog.exec',new=rename):
                double_click(chat.item)
            self.assertEqual(chat.item.text(0),'安装说明')
            pane.input.setPlainText('保留到确认删除')

            def drag_to_trash(item):
                start = tree.visualItemRect(item).topRight()+QPoint(-12,12)
                self.sidebar_mouse(viewport,QEvent.Type.MouseButtonPress,start)
                self.sidebar_mouse(viewport,QEvent.Type.MouseMove,start+QPoint(-27,41))
                self.assertTrue(tree.drag_preview.isVisible())
                cache = tree.delete_glass.frost.cacheKey()
                self.wait(lambda: tree.delete_glass.progress == 1.)
                self.assertEqual(tree.delete_glass.frost.cacheKey(),cache)
                self.assertTrue(pane.sidebar.rect().adjusted(1,1,-1,-1).contains(tree.delete_glass.geometry()))
                self.assertEqual(tree.delete_glass.height(),pane.sidebar.height()-2)
                frost = tree.delete_glass.frost.toImage()
                ratio = frost.devicePixelRatio()
                crest = round(tree.delete_glass.height()*.45*ratio)
                self.assertGreater(frost.pixelColor(round(30*ratio),crest).alpha(),
                                   frost.pixelColor(round(5*ratio),crest).alpha())
                self.assertEqual(frost.pixelColor(round(30*ratio),round(5*ratio)).alpha(),0)
                self.assertEqual(frost.pixelColor(round(30*ratio),frost.height()-round(5*ratio)).alpha(),0)
                self.assertTrue(tree.delete_button.isVisible())
                self.assertEqual(tree.delete_button.x(),6)
                self.assertAlmostEqual(tree.delete_button.geometry().center().y()/pane.sidebar.height(),.45,places=2)
                point = viewport.mapFromGlobal(tree.delete_button.mapToGlobal(tree.delete_button.rect().center()))
                first = tree.drag_preview.pos()
                for step in range(1,20):
                    sample = start+QPoint(-step*3,step*2)
                    self.sidebar_mouse(viewport,QEvent.Type.MouseMove,sample)
                    self.assertEqual(tree.drag_preview.pos(),viewport.mapTo(pane.sidebar,sample-tree.drag_offset))
                self.sidebar_mouse(viewport,QEvent.Type.MouseMove,point)
                self.assertNotEqual(tree.drag_preview.pos(),first)
                self.assertIs(item.treeWidget(),tree)
                return point

            drag_to_trash(chat.item)
            away = viewport.mapFromGlobal(pane.sidebar.mapToGlobal(QPoint(1,3)))
            self.sidebar_mouse(viewport,QEvent.Type.MouseButtonRelease,away)
            self.assertEqual(project.childCount(),1)
            with patch.object(pane,'confirm_deletion',return_value=False) as confirm:
                point = drag_to_trash(chat.item)
                self.sidebar_mouse(viewport,QEvent.Type.MouseButtonRelease,point)
                confirm.assert_not_called()
            self.assertEqual(project.childCount(),0)
            with (patch.object(pane,'confirm_project_deletion',return_value=True) as confirm,
                  patch.object(pane,'recycle_workspace_path',side_effect=lambda path: path.rename(root/'recycled'))):
                point = drag_to_trash(project)
                self.sidebar_mouse(viewport,QEvent.Type.MouseButtonRelease,point)
                confirm.assert_called_once_with(project)
            self.assertNotIn(workspace,pane.projects)
            self.assertTrue((root/'recycled').is_dir())

    def test_sidebar_reorders_projects_and_saved_chats_without_switching_the_draft(self):
        with TemporaryDirectory() as directory:
            server = CodexAppServer(Path(directory)/'codex')
            pane = WorkspacePane(QPixmap(), '', lambda: None, server, lambda: None)
            self.addCleanup(server.close)
            self.addCleanup(pane.close)
            pane.resize(820,650)
            pane.show()
            first_project = pane.create_managed_project()
            second_project = pane.create_managed_project()
            first_path = pane.project_path(first_project)
            second_path = pane.project_path(second_project)
            first_chat = pane.add_chat(first_project,'一号',thread_id='one')
            second_chat = pane.add_chat(first_project,'二号',thread_id='two')
            pane.tree.setCurrentItem(first_chat.item)
            pane.input.setPlainText('继续编辑')
            tree = pane.tree
            viewport = tree.viewport()
            self.app.processEvents()

            def reorder(source,target,*,after):
                position = tree.visualItemRect(source).topRight()+QPoint(-12,12)
                row = tree.visualItemRect(target)
                destination = QPoint(row.right()-16,row.bottom()-3 if after else row.top()+3)
                self.sidebar_mouse(viewport,QEvent.Type.MouseButtonPress,position)
                self.sidebar_mouse(viewport,QEvent.Type.MouseMove,destination)
                self.assertTrue(tree.drag_preview.isVisible())
                self.sidebar_mouse(viewport,QEvent.Type.MouseButtonRelease,destination)
                self.assertFalse(tree.drag_preview.isVisible())

            reorder(second_chat.item,first_chat.item,after=False)
            self.assertIs(first_project.child(0),second_chat.item)
            reorder(first_project,second_project,after=True)
            self.assertLess(tree.indexOfTopLevelItem(second_project),tree.indexOfTopLevelItem(first_project))
            self.assertIs(pane.active_chat,first_chat)
            self.assertEqual(pane.input.toPlainText(),'继续编辑')

            restored = WorkspacePane(QPixmap(), '', lambda: None, server, lambda: None)
            self.addCleanup(restored.close)
            restored.import_thread({'id':'one','cwd':str(first_path)})
            restored.import_thread({'id':'two','cwd':str(first_path)})
            parent = restored.projects[first_path]
            self.assertEqual([chat.thread_id for chat in restored.project_chats(parent)],['two','one'])
            self.assertLess(restored.tree.indexOfTopLevelItem(restored.projects[second_path]),
                            restored.tree.indexOfTopLevelItem(parent))

    def test_first_send_moves_unassigned_draft_to_managed_project(self):
        with TemporaryDirectory() as directory:
            root = Path(directory)
            server = CodexAppServer(root/'codex')
            server.account = {'type':'chatgpt'}
            self.addCleanup(server.close)
            pane = WorkspacePane(QPixmap(),'',lambda: None,server,lambda: None)
            self.addCleanup(pane.close)
            draft = pane.active_chat
            image = QImage(12,12,QImage.Format.Format_RGB32)
            image.fill(QColor('white'))
            pane.attach_image(image)
            pane.input.setPlainText('检查截图')
            with (patch('client_workspace.Path.mkdir',side_effect=PermissionError),
                  patch.object(server,'call') as call):
                pane.submit()
            call.assert_not_called()
            self.assertEqual(pane.input.toPlainText(),'检查截图')
            self.assertIn('无法在若娜瓦数据目录新建',pane.alert_text.text())
            self.assertIs(draft.item.parent(),pane.projects[None])
            self.assertEqual(len(draft.pictures),1)

            with patch.object(server,'call') as call:
                pane.submit()
            method, options, _ = call.call_args.args
            created = server.home/'projects'/'新项目'
            self.assertTrue(created.is_dir())
            self.assertIs(pane.active_chat,draft)
            self.assertIs(draft.item.parent(),pane.projects[created])
            self.assertEqual(pane.tree.columnCount(),1)
            self.assertEqual(draft.turns[0].question,'检查截图')
            self.assertEqual(len(draft.turns[0].pictures),1)
            self.assertEqual(draft.pictures,())
            self.assertFalse(pane.attachment.isVisible())
            self.assertEqual((method,Path(options['cwd']),options['sandbox']),
                             ('thread/start',created,'workspace-write'))

    def test_short_user_messages_stay_on_one_line_in_workspace_and_dock(self):
        with TemporaryDirectory() as directory:
            server = CodexAppServer(Path(directory) / 'codex')
            pane = WorkspacePane(QPixmap(), '', lambda: None, server, lambda: None)
            self.addCleanup(pane.close)
            self.addCleanup(server.close)
            pane.active_chat.turns.extend(WorkspaceTurn(text, state='done') for text in
                                          ('继续', '继续任务', '手动\n换行', '这是一条较长的消息' * 35))
            pane.resize(920, 700)
            pane.show()
            pane.render_history()
            for width in (920, 350):
                pane.set_docked(width == 350)
                pane.resize(width, 700)
                self.app.processEvents()
                for turn in pane.active_chat.turns:
                    row = pane.history.rows[turn]
                    question = row.question
                    block = question.document().begin()
                    line_count = 0
                    while block.isValid():
                        line_count += block.layout().lineCount()
                        block = block.next()
                    if turn.question in ('继续', '继续任务'):
                        self.assertEqual(line_count, 1)
                    else:
                        self.assertGreater(line_count, 1)

    def test_turn_navigator_jumps_to_selected_message(self):
        with TemporaryDirectory() as directory:
            server = CodexAppServer(Path(directory) / 'codex')
            pane = WorkspacePane(QPixmap(), '', lambda: None, server, lambda: None)
            self.addCleanup(pane.close)
            self.addCleanup(server.close)
            pane.resize(920, 500)
            pane.show()
            pane.active_chat.turns.extend(WorkspaceTurn('第%d轮' % i + '长消息' * 200, state='done') for i in range(8))
            pane.render_history()
            self.app.processEvents()
            QTest.qWait(50)
            nav = pane.history.navigator
            self.assertLessEqual(nav.position(7,8)-nav.position(0,8),70)
            idle = nav.grab().toImage()
            QTest.mouseMove(nav,QPoint(6,nav.position(2,8)))
            self.assertTrue(nav.preview.isVisible())
            self.assertTrue(nav.preview.text().startswith('第2轮'))
            self.assertTrue(nav.preview.text().endswith('…'))
            hovered = nav.grab().toImage()
            ratio = hovered.devicePixelRatio()
            for x,index in ((5,2),(13,2),(9,1),(9,3)):
                y = nav.position(index,8)
                sample = QRect(round(x*ratio),round((y-1)*ratio),1,round(3*ratio))
                self.assertNotEqual(hovered.copy(sample),idle.copy(sample))
            QTest.mouseMove(nav,QPoint(6,0))
            self.assertFalse(nav.preview.isVisible())
            QTest.mouseClick(nav,Qt.MouseButton.LeftButton,pos=QPoint(10,nav.position(2,8)))
            self.assertEqual(pane.history.verticalScrollBar().value(),pane.history.rows[pane.active_chat.turns[2]].y())

    def test_chat_backdrop_automatically_fades_for_drafts_and_messages(self):
        with TemporaryDirectory() as directory:
            server = CodexAppServer(Path(directory) / 'codex')
            avatar = QPixmap(1254, 1254)
            avatar.fill(QColor('#30202A'))
            pane = WorkspacePane(avatar, '', lambda: None, server, lambda: None)
            self.addCleanup(pane.close)
            self.addCleanup(server.close)
            pane.resize(920, 700)
            pane.show()
            backdrop = pane.history.parentWidget()
            empty = backdrop.grab().toImage()
            center = empty.width() // 2
            lower = empty.height() * 3 // 4
            self.assertNotEqual(empty.pixelColor(center, lower), empty.pixelColor(2, lower))
            self.assertEqual(empty.pixelColor(center - empty.height() // 2 + 2, 2), empty.pixelColor(2, 2))

            pane.input.setPlainText('保留这条草稿')
            QTest.qWait(260)
            self.assertNotEqual(backdrop.grab().toImage(), empty)

            pane.active_chat.turns.append(WorkspaceTurn('请检查项目', state='done'))
            pane.render_history()
            pane.refresh_controls()
            self.assertIn('请检查项目', pane.history.toPlainText())
            QTest.qWait(260)
            self.assertAlmostEqual(backdrop.opacity,0.,places=2)

    def test_login_marked_screenshot_approval_and_project_history(self):
        with TemporaryDirectory() as directory:
            root = Path(directory)
            project = root/'项目'
            project.mkdir()
            server, pane = self.open_workspace(root/'codex')
            self.assertEqual(pane.model_button.text(),'Codex ▾')
            self.assertTrue(pane.account_banner.isVisible())
            with patch('client_codex.QDesktopServices.openUrl',return_value=True) as browser:
                server.login()
                self.wait(lambda:server.signed_in)
                self.assertEqual(browser.call_args.args[0].host(),'auth.openai.com')
            self.assertFalse(pane.account_banner.isVisible())
            self.wait(lambda:pane.catalog_state == 'ready')
            short_bar,short_value = pane.quota.rows[300]
            week_bar,week_value = pane.quota.rows[10080]
            self.wait(lambda:short_value.text() == '72%')
            self.assertEqual((short_bar.value(),week_bar.value(),week_value.text()),(720,600,'60%'))
            short_reset = QDateTime.fromSecsSinceEpoch(1795608000).toLocalTime().toString('M月d日 HH:mm')
            week_reset = QDateTime.fromSecsSinceEpoch(1796126400).toLocalTime().toString('M月d日 HH:mm')
            self.assertIn(short_reset, short_bar.toolTip())
            self.assertIn(week_reset, week_bar.toolTip())
            center = short_bar.rect().center()
            QApplication.sendEvent(short_bar, QHelpEvent(QEvent.Type.ToolTip, center, short_bar.mapToGlobal(center)))
            self.assertTrue(pane.quota.reset_popup.isVisible())
            self.assertIn(short_reset, pane.quota.reset_time.text())
            QApplication.sendEvent(short_bar, QEvent(QEvent.Type.Leave))
            self.assertFalse(pane.quota.reset_popup.isVisible())
            pane.quota.refresh()
            server.event.emit('account/rateLimits/updated',{'rateLimits':{'limitId':'codex',
                'primary':{'usedPercent':57.5,'windowDurationMins':None}}})
            self.wait(lambda:pane.quota.pending is None)
            self.assertEqual((short_bar.value(),short_value.text(),week_value.text()),(425,'42.5%','60%'))
            self.assertIn(short_reset, short_bar.toolTip())

            pane.add_project(project)
            chat = pane.active_chat
            menu = QMenu()
            pane.chat_menu(menu,chat)
            self.assertTrue(all(action.isIconVisibleInMenu() and not action.icon().isNull() for action in menu.actions()))
            with patch.object(pane,'prompt_name',return_value='截图检查'):
                menu.actions()[0].trigger()
            self.assertEqual(pane.chat_title.toolTip(),'项目  /  截图检查')
            model_menu = pane.model_button.menu()
            model_menu.popup(pane.model_button.mapToGlobal(QPoint(0,0)))
            picker = model_menu.actions()[0].defaultWidget()
            self.assertTrue(picker.slider.isVisible())
            self.assertEqual(picker.slider.maximum(),0)
            self.assertFalse(picker.models.isVisible())
            picker.model_menu.popup(picker.model_button.mapToGlobal(QPoint(0,picker.model_button.height())))
            self.wait(picker.models.isVisible)
            vision = picker.models.item(1)
            QTest.mouseClick(picker.models.viewport(),Qt.MouseButton.LeftButton,
                             pos=picker.models.visualItemRect(vision).center())
            self.assertFalse(picker.model_menu.isVisible())
            self.assertTrue(model_menu.isVisible())
            self.assertEqual(picker.slider.maximum(),1)
            self.assertEqual(chat.effort,'high')
            picker.slider.resize(260,36)
            QTest.mouseClick(picker.slider,Qt.MouseButton.LeftButton,pos=QPoint(246,18))
            self.assertEqual(chat.effort,'xhigh')
            picker.reset.click()
            self.assertEqual(chat.effort,'high')
            QTest.keyClick(picker.slider,Qt.Key.Key_Right)
            self.assertEqual(chat.effort,'xhigh')
            model_menu.close()
            menu.clear()
            pane.permission_menu(menu)
            permissions = menu.actions()[0].defaultWidget()
            buttons = permissions.findChildren(QPushButton,'workPermissionRow')
            self.assertTrue(next(button for button in buttons if button.property('permission') == 'manual').property('chosen'))
            next(button for button in buttons if button.property('permission') == 'review').click()
            self.assertIn('Fixture Vision · 极高',pane.model_button.text())
            image = QImage(80,60,QImage.Format.Format_RGB32)
            image.fill(QColor('#203060'))
            picture = Picture(image,(Mark('line',((4,10),(44,10))),))
            pane.add_picture(picture)
            second_image = image.copy(); second_image.fill(QColor('#4A3060'))
            pane.attach_image(second_image)
            pictures = pane.pictures
            self.wait(lambda: pane.attachment.viewport().height() >= pane.attachment_row.sizeHint().height())
            pane.input.setPlainText('检查截图')
            completed = []
            pane.task_completed.connect(completed.append)
            pane.submit()
            self.wait(pane.approval_card.isVisible)
            self.assertIn('Get-Location',pane.approval_detail.toPlainText())
            self.assertIn(str(project),pane.approval_detail.toPlainText())
            pane.new_chat(chat.item.parent())
            self.assertFalse(pane.approval_card.isVisible())
            self.assertFalse(chat.item.icon(0).isNull())
            pane.tree.setCurrentItem(chat.item)
            pane.allow.click()
            self.wait(lambda:pane.request is None)
            self.assertIn('处理完成',pane.history.toPlainText())
            self.assertEqual(len(completed), 1)
            self.assertNotIn('cwd result',pane.history.toPlainText())
            row = pane.history.rows[chat.turns[-1]]
            files = row.changed_files
            self.assertFalse(hasattr(row,'execution'))
            self.assertEqual(files.button.text(),'修改的文件（2）')
            self.assertTrue(files.button.isVisible())
            self.assertFalse(files.detail.isVisible())
            self.assertNotIn('src/main.py',pane.history.toPlainText())
            files.button.click()
            self.assertTrue(files.detail.isVisible())
            self.assertEqual(files.detail.toPlainText().splitlines(),['src/main.py','docs/说明.md'])
            files.button.click()
            self.assertFalse(files.detail.isVisible())
            self.assertNotIn('cwd result',pane.history.toPlainText())
            self.assertEqual(pane.context_button.text(),'')
            self.assertEqual(pane.context_button.toolTip(),'已占用 15%')
            menu.clear()
            pane.context_menu(menu)
            self.assertTrue(any('1,200 / 8,000' in action.text() for action in menu.actions()))
            menu.clear()
            pane.composer_menu(menu)
            self.assertEqual([action.text() for action in menu.actions()], ['压缩上下文','计划模式'])
            capture = pane.findChild(QPushButton, 'workCapture')
            self.assertLess(pane.add_action.geometry().right(), capture.x())
            menu.actions()[0].trigger()
            self.wait(lambda:not chat.compacting)
            self.assertEqual(pane.context_button.toolTip(),'已占用 2.5%')
            self.assertEqual(chat.item.icon(0).cacheKey(), pane.task_finished_icon.cacheKey())
            stored = json.loads((server.home/'fixture.json').read_text(encoding='utf-8'))
            self.assertEqual(stored[0]['approvalsReviewer'],'auto_review')
            text_input, *image_inputs = stored[1][0]['items'][0]['content']
            self.assertEqual(text_input, {'type':'text','text':'检查截图','text_elements':[]})
            self.assertEqual([item['type'] for item in image_inputs], ['localImage','localImage'])
            self.assertEqual([Path(item['path']).read_bytes() for item in image_inputs],
                             [item.png for item in pictures])

            menu.clear()
            pane.composer_menu(menu)
            menu.actions()[1].trigger()
            self.assertTrue(chat.plan_mode)
            self.assertEqual(pane.status.text(), '计划模式')
            pane.input.setPlainText('制定修改计划')
            pane.submit()
            self.wait(pane.approval_card.isVisible)
            self.assertEqual(pane.allow.text(), '回答问题')
            self.wait(lambda: pane.open_question is not None)
            dialog = pane.open_question
            self.assertTrue(dialog.isVisible())
            self.assertFalse(dialog.confirm.isEnabled())
            dialog.cancel.click()
            self.assertIsNotNone(pane.request)
            self.assertTrue(pane.approval_card.isVisible())
            pane.allow.click()
            self.assertIsNotNone(pane.open_question)
            dialog = pane.open_question
            self.assertEqual(dialog.heading.text(), '要处理哪个部分？')
            single = dialog.findChild(CodexQuestionChoices)
            self.assertTrue(single.group.exclusive())
            self.assertEqual(len(dialog.findChildren(QCheckBox)), 2)
            first, second = single.group.buttons()
            second.click()
            first.click()
            self.assertFalse(second.isChecked())
            self.assertTrue(first.isChecked())
            self.assertTrue(dialog.confirm.isEnabled())
            dialog.confirm.click()
            self.wait(lambda: pane.open_question is not None)
            dialog = pane.open_question
            self.assertEqual(dialog.heading.text(), '要检查哪些内容？')
            choices = dialog.findChild(CodexQuestionChoices)
            self.assertFalse(choices.group.exclusive())
            self.assertEqual(len(dialog.findChildren(QCheckBox)), 3)
            first, second, third = choices.group.buttons()
            first.click()
            third.click()
            third.click()
            second.click()
            self.assertTrue(first.isChecked() and second.isChecked() and not third.isChecked())
            self.assertTrue(dialog.confirm.isEnabled())
            dialog.confirm.click()
            self.wait(lambda: pane.open_question is not None)
            dialog = pane.open_question
            self.assertTrue(dialog.isVisible())
            self.assertEqual(dialog.heading.text(), '还有什么要求？')
            self.assertIsNone(dialog.findChild(CodexQuestionChoices))
            self.assertFalse(dialog.confirm.isEnabled())
            field = dialog.findChild(QLineEdit)
            self.assertEqual(field.placeholderText(), '输入你的回答')
            field.setText('保留原有快捷键')
            self.assertTrue(dialog.confirm.isEnabled())
            dialog.confirm.click()
            self.wait(lambda:pane.request is None)
            self.assertIn('第一步：检查界面',pane.history.toPlainText())
            menu.clear()
            pane.composer_menu(menu)
            self.assertTrue(menu.actions()[1].isChecked())
            menu.actions()[1].trigger()
            self.assertFalse(chat.plan_mode)
            pane.set_permission(chat, 'read')
            pane.input.setPlainText('请只读检查')
            pane.submit()
            self.wait(lambda:pane.request is None)
            self.assertIn('只读模式完成',pane.history.toPlainText())
            server.close()
            pane.hide()

            restored_server, restored = self.open_workspace(server.home)
            self.assertIn(project,restored.projects)
            restored.tree.setCurrentItem(restored.projects[project].child(0))
            self.wait(lambda:restored.active_chat.history_loaded)
            self.assertEqual(restored.chat_title.toolTip(),'项目  /  截图检查')
            with patch.object(restored,'prompt_name',return_value='更新截图检查'):
                restored.rename_chat(restored.active_chat)
            self.wait(lambda:restored.chat_title.toolTip() == '项目  /  更新截图检查' and not restored.active_chat.renaming)
            self.assertIn('处理完成',restored.history.toPlainText())
            saved_files = restored.history.rows[restored.turns[0]].changed_files
            self.assertEqual(saved_files.button.text(),'修改的文件（2）')
            self.assertFalse(saved_files.button.isChecked())
            saved_files.button.click()
            self.assertEqual(saved_files.detail.toPlainText().splitlines(),['src/main.py','docs/说明.md'])
            self.assertEqual(len(restored.turns[0].pictures), 2)
            for saved, original in zip(restored.turns[0].pictures, pictures):
                self.assertEqual(saved.preview.convertToFormat(original.preview.format()), original.preview)
            restored.input.setPlainText('再运行一次')
            restored.submit()
            self.wait(restored.approval_card.isVisible)
            restored.reject.click()
            self.wait(lambda:restored.request is None)
            self.assertIn('操作已拒绝',restored.history.toPlainText())
            self.assertTrue(restored.history.rows[restored.turns[-1]].changed_files.isHidden())
            restored.input.setPlainText('本轮会停止')
            restored.submit()
            self.wait(restored.approval_card.isVisible)
            restored.stop.click()
            self.wait(lambda:restored.request is None)
            self.assertEqual(restored.turns[-1].state,'stopped')
            menu.clear()
            restored.permission_menu(menu)
            permissions = menu.actions()[0].defaultWidget()
            buttons = permissions.findChildren(QPushButton,'workPermissionRow')
            next(button for button in buttons if button.property('permission') == 'read').click()
            restored.input.setPlainText('请只读检查')
            restored.submit()
            self.wait(lambda:restored.request is None)
            self.assertIn('只读模式完成',restored.history.toPlainText())
            project_item = restored.projects[project]
            saved = restored.active_chat
            restored.new_chat(project_item)
            restored.delete_selected_chat()
            self.assertIs(restored.active_chat,saved)
            with patch('client_workspace.QMessageBox.exec',return_value=QMessageBox.StandardButton.Yes):
                restored.delete_selected_chat()
            self.wait(lambda:restored.active_chat is None)
            self.assertEqual(project_item.childCount(),0)
            self.assertFalse((restored_server.home/'fixture.json').exists())
            self.assertTrue(all(not Path(item['path']).exists() for item in image_inputs))
            self.assertFalse(restored.input.isEnabled())
            restored_server.close()

    def test_delete_chat_recycles_created_files_and_keeps_shared_files(self):
        with TemporaryDirectory() as directory:
            root = Path(directory)
            project = root/'project'
            project.mkdir()
            home = root/'codex'
            home.mkdir()
            for name in ('产物.txt','原稿.txt','共享.txt'):
                (project/name).write_text(name,encoding='utf-8')
            own = {'type':'fileChange','id':'own','status':'completed','changes':[
                {'path':str(project/'产物.txt'),'kind':{'type':'add'}},
                {'path':'原稿.txt','kind':{'type':'update'}},
                {'path':'共享.txt','kind':{'type':'add'}},
            ]}
            shared = {'type':'fileChange','id':'shared','status':'completed',
                      'changes':[{'path':'共享.txt','kind':{'type':'update'}}]}
            for name,thread,item in (('fixture.json','own',own),('fixture-archived.json','shared',shared)):
                (home/name).write_text(json.dumps([{'id':thread,'cwd':str(project)},
                    [{'id':thread+'-turn','status':'completed','items':[item]}]]),encoding='utf-8')
            server,pane = self.open_workspace(home)
            chat = pane.codex_chats['own']
            pane.tree.setCurrentItem(chat.item)
            self.wait(lambda: chat.history_loaded)
            with patch.object(pane,'recycle_workspace_path',side_effect=lambda path: path.rename(root/path.name)) as recycle:
                pane.delete_chat(chat,confirm=False)
                self.wait(lambda: 'own' not in pane.codex_chats)
            recycle.assert_called_once_with((project/'产物.txt').resolve())
            self.assertTrue((root/'产物.txt').is_file())
            self.assertTrue((project/'原稿.txt').is_file() and (project/'共享.txt').is_file())
            server.close()

    def test_delete_project_cleans_older_cache_and_recycles_source_folder(self):
        with TemporaryDirectory() as directory:
            root = Path(directory)
            project, other_project = root/'project', root/'other'
            project.mkdir()
            other_project.mkdir()
            source = project/'source.txt'
            source.write_text('keep the original',encoding='utf-8')
            home = root/'codex'
            media = home/'screenshots'
            media.mkdir(parents=True)
            older_image = media/('a'*32+'.png')
            unrelated_image = media/('b'*32+'.png')
            outside_image = project/('c'*32+'.png')
            shared_image = media/('d'*32+'.png')
            for image in (older_image,unrelated_image,outside_image,shared_image):
                image.write_bytes(b'fixture screenshot')
            turns = [{'id':'saved-turn','status':'completed','items':[{'type':'userMessage','id':'input',
                     'content':[{'type':'localImage','path':str(image)} for image in (older_image,outside_image,shared_image)]}]}]
            (home/'fixture.json').write_text(json.dumps([{'id':'stored','cwd':str(project)},turns]),encoding='utf-8')
            archived_turns = [{'id':'archive-turn','status':'completed','items':[{'type':'userMessage','id':'input',
                              'content':[{'type':'localImage','path':str(shared_image)}]}]}]
            (home/'fixture-archived.json').write_text(json.dumps(
                [{'id':'archived','cwd':str(other_project)},archived_turns]),encoding='utf-8')
            server,pane = self.open_workspace(home)
            project_item = pane.projects[project]
            pane.new_chat(project_item)
            pane.input.setPlainText('要一起删除的草稿')
            pane.add_project(other_project)
            pane.input.setPlainText('保留另一项目的草稿')
            menu = QMenu()
            pane.project_menu(menu,project_item)
            self.assertTrue(all(action.isIconVisibleInMenu() and not action.icon().isNull() for action in menu.actions()))
            def rename(dialog):
                dialog.findChild(QLineEdit).setText('另一个名称')
                return QDialog.DialogCode.Accepted
            with patch('client_workspace.ProjectDialog.exec',new=rename):
                menu.actions()[0].trigger()
            self.assertEqual(project_item.text(0),'另一个名称')
            self.assertEqual(pane.project_cwd(project_item),project)
            with (patch('client_workspace.ProjectDialog.exec',return_value=QDialog.DialogCode.Accepted),
                  patch.object(pane,'recycle_workspace_path',side_effect=lambda path: path.rename(root/'recycled'))):
                menu.actions()[1].trigger()
                self.wait(lambda:project not in pane.projects)
            self.assertEqual(pane.input.toPlainText(),'保留另一项目的草稿')
            self.assertFalse((home/'fixture.json').exists())
            self.assertFalse(older_image.exists())
            self.assertTrue(unrelated_image.exists() and (root/'recycled'/outside_image.name).exists())
            self.assertTrue(shared_image.exists())
            self.assertFalse(project.exists())
            self.assertEqual((root/'recycled'/source.name).read_text(encoding='utf-8'),'keep the original')
            server.close()

    def test_rename_and_delete_unassigned_project(self):
        with TemporaryDirectory() as directory:
            home = Path(directory)/'codex'
            workspace = home/'workspace'
            workspace.mkdir(parents=True)
            history = home/'fixture.json'
            history.write_text(json.dumps([{'id':'unassigned','cwd':str(workspace)},[]]),encoding='utf-8')
            server,pane = self.open_workspace(home)
            unassigned = pane.projects[None]
            self.assertEqual(pane.tree.columnCount(),1)
            menu = QMenu()
            pane.project_menu(menu,unassigned)
            def rename(dialog):
                dialog.findChild(QLineEdit).setText('随手记')
                return QDialog.DialogCode.Accepted
            with patch('client_workspace.ProjectDialog.exec',new=rename):
                menu.actions()[0].trigger()
            self.assertEqual(unassigned.text(0),'随手记')
            server.close()
            pane.hide()

            server,pane = self.open_workspace(home)
            unassigned = pane.projects[None]
            self.assertEqual(unassigned.text(0),'随手记')
            self.assertIn('unassigned',pane.codex_chats)
            pane.tree.setCurrentItem(pane.codex_chats['unassigned'].item)
            self.wait(lambda:pane.active_chat is not None and not pane.active_chat.loading_history)
            menu.clear()
            pane.project_menu(menu,unassigned)
            with patch('client_workspace.ProjectDialog.exec',return_value=QDialog.DialogCode.Accepted):
                menu.actions()[1].trigger()
            self.wait(lambda:None not in pane.projects)
            self.assertIsNone(pane.active_chat)
            self.assertFalse(history.exists())
            server.close()
            pane.hide()

            server,pane = self.open_workspace(home)
            self.assertNotIn(None,pane.projects)
            self.assertFalse(pane.input.isEnabled())
            desktop = home.parent/'Desktop'
            desktop.mkdir()
            pane.findChild(QPushButton,'workNewChat').click()
            created = home/'projects'/'新项目'
            self.assertTrue(created.is_dir())
            self.assertEqual(list(desktop.iterdir()),[])
            self.assertNotIn(None,pane.projects)
            self.assertIs(pane.active_chat.item.parent(),pane.projects[created])
            server.close()
