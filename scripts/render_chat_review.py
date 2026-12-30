"""Render companion chat with local fixtures; no model or audio device calls."""
from dataclasses import replace
from pathlib import Path
from tempfile import TemporaryDirectory
import sys
import time

sys.path.insert(0,str(Path(__file__).resolve().parents[1]))
from PySide6.QtWidgets import QApplication
from PySide6.QtTest import QTest
from client_app import ClientWindow
from client_controller import DesktopController
from client_fixtures import FakeCall, fake_router

app = QApplication([])
stage = sys.argv[1] if len(sys.argv)>1 else 'after'
with TemporaryDirectory() as folder:
    controller = DesktopController(folder,router=fake_router()[0],call_factory=FakeCall)
    window = ClientWindow(controller,desktop=True)
    window.timer.stop()
    window.text(); window.show()
    pane = window.text_pane
    base = time.time()-900
    samples = [
        dict(id='one',user='今天终于把图纸画完了。',assistant='辛苦了。先放下鼠标，起来走两步吧。',state='completed',created=base,updated=base+10),
        dict(id='two',user='',assistant='窗外的天色已经暗了，记得开灯。',state='completed',source='proactive',created=base+30,updated=base+30),
        dict(id='three',user='平面和节点都改好了，剩下的明天再检查。',assistant='嗯。今晚就到这里，给自己留一点休息的时间。',state='completed',created=base+610,updated=base+620),
    ]
    for theme in ('dark','light'):
        controller.preferences = replace(controller.preferences,theme=theme)
        window.apply_theme(theme)
        for name,rows in [('conversation',samples),('long',[dict(id='long',user='请帮我核对明天要检查的内容。',assistant='先检查平面轴网与尺寸，再对照节点索引。\n\nThe drawing review includes A-101, B-203 and structural details.\n文件名：Architecture_Structure_Detail_Review_2026_12_29.pdf\n\n明天从最重要的三项开始。',state='completed')]),
                          ('pending',[dict(id='pending',user='接下来先检查哪一项？',assistant='',state='pending')]),
                          ('failed',[dict(id='failed',user='再看一下节点索引。',assistant='',state='failed')])]:
            window.state.update(responding=name=="pending",playing=False,playback_record_id=None,busy=False)
            controller.records = lambda data=rows:data
            pane.refresh()
            QTest.qWait(320)
            window.grab().save(f'runtime/phase5-{stage}-{name}-{theme}.png')
        if stage == 'after':
            for extra in ('empty','hover','playback'):
                rows = [] if extra=='empty' else [dict(id='extra',user='明天从哪里开始？',assistant='先核对最重要的三项，其他的逐项整理。',state='completed')]
                controller.records = lambda data=rows:data
                window.state.update(responding=False,playing=extra=='playback',playback_record_id='extra' if extra=='playback' else None)
                pane.refresh()
                if extra in ('hover','playback'): pane.history._messages[('extra',False)]['widget'].reveal(extra=='hover')
                QTest.qWait(300)
                window.grab().save(f'runtime/phase5-after-{extra}-{theme}.png')
            window.state.update(playing=False,playback_record_id=None)
            controller.records = lambda:[dict(id='input',user='再看一下节点索引。',assistant='',state='failed')]
            pane.refresh()
        pane.input.setPlainText('先检查楼梯和疏散，再核对门窗编号。\n节点索引也请保留在明天的清单里。')
        QTest.qWait(150)
        window.grab().save(f'runtime/phase5-{stage}-input-{theme}.png')
        pane.input.clear()
    controller.close().result(5)
    window.hide()
print('companion review: '+stage)


if stage == 'after':
    cards = []
    for title,name in [('聊天与分组','conversation'),('中英文与长文件名','long'),('生成中','pending'),('失败与重试','failed'),('多行输入','input')]:
        cards.append('<section><h2>'+title+'</h2><div class="grid">'+''.join(
            f'<figure><figcaption>{label} · {step}</figcaption><a href="phase5-{step}-{name}-{theme}.png"><img src="phase5-{step}-{name}-{theme}.png"></a></figure>'
            for theme,label in (('dark','深色'),('light','浅色')) for step in ('before','after'))+'</div></section>')
    for title,name in [('空对话','empty'),('消息操作展开','hover'),('播放指示与停止','playback')]:
        cards.append('<section><h2>'+title+'</h2><div class="pair">'+''.join(
            f'<figure><figcaption>{label}</figcaption><a href="phase5-after-{name}-{theme}.png"><img src="phase5-after-{name}-{theme}.png"></a></figure>'
            for theme,label in (('dark','深色'),('light','浅色')) )+'</div></section>')
    html = ('<!doctype html><meta charset="utf-8"><title>Ronova 第五阶段陪伴聊天</title>'
            '<style>body{background:#1c1c1c;color:#ececef;font:15px "Segoe UI","Microsoft YaHei UI",sans-serif;margin:32px}'
            'h1{font-size:24px}h2{font-size:18px;margin-top:36px}.grid,.pair{display:grid;gap:20px}'
            '.grid{grid-template-columns:repeat(4,minmax(0,1fr))}.pair{grid-template-columns:repeat(2,minmax(0,374px))}'
            'figure{margin:0}figcaption,p{color:#aaa}figcaption{margin:10px 0}img{width:100%;border-radius:14px}'
            '@media(max-width:900px){.grid{grid-template-columns:1fr 1fr}}</style>'
            '<h1>Ronova · 第五阶段陪伴聊天</h1><p>Qt 实际离屏渲染，374×709 逻辑像素、100% 字号，临时配置与模拟聊天。'
            '播放状态仅模拟指示，没有输出真实语音。前后时间标记来自生成截图的本地时间。</p>'+''.join(cards))
    Path('runtime/phase5-review.html').write_text(html,encoding='utf-8')
