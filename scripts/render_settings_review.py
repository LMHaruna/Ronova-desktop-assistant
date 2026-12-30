"""Offline settings review using temporary preferences and synthetic model state."""
from dataclasses import replace
from pathlib import Path
from tempfile import TemporaryDirectory
import sys

sys.path.insert(0,str(Path(__file__).resolve().parents[1]))
from PySide6.QtWidgets import QApplication
from PySide6.QtTest import QTest
from client_app import ClientWindow
from client_controller import DesktopController
from client_fixtures import FakeCall, fake_router

app = QApplication([])
stage = sys.argv[1] if len(sys.argv)>1 else 'after'
with TemporaryDirectory() as directory:
    controller = DesktopController(directory,router=fake_router()[0],call_factory=FakeCall)
    window = ClientWindow(controller,desktop=True)
    window.codex.start = lambda: None
    pane = window.settings_pane
    host = window.settings_window
    host.show()
    for theme in ('dark','light'):
        controller.preferences = replace(controller.preferences,theme=theme)
        pane.values = replace(controller.preferences)
        pane.refresh_values()
        window.apply_theme(theme)
        pane.stack.setCurrentWidget(pane.root,animate=False)
        QTest.qWait(300)
        host.grab().save(f'runtime/phase4-{stage}-home-{theme}.png')
        if hasattr(pane,'home_scroll'):
            pane.home_scroll.verticalScrollBar().setValue(pane.home_scroll.verticalScrollBar().maximum())
            QTest.qWait(80)
            host.grab().save(f'runtime/phase4-{stage}-home-bottom-{theme}.png')
            pane.home_scroll.verticalScrollBar().setValue(pane.home_scroll.verticalScrollBar().maximum()//2)
            QTest.qWait(80)
            host.grab().save(f'runtime/phase4-{stage}-home-middle-{theme}.png')
            pane.home_scroll.verticalScrollBar().setValue(0)
        pane.choose_models()
        QTest.qWait(350)
        host.grab().save(f'runtime/phase4-{stage}-models-{theme}.png')
        pane.toggle_provider('qwen')
        QTest.qWait(400)
        host.grab().save(f'runtime/phase4-{stage}-qwen-{theme}.png')
        if hasattr(pane,'codex_detail'):
            pane.choose_models()
            pane.toggle_codex_provider()
            QTest.qWait(350)
            host.grab().save(f'runtime/phase4-{stage}-chatgpt-{theme}.png')
        if hasattr(pane,'appearance_page'):
            pane.stack.setCurrentWidget(pane.appearance_page)
            QTest.qWait(350)
            host.grab().save(f'runtime/phase4-{stage}-appearance-{theme}.png')
            from PySide6.QtWidgets import QScrollArea
            appearance_scroll = pane.appearance_page.findChild(QScrollArea)
            appearance_scroll.verticalScrollBar().setValue(appearance_scroll.verticalScrollBar().maximum())
            QTest.qWait(80)
            host.grab().save(f'runtime/phase4-{stage}-appearance-bottom-{theme}.png')
            appearance_scroll.verticalScrollBar().setValue(0)
        if hasattr(pane,'about_page'):
            pane.stack.setCurrentWidget(pane.about_page)
            QTest.qWait(350)
            host.grab().save(f'runtime/phase4-{stage}-about-{theme}.png')
    controller.close().result(5)
    host.hide()
print('settings review: '+stage)


if stage == 'after':
    sections = []
    for caption,name in [('设置首页','home'),('供应商卡片','models'),('Qwen 详情','qwen')]:
        sections.append('<section><h2>'+caption+'</h2><div class="grid">'+''.join(
            f'<figure><figcaption>{label} · {step}</figcaption><a href="phase4-{step}-{name}-{theme}.png"><img src="phase4-{step}-{name}-{theme}.png"></a></figure>'
            for theme,label in (('dark','深色'),('light','浅色')) for step in ('before','after'))+'</div></section>')
    for caption,name in [('声音与界面','home-middle'),('首页下半部','home-bottom'),('ChatGPT 登录与模型','chatgpt'),('界面外观','appearance'),
                         ('外观选项下半部','appearance-bottom'),('关于 Ronova','about')]:
        sections.append('<section><h2>'+caption+'</h2><div class="pair">'+''.join(
            f'<figure><figcaption>{label}</figcaption><a href="phase4-after-{name}-{theme}.png"><img src="phase4-after-{name}-{theme}.png"></a></figure>'
            for theme,label in (('dark','深色'),('light','浅色')) )+'</div></section>')
    html = ('<!doctype html><meta charset="utf-8"><title>Ronova 第四阶段设置改造</title>'
            '<style>body{background:#1c1c1c;color:#ececef;font:15px "Segoe UI","Microsoft YaHei UI",sans-serif;margin:32px}'
            'h1{font-size:24px}h2{font-size:18px;margin-top:36px}.grid,.pair{display:grid;gap:20px}'
            '.grid{grid-template-columns:repeat(4,minmax(0,1fr))}.pair{grid-template-columns:repeat(2,minmax(0,420px))}'
            'figure{margin:0}figcaption,p{color:#aaa}figcaption{margin:10px 0}img{width:100%;border-radius:14px}'
            '@media(max-width:900px){.grid{grid-template-columns:1fr 1fr}}</style>'
            '<h1>Ronova · 第四阶段设置系统</h1><p>Qt 实际离屏渲染，临时配置与模拟服务；420×654 逻辑像素、100% 字号。'
            '未使用真实账号或密钥，未启动设备及云服务。点击图片查看原尺寸。</p>'+''.join(sections))
    Path('runtime/phase4-review.html').write_text(html,encoding='utf-8')
