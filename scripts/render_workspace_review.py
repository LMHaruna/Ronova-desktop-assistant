"""Render synthetic workspace states; never connects to a model or touches the desktop."""
from pathlib import Path
from tempfile import TemporaryDirectory
import sys

sys.path.insert(0,str(Path(__file__).resolve().parents[1]))

from PySide6.QtCore import Qt
from PySide6.QtTest import QTest
from PySide6.QtWidgets import QApplication

from client_app import ClientWindow
from client_controller import DesktopController
from client_fixtures import FakeCall, fake_router
from client_workspace import CodexRun, WorkspaceTurn


app = QApplication.instance() or QApplication([])
output = Path('runtime')
output.mkdir(exist_ok=True)
with TemporaryDirectory() as directory:
    controller = DesktopController(directory,router=fake_router()[0],call_factory=FakeCall)
    window = ClientWindow(controller,desktop=True)
    pane = window.ensure_workspace()
    host = window.workspace_window
    host.show()
    sample = WorkspaceTurn('请检查一下今天的设计图纸。',state='done',items={'reply':{
        'type':'agentMessage','text':'**图纸检查**\n\n建议先核对平面，再更新对应节点。'}})
    pane.active_chat.turns.append(sample)
    pane.render_history()
    QTest.qWait(300)
    for sample_theme in ('dark','light'):
        window.apply_theme(sample_theme)
        QTest.qWait(150)
        host.grab().save(str(output/f'phase3-after-work{sample_theme}.png'))
    pane.active_chat.turns.clear()
    project = Path(directory)/'建筑设计'
    project.mkdir()
    pane.add_project(project)
    pane.set_chat_title(pane.active_chat,'图纸检查与节点整理')
    code = project/'drawing_review.py'
    code.write_text('# 图纸核对\nfrom pathlib import Path\n\n'
                    'def review_drawings(folder):\n    drawings = sorted(Path(folder).glob("*.pdf"))\n'
                    '    for drawing in drawings:\n        print(drawing.name)\n    return len(drawings)\n',encoding='utf-8')
    reply = ('## 图纸检查\n\n建议先核对平面，再更新对应节点。\n\n'
             '1. 核对轴网、标高和主要尺寸。\n2. 对照门窗表检查编号。\n3. 整理需要同步的节点。\n\n'
             '> 修改前保留当前版本，便于逐项核对。\n\n'
             '### 检查脚本\n\n```python\ncount = review_drawings("./drawings")\nprint(count)\n```\n\n'
             '| 检查项 | 状态 |\n| --- | --- |\n| 平面图 | 已核对 |\n| 节点详图 | 待确认 |')

    def capture(name):
        QTest.qWait(300)
        if name in ('normal','wide','preview','docked'):
            pane.history.verticalScrollBar().setValue(0)
            QTest.qWait(50)
        host.grab().save(str(output/f'phase3-{name}-{theme}.png'))

    for theme in ('dark','light'):
        window.apply_theme(theme)
        pane.set_docked(False)
        host.resize(920,700)
        pane.active_chat.turns.clear()
        pane.input.clear()
        pane.render_history(True)
        pane.refresh_controls()
        capture('empty')
        pane.input.setPlainText('请检查今天的设计图纸，并整理需要同步的节点。')
        capture('draft')
        pane.input.clear()
        done = WorkspaceTurn('请检查今天的设计图纸，并整理需要同步的节点。',state='done',items={
            'reply':{'type':'agentMessage','text':reply},
            'command':{'type':'commandExecution','status':'completed','command':'检查项目图纸',
                       'aggregatedOutput':'已检查 12 份图纸'},
            'files':{'type':'fileChange','status':'completed','changes':[{'path':'drawing_review.py'}]}})
        pane.active_chat.turns.append(done)
        pane.render_history(True)
        capture('normal')
        host.resize(1360,900)
        capture('wide')
        pane.preview.open_file(code)
        pane.preview_motion.setCurrentTime(pane.preview_motion.duration())
        capture('preview')
        while pane.preview.count():
            pane.preview.close_tab(0)
        pane.set_docked(True)
        host.resize(480,800)
        capture('docked')
        pane.set_docked(False)
        host.resize(920,700)
        pending = WorkspaceTurn('继续检查节点索引。',items={
            'reply':{'type':'agentMessage','text':'正在对照平面编号与详图索引。'},
            'command':{'type':'commandExecution','status':'inProgress','command':'检查节点索引'}})
        pane.active_chat.turns.append(pending)
        run = CodexRun(pane.active_chat,pending,project,{})
        pane.active_chat.request = run
        pane.render_history(True)
        pane.refresh_controls()
        capture('running')
        run.approvals['example'] = ('item/commandExecution/requestApproval',{
            'command':'检查外部参考图纸','cwd':str(project),'reason':'需要读取你指定的参考目录。'})
        pane.refresh_controls()
        capture('approval')
        pane.active_chat.request = None
        pane.refresh_controls()
    window.workspace_voice.close()
    host.hide()
    controller.close().result(5)

cards = []
for title,name in [('空对话','empty'),('输入草稿','draft'),('普通窗口','normal'),('宽窗口阅读','wide'),
                   ('代码文件预览','preview'),('右侧吸附布局（模拟 480×800）','docked'),('运行中','running'),('等待审批','approval')]:
    cards.append(f'<section><h2>{title}</h2><div class="pair">'+''.join(
        f'<figure><figcaption>{label}</figcaption><a href="phase3-{name}-{theme}.png"><img src="phase3-{name}-{theme}.png"></a></figure>'
        for theme,label in [('dark','深色'),('light','浅色')])+'</div></section>')
baseline = '<section><h2>同内容改前 / 改后 · 920×700</h2>'+''.join(
    '<div class="pair">'+''.join(f'<figure><figcaption>{theme} · {stage}</figcaption><img src="phase3-{stage}-work{theme}.png"></figure>'
    for stage in ('before','after'))+'</div>' for theme in ('dark','light'))+'</section>'
html = ('<!doctype html><meta charset="utf-8"><title>Ronova 工作区第三阶段</title>'
        '<style>body{background:#1c1c1c;color:#ececef;font:15px "Segoe UI","Microsoft YaHei UI",sans-serif;margin:32px;}'
        'h1{font-size:24px}h2{font-size:18px;margin-top:36px}.pair{display:grid;grid-template-columns:1fr 1fr;gap:20px}'
        'figure{margin:0}figcaption{color:#aaa;margin:10px 0}img{width:100%;border-radius:12px}p{color:#aaa}</style>'
        '<h1>Ronova · 第三阶段工作区</h1><p>Qt 实际离屏渲染，模拟账号及项目，100% 逻辑像素。'
        '普通 920×700、宽窗口 1360×900、吸附布局模拟 480×800。Windows 原生多屏和 DPI 另行验收。'
        '点击图片查看原尺寸。</p>'+baseline+''.join(cards))
(output/'phase3-review.html').write_text(html,encoding='utf-8')
print(output/'phase3-review.html')
