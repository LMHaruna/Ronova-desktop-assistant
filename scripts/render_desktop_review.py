from pathlib import Path
import sys
from unittest.mock import Mock
from PySide6.QtWidgets import QApplication,QListWidgetItem,QStyle
from PySide6.QtGui import QImage,QColor,QPainter
from PySide6.QtCore import QSize,QPoint
from client_fonts import load_fonts
from client_theme import set_theme
from client_desktop_organizer import GroupPanel,PanelSettings
from client_game_overlay import GameOverlay
from client_hardware import HardwareReading

app=QApplication([])
load_fonts()
stage=sys.argv[1]
for theme,color in [('dark','#273348'),('light','#e6ded6')]:
    set_theme(theme)
    wall=QImage(400,370,QImage.Format.Format_RGB32)
    wall.fill(QColor(color))
    owner=Mock(icon_size=40)
    owner.wallpaper_for.return_value=(wall,QPoint())
    panel=GroupPanel(owner,'demo','设计资料',QSize(98,105),PanelSettings())
    panel.setGeometry(0,0,317,254)
    for name in ['项目方案','节点详图.pdf','建筑施工图设计说明与技术规范修订版.docx','参考图纸']:
        item=QListWidgetItem(app.style().standardIcon(QStyle.StandardPixmap.SP_DirIcon),name,panel.items)
        panel.items.entries[name]=item
    panel.items.update_row_height()
    panel.show()
    app.processEvents()
    bar=GameOverlay()
    bar.reading=HardwareReading(gpu_load=77,gpu_temperature=89,memory_load=61,game_fps=None)
    painter=QPainter(wall)
    painter.drawPixmap(41,26,panel.grab())
    painter.drawPixmap(28,310,bar.grab())
    painter.end()
    wall.save(f'runtime/phase8-{stage}-{theme}.png')
    panel.close()
    bar.close()
if stage=='after':
    Path('runtime/phase8-review.html').write_text('<meta charset=utf-8><title>桌面分区</title><style>body{background:#202020;color:white;font:16px sans-serif}figure{display:inline-grid;gap:12px;margin:16px}</style>'+''.join(f'<figure>{label} · {caption}<img src="phase8-{step}-{theme}.png"></figure>' for theme,label in [('dark','深色'),('light','浅色')] for step,caption in [('before','改前'),('after','改后')]),encoding='utf8')
