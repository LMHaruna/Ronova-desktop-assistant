"""Desktop automation on isolated files and simulated Explorer icons."""
from dataclasses import replace
from pathlib import Path
import tempfile
from types import SimpleNamespace
import unittest
from unittest.mock import Mock, patch

from PySide6.QtCore import QPoint, QRect, QSize
from PySide6.QtTest import QTest
from PySide6.QtWidgets import QApplication
from client_desktop_organizer import (DesktopOrganizer, OrganizerLayout, OUTSIDE, UNASSIGNED,
                                      PANEL_GAP, left_layout, path_key)
from client_desktop_sort import classify, eligible
from client_store import Preferences


class DesktopSortTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.app = QApplication.instance() or QApplication([])

    def setUp(self):
        directory = tempfile.TemporaryDirectory()
        self.addCleanup(directory.cleanup)
        self.root = Path(directory.name)
        self.controller = SimpleNamespace(preferences=Preferences())
        self.organizer = DesktopOrganizer(self.root,self.controller)
        self.organizer.area = QRect(10,10,1200,740)
        self.organizer.grid = QSize(90,100)
        self.organizer.create_favorites()
        self.organizer.desktop = Mock()
        self.organizer.desktop.icon_rectangles.return_value = {}
        self.organizer.desktop.desktop_size.return_value = (1200,740)
        self.organizer.desktop.spacing.return_value = (90,100)
        self.organizer.desktop.window_bounds.return_value = (0,0,0,0)
        self.organizer.arrange()

    def tearDown(self):
        for panel in self.organizer.windows():
            panel.close()
            panel.deleteLater()
        self.app.processEvents()

    def file(self, name):
        path = self.root/name
        path.touch()
        return path_key(path)

    def test_local_semantics_and_examples(self):
        keys = [self.file(name) for name in ('毕业设计总平面图.dwg','设计任务书.pdf','原神.lnk',
                                               '旅行照片.jpg','网易云音乐.lnk','助手.lnk','Rhino.lnk')]
        groups = {'work':'生产力','personal':'日常','models':'AI','game':'游戏'}
        examples = {self.file('SketchUp.lnk'):'work'}
        result, degraded = classify(keys,groups,examples,{keys[5]:r'C:\Apps\ComfyUI\launcher.exe'})
        self.assertFalse(degraded)
        self.assertEqual([result[key] for key in keys],['生产力','生产力','游戏','日常','影音娱乐','AI','生产力'])

    def test_custom_titles_without_encoder(self):
        keys = [self.file(name) for name in ('总图.dwg','Chrome.lnk','Steam.lnk','老谢作业.pdf')]
        titles = ['Working','Network','Games','老谢的课']
        with patch('client_desktop_sort.embeddings',side_effect=OSError):
            result,degraded = classify(keys,dict(enumerate(titles)),{},{})
        self.assertTrue(degraded)
        self.assertEqual([result[key] for key in keys],titles)

    def test_renamed_default_is_protected(self):
        organizer = self.organizer
        key = self.file('方案.pdf')
        organizer.state = replace(organizer.state,groups=((UNASSIGNED,'个人'),),placements={key:UNASSIGNED})
        self.assertFalse(organizer.sortable(key))

    def test_single_file_creates_group_and_retains_manual_exclusion(self):
        organizer = self.organizer
        first,second = self.file('歌.mp3'),self.file('保留.mp3')
        organizer.items = {first:(0,0),second:(0,100)}
        organizer.state = replace(organizer.state,placements={second:OUTSIDE},outside_by_default=True)
        organizer.pending_sort = {first:1}
        organizer.finish_sort(0,{first:1},{first:'影音娱乐'},(False,False,organizer.state))
        saved = OrganizerLayout.load(organizer.state_path)
        self.assertEqual(saved.placements[second],OUTSIDE)
        self.assertEqual(dict(saved.groups)[saved.placements[first]],'影音娱乐')
        self.assertEqual(len(saved.groups),2)

    def test_manual_move_while_classifying_wins(self):
        organizer = self.organizer
        key = self.file('项目.pdf')
        organizer.items = {key:(0,0)}
        organizer.pending_sort = {key:1}
        original = organizer.state
        organizer.state = replace(original,placements={key:OUTSIDE})
        organizer.finish_sort(0,{key:1},{key:'工作'},(False,False,original))
        self.assertEqual(organizer.state.placements[key],OUTSIDE)

    def test_temporary_files_and_disabled_creation(self):
        self.assertFalse(eligible(self.file('~$草稿.docx')))
        self.assertFalse(eligible(self.file('下载.crdownload')))
        self.controller.preferences.organizer_create = False
        organizer = self.organizer
        key = self.file('项目.pdf')
        organizer.items = {key:(0,0)}
        organizer.pending_sort = {key:1}
        organizer.finish_sort(0,{key:1},{key:'工作'},(False,False,organizer.state))
        self.assertEqual(organizer.state.placements[key],UNASSIGNED)

    def test_panel_labels_count_and_interrupted_alignment(self):
        panel=self.organizer.favorites
        panel.show()
        panel.items.addItem('测试')
        self.assertEqual(panel.count_label.text(),'1')
        layout,_=panel.items.tiles.label_layout('建筑设计方案说明'*16+'.pdf')
        self.assertLessEqual(layout.lineCount(),2)
        panel.items.clear()
        self.assertEqual(panel.count_label.text(),'0')
        panel.slide.setStartValue(QPoint(5,5))
        panel.slide.setEndValue(QPoint(105,105))
        panel.slide.start()
        panel.slide.setCurrentTime(100)
        with patch.object(self.organizer,'raise_panel'):
            panel.begin_move()
        self.assertEqual(panel.slide.state(),panel.slide.State.Stopped)
        self.assertTrue(panel.save_timer.isActive())

    def test_pack_columns_and_preserve_sizes_on_negative_monitor(self):
        area = QRect(-1600,10,1000,500)
        sizes = [('first',QSize(120,490)),('second',QSize(280,200)),
                 ('third',QSize(240,200)),('fourth',QSize(260,220))]
        positions = left_layout(area,sizes)
        self.assertEqual(positions['second'],area.topLeft())
        self.assertEqual(positions['fourth'],positions['second']+QPoint(0,200+PANEL_GAP))
        self.assertEqual(positions['third'],area.topLeft()+QPoint(280+PANEL_GAP,0))
        self.assertEqual(positions['first'],area.topLeft()+QPoint(520+2*PANEL_GAP,0))
        self.assertIsNone(left_layout(QRect(0,0,300,500),sizes))

    def test_fit_wide_panels_in_one_column(self):
        sizes = list(enumerate(QSize(width,200) for width in (300,120,300,120)))
        positions = left_layout(QRect(0,0,450,430),sizes)
        self.assertEqual(positions[0].x(),positions[2].x())

    def test_sort_waits_for_capture_without_reclassifying(self):
        organizer = self.organizer
        key = self.file('工作.pdf')
        organizer.items = {key:(0,0)}
        organizer.pending_sort = {key:1}
        organizer.capture_hidden = organizer.sort_running = True
        organizer.finish_sort(0,{key:1},{key:'工作'},(False,False,organizer.state))
        self.assertTrue(organizer.sort_running)
        organizer.capture_hidden = False
        QTest.qWait(450)
        self.assertIn(key,organizer.state.placements)

    def test_poll_and_worker_apply_to_simulated_desktop(self):
        organizer = self.organizer
        organizer.desktop.flags.return_value = (0,0)
        key = self.file('旅行照片.jpg')
        organizer.desktop.positions.return_value = {key:(800,300)}
        with patch.object(organizer,'load_icons'), patch('requests.post') as network:
            organizer.refresh_items()
            self.assertNotIn(key,organizer.state.placements)
            organizer.pending_sort[key] = 0
            organizer.refresh_items()
            for _ in range(200):
                QTest.qWait(25)
                if not organizer.sort_running:
                    break
            self.assertEqual(dict(organizer.state.groups)[organizer.state.placements[key]],'日常')
            network.assert_not_called()
