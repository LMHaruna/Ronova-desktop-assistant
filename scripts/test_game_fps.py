"""Game identification and displayed-frame telemetry without starting a game."""
import io
from pathlib import Path
import tempfile
import time
import unittest
from unittest.mock import Mock, patch

from PySide6.QtGui import QPixmap
from PySide6.QtTest import QTest
from PySide6.QtWidgets import QApplication, QWidget

from client_game_fps import FrameSamples, GameFpsCapture, GameProcess, is_game_path, normalized, valid_presentmon
from client_hardware import GpuSample, HardwareReading, HardwareSampler
from client_shell import AvatarButton, hardware_rows
from client_shell import DesktopLauncher
from client_game_overlay import game_rows
from types import SimpleNamespace
from PySide6.QtCore import QPoint, Qt
from build_desktop_package import PACKAGE_PATHS


class GameRecognitionTests(unittest.TestCase):
    def test_standalone_games(self):
        for title in ('ff7remake','ff7rebirth'):
            for suffix in ('.exe','_.exe'):
                self.assertTrue(is_game_path('D:/Game/'+title+suffix,set(),set()))
        self.assertFalse(is_game_path('D:/Game/ff7remake Trainer.exe',set(),set()))
        self.assertTrue(is_game_path('D:/Game/Test/Binaries/Win64/Test-Win64-Shipping.exe',set(),set()))
        self.assertFalse(is_game_path('D:/Game/Engine/Binaries/Win64/CrashReportClient.exe',set(),set()))

    def test_steam_epic_and_registered_executables(self):
        steam=r'E:\SteamLibrary\steamapps\common\Example\game.exe'
        epic=normalized(r'D:\Epic Games\Example')
        registered=normalized(r'D:\Standalone\game.exe')
        self.assertTrue(is_game_path(steam,set(),set()))
        self.assertTrue(is_game_path(r'D:\Epic Games\Example\bin\game.exe',set(),{epic}))
        self.assertTrue(is_game_path(registered,{registered},set()))
        self.assertFalse(is_game_path(r'D:\Epic Games\ExampleOther\app.exe',set(),{epic}))
        self.assertFalse(is_game_path(r'C:\Windows\explorer.exe',set(),set()))
        self.assertFalse(is_game_path(r'E:\SteamLibrary\steamapps\common\Example\chrome.exe',set(),set()))

    def test_unverified_binary_is_never_used(self):
        with tempfile.TemporaryDirectory() as directory:
            fake=Path(directory)/'presentmon.exe'; fake.write_bytes(b'not the pinned binary')
            self.assertFalse(valid_presentmon(fake))
            self.assertFalse(valid_presentmon(fake.with_name('missing.exe')))

    def test_release_contains_the_frame_capture_component(self):
        self.assertIn('runtime/presentmon',PACKAGE_PATHS)


class FrameSampleTests(unittest.TestCase):
    def row(self, **values):
        return {'ProcessID':'42','SwapChainAddress':'0x01','Dropped':'0',
                'msBetweenDisplayChange':'16.6667',**values}

    def test_uses_displayed_frames_for_the_target_process(self):
        frames=FrameSamples(42)
        for time_value in (1,1.1,1.2): frames.accept(self.row(),now=time_value)
        frames.accept(self.row(ProcessID='43',msBetweenDisplayChange='2'),now=1.2)
        frames.accept(self.row(Dropped='1',msBetweenDisplayChange='2'),now=1.2)
        frames.accept(self.row(msBetweenDisplayChange='NA'),now=1.2)
        self.assertAlmostEqual(frames.fps(now=1.3),60,places=1)
        self.assertIsNone(frames.fps(now=2.0))

    def test_different_swapchains_are_not_averaged_together(self):
        frames=FrameSamples(42)
        for time_value in (1,1.1,1.2): frames.accept(self.row(),now=time_value)
        for time_value in (1,1.1): frames.accept(self.row(SwapChainAddress='0x02',msBetweenDisplayChange='50'),now=time_value)
        self.assertAlmostEqual(frames.fps(now=1.3),60,places=1)

    def test_no_games_or_unavailable_fps_hides_the_row(self):
        self.assertEqual([row[0] for row in hardware_rows(HardwareReading())],['CPU','GPU','内存'])
        rows=hardware_rows(HardwareReading(game_fps=59.7))
        self.assertEqual(rows[-1],('游戏','60 FPS',''))

    def test_capture_reads_target_display_data_and_stops_when_requested(self):
        output=io.StringIO('ProcessID,SwapChainAddress,Dropped,msBetweenDisplayChange\n'
                           '42,0x01,0,16.6667\n42,0x01,0,16.6667\n')
        process=Mock(stdout=output); process.poll.return_value=None
        with tempfile.TemporaryDirectory() as directory, \
             patch('client_game_fps.FPS_LOG',Path(directory)/'fps.log'), \
             patch('client_game_fps.valid_presentmon',return_value=True), \
             patch('client_game_fps.subprocess.Popen',return_value=process) as popen, \
             patch('client_game_fps.subprocess.run'):
            capture=GameFpsCapture(GameProcess(42,1))
            deadline=time.monotonic()+2
            while capture.fps() is None and time.monotonic()<deadline: time.sleep(.01)
            self.assertAlmostEqual(capture.fps(),60,places=1)
            command=popen.call_args.args[0]
            self.assertEqual(command[command.index('--process_id')+1],'42')
            self.assertIn('--exclude_dropped',command)
            self.assertIn('--output_stdout',command)
            self.assertEqual(command[command.index('--set_circular_buffer_size')+1],'4096')
            self.assertIn('--terminate_on_proc_exit', command)
            self.assertNotIn('--timed', command)
            capture.stop()
            self.assertIsNone(capture.fps())

    def test_sampler_updates_each_second_keeps_short_gaps_and_clears_after_exit(self):
        game=GameProcess(42,1)
        capture=Mock()
        capture.fps.side_effect = [60., None, 55., None, None, 50.]
        with patch('client_hardware.registered_games',return_value=(set(),set())), \
             patch('client_hardware.visible_game',side_effect=[game]*6+[None]), \
             patch('client_hardware.GameFpsCapture',return_value=capture), \
             patch('client_hardware.threading.Thread'), \
             patch('client_hardware.psutil.cpu_percent',return_value=20):
            sampler = HardwareSampler()
            frames = []
            temperatures = []
            clock = 0.
            sampler.gpu_sample = GpuSample(28, 50, clock)

            def wait(seconds):
                nonlocal clock
                frames.append(sampler.reading.game_fps)
                temperatures.append(sampler.reading.gpu_temperature)
                self.assertEqual(seconds, 1.)
                clock += seconds
                if len(frames) == 7:
                    sampler.stopped.set()

            with patch('client_hardware.time', monotonic=lambda: clock), patch.object(sampler.stopped, 'wait', wait):
                sampler.sample()
        self.assertEqual(frames, [60., 60., 55., 55., None, 50., None])
        self.assertEqual(temperatures, [50, 50, 50, 50, None, None, None])
        capture.stop.assert_called_once()

    def test_gpu_samples_each_second_with_the_hardware_card_hidden(self):
        driver = Mock()
        driver.reading.side_effect = [(10, 46), (20, 48), (30, 51)]
        with patch('client_hardware.threading.Thread'), patch('client_hardware.Nvml.open',return_value=driver):
            sampler = HardwareSampler()
            readings = []
            clock = 0.

            def wait(seconds):
                nonlocal clock
                self.assertEqual(seconds,1.)
                self.assertFalse(sampler.hardware_visible.is_set())
                readings.append(sampler.gpu_sample)
                clock += seconds
                if len(readings)==3:
                    sampler.stopped.set()

            with patch('client_hardware.time',monotonic=lambda:clock), patch.object(sampler.stopped,'wait',wait):
                sampler.sample_gpu()
        self.assertEqual(readings,[GpuSample(10,46,0.),GpuSample(20,48,1.),GpuSample(30,51,2.)])
        driver.close.assert_called_once()

    def test_avatar_keeps_game_sampling_after_hardware_card_closes(self):
        app = QApplication.instance() or QApplication([])
        parent = QWidget()
        avatar = AvatarButton(QPixmap(), parent)
        sampler = Mock(reading=HardwareReading(game_fps=60.))
        with patch('client_shell.HardwareSampler', return_value=sampler):
            parent.show()
            try:
                avatar.refresh_reading()
                self.assertEqual(avatar.reading.game_fps, 60.)
                avatar.click()
                QTest.qWait(avatar.animation.duration() + 50)
                avatar.hold.timeout.emit()
                QTest.qWait(avatar.animation.duration() + 50)
                self.assertEqual(avatar.animation.currentValue(), 0.)
                sampler.hardware_visible.clear.assert_called_once()
                sampler.stop.assert_not_called()
                sampler.reading = HardwareReading(game_fps=58.)
                avatar.refresh_reading()
                self.assertEqual(avatar.reading.game_fps, 58.)
            finally:
                parent.close()
        sampler.stop.assert_called_once()


class GameOverlayTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.app = QApplication.instance() or QApplication([])

    def test_overlay_corner_subset_and_hot_temperature(self):
        from client_game_overlay import GameOverlay
        with patch.object(Path,'read_text',return_value='{"corner":"bottom-right","metrics":["temperature","fps"],"opacity":0.5}'):
            bar=GameOverlay()
        try:
            bar.present(HardwareReading(gpu_temperature=90))
            self.assertEqual(bar.width(),184)
            self.assertEqual(bar.geometry().bottomRight(),bar.screen().geometry().bottomRight()-QPoint(16,16))
            self.assertIn('90°C',bar.accessibleDescription())
            self.assertNotIn('内存',bar.accessibleDescription())
            self.assertFalse(bar.grab().isNull())
        finally:
            bar.close()

    def test_game_hides_avatar_keeps_sampling_and_restores(self):
        sampler = Mock(reading=HardwareReading(game_active=True,gpu_load=82,
                       gpu_temperature=69,memory_load=61,game_fps=120))
        with patch('client_shell.HardwareSampler',return_value=sampler):
            launcher = DesktopLauncher(SimpleNamespace(avatar=QPixmap()),Path('.'),())
            launcher.show()
            self.app.processEvents()
            try:
                launcher.refresh_game_mode()
                self.assertFalse(launcher.isVisible())
                self.assertTrue(launcher.game_overlay.isVisible())
                sampler.stop.assert_not_called()
                self.assertTrue(launcher.game_watch.isActive())
                overlay = launcher.game_overlay
                self.assertEqual(overlay.pos(),overlay.screen().geometry().topLeft()+QPoint(16,16))
                self.assertTrue(overlay.windowFlags() & Qt.WindowType.WindowTransparentForInput)
                launcher.set_game_capture_hidden(True)
                launcher.refresh_game_mode()
                self.assertFalse(overlay.isVisible())
                launcher.set_game_capture_hidden(False)
                self.assertTrue(overlay.isVisible())
                sampler.reading = HardwareReading()
                launcher.refresh_game_mode()
                self.assertTrue(launcher.isVisible())
                self.assertFalse(overlay.isVisible())
                self.assertTrue(launcher.avatar.refresh.isActive())
                self.assertIs(launcher.avatar.sampler,sampler)
                sampler.stop.assert_not_called()
            finally:
                launcher.close()
            sampler.stop.assert_called_once()

    def test_missing_fps_still_shows_game_card_and_manual_hide_stops_it(self):
        sampler = Mock(reading=HardwareReading(game_active=True))
        self.assertEqual([value for _,value in game_rows(sampler.reading)],['—']*4)
        with patch('client_shell.HardwareSampler',return_value=sampler):
            launcher = DesktopLauncher(SimpleNamespace(avatar=QPixmap()),Path('.'),())
            launcher.show()
            self.app.processEvents()
            launcher.refresh_game_mode()
            self.assertTrue(launcher.game_overlay.isVisible())
            image = launcher.game_overlay.grab().toImage()
            self.assertEqual(image.pixelColor(0,0).alpha(),0)
            self.assertGreater(image.pixelColor(10,16).alpha(),0)
            self.assertLess(image.pixelColor(10,16).alpha(),255)
            launcher.hide()
            self.assertFalse(launcher.game_watch.isActive())
            self.assertFalse(launcher.game_overlay.isVisible())
            launcher.close()
            sampler.stop.assert_called_once()


if __name__=='__main__': unittest.main()
