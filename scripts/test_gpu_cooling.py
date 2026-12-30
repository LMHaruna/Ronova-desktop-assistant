"""Check GPU curve editing and restoration without touching physical hardware."""

from pathlib import Path
import json
import queue
import tempfile
import unittest
from unittest.mock import Mock, patch

from PySide6.QtCore import Qt
from PySide6.QtTest import QTest
from PySide6.QtWidgets import QApplication, QLabel

from client_cooling_panel import CoolingPanel
from client_gpu_cooling import DEFAULT_CURVE, configured_speed, control_fans, curve_speed, validate_curve


class CoolingTests(unittest.TestCase):
    def test_curve_interpolation_bounds_and_high_temperature_override(self):
        curve = validate_curve([(40,30),(60,50),(80,80)])
        self.assertEqual([curve_speed(curve,temp) for temp in (10,50,70,83,85)],
                         [30,40,65,80,100])
        self.assertAlmostEqual(configured_speed(DEFAULT_CURVE,25),31.25)
        self.assertEqual(configured_speed(validate_curve([(80,45),(100,90)]),100),90)
        self.assertEqual(curve_speed(validate_curve([(80,45),(100,90)]),85),100)
        for bad in ([(50,29),(70,80)],[(50,40),(50,50)],[(10,40),(70,50)],[(50,40),(101,50)],
                    [(50,80),(70,40)]):
            with self.assertRaises(ValueError):
                validate_curve(bad)

    def test_restores_both_channels_after_a_partial_driver_failure(self):
        with tempfile.TemporaryDirectory() as folder:
            lease = Path(folder)/'lease.json'
            driver = Mock()
            driver.fan_report.return_value = {
                'temperature_c':55, 'driver_percent_range':[30,100],
                'channels':[{'index':i,'policy':'automatic','reported_rpm':0} for i in (0,1)],
                'set_speed_api_present':True, 'restore_default_api_present':True}
            commands = queue.Queue()
            commands.put({'curve':DEFAULT_CURVE})
            driver.call.side_effect = [0,4]
            with (patch('client_gpu_cooling.gpu_uuid',return_value='GPU-test'),
                  patch('client_gpu_cooling.restore',return_value=True) as restore):
                with self.assertRaisesRegex(RuntimeError,'NVML 4'):
                    control_fans(lease,driver,commands,Mock())
                restore.assert_called_once_with(driver,driver.device.return_value,[0,1])
            self.assertFalse(lease.exists())

    def test_curve_editor_saves_and_loads_edits_without_starting_the_driver(self):
        app = QApplication.instance() or QApplication([])
        with tempfile.TemporaryDirectory() as folder:
            page = CoolingPanel(Path(folder),QLabel('散热控制'))
            page.add_point()
            self.assertEqual(len(page.draft),len(DEFAULT_CURVE)+1)
            QTest.qWait(350)
            self.assertEqual(page.saved,page.draft)
            self.assertFalse(page.lease.exists())
            restored = CoolingPanel(Path(folder),QLabel('散热控制'))
            self.assertEqual(restored.saved,page.draft)
            self.assertTrue(restored.telemetry.isHidden())
            restored.shutdown()
            page.shutdown()
        self.assertIsNotNone(app)

    def test_clicking_a_curve_point_enables_numeric_edits(self):
        app = QApplication.instance() or QApplication([])
        with tempfile.TemporaryDirectory() as folder:
            root = Path(folder)
            config = root/'config/gpu-fan-curve.json'
            config.parent.mkdir()
            old = [(40,30),(60,45),(70,65),(80,90),(85,100)]
            config.write_text(json.dumps(old),encoding='utf-8')
            page = CoolingPanel(root,QLabel('散热控制'))
            page.resize(420,654)
            page.show()
            app.processEvents()
            self.assertEqual(page.saved,tuple(old))
            self.assertEqual(page.draft[:2],((20,30),(40,35)))
            self.assertEqual(page.draft[-1],(100,100))
            self.assertFalse(page.add.icon().isNull())
            self.assertFalse(page.remove.icon().isNull())
            QTest.mouseClick(page.plot,Qt.MouseButton.LeftButton,pos=page.plot.position(70,65).toPoint())
            self.assertEqual(page.temperature.value(),70)
            edit = page.temperature.lineEdit()
            edit.setFocus()
            edit.selectAll()
            QTest.keyClicks(edit,'72')
            QTest.keyClick(edit,Qt.Key.Key_Return)
            self.assertEqual(page.draft[page.point.currentIndex()],(72,65))
            self.assertEqual(page.saved,tuple(old))
            QTest.qWait(350)
            self.assertEqual(json.loads(config.read_text(encoding='utf-8')),
                             {'enabled':True,'curve':[list(point) for point in page.draft]})
            page.shutdown()
            page.close()

    def test_automatic_control_starts_by_default_and_remembers_switch(self):
        app = QApplication.instance() or QApplication([])
        with tempfile.TemporaryDirectory() as folder:
            root = Path(folder)
            page = CoolingPanel(root,QLabel('散热控制'))
            self.assertTrue(page.toggle.isChecked())
            with patch.object(page,'start_worker') as start:
                page.activate()
                start.assert_called_once_with()
            page.toggle.click()
            page.shutdown()
            restored = CoolingPanel(root,QLabel('散热控制'))
            self.assertFalse(restored.toggle.isChecked())
            with patch.object(restored,'start_worker') as start:
                restored.activate()
                start.assert_not_called()
            restored.shutdown()
        self.assertIsNotNone(app)
