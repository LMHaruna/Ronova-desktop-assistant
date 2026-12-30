"""Sample GPU temperature in the background and show local hardware readings."""

from dataclasses import dataclass
import math
import subprocess
import threading
import time

import psutil
from client_game_fps import GameFpsCapture, registered_games, visible_game
from client_fans import NVSMI, SYSTEM32, Nvml


@dataclass(frozen=True)
class HardwareReading:
    cpu_load: float | None = None
    memory_load: float | None = None
    gpu_load: float | None = None
    gpu_temperature: float | None = None
    game_fps: float | None = None
    game_active: bool = False
    game_bounds: tuple | None = None


@dataclass(frozen=True)
class GpuSample:
    load: float | None = None
    temperature: float | None = None
    sampled_at: float | None = None


def command_output(command, timeout):
    try:
        result = subprocess.run(command, capture_output=True, text=True, errors='replace',
                                creationflags=subprocess.CREATE_NO_WINDOW, timeout=timeout)
        return result.stdout.strip() if result.returncode == 0 else ''
    except (OSError, subprocess.TimeoutExpired):
        return ''


def numeric(value, minimum, maximum):
    try:
        number = float(value)
    except ValueError:
        return None
    return number if math.isfinite(number) and minimum <= number <= maximum else None


def gpu_reading():
    for executable in (SYSTEM32 / 'nvidia-smi.exe', NVSMI / 'nvidia-smi.exe'):
        if executable.is_file():
            break
    else:
        return None, None
    output = command_output([str(executable), '--query-gpu=utilization.gpu,temperature.gpu',
                             '--format=csv,noheader,nounits', '--id=0'], timeout=1.0)
    fields = output.split(',')
    if len(fields) != 2:
        return None, None
    return numeric(fields[0], 0, 100), numeric(fields[1], 0, 125)


class HardwareSampler:
    def __init__(self):
        self.reading = HardwareReading()
        self.gpu_sample = GpuSample()
        self.stopped = threading.Event()
        self.hardware_visible = threading.Event()
        self.capture_lock = threading.Lock()
        self.capture = None
        threading.Thread(target=self.sample_gpu, name='desktop-gpu', daemon=True).start()
        threading.Thread(target=self.sample, name='desktop-hardware', daemon=True).start()

    def stop(self):
        with self.capture_lock:
            self.stopped.set()
            if self.capture is not None:
                self.capture.stop()
                self.capture = None

    def sample_gpu(self):
        # Keep native driver calls and the fallback process away from the FPS and UI loops.
        next_sample = None
        next_probe = time.monotonic()
        driver = device = None
        try:
            while not self.stopped.is_set():
                if device is None and time.monotonic() >= next_probe:
                    driver = Nvml.open()
                    device = driver.device(0) if driver else None
                    if driver and device is None:
                        driver.close()
                        driver = None
                    next_probe = time.monotonic() + 30
                if device is None:
                    load, temperature = gpu_reading()
                else:
                    load, temperature = driver.reading(device)
                    if temperature is None:
                        driver.close()
                        driver = device = None
                        load, temperature = gpu_reading()
                now = time.monotonic()
                self.gpu_sample = GpuSample(load,temperature,now)
                next_sample = now + 1. if next_sample is None else max(next_sample + 1., now + .05)
                self.stopped.wait(next_sample - now)
        finally:
            if driver:
                driver.close()

    def sample(self):
        psutil.cpu_percent()
        try:
            executables, folders = registered_games()
        except (OSError,ImportError):
            executables, folders = set(), set()
        game = None
        fps = None
        last_frame_reading = 0.
        next_sample = time.monotonic()
        try:
            while not self.stopped.is_set():
                active = visible_game(executables, folders)
                with self.capture_lock:
                    if self.stopped.is_set():
                        break
                    if active != game:
                        if self.capture is not None:
                            self.capture.stop()
                        game = active
                        self.capture = GameFpsCapture(game) if game else None
                        fps = None
                    measured = self.capture.fps() if self.capture else None
                now = time.monotonic()
                if measured is not None:
                    fps, last_frame_reading = measured, now
                elif now - last_frame_reading >= 2:
                    # Keep the last value through a single missed sample for the same game.
                    fps = None
                gpu = self.gpu_sample
                visible = self.hardware_visible.is_set() or active is not None
                fresh = gpu.sampled_at is not None and now - gpu.sampled_at <= 3
                self.reading = HardwareReading(
                    cpu_load=psutil.cpu_percent() if visible else None,
                    memory_load=psutil.virtual_memory().percent if visible else None,
                    gpu_load=gpu.load if fresh else None,
                    gpu_temperature=gpu.temperature if fresh else None,
                    game_fps=fps,game_active=active is not None,
                    game_bounds=active.bounds if active else None)
                next_sample = max(next_sample + 1., now)
                self.stopped.wait(max(0., next_sample - time.monotonic()))
        finally:
            self.stop()
