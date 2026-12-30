"""Local Qt fixtures for call and relationship review; never starts capture/audio."""
from dataclasses import replace
from pathlib import Path
from tempfile import TemporaryDirectory
import sys
import time

sys.path.insert(0,str(Path(__file__).resolve().parents[1]))
from PySide6.QtWidgets import QApplication, QScrollArea
from PySide6.QtTest import QTest
from client_app import ClientWindow
from client_controller import DesktopController
from client_fixtures import FakeCall, fake_router
from client_motion import SpeakingMotion
from client_oath_panel import OathDialog

app = QApplication([])
stage = sys.argv[1] if len(sys.argv)>1 else 'after'
with TemporaryDirectory() as folder:
    controller = DesktopController(folder,router=fake_router()[0],call_factory=FakeCall)
    for content,category in [('我正在学习建筑设计。','fact'),('我喜欢喝热茶，不喜欢太甜。','preference'),('周末留一些时间散步。','event')]:
        controller.memory.save(content,category)
    window = ClientWindow(controller,desktop=True)
    window.timer.stop(); window.motion_timer.stop()
    window.codex.start = lambda:None
    baseline = dict(window.state)
    for theme in ('dark','light'):
        controller.preferences = replace(controller.preferences,theme=theme)
        window.apply_theme(theme)
        for name,changes in [('idle',{}),('incoming',dict(incoming={'id':'preview','reason':'忙完了吗？一起休息一会儿吧。'})),
                             ('connected',dict(call_requested=True,active=True,microphone_state='listening')),
                             ('muted',dict(call_requested=True,active=True,muted=True,speaker_muted=True)),
                             ('speaking',dict(call_requested=True,active=True,playing=True,playback_level=.5)),
                             ('error',dict(microphone_error='未能打开所选麦克风')),
                             ('video',dict(call_requested=True,active=True,playing=True,playback_level=.5))]:
            window.open_call(); QTest.qWait(280)
            window.video_call = name=='video'
            window.state = {**baseline,**changes}
            window.call_started = time.monotonic()-125 if changes.get('call_requested') else None
            window.speaking_motion = SpeakingMotion()
            for _ in range(20): window.speaking_motion.tick(changes.get('playing',False),.5)
            if hasattr(window,'refresh_call_controls'): window.refresh_call_controls()
            window.show(); app.processEvents()
            window.grab().save(f'runtime/phase6-{stage}-{name}-{theme}.png')
        window.video_call = False; window.state = baseline.copy()
        window.hide()
        pane = window.settings_pane.memory_page
        host = window.settings_window
        host.show(); window.settings_pane.stack.setCurrentWidget(pane)
        pane.open(); QTest.qWait(300)
        host.grab().save(f'runtime/phase6-{stage}-memory-{theme}.png')
        scroll = pane.home.findChild(QScrollArea)
        scroll.verticalScrollBar().setValue(350); QTest.qWait(80)
        host.grab().save(f'runtime/phase6-{stage}-memories-{theme}.png')
        if stage=='after' and getattr(pane,'memory_cards',None):
            pane.memory_cards[0].reveal(True)
            host.grab().save(f'runtime/phase6-after-memory-actions-{theme}.png')
        pane.choose_stage(); QTest.qWait(280)
        host.grab().save(f'runtime/phase6-{stage}-relationship-{theme}.png')
        if stage=='after':
            scroll = pane.stages.findChild(QScrollArea)
            scroll.verticalScrollBar().setValue(scroll.verticalScrollBar().maximum()); QTest.qWait(80)
            host.grab().save(f'runtime/phase6-after-oath-settings-{theme}.png')
            # Render only the existing local poster, without opening/starting the ceremony.
            dialog = OathDialog(window); dialog.timer.stop()
            dialog.open_animation.stop(); dialog.opacity.setOpacity(1.)
            dialog.resize(1000,640)
            dialog.grab().save(f'runtime/phase6-after-oath-overlay-{theme}.png')
            dialog.status.setText('未能保存，请重试。')
            dialog.grab().save(f'runtime/phase6-after-oath-error-{theme}.png')
            dialog.reject()
        host.hide()
    controller.close().result(5)
    window.hide()
print('call and relationship review: '+stage)

if stage=='after':
    sections=[]
    for title,name in [('等待通话','idle'),('来电','incoming'),('已接通','connected'),('双静音','muted'),('声音活动','speaking'),('设备异常','error'),('视频通话','video'),('记忆与关系','memory'),('记忆卡片','memories'),('关系与誓约','relationship')]:
        sections.append('<section><h2>'+title+'</h2><div class="grid">'+''.join(
            f'<figure><figcaption>{label} · {step}</figcaption><a href="phase6-{step}-{name}-{theme}.png"><img src="phase6-{step}-{name}-{theme}.png"></a></figure>'
            for theme,label in (('dark','深色'),('light','浅色')) for step in ('before','after'))+'</div></section>')
    for title,name in [('记忆操作展开','memory-actions'),('誓约设置','oath-settings'),('誓约控件','oath-overlay'),('誓约异常提示','oath-error')]:
        sections.append('<section><h2>'+title+'</h2><div class="grid">'+''.join(
            f'<figure><figcaption>{label}</figcaption><a href="phase6-after-{name}-{theme}.png"><img src="phase6-after-{name}-{theme}.png"></a></figure>'
            for theme,label in (('dark','深色'),('light','浅色')) )+'</div></section>')
    Path('runtime/phase6-review.html').write_text('<!doctype html><meta charset="utf-8"><title>Ronova 第六阶段</title>'
        '<style>body{background:#1c1c1c;color:#ececef;font:15px "Segoe UI","Microsoft YaHei UI";margin:32px}.grid{display:grid;grid-template-columns:repeat(4,minmax(0,1fr));gap:20px}figure{margin:0}img{width:100%;border-radius:14px}figcaption,p{color:#aaa}h2{margin-top:36px}@media(max-width:900px){.grid{grid-template-columns:1fr 1fr}}</style>'
        '<h1>Ronova · 通话与角色界面</h1><p>实际 Qt 离屏渲染，临时配置、模拟状态；没有真实麦克风、在线模型或语音输出。通话窗口 374×709，设置窗口 420×654 逻辑像素。静态画面不代表实时摄像头画面。</p>'+''.join(sections),encoding='utf-8')
