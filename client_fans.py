"""Read-only GPU and chassis fan diagnostics for the Windows desktop assistant."""

import ctypes as ct
import json
import math
import os
from pathlib import Path
import subprocess
import sys


SYSTEM32 = Path(os.environ.get('SystemRoot', r'C:\Windows')) / 'System32'
NVSMI = Path(os.environ.get('ProgramFiles', r'C:\Program Files')) / 'NVIDIA Corporation' / 'NVSMI'


class NvmlUtilization(ct.Structure):
    _fields_ = [('gpu', ct.c_uint), ('memory', ct.c_uint)]


class NvmlFanSpeed(ct.Structure):
    _fields_ = [('version', ct.c_uint), ('fan', ct.c_uint), ('speed', ct.c_uint)]


class Nvml:
    def __init__(self, library):
        self.library = library

    @classmethod
    def open(cls):
        if sys.platform != 'win32':
            return None
        store = SYSTEM32 / 'DriverStore' / 'FileRepository'
        candidates = [SYSTEM32 / 'nvml.dll', NVSMI / 'nvml.dll', *sorted(store.glob('nv*.inf*/nvml.dll'))]
        for path in candidates:
            try:
                if not path.is_file():
                    continue
                driver = cls(ct.CDLL(str(path)))
                if driver.call('nvmlInit_v2', ()) == 0:
                    return driver
            except OSError:
                continue
        return None

    def call(self, name, types, *args):
        function = getattr(self.library, name, None)
        if function is None:
            return None
        function.argtypes = types
        function.restype = ct.c_int
        return function(*args)

    def unsigned(self, name, types=(), *args):
        value = ct.c_uint()
        status = self.call(name, (*types, ct.POINTER(ct.c_uint)), *args, ct.byref(value))
        return value.value if status == 0 else None

    def close(self):
        self.call('nvmlShutdown', ())

    def device(self, index):
        handle = ct.c_void_p()
        status = self.call('nvmlDeviceGetHandleByIndex_v2',
                           (ct.c_uint, ct.POINTER(ct.c_void_p)), index, ct.byref(handle))
        return handle if status == 0 and handle.value else None

    def reading(self, device):
        temperature = self.unsigned('nvmlDeviceGetTemperature', (ct.c_void_p, ct.c_uint), device, 0)
        utilization = NvmlUtilization()
        result = self.call('nvmlDeviceGetUtilizationRates', (ct.c_void_p, ct.POINTER(NvmlUtilization)),
                           device, ct.byref(utilization))
        return (utilization.gpu if result == 0 and utilization.gpu <= 100 else None,
                temperature if temperature is not None and temperature <= 125 else None)

    def fan_report(self, index, device):
        name = ct.create_string_buffer(96)
        name_status = self.call('nvmlDeviceGetName', (ct.c_void_p, ct.c_void_p, ct.c_uint),
                                device, name, len(name))
        minimum, maximum = ct.c_uint(), ct.c_uint()
        bounds_status = self.call('nvmlDeviceGetMinMaxFanSpeed',
                                  (ct.c_void_p, ct.POINTER(ct.c_uint), ct.POINTER(ct.c_uint)),
                                  device, ct.byref(minimum), ct.byref(maximum))
        count = self.unsigned('nvmlDeviceGetNumFans', (ct.c_void_p,), device)
        channels = []
        for fan in range(count or 0):
            rpm = NvmlFanSpeed(ct.sizeof(NvmlFanSpeed) | (1 << 24), fan, 0)
            rpm_status = self.call('nvmlDeviceGetFanSpeedRPM', (ct.c_void_p, ct.POINTER(NvmlFanSpeed)),
                                   device, ct.byref(rpm))
            percent = self.unsigned('nvmlDeviceGetFanSpeed_v2', (ct.c_void_p, ct.c_uint), device, fan)
            target = self.unsigned('nvmlDeviceGetTargetFanSpeed', (ct.c_void_p, ct.c_uint), device, fan)
            policy = self.unsigned('nvmlDeviceGetFanControlPolicy_v2', (ct.c_void_p, ct.c_uint), device, fan)
            channels.append({'index':fan, 'target_percent':target, 'reported_percent':percent,
                             'reported_rpm':rpm.speed if rpm_status == 0 else None,
                             'policy':{0:'automatic',1:'manual'}.get(policy)})
        load, temperature = self.reading(device)
        return {'index':index, 'name':name.value.decode('utf-8', 'replace') if name_status == 0 else None,
                'temperature_c':temperature, 'load_percent':load, 'channel_count':count, 'channels':channels,
                'driver_percent_range':[minimum.value,maximum.value] if bounds_status == 0 else None,
                'set_speed_api_present':hasattr(self.library,'nvmlDeviceSetFanSpeed_v2'),
                'restore_default_api_present':hasattr(self.library,'nvmlDeviceSetDefaultFanSpeed_v2'),
                'write_verified':False}


def motherboard():
    if sys.platform != 'win32':
        return {}
    import winreg
    try:
        with winreg.OpenKey(winreg.HKEY_LOCAL_MACHINE, r'HARDWARE\DESCRIPTION\System\BIOS') as key:
            return {'manufacturer':winreg.QueryValueEx(key,'BaseBoardManufacturer')[0],
                    'product':winreg.QueryValueEx(key,'BaseBoardProduct')[0]}
    except OSError:
        return {}


def chassis_fans():
    board = motherboard()
    headers = ['SYS_FAN1','SYS_FAN2'] if board.get('product','').startswith('MAG B660M MORTAR DDR4') else []
    report = {'motherboard':board, 'documented_headers':headers, 'sensors':[],
              'sensor_source':'LibreHardwareMonitor WMI', 'sensor_source_available':False,
              'physical_mapping_verified':False, 'write_verified':False}
    if sys.platform != 'win32':
        return report
    command = r"""
[Console]::OutputEncoding = [System.Text.UTF8Encoding]::new($false)
$ErrorActionPreference = 'Stop'
try {
    $sensors = @(Get-CimInstance -Namespace root/LibreHardwareMonitor -ClassName Sensor |
        Where-Object { $_.SensorType -in ('Fan','Control') } |
        Select-Object Name, Identifier, Parent, SensorType, Value)
    ConvertTo-Json -InputObject @{ sensors = $sensors } -Compress
} catch {
    ConvertTo-Json -InputObject @{ error = $_.FullyQualifiedErrorId; cim_status = [string]$_.Exception.StatusCode } -Compress
}
"""
    powershell = SYSTEM32 / 'WindowsPowerShell' / 'v1.0' / 'powershell.exe'
    try:
        result = subprocess.run([str(powershell), '-NoProfile', '-NonInteractive', '-Command', command],
                                capture_output=True, timeout=5, check=True, encoding='utf-8',
                                creationflags=subprocess.CREATE_NO_WINDOW)
        response = json.loads(result.stdout)
    except (OSError, subprocess.SubprocessError, ValueError) as exc:
        report['sensor_error'] = type(exc).__name__
        return report
    if 'error' in response:
        report['sensor_error'] = response.get('cim_status') or response['error']
        return report
    report['sensor_source_available'] = True
    for row in response['sensors']:
        parent = row['Parent'] or ''
        if not parent.lower().startswith(('/lpc/', '/motherboard/')):
            continue
        value = row['Value']
        report['sensors'].append({'name':row['Name'], 'identifier':row['Identifier'],
                                  'kind':row['SensorType'], 'value':value
                                  if isinstance(value,(int,float)) and math.isfinite(value) else None})
    return report


def fan_diagnostics():
    reports = []
    driver = Nvml.open()
    if driver:
        try:
            for index in range(driver.unsigned('nvmlDeviceGetCount_v2') or 0):
                device = driver.device(index)
                if device is not None:
                    reports.append(driver.fan_report(index,device))
        finally:
            driver.close()
    return {'nvidia_nvml_available':driver is not None, 'gpus':reports, 'chassis':chassis_fans()}


if __name__ == '__main__':
    print(json.dumps(fan_diagnostics(),ensure_ascii=True,indent=2))
