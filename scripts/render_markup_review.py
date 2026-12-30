from pathlib import Path
import sys
from PySide6.QtWidgets import QApplication
from PySide6.QtGui import QImage,QColor,QPainter
from client_fonts import load_fonts
from client_theme import set_theme
from client_markup import MarkupEditor,Mark
app=QApplication([])
load_fonts()
stage=sys.argv[1]
image=QImage(700,390,QImage.Format.Format_RGB32)
image.fill(QColor('#e4eaf0'))
p=QPainter(image)
p.fillRect(60,60,260,190,QColor('#6485a1'))
p.fillRect(350,100,270,160,QColor('#c9ad83'))
p.end()
for theme in ('dark','light'):
    set_theme(theme)
    editor=MarkupEditor()
    editor.resize(620,440)
    editor.open(image,(Mark('rect',((45,45),(330,265))),))
    editor.show()
    app.processEvents()
    editor.grab().save(f'runtime/phase9-{stage}-{theme}.png')
    editor.resize(300,440)
    app.processEvents()
    editor.grab().save(f'runtime/phase9-{stage}-narrow-{theme}.png')
    editor.close()
    if stage=='after':
        from client_capture import ScreenFrame,SelectionOverlay
        from PySide6.QtCore import QRect
        from unittest.mock import Mock
        capture=Mock(selections=[],region=QRect(60,60,460,210),ready=True,dragging=False)
        overlay=SelectionOverlay(capture,app.primaryScreen(),ScreenFrame(QRect(0,0,700,390),image))
        capture.owner=overlay
        overlay.present_controls()
        overlay.show()
        app.processEvents()
        overlay.grab().save(f'runtime/phase9-capture-{theme}.png')
        overlay.close()
if stage=='after':
    Path('runtime/phase9-review.html').write_text('<meta charset=utf-8><title>截图标注</title><style>body{background:#202020;color:white;font:16px sans-serif}figure{display:inline-grid;gap:12px;margin:16px}img{max-width:620px}</style>'+''.join(f'<figure>{label} · {step}<img src="phase9-{step}-{name}{theme}.png"></figure>' for name in ('','narrow-') for theme,label in [('dark','深色'),('light','浅色')] for step in ('before','after')),encoding='utf8')

if stage=='after':
    gallery=Path('runtime/phase9-review.html')
    gallery.write_text(gallery.read_text('utf8')+''.join(f'<figure>框选工具栏 · {theme}<img src="phase9-capture-{theme}.png"></figure>' for theme in ('dark','light')),encoding='utf8')
