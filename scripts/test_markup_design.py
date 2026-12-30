"""Image integrity, annotation history and feedback lifecycle regressions."""
import json
from pathlib import Path
import time
import unittest
import psutil
from PySide6.QtCore import QPoint, Qt, QVariantAnimation
from PySide6.QtGui import QColor, QImage
from PySide6.QtTest import QTest
from PySide6.QtWidgets import QApplication, QWidget
from client_fonts import load_fonts
from client_feedback import FeedbackLabel
from client_markup import Mark, MarkupEditor, marked_image, mark_path
from client_motion import ThemeVeil, set_motion_enabled
from client_theme import set_theme


class MarkupDesign(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.app=QApplication.instance() or QApplication([])
        load_fonts()

    def setUp(self):
        self.editor=MarkupEditor()
        self.editor.resize(620,440)
        self.image=QImage(300,180,QImage.Format.Format_RGB32)
        self.image.fill(QColor('#6485a1'))
        self.editor.open(self.image,())
        self.editor.show(); self.app.processEvents()

    def tearDown(self):
        self.editor.close(); set_motion_enabled(True)

    def test_width_arrow_and_undo_preserve_existing_marks_and_source(self):
        canvas=self.editor.canvas
        self.editor.width_menu.actions()[-1].trigger()
        self.assertEqual(canvas.width_factor,2.5)
        self.editor.select_tool('arrow')
        QTest.mousePress(canvas,Qt.MouseButton.LeftButton,pos=QPoint(30,60))
        QTest.mouseRelease(canvas,Qt.MouseButton.LeftButton,pos=QPoint(150,60))
        self.assertEqual(canvas.marks[0].width,2.5)
        self.assertGreater(mark_path(self.image,canvas.marks[0]).elementCount(),2)
        self.editor.width_menu.actions()[0].trigger()
        self.assertEqual(canvas.marks[0].width,2.5)
        preview=marked_image(self.image,canvas.marks)
        self.assertNotEqual(preview,self.image)
        self.assertEqual(self.image.pixelColor(100,60).name(),'#6485a1')
        canvas.undo(); self.assertFalse(canvas.marks)
        self.assertTrue(self.editor.redo_button.isEnabled())
        canvas.redo(); self.assertEqual(canvas.marks[0].width,2.5)
        canvas.tool='erase'
        start,end=canvas.marks[0].points
        middle=((start[0]+end[0])/2,(start[1]+end[1])/2)
        canvas.begin_gesture(middle); canvas.erase_to(middle)
        self.assertFalse(canvas.marks)

    def test_theme_icons_and_small_toolbar_keep_original_image(self):
        for theme in ('dark','light'):
            set_theme(theme); self.editor.refresh_theme_icons()
            for size in ((620,440),(300,440)):
                self.editor.resize(*size); self.app.processEvents()
                self.assertTrue(self.editor.rect().contains(self.editor.bar.geometry()))
                for button in self.editor.icon_controls:
                    self.assertFalse(button.icon().isNull())
                self.assertEqual(self.editor.canvas.image,self.image)
        self.assertFalse(self.editor.undo_button.isEnabled())

    def test_feedback_plain_text_recovery_and_clear(self):
        label=FeedbackLabel()
        label.setText('Connection timeout <b>服务</b>')
        self.assertIn('检查网络',label.text())
        self.assertEqual(label.textFormat(),Qt.TextFormat.PlainText)
        self.assertEqual(label.property('feedbackKind'),'error')
        label.setText('已保存'); self.assertEqual(label.property('feedbackKind'),'status')
        label.clear(); self.assertTrue(label.isHidden()); label.close()

    def test_theme_fade_finishes_on_resize_and_motion_can_be_disabled(self):
        host=QWidget(); host.resize(120,100); host.show()
        try:
            veil=ThemeVeil(host,host.grab())
            host.resize(140,100); self.app.processEvents()
            self.assertFalse(host.findChildren(ThemeVeil))
            set_motion_enabled(False)
            veil=ThemeVeil(host,host.grab())
            self.assertEqual(veil.animation.duration(),0)
        finally: host.close()

    def test_idle_motion_cpu_and_animation_cleanup(self):
        report={}; process=psutil.Process()
        for enabled in (True,False):
            set_motion_enabled(enabled)
            before=process.cpu_times()
            veil=ThemeVeil(self.editor,self.editor.grab())
            QTest.qWait(300)
            after=process.cpu_times()
            active_cpu=after.user+after.system-before.user-before.system
            start=process.cpu_times(); clock=time.perf_counter()
            QTest.qWait(700)
            end=process.cpu_times(); elapsed=time.perf_counter()-clock
            running=[a for a in self.editor.findChildren(QVariantAnimation) if a.state()==a.State.Running]
            self.assertFalse(running)
            report[str(enabled)]={'idle_process_cpu_seconds':round(end.user+end.system-start.user-start.system,4),
                                  'transition_process_cpu_seconds':round(active_cpu,4),'sample_seconds':round(elapsed,3),'running_animations':len(running)}
        report['gpu_measurement']=None
        Path('runtime/phase9-motion-profile.json').write_text(json.dumps(report,indent=2),encoding='utf8')


if __name__=='__main__': unittest.main()
