"""Companion turns on the workspace's authenticated Codex process."""
from dataclasses import dataclass, field
import json
import threading
import time

from PySide6.QtCore import QObject, Signal, Qt

from chat_client import ChatClient, ChatCancelled, ChatError


@dataclass(frozen=True)
class CodexConfig:
    model: str
    effort: str
    bridge: object


@dataclass(eq=False)
class Request:
    config: CodexConfig
    instructions: str
    prompt: str
    done: threading.Event = field(default_factory=threading.Event)
    cancelled: threading.Event = field(default_factory=threading.Event)
    thread: str = ''
    turn: str = ''
    answer: str = ''
    error: str = ''


class CodexChat(ChatClient):
    def __init__(self, config):
        super().__init__(config=config)
        self.active = None

    def configured(self):
        return self.config

    def cancel_transport(self):
        with self._lock:
            if self.active:
                self.active.cancelled.set()

    def reply(self, text, on_token=None, max_tokens=512, cancel=None, *, image_png=None):
        if image_png is not None:
            raise ChatError('请在工作区发送图片')
        with self._transport_lock:
            config = self.config
            bridge = config.bridge()
            if bridge is None:
                raise ChatError('请在桌面端登录 Codex')
            with self._lock:
                messages, omitted = self._messages(text)
                revision = self._revision
                instructions = messages[0]['content'] + '\n只回复对话内容，禁止使用工具、访问文件、执行命令或联网。'
                prompt = text
                if len(messages)>2:
                    prompt = ('以下是历史对话，仅供参考：\n'+json.dumps(messages[1:-1],ensure_ascii=False)
                              +'\n当前用户消息：\n'+text)
                request = self.active = Request(config,instructions,prompt)
            started = time.monotonic()
            self.metrics = dict(model=config.model, omitted_history_turns=omitted, content_events=0)
            try:
                if cancel and cancel.is_set():
                    raise ChatCancelled('本轮已停止')
                bridge.submit.emit(request)
                while not request.done.wait(.05):
                    if request.cancelled.is_set() or (cancel and cancel.is_set()):
                        raise ChatCancelled('本轮已停止')
                    if time.monotonic()-started > 180:
                        raise ChatError('Codex 聊天超时，请重试')
                if request.cancelled.is_set() or (cancel and cancel.is_set()):
                    raise ChatCancelled('本轮已停止')
                if request.error or not request.answer:
                    raise ChatError(request.error or 'Codex 未返回文字回复')
                self.metrics.update(content_events=1,first_token_seconds=time.monotonic()-started)
                if on_token:
                    on_token(request.answer)
                with self._lock:
                    if revision != self._revision or request.cancelled.is_set() or (cancel and cancel.is_set()):
                        raise ChatCancelled('本轮已停止')
                    self.history.extend([messages[-1],dict(role='assistant',content=request.answer)])
                return request.answer
            finally:
                with self._lock:
                    self.active = None
                if not request.done.is_set():
                    request.cancelled.set()
                    bridge.stop.emit(request)


class ChatBridge(QObject):
    submit = Signal(object)
    stop = Signal(object)

    def __init__(self, server):
        super().__init__(server)
        self.server = server
        self.requests = {}
        self.waiting = set()
        self.opening = set()
        self.submit.connect(self.begin, Qt.ConnectionType.QueuedConnection)
        self.stop.connect(self.interrupt, Qt.ConnectionType.QueuedConnection)
        server.event.connect(self.receive_event)
        server.account_changed.connect(self.account_changed)
        server.disconnected.connect(self.fail_all)

    def call(self, method, params, callback=lambda *_:None):
        self.server.call(method,params,callback,disconnect_on_timeout=False,timeout_error='Codex 聊天连接超时')

    def begin(self, req):
        if req.cancelled.is_set():
            return
        self.waiting.add(req)
        self.server.start()
        self.account_changed()

    def account_changed(self):
        server = self.server
        if server.connecting or server.login_busy:
            return
        if not server.signed_in:
            self.fail_all(server.message or '请先在大模型设置中使用 ChatGPT 登录 Codex')
            return
        for req in tuple(self.waiting):
            self.waiting.remove(req)
            self.opening.add(req)
            params = dict(model=req.config.model,modelProvider='openai',ephemeral=True,
                          cwd=str(server.default_cwd),approvalPolicy='never',sandbox='read-only',
                          baseInstructions=req.instructions,
                          config={'web_search':'disabled','features.shell_tool':False,
                                  'features.multi_agent':False,'features.apps':False})
            self.call('thread/start',params,lambda data,error,r=req:self.started(r,data,error))

    def started(self, req, data, error):
        self.opening.discard(req)
        req.thread = (data.get('thread') or {}).get('id')
        if req.done.is_set() or error or not req.thread or req.cancelled.is_set() or not self.server.signed_in:
            self.finish(req,error or 'Codex 会话未建立')
            return
        self.requests[req.thread] = req
        params = dict(threadId=req.thread,model=req.config.model,approvalPolicy='never',
                      input=[dict(type='text',text=req.prompt,text_elements=[])])
        if req.config.effort:
            params['effort'] = req.config.effort
        self.call('turn/start',params,lambda result,err:self.turn_started(req,result,err))

    def turn_started(self, req, result, error):
        if req.done.is_set():
            return
        req.turn = (result.get('turn') or {}).get('id')
        if error or not req.turn:
            self.finish(req,error or 'Codex 未启动回复')
        elif req.cancelled.is_set():
            self.interrupt(req)

    def receive_event(self, method, params):
        req = self.requests.get(params.get('threadId'))
        if not req:
            return
        turn = params.get('turn') or {}
        if method=='turn/started':
            self.turn_started(req,params,'')
        elif method=='item/completed':
            item = params.get('item') or {}
            if item.get('type')=='agentMessage' and item.get('phase')!='commentary':
                req.answer = (item.get('text') or '').strip()
        elif method=='turn/completed':
            error = (turn.get('error') or {}).get('message')
            self.finish(req,error or ('' if turn.get('status')=='completed' else 'Codex 回复中断'))
        elif method=='error' and not params.get('willRetry'):
            self.finish(req,(params.get('error') or {}).get('message') or 'Codex 聊天失败')

    def interrupt(self, req):
        self.waiting.discard(req)
        if req.turn and not req.done.is_set():
            self.call('turn/interrupt',dict(threadId=req.thread,turnId=req.turn))
            self.finish(req,'本轮已停止')

    def finish(self, req, error):
        self.waiting.discard(req)
        self.opening.discard(req)
        self.requests.pop(req.thread,None)
        req.error = error[:500]
        req.done.set()
        if req.thread and self.server.connected:
            self.call('thread/unsubscribe',dict(threadId=req.thread))

    def fail_all(self, error):
        for req in (*self.waiting,*self.opening,*self.requests.values()):
            self.finish(req,error)
