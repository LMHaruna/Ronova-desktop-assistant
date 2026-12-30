"""GPU fan control worker. The desktop sends a heartbeat while it owns control."""

import ctypes as ct
import json
import os
from pathlib import Path
import queue
import sys
import threading
import time

import psutil

from client_fans import Nvml


MIN_SPEED = 30
MIN_CURVE_TEMPERATURE = 20
MAX_CURVE_TEMPERATURE = 100
TEMPERATURE_LIMIT = 85
DRIVER_HANDOFF_TEMPERATURE = 90
DEFAULT_CURVE = ((20, 30), (40, 35), (55, 40), (70, 65), (80, 90), (85, 100), (100, 100))
HEARTBEAT_TIMEOUT = 4


def validate_curve(points):
    if not isinstance(points, (tuple, list)) or not 2 <= len(points) <= 12:
        raise ValueError('曲线需要 2–12 个控制点')
    previous = MIN_CURVE_TEMPERATURE-1
    validated = []
    for point in points:
        if not isinstance(point, (tuple, list)) or len(point) != 2:
            raise ValueError('控制点格式有误')
        temperature, speed = point
        if (type(temperature) is not int or not previous < temperature <= MAX_CURVE_TEMPERATURE
                or type(speed) is not int or not MIN_SPEED <= speed <= 100):
            raise ValueError('温度须在 20–100°C 内递增，速度须在 30%–100% 内')
        if validated and speed < validated[-1][1]:
            raise ValueError('转速不能随温度升高而降低')
        validated.append((temperature,speed))
        previous = temperature
    return tuple(validated)


def configured_speed(curve, temperature):
    if temperature <= curve[0][0]:
        return curve[0][1]
    for (low,start),(high,end) in zip(curve,curve[1:]):
        if temperature <= high:
            fraction = (temperature-low)/(high-low)
            return start+(end-start)*fraction
    return curve[-1][1]


def curve_speed(curve, temperature):
    return 100 if temperature >= TEMPERATURE_LIMIT else round(configured_speed(curve,temperature))


def gpu_uuid(driver, device):
    value = ct.create_string_buffer(96)
    status = driver.call('nvmlDeviceGetUUID',(ct.c_void_p,ct.c_void_p,ct.c_uint),device,value,len(value))
    return value.value.decode('ascii') if status == 0 else ''


def find_gpu(driver, uuid):
    for index in range(driver.unsigned('nvmlDeviceGetCount_v2') or 0):
        device = driver.device(index)
        if device and gpu_uuid(driver,device) == uuid:
            return device
    return None


def policies(driver, device, channels):
    return [driver.unsigned('nvmlDeviceGetFanControlPolicy_v2',(ct.c_void_p,ct.c_uint),device,fan)
            for fan in channels]


def restore(driver, device, channels):
    for _ in range(3):
        for fan,policy in zip(channels,policies(driver,device,channels)):
            if policy != 0:
                driver.call('nvmlDeviceSetDefaultFanSpeed_v2',(ct.c_void_p,ct.c_uint),device,fan)
        if all(policy == 0 for policy in policies(driver,device,channels)):
            return True
        time.sleep(.2)
    return False


def recover(path, driver):
    if not path.exists():
        return
    marker = json.loads(path.read_text(encoding='utf-8'))
    try:
        if psutil.Process(marker['pid']).create_time() == marker['created']:
            raise RuntimeError('另一个调速进程仍在运行')
    except psutil.NoSuchProcess:
        pass
    device = find_gpu(driver,marker['uuid'])
    count = driver.unsigned('nvmlDeviceGetNumFans',(ct.c_void_p,),device) if device else None
    if (not count or marker['channels'] != list(range(count)) or not restore(driver,device,marker['channels'])):
        raise RuntimeError('驱动未确认已恢复自动控制')
    path.unlink(missing_ok=True)


def control_fans(path, driver, commands, output):
    device = driver.device(0)
    if not device:
        raise RuntimeError('未检测到可调速的 NVIDIA 显卡')
    report = driver.fan_report(0,device)
    channels = [row['index'] for row in report['channels']]
    bounds = report['driver_percent_range']
    if (not channels or not bounds or not bounds[0]<=MIN_SPEED<=bounds[1] or bounds[1]<100
            or not report['set_speed_api_present'] or not report['restore_default_api_present']
            or any(row['policy']!='automatic' or row['reported_rpm'] is None for row in report['channels'])):
        raise RuntimeError('显卡不支持此调速范围，或风扇当前由其他程序控制')
    uuid = gpu_uuid(driver,device)
    if not uuid:
        raise RuntimeError('无法确认要控制的显卡')
    first = commands.get(timeout=HEARTBEAT_TIMEOUT)
    if first is None:
        return
    curve = validate_curve(first['curve'])
    marker = {'pid':os.getpid(),'created':psutil.Process().create_time(),'uuid':uuid,'channels':channels}
    pending = path.with_suffix('.tmp')
    with pending.open('w',encoding='utf-8') as handle:
        json.dump(marker,handle)
        handle.flush()
        os.fsync(handle.fileno())
    pending.replace(path)
    try:
        last_speed = None
        last_message = time.time()
        next_sample = time.monotonic()
        cool_since = zero_since = None
        while True:
            now = time.monotonic()
            wall = time.time()
            if abs(wall-last_message)>HEARTBEAT_TIMEOUT:
                raise RuntimeError('连接中断或电脑休眠，已退出曲线控制')
            if now >= next_sample:
                report = driver.fan_report(0,device)
                temp = report['temperature_c']
                if temp is None or temp >= DRIVER_HANDOFF_TEMPERATURE:
                    raise RuntimeError('无法读取 GPU 温度，或已达到高温保护阈值')
                if [row['index'] for row in report['channels']] != channels:
                    raise RuntimeError('风扇通道已变化')
                if last_speed is not None and any(
                        row['policy']!='manual' or row['target_percent'] not in (None,last_speed)
                        for row in report['channels']):
                    raise RuntimeError('检测到驱动或其他程序接管风扇')
                target = curve_speed(curve,temp)
                lower = last_speed is not None and target < last_speed
                if lower:
                    target = min(last_speed,curve_speed(curve,min(temp+2,TEMPERATURE_LIMIT)))
                    cool_since = now if cool_since is None else cool_since
                    target = last_speed if now-cool_since < 4 else max(target,last_speed-5)
                else:
                    cool_since = None
                if target!=last_speed:
                    for fan in channels:
                        code = driver.call('nvmlDeviceSetFanSpeed_v2',(ct.c_void_p,ct.c_uint,ct.c_uint),device,fan,target)
                        if code != 0:
                            raise RuntimeError(f'驱动拒绝调速（NVML {code}）')
                    last_speed = target
                if any(not row['reported_rpm'] for row in report['channels']):
                    zero_since = now if zero_since is None else zero_since
                    if now-zero_since >= 8:
                        raise RuntimeError('至少一路风扇持续缺少转速反馈')
                else:
                    zero_since = None
                output({'state':'running','temperature':temp,'speed':target,
                        'rpm':[row['reported_rpm'] for row in report['channels']]})
                next_sample = now+1
            try:
                command = commands.get(timeout=max(0,next_sample-time.monotonic()))
            except queue.Empty:
                continue
            if command is None:
                return
            if 'curve' in command:
                curve = validate_curve(command['curve'])
            last_message = wall
    finally:
        if restore(driver,device,channels):
            path.unlink(missing_ok=True)
        else:
            raise RuntimeError('驱动未确认恢复自动控制，将在重新连接时尝试恢复')


def worker(path, recover_only):
    def output(value):
        print(json.dumps(value,ensure_ascii=True),flush=True)

    commands = queue.Queue()
    if not recover_only:
        def read_commands():
            try:
                with os.fdopen(os.dup(sys.stdin.fileno()),'rb',buffering=0) as stream:
                    for line in stream:
                        commands.put(json.loads(line))
            finally:
                commands.put(None)
        threading.Thread(target=read_commands,daemon=True).start()

    driver = Nvml.open()
    try:
        if driver is None:
            raise RuntimeError('NVIDIA 驱动不可用')
        if sys.platform!='win32':
            raise RuntimeError('GPU 调速需要 Windows')
        import msvcrt
        path.parent.mkdir(parents=True,exist_ok=True)
        with path.with_suffix('.lock').open('a+b') as lock:
            lock.seek(0)
            try:
                msvcrt.locking(lock.fileno(),msvcrt.LK_NBLCK,1)
            except OSError as exc:
                raise RuntimeError('另一个调速进程仍在运行') from exc
            recover(path,driver)
            if not recover_only:
                control_fans(path,driver,commands,output)
        output({'state':'automatic'})
        return 0
    except (RuntimeError,ValueError,OSError,KeyError,queue.Empty,psutil.Error) as error:
        output({'state':'error','detail':str(error) or '风扇控制没有启动'})
        return 1
    finally:
        if driver:
            driver.close()


if __name__ == '__main__':
    sys.exit(worker(Path(sys.argv[2]),sys.argv[1]=='--recover'))
