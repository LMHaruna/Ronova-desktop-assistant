"""Render launcher fixtures over synthetic wallpapers, without hardware sampling."""
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import patch
import sys
import threading

sys.path.insert(0,str(Path(__file__).resolve().parents[1]))
from PySide6.QtCore import QPoint, QRect, Qt
from PySide6.QtGui import QColor, QPainter, QPixmap
from PySide6.QtWidgets import QApplication
from client_hardware import HardwareReading
from client_scene import SceneAssets
from client_shell import DesktopLauncher
from client_theme import set_theme
from client_fonts import load_fonts

app=QApplication([])
load_fonts()
root=Path(__file__).resolve().parents[1]
stage=sys.argv[1] if len(sys.argv)>1 else 'after'
keys=('companion','screenshot','workspace','desktop-organizer','settings')
sampler=SimpleNamespace(reading=HardwareReading(),hardware_visible=threading.Event(),stop=lambda:None)
with patch('client_shell.HardwareSampler',return_value=sampler),patch('client_shell.available_at',return_value=QRect(-2000,-2000,4000,4000)):
    launcher=DesktopLauncher(SceneAssets(root),root/'design/desktop-assistant-icons',tuple((key,key,lambda:None) for key in keys))
    launcher.show(); launcher.watch.stop(); launcher.game_watch.stop(); launcher.avatar.refresh.stop()
    def capture(name,theme,wallpaper):
        picture=QPixmap(360,360); picture.fill(QColor(wallpaper))
        painter=QPainter(picture)
        painter.setPen(Qt.PenStyle.NoPen)
        if name=='complex':
            for i,color in enumerate(('#F4F0E8','#595E67','#C6AD94','#343C46','#AEB6C3')):
                painter.setBrush(QColor(color)); painter.drawRect(i*72,0,72,360)
        painter.drawPixmap((360-launcher.width())//2,(360-launcher.height())//2,launcher.grab())
        painter.end(); picture.save(f'runtime/phase7-{stage}-{name}-{theme}.png')
    for theme in ('dark','light'):
        set_theme(theme)
        wallpaper='#24272D' if theme=='dark' else '#ECEDEF'
        for name in ('collapsed','expanded','hardware','missing','complex'):
            launcher.animation.stop(); launcher.avatar.animation.stop()
            launcher.place_buttons(0 if name in ('collapsed','hardware','missing') else 600)
            launcher.avatar.animation.setCurrentTime(0)
            if name in ('hardware','missing'):
                launcher.avatar.reading=HardwareReading() if name=='missing' else HardwareReading(cpu_load=24,memory_load=61,gpu_load=38,gpu_temperature=56)
                launcher.avatar.show_hardware(); launcher.avatar.animation.stop()
                launcher.avatar.animation.setCurrentTime(launcher.avatar.animation.duration())
                launcher.avatar.hold.stop()
            if hasattr(launcher,'set_panel_key'): launcher.set_panel_key('workspace' if name=='expanded' else None)
            capture(name,theme,wallpaper)
        if stage=='after':
            for size in (132,196):
                launcher.avatar.animation.setCurrentTime(0); launcher.set_avatar_size(size)
                launcher.place_buttons(600); capture(f'size-{size}',theme,wallpaper)
            launcher.set_avatar_size(164)
            launcher.avatar.reading=HardwareReading(cpu_load=10,memory_load=72,gpu_load=None,game_fps=60)
            launcher.avatar.show_hardware(); launcher.avatar.animation.stop()
            launcher.avatar.animation.setCurrentTime(launcher.avatar.animation.duration()); launcher.avatar.hold.stop()
            launcher.place_buttons(0); capture('fps',theme,wallpaper)
    launcher.close()
print('launcher review: '+stage)
if stage=='after':
    sections=[]
    for title,name in [('头像','collapsed'),('五个入口','expanded'),('本机硬件','hardware'),('缺失数据','missing'),('复杂壁纸','complex')]:
        sections.append('<section><h2>'+title+'</h2><div class="grid">'+''.join(
            f'<figure><figcaption>{label} · {step}</figcaption><a href="phase7-{step}-{name}-{theme}.png"><img src="phase7-{step}-{name}-{theme}.png"></a></figure>'
            for theme,label in (('dark','深色'),('light','浅色')) for step in ('before','after'))+'</div></section>')
    for title,name in [('小头像','size-132'),('大头像','size-196'),('附加帧率与部分缺失','fps')]:
        sections.append('<section><h2>'+title+'</h2><div class="pair">'+''.join(
            f'<figure><figcaption>{label}</figcaption><a href="phase7-after-{name}-{theme}.png"><img src="phase7-after-{name}-{theme}.png"></a></figure>'
            for theme,label in (('dark','深色'),('light','浅色')))+'</div></section>')
    Path('runtime/phase7-review.html').write_text('<!doctype html><meta charset="utf-8"><title>Ronova 第七阶段</title>'
        '<style>body{background:#1c1c1c;color:#ececef;font:15px "Segoe UI","Microsoft YaHei UI";margin:32px}.grid,.pair{display:grid;gap:20px}.grid{grid-template-columns:repeat(4,minmax(0,1fr))}.pair{grid-template-columns:repeat(2,minmax(0,360px))}figure{margin:0}img{width:100%;border-radius:14px}figcaption,p{color:#aaa}h2{margin-top:36px}@media(max-width:900px){.grid{grid-template-columns:1fr 1fr}}</style>'
        '<h1>Ronova · 桌面悬浮头像</h1><p>Qt 离屏渲染，360×360 逻辑像素画布，100% 字号；合成壁纸、模拟硬件数据，没有采集真实硬件或启动游戏。小/中/大头像为 132/164/196 px。</p>'+''.join(sections),encoding='utf-8')
