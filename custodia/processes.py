"""Top apps by CPU or memory, grouped by program name like Task Manager's Apps view."""
import os
from dataclasses import dataclass, field
from typing import List

import psutil

_SKIP = {0}  # System Idle Process


@dataclass
class AppUsage:
    name: str
    cpu: float = 0.0            # % of the whole CPU (all cores = 100%)
    mem: int = 0                # bytes (working set)
    pids: List[int] = field(default_factory=list)


class ProcessSampler:
    """Call sample() repeatedly; CPU figures need two samples, so the first one reads ~0."""

    def __init__(self):
        self.ncpu = psutil.cpu_count(logical=True) or 1
        self.own_pid = os.getpid()

    def sample(self) -> List[AppUsage]:
        groups = {}
        for p in psutil.process_iter(["name", "memory_info"]):
            if p.pid in _SKIP:
                continue
            try:
                cpu = p.cpu_percent(None)  # psutil caches Process objects between calls
            except (psutil.NoSuchProcess, psutil.AccessDenied):
                cpu = 0.0
            name = p.info.get("name") or f"pid {p.pid}"
            mi = p.info.get("memory_info")
            g = groups.setdefault(name.lower(), AppUsage(name))
            g.cpu += cpu / self.ncpu
            g.mem += mi.rss if mi else 0
            g.pids.append(p.pid)
        return list(groups.values())

    @staticmethod
    def top(apps: List[AppUsage], by: str, n: int = 5) -> List[AppUsage]:
        key = (lambda a: a.cpu) if by == "cpu" else (lambda a: a.mem)
        return sorted(apps, key=key, reverse=True)[:n]


def end_app(app: AppUsage) -> str:
    """Terminate every process of an app. Returns "" on success, otherwise an error message."""
    denied = 0
    procs = []
    for pid in app.pids:
        try:
            p = psutil.Process(pid)
            if p.pid == os.getpid():
                continue
            p.terminate()
            procs.append(p)
        except psutil.NoSuchProcess:
            pass
        except psutil.AccessDenied:
            denied += 1
    psutil.wait_procs(procs, timeout=3)
    if denied:
        return (f"Windows refused to end {denied} of its processes. It may be a system "
                "process, or need Custodia to be run as administrator.")
    return ""
