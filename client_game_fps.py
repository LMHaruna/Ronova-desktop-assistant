"""Identify visible games and read their displayed frames from PresentMon."""
from collections import deque
import csv
import ctypes
from ctypes import wintypes
from dataclasses import dataclass, field
import hashlib
import json
import math
import os
from pathlib import Path
import subprocess
import threading
import time
import uuid

import psutil


ROOT = Path(__file__).resolve().parent
PRESENTMON = ROOT/'runtime/presentmon/PresentMon-2.5.1-x64.exe'
FPS_LOG = ROOT/'data/game-fps.log'
PRESENTMON_SHA256 = '9bec3083069f58f911e6a512f4806db51a27bd096103087bc1d05ef54c80a191'
EXCLUDED_EXECUTABLES = {'steam.exe','steamwebhelper.exe','gameoverlayui.exe',
                        'epicgameslauncher.exe','galaxyclient.exe','galaxyclientservice.exe',
                        'explorer.exe','dwm.exe','chrome.exe','msedge.exe','firefox.exe',
                        'brave.exe','opera.exe','discord.exe','code.exe','python.exe','pythonw.exe'}


def normalized(path):
    return os.path.normcase(os.path.normpath(os.path.expandvars(str(path))))


def within(path, directory):
    try:
        return os.path.commonpath((path,directory)) == directory
    except ValueError:
        return False


def registered_games():
    """Read known game paths from Windows, Epic and GOG without changing them."""
    import winreg
    executables=set(); folders=set()
    try:
        with winreg.OpenKey(winreg.HKEY_CURRENT_USER,r'System\GameConfigStore\Children') as root:
            for index in range(winreg.QueryInfoKey(root)[0]):
                try:
                    with winreg.OpenKey(root,winreg.EnumKey(root,index)) as child:
                        value,_=winreg.QueryValueEx(child,'MatchedExeFullPath')
                        if isinstance(value,str) and value.lower().endswith('.exe'):
                            executables.add(normalized(value))
                except OSError:
                    continue
    except OSError:
        pass
    epic=Path(os.environ.get('ProgramData',r'C:\ProgramData'))/'Epic/EpicGamesLauncher/Data/Manifests'
    try:
        for manifest in epic.glob('*.item'):
            try:
                if manifest.stat().st_size>1024*1024: continue
                value=json.loads(manifest.read_text(encoding='utf-8-sig'))
                directory=value.get('InstallLocation'); executable=value.get('LaunchExecutable')
                if isinstance(directory,str) and directory and isinstance(executable,str) and executable:
                    folders.add(normalized(directory))
            except (OSError,ValueError,AttributeError):
                continue
    except OSError:
        pass
    for hive in (winreg.HKEY_LOCAL_MACHINE,winreg.HKEY_CURRENT_USER):
        for key in (r'SOFTWARE\WOW6432Node\GOG.com\Games',r'SOFTWARE\GOG.com\Games'):
            try:
                with winreg.OpenKey(hive,key) as root:
                    for index in range(winreg.QueryInfoKey(root)[0]):
                        try:
                            with winreg.OpenKey(root,winreg.EnumKey(root,index)) as game:
                                path,_=winreg.QueryValueEx(game,'PATH')
                                if isinstance(path,str) and path: folders.add(normalized(path))
                        except OSError:
                            continue
            except OSError:
                continue
    return executables,folders


def is_game_path(path, executables, folders):
    path=normalized(path)
    exe=Path(path)
    name=exe.name.lower()
    if name in EXCLUDED_EXECUTABLES or not name.endswith('.exe'): return False
    if name in {'ff7remake.exe','ff7remake_.exe','ff7rebirth.exe','ff7rebirth_.exe'}:
        return True
    if name.startswith(('crashreport','unrealcef','unrealeditor','unitycrashhandler')): return False
    steam_marker=os.sep+'steamapps'+os.sep+'common'+os.sep
    if steam_marker in path or path in executables or any(within(path,folder) for folder in folders):
        return True
    # Standalone Unreal games may register only a launcher. The actual rendering
    # process lives in <project>/Binaries/Win64 and owns the visible window.
    if exe.parent.name in ('win64','win32') and exe.parent.parent.name=='binaries':
        return (name.endswith('-shipping.exe') or
                (exe.parents[2].name!='engine' and (exe.parents[2]/'Content/Paks').is_dir()))
    if any(part in ('game','games','游戏','xboxgames') for part in exe.parts):
        return (exe.parent/(exe.stem+'_Data')/'globalgamemanagers').is_file()
    return False


@dataclass(frozen=True)
class GameProcess:
    pid: int
    started: float
    bounds: tuple | None = field(default=None,compare=False)


def visible_game(executables, folders):
    """Choose the uppermost visible, non-minimized registered game window."""
    try:
        user=ctypes.WinDLL('user32',use_last_error=True)
        dwm=ctypes.WinDLL('dwmapi',use_last_error=True)
        callback_type=ctypes.WINFUNCTYPE(wintypes.BOOL,wintypes.HWND,wintypes.LPARAM)
        user.EnumWindows.argtypes=(callback_type,wintypes.LPARAM)
        user.EnumWindows.restype=wintypes.BOOL
        user.IsWindowVisible.argtypes=(wintypes.HWND,); user.IsWindowVisible.restype=wintypes.BOOL
        user.IsIconic.argtypes=(wintypes.HWND,); user.IsIconic.restype=wintypes.BOOL
        user.GetWindowRect.argtypes=(wintypes.HWND,ctypes.POINTER(wintypes.RECT)); user.GetWindowRect.restype=wintypes.BOOL
        user.GetWindowThreadProcessId.argtypes=(wintypes.HWND,ctypes.POINTER(wintypes.DWORD))
        dwm.DwmGetWindowAttribute.argtypes=(wintypes.HWND,wintypes.DWORD,ctypes.c_void_p,wintypes.DWORD)
        found=[]
        @callback_type
        def inspect(hwnd,_):
            if not user.IsWindowVisible(hwnd) or user.IsIconic(hwnd): return True
            cloaked=wintypes.DWORD()
            if dwm.DwmGetWindowAttribute(hwnd,14,ctypes.byref(cloaked),ctypes.sizeof(cloaked))==0 and cloaked.value:
                return True
            rect=wintypes.RECT()
            if not user.GetWindowRect(hwnd,ctypes.byref(rect)) or rect.right-rect.left<480 or rect.bottom-rect.top<270:
                return True
            pid=wintypes.DWORD(); user.GetWindowThreadProcessId(hwnd,ctypes.byref(pid))
            if not pid.value or pid.value==os.getpid(): return True
            try:
                process=psutil.Process(pid.value)
                if is_game_path(process.exe(),executables,folders):
                    found.append(GameProcess(pid.value,process.create_time(),
                                             (rect.left,rect.top,rect.right,rect.bottom)))
                    return False
            except (psutil.Error,OSError):
                pass
            return True
        user.EnumWindows(inspect,0)
        return found[0] if found else None
    except (AttributeError,OSError):
        return None


def valid_presentmon(path=PRESENTMON):
    try:
        with path.open('rb') as stream:
            return hashlib.file_digest(stream,'sha256').hexdigest()==PRESENTMON_SHA256
    except OSError:
        return False


class FrameSamples:
    def __init__(self, pid):
        self.pid=pid; self.samples={}; self.lock=threading.Lock()

    def accept(self, row, now=None):
        try:
            if int(row['ProcessID'])!=self.pid: return
            if str(row.get('Dropped','')).lower() not in ('0','false'): return
            chain=row['SwapChainAddress']
            if not chain: return
            duration=float(row['msBetweenDisplayChange'])
            if not math.isfinite(duration) or not 0.5<=duration<=2000: return
        except (KeyError,TypeError,ValueError):
            return
        with self.lock:
            if chain not in self.samples and len(self.samples)>=32: return
            self.samples.setdefault(chain,deque(maxlen=1000)).append(
                (time.monotonic() if now is None else now,duration))

    def fps(self, now=None):
        now=time.monotonic() if now is None else now
        with self.lock:
            for chain in tuple(self.samples):
                samples=self.samples[chain]
                while samples and now-samples[0][0]>1.5: samples.popleft()
                if not samples: del self.samples[chain]
            if not self.samples: return None
            samples=max(self.samples.values(),key=len)
            if len(samples)<2 or now-samples[-1][0]>.75: return None
            return 1000*len(samples)/sum(duration for _,duration in samples)


class GameFpsCapture:
    def __init__(self, game):
        self.game=game; self.samples=FrameSamples(game.pid); self.process=None
        self.stopped=threading.Event(); self.session='Ronova-'+uuid.uuid4().hex
        self.process_lock = threading.Lock()
        threading.Thread(target=self.capture,name='game-fps',daemon=True).start()

    def capture(self):
        if not valid_presentmon():
            self.log_message('采集组件缺失或校验失败')
            return
        command=[str(PRESENTMON),'--process_id',str(self.game.pid),'--output_stdout','--no_console_stats',
                 '--set_circular_buffer_size','4096','--v1_metrics','--no_track_gpu','--no_track_input','--exclude_dropped',
                 '--terminate_on_proc_exit','--stop_existing_session','--session_name',self.session]
        while not self.stopped.is_set():
            self.read_session(command)
            if self.stopped.wait(5):
                return

    def read_session(self, command):
        process = None
        diagnostics = None
        try:
            FPS_LOG.parent.mkdir(parents=True,exist_ok=True)
            mode = 'w' if FPS_LOG.exists() and FPS_LOG.stat().st_size>128*1024 else 'a'
            diagnostics = FPS_LOG.open(mode,encoding='utf-8')
            diagnostics.write(f'\n{time.strftime("%Y-%m-%d %H:%M:%S")} 启动帧率采集 PID={self.game.pid}\n')
            diagnostics.flush()
            with self.process_lock:
                if self.stopped.is_set():
                    return
                process = self.process = subprocess.Popen(
                    command, stdout=subprocess.PIPE, stderr=diagnostics,
                    text=True, encoding='utf-8-sig', errors='replace', bufsize=1,
                    creationflags=subprocess.CREATE_NO_WINDOW)
            with process.stdout as output:
                for row in csv.DictReader(line.replace('\x00','').lstrip('\ufeff�') for line in output if line.strip('\x00\r\n ')):
                    if self.stopped.is_set():
                        break
                    self.samples.accept(row)
            code = process.wait(timeout=2)
            if not self.stopped.is_set():
                self.log_message(f'采集进程退出，返回码={code}')
        except (OSError, ValueError, subprocess.TimeoutExpired) as error:
            self.log_message(f'采集失败：{error}')
            if process and not self.stopped.is_set():
                self.stop_session(process)
        finally:
            if diagnostics:
                diagnostics.close()
            with self.process_lock:
                self.process = None

    def log_message(self, message):
        try:
            FPS_LOG.parent.mkdir(parents=True,exist_ok=True)
            with FPS_LOG.open('a',encoding='utf-8') as output:
                output.write(f'{time.strftime("%Y-%m-%d %H:%M:%S")} {message}\n')
        except OSError:
            pass

    def fps(self):
        return None if self.stopped.is_set() else self.samples.fps()

    def stop(self):
        with self.process_lock:
            if self.stopped.is_set():
                return
            self.stopped.set()
            process = self.process
        if process and process.poll() is None:
            threading.Thread(target=self.stop_session, args=(process,),
                             name='game-fps-stop', daemon=False).start()

    def stop_session(self, process):
        try:
            subprocess.run([str(PRESENTMON),'--terminate_existing_session','--session_name',self.session],
                           stdout=subprocess.DEVNULL,stderr=subprocess.DEVNULL,
                           creationflags=subprocess.CREATE_NO_WINDOW,timeout=4)
        except (OSError,subprocess.TimeoutExpired):
            pass
        try:
            process.wait(timeout=1)
        except subprocess.TimeoutExpired:
            process.kill()
