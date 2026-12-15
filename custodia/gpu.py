"""GPU usage readers.

Order of preference:
  1. NVIDIA NVML (nvidia-ml-py) - accurate utilisation + VRAM, very cheap to poll.
  2. Windows GPU performance counters via one long-lived hidden PowerShell process.
     Works for NVIDIA, AMD and Intel on Windows 10 1709+ (the same counters Task
     Manager uses). Uses the WMI/CIM classes so it also works on non-English Windows.
  3. Nothing -> the widget shows "n/a".
"""
import subprocess
import sys
import threading
from dataclasses import dataclass
from typing import Optional


@dataclass
class GpuReading:
    util: float                      # 0-100 %
    mem_used: Optional[int] = None   # bytes
    mem_total: Optional[int] = None  # bytes


class _NvmlReader:
    def __init__(self):
        import pynvml  # provided by the "nvidia-ml-py" package
        pynvml.nvmlInit()
        self._nv = pynvml
        self._h = pynvml.nvmlDeviceGetHandleByIndex(0)
        name = pynvml.nvmlDeviceGetName(self._h)
        self.name = name.decode() if isinstance(name, bytes) else name

    def read(self) -> Optional[GpuReading]:
        try:
            u = self._nv.nvmlDeviceGetUtilizationRates(self._h)
            m = self._nv.nvmlDeviceGetMemoryInfo(self._h)
            return GpuReading(float(u.gpu), int(m.used), int(m.total))
        except Exception:
            return None

    def close(self):
        try:
            self._nv.nvmlShutdown()
        except Exception:
            pass


# Prints "NAME;<adapter name>" once, then "<util>;<dedicated bytes>" every ~second.
_PS_SCRIPT = r"""
$ErrorActionPreference = 'SilentlyContinue'
$inv = [Globalization.CultureInfo]::InvariantCulture
$name = (Get-CimInstance Win32_VideoController | Select-Object -First 1).Name
try { [Console]::Out.WriteLine("NAME;" + $name); [Console]::Out.Flush() } catch { exit }
while ($true) {
  $u = (Get-CimInstance Win32_PerfFormattedData_GPUPerformanceCounters_GPUEngine |
        Where-Object { $_.Name -like '*engtype_3D' } |
        Measure-Object -Property UtilizationPercentage -Sum).Sum
  $m = (Get-CimInstance Win32_PerfFormattedData_GPUPerformanceCounters_GPUAdapterMemory |
        Measure-Object -Property DedicatedUsage -Sum).Sum
  if ($u -eq $null) { $u = -1 }
  if ($m -eq $null) { $m = -1 }
  try {
    [Console]::Out.WriteLine([string]::Format($inv, '{0:F1};{1:F0}', [double]$u, [double]$m))
    [Console]::Out.Flush()
  } catch { exit }
  Start-Sleep -Milliseconds 1000
}
"""


class _WinCounterReader:
    def __init__(self):
        self.name = "GPU"
        self._latest: Optional[GpuReading] = None
        self._lock = threading.Lock()
        self._proc = subprocess.Popen(
            ["powershell.exe", "-NoProfile", "-NonInteractive", "-ExecutionPolicy", "Bypass",
             "-Command", _PS_SCRIPT],
            stdout=subprocess.PIPE,
            stderr=subprocess.DEVNULL,
            stdin=subprocess.DEVNULL,
            text=True,
            creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0),
        )
        threading.Thread(target=self._pump, daemon=True).start()

    def _pump(self):
        for line in self._proc.stdout:
            line = line.strip()
            if line.startswith("NAME;"):
                self.name = line[5:].strip() or "GPU"
                continue
            try:
                u, m = line.split(";")
                util, mem = float(u), float(m)
            except ValueError:
                continue
            if util < 0:
                continue
            reading = GpuReading(min(util, 100.0), int(mem) if mem >= 0 else None)
            with self._lock:
                self._latest = reading

    def read(self) -> Optional[GpuReading]:
        with self._lock:
            return self._latest

    def close(self):
        try:
            self._proc.kill()
        except Exception:
            pass


class GpuMonitor:
    def __init__(self):
        self._reader = None
        self.name = "GPU"
        self.source = "none"
        try:
            self._reader = _NvmlReader()
            self.source = "nvml"
        except Exception:
            if sys.platform == "win32":
                try:
                    self._reader = _WinCounterReader()
                    self.source = "perf-counters"
                except Exception:
                    self._reader = None
        if self._reader is not None:
            self.name = self._reader.name

    @property
    def available(self) -> bool:
        return self._reader is not None

    def read(self) -> Optional[GpuReading]:
        if self._reader is None:
            return None
        self.name = self._reader.name
        return self._reader.read()

    def close(self):
        if self._reader is not None:
            self._reader.close()
