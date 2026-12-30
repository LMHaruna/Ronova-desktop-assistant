from dataclasses import replace
import json
import os
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest.mock import patch
from PySide6.QtCore import QRect
from PySide6.QtWidgets import QApplication
from PySide6.QtTest import QTest
from client_app import ClientWindow
from client_controller import DesktopController
from client_fixtures import FakeCall,fake_router
from client_fonts import load_fonts
from client_workspace_controls import ModelPicker
from client_workspace import EFFORT_NAMES

app=QApplication([])
load_fonts()
target=Path('runtime/ui-acceptance')
target.mkdir(parents=True,exist_ok=True)
scale=os.environ.get('QT_SCALE_FACTOR','1')
adapt=os.environ.get('RONOVA_ADAPT')=='1'
records=[]
with TemporaryDirectory() as directory,patch('client_codex.CodexAppServer.start'),patch('client_models.environment',return_value='fixture-key'):
    controller=DesktopController(directory,router=fake_router()[0],call_factory=FakeCall)
    window=ClientWindow(controller,desktop=True)
    window.timer.stop()
    pane=window.ensure_workspace()
    pane.library_timer.stop()
    host=window.workspace_window
    try:
        for theme in ('dark','light'):
            controller.preferences=replace(controller.preferences,theme=theme,font_scale=130 if adapt else 100)
            window.settings_pane.values=replace(controller.preferences)
            window.settings_pane.refresh_values()
            window.apply_theme(theme)
            if adapt:
                window.resize(248,460)
                window.text(); window.show(); QTest.qWait(280)
                picture=window.grab()
                picture.save(str(target/f'adapt-{scale}-{theme}.png'))
                assert picture.width()==round(window.width()*picture.devicePixelRatio())
                assert window.text_pane.input.isVisible()
                records.append(dict(theme=theme,scale=scale,logical=[window.width(),window.height()],pixels=[picture.width(),picture.height()],font=130))
                window.hide()
                continue
            cooling=window.settings_pane.cooling_page
            host.hide()
            window.settings_window.show()
            window.settings_pane.stack.setCurrentWidget(cooling)
            QTest.qWait(280)
            window.settings_window.grab().save(str(target/f'cooling-{theme}.png'))
            window.settings_window.hide()
            host.show(); host.resize(920,700)
            for section in pane.library_sections:
                section.header.setChecked(True)
                section.items.clear()
                section.items.addItem('local-editor' if section is pane.library_sections[0] else 'draft-skill')
                section.show()
            QTest.qWait(300)
            host.grab().save(str(target/f'extensions-{theme}.png'))
            for index,section in enumerate(pane.library_sections):
                section.header.setChecked(False)
            for name,section in zip(('mcp','skills'),pane.library_sections):
                section.header.click()
                QTest.qWait(280)
                host.grab().save(str(target/f'{name}-{theme}.png'))
                section.header.setChecked(False)
            for width,height in ((1920,1080),(2560,1440),(3840,2160)):
                host.resize(width,height); app.processEvents()
                host.grab().save(str(target/f'resolution-{width}-{theme}.png'))
                records.append(dict(theme=theme,requested=[width,height],actual=[host.width(),host.height()]))
            catalog={'gpt-fixture-long-model':{'model':'gpt-fixture-long-model','displayName':'GPT · 模拟长名称模型 · 工作区验收','supportedReasoningEfforts':[{'reasoningEffort':'low'},{'reasoningEffort':'high'}]}}
            picker=ModelPicker(catalog,'gpt-fixture-long-model','low',EFFORT_NAMES,lambda *_:None,QRect(0,0,800,600))
            picker.setStyleSheet(pane.styleSheet())
            picker.show(); app.processEvents()
            picker.grab().save(str(target/f'model-picker-{theme}.png'))
            picker.close()
    finally:
        if window.workspace_voice is not None: window.workspace_voice.close()
        host.hide(); window.settings_window.hide()
        controller.close().result(5)
        window.close()
(target/f'adapt-{scale}.json' if adapt else target/'resolution.json').write_text(json.dumps(records,indent=2),encoding='utf8')
