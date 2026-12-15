"""GPU usage and CPU/GPU temperature readers.

GPU usage, in order of preference:
  1. NVIDIA NVML (nvidia-ml-py) - accurate utilisation, VRAM and temperature, cheap to poll.
  2. Windows GPU performance counters (the ones Task Manager uses; NVIDIA, AMD and Intel).
     On macOS: the GPU driver's own statistics in the I/O Registry (`ioreg`), which Activity
     Monitor's GPU history uses too; Apple Silicon, Intel and AMD. Temperatures on the Mac
     need admin rights, so they are not shown.
  3. Nothing -> the widget shows "n/a".

Temperatures:
  - GPU: NVML on NVIDIA cards; otherwise LibreHardwareMonitor / OpenHardwareMonitor if running.
  - CPU: Windows gives ordinary apps no CPU temperature. Reading it directly needs admin
    rights and a kernel driver, so instead we read it from LibreHardwareMonitor or
    OpenHardwareMonitor when one is running (they publish their sensors to WMI), and fall
    back to the ACPI thermal zone counter, which needs no admin but is only approximate
    (on many desktops it is a motherboard zone, not the CPU itself).

All Windows queries share ONE long-lived hidden PowerShell process. The CIM/WMI classes are
used instead of counter names so it also works on non-English Windows.
"""
import subprocess
import sys
import threading
from dataclasses import dataclass
from typing import Optional, Tuple


@dataclass
class GpuReading:
    util: float                      # 0-100 %
    mem_used: Optional[int] = None   # bytes
    mem_total: Optional[int] = None  # bytes


@dataclass
class Temps:
    cpu: Optional[float] = None      # deg C
    cpu_source: str = ""             # "lhm" (accurate) | "acpi" (approximate) | ""
    gpu: Optional[float] = None
    gpu_source: str = ""             # "nvml" | "lhm" | ""


def _valid(t) -> bool:
    return t is not None and 5.0 <= t <= 125.0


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

    def temperature(self) -> Optional[float]:
        try:
            return float(self._nv.nvmlDeviceGetTemperature(self._h, 0))  # NVML_TEMPERATURE_GPU
        except Exception:
            return None

    def close(self):
        try:
            self._nv.nvmlShutdown()
        except Exception:
            pass


# Output lines:
#   NAME;<adapter name>                      once
#   GPU;<util %>;<dedicated bytes>           every second (only when $wantGpu)
#   TEMP;<cpu C>;<cpu src>;<gpu C>;<gpu src> every ~3 seconds (-999 = unknown)
_PS_SCRIPT = r"""
$ErrorActionPreference = 'SilentlyContinue'
$inv = [Globalization.CultureInfo]::InvariantCulture
function Out($s) { try { [Console]::Out.WriteLine($s); [Console]::Out.Flush() } catch { exit } }
$name = (Get-CimInstance Win32_VideoController | Select-Object -First 1).Name
Out ("NAME;" + $name)
$i = 0
while ($true) {
  if ($wantGpu) {
    $u = (Get-CimInstance Win32_PerfFormattedData_GPUPerformanceCounters_GPUEngine |
          Where-Object { $_.Name -like '*engtype_3D' } |
          Measure-Object -Property UtilizationPercentage -Sum).Sum
    $m = (Get-CimInstance Win32_PerfFormattedData_GPUPerformanceCounters_GPUAdapterMemory |
          Measure-Object -Property DedicatedUsage -Sum).Sum
    if ($u -eq $null) { $u = -1 }
    if ($m -eq $null) { $m = -1 }
    Out ([string]::Format($inv, 'GPU;{0:F1};{1:F0}', [double]$u, [double]$m))
  }
  if ($i % 3 -eq 0) {
    $ct = -999; $cs = ''; $gt = -999; $gs = ''
    foreach ($ns in 'root/LibreHardwareMonitor', 'root/OpenHardwareMonitor') {
      $s = @(Get-CimInstance -Namespace $ns -ClassName Sensor | Where-Object { $_.SensorType -eq 'Temperature' })
      if ($s.Count -eq 0) { continue }
      $c = @($s | Where-Object { $_.Identifier -match 'cpu' })
      $pkg = $c | Where-Object { $_.Name -match 'Package|Tctl|Tdie' } | Select-Object -First 1
      if ($pkg) { $ct = [double]$pkg.Value; $cs = 'lhm' }
      elseif ($c.Count -gt 0) { $ct = [double]($c | Measure-Object -Property Value -Maximum).Maximum; $cs = 'lhm' }
      $g = @($s | Where-Object { $_.Identifier -match 'gpu' })
      $core = $g | Where-Object { $_.Name -match '^GPU Core$|^GPU Temperature$' } | Select-Object -First 1
      if ($core) { $gt = [double]$core.Value; $gs = 'lhm' }
      elseif ($g.Count -gt 0) { $gt = [double]($g | Measure-Object -Property Value -Maximum).Maximum; $gs = 'lhm' }
      break
    }
    if ($cs -eq '') {
      $z = @(Get-CimInstance Win32_PerfFormattedData_Counters_ThermalZoneInformation)
      if ($z.Count -gt 0) {
        $k = ($z | Measure-Object -Property Temperature -Maximum).Maximum
        if ($k -gt 200) { $ct = [double]$k - 273.15; $cs = 'acpi' }
      }
    }
    Out ([string]::Format($inv, 'TEMP;{0:F1};{1};{2:F1};{3}', $ct, $cs, $gt, $gs))
  }
  $i++
  Start-Sleep -Milliseconds 1000
}
"""


class _WinSensorReader:
    """The shared PowerShell sampler: GPU counters (optional) and temperatures."""

    def __init__(self, want_gpu: bool):
        self.name = "GPU"
        self._latest: Optional[GpuReading] = None
        self.cpu_temp: Tuple[Optional[float], str] = (None, "")
        self.gpu_temp: Tuple[Optional[float], str] = (None, "")
        self._lock = threading.Lock()
        script = ("$wantGpu = $true\n" if want_gpu else "$wantGpu = $false\n") + _PS_SCRIPT
        self._proc = subprocess.Popen(
            ["powershell.exe", "-NoProfile", "-NonInteractive", "-ExecutionPolicy", "Bypass",
             "-Command", script],
            stdout=subprocess.PIPE,
            stderr=subprocess.DEVNULL,
            stdin=subprocess.DEVNULL,
            text=True,
            errors="replace",
            creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0),
        )
        threading.Thread(target=self._pump, daemon=True).start()

    def _pump(self):
        for line in self._proc.stdout:
            self.handle_line(line)

    def handle_line(self, line: str):
        parts = line.strip().split(";")
        kind = parts[0]
        try:
            if kind == "NAME":
                self.name = ";".join(parts[1:]).strip() or "GPU"
            elif kind == "GPU" and len(parts) == 3:
                util, mem = float(parts[1]), float(parts[2])
                if util >= 0:
                    with self._lock:
                        self._latest = GpuReading(min(util, 100.0), int(mem) if mem >= 0 else None)
            elif kind == "TEMP" and len(parts) == 5:
                ct, gt = float(parts[1]), float(parts[3])
                with self._lock:
                    self.cpu_temp = (ct, parts[2]) if _valid(ct) and parts[2] else (None, "")
                    self.gpu_temp = (gt, parts[4]) if _valid(gt) and parts[4] else (None, "")
        except ValueError:
            pass

    def read(self) -> Optional[GpuReading]:
        with self._lock:
            return self._latest

    def close(self):
        try:
            self._proc.kill()
        except Exception:
            pass


class _MacGpuReader:
    """Polls `ioreg -c IOAccelerator` once a second on a worker thread (no admin needed)."""

    def __init__(self):
        self.name = "GPU"
        self._latest: Optional[GpuReading] = None
        self._lock = threading.Lock()
        self._alive = True
        if self._sample() is None:
            raise RuntimeError("no GPU statistics")
        threading.Thread(target=self._loop, daemon=True).start()

    def _sample(self) -> Optional[GpuReading]:
        import re
        try:
            out = subprocess.run(["/usr/sbin/ioreg", "-r", "-d", "1", "-w", "0", "-c",
                                  "IOAccelerator"], capture_output=True, text=True,
                                 timeout=5, errors="replace").stdout
        except (OSError, subprocess.SubprocessError):
            return None
        utils = [float(v) for v in re.findall(r'"Device Utilization %"=(\d+)', out)]
        if not utils:
            return None
        mem = [int(v) for v in re.findall(r'"In use system memory"=(\d+)', out)]
        m = re.search(r'"model"\s*=\s*<?"([^"]+)"', out)
        if m:
            self.name = m.group(1)
        reading = GpuReading(min(max(utils), 100.0), max(mem) if mem else None)
        with self._lock:
            self._latest = reading
        return reading

    def _loop(self):
        import time
        while self._alive:
            time.sleep(1.0)
            self._sample()

    def read(self) -> Optional[GpuReading]:
        with self._lock:
            return self._latest

    def close(self):
        self._alive = False


class GpuMonitor:
    def __init__(self):
        self._nvml = None
        self._win = None
        self.name = "GPU"
        self.source = "none"
        try:
            self._nvml = _NvmlReader()
            self.source = "nvml"
            self.name = self._nvml.name
        except Exception:
            self._nvml = None
        if sys.platform == "win32":
            try:
                self._win = _WinSensorReader(want_gpu=self._nvml is None)
                if self._nvml is None:
                    self.source = "perf-counters"
            except Exception:
                self._win = None
        elif sys.platform == "darwin" and self._nvml is None:
            try:
                self._win = _MacGpuReader()
                self.source = "ioreg"
                self.name = self._win.name
            except Exception:
                self._win = None

    @property
    def available(self) -> bool:
        return self._nvml is not None or self._win is not None

    def read(self) -> Optional[GpuReading]:
        if self._nvml is not None:
            return self._nvml.read()
        if self._win is not None:
            self.name = self._win.name
            return self._win.read()
        return None

    def temps(self) -> Temps:
        t = Temps()
        if self._win is not None and hasattr(self._win, "cpu_temp"):
            t.cpu, t.cpu_source = self._win.cpu_temp
            t.gpu, t.gpu_source = self._win.gpu_temp
        if self._nvml is not None:
            g = self._nvml.temperature()
            if _valid(g):
                t.gpu, t.gpu_source = g, "nvml"
        return t

    def close(self):
        if self._nvml is not None:
            self._nvml.close()
        if self._win is not None:
            self._win.close()
