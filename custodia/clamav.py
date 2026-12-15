"""macOS scanning through ClamAV, the free open-source antivirus engine.

macOS has no on-demand scanner an app can drive (XProtect works on its own), so on the Mac
Custodia uses ClamAV when it is installed (`brew install clamav`). Custodia keeps its own
copy of the virus definitions in ~/Library/Application Support/Custodia/clamav, downloads
them with freshclam the first time a scan needs them, and moves anything infected to
Custodia's Quarantine folder, the way Microsoft Defender quarantines on Windows.

Exit codes: clamscan 0 = clean, 1 = infected files found, 2 = error (also when some files
could not be read); freshclam 0 = updated, 1 = already up to date.
"""
import os
import queue
import re
import shutil
import subprocess
import threading
import time
from pathlib import Path
from typing import List, Optional

from custodia.scanner import CUSTOM, FULL, LABELS, QUICK, UPDATE, ScanEvent

BASE = Path.home() / "Library" / "Application Support" / "Custodia"
DB_DIR = BASE / "clamav"
QUARANTINE = BASE / "Quarantine"
_SEARCH = ("/opt/homebrew/bin", "/usr/local/bin", "/opt/local/bin")   # Homebrew, MacPorts


def find(tool: str) -> Optional[str]:
    """Apps started from Finder get a bare PATH, so look where package managers install."""
    for d in _SEARCH:
        p = os.path.join(d, tool)
        if os.access(p, os.X_OK):
            return p
    return shutil.which(tool)


def has_definitions() -> bool:
    return any(DB_DIR.glob("daily.c[lv]d")) or any(DB_DIR.glob("main.c[lv]d"))


def definitions_age_days() -> Optional[int]:
    files = list(DB_DIR.glob("daily.c[lv]d"))
    if not files:
        return None
    newest = max(f.stat().st_mtime for f in files)
    return max(0, int((time.time() - newest) // 86400))


def _freshclam_conf() -> Path:
    DB_DIR.mkdir(parents=True, exist_ok=True)
    conf = DB_DIR / "freshclam.conf"
    text = f"DatabaseDirectory {DB_DIR}\nDatabaseMirror database.clamav.net\n"
    if not conf.exists() or conf.read_text() != text:
        conf.write_text(text)
    return conf


def quick_targets() -> List[str]:
    home = Path.home()
    paths = [home / "Downloads", home / "Desktop", home / "Library" / "LaunchAgents",
             Path("/Library/LaunchAgents"), Path("/Library/LaunchDaemons"), Path("/tmp")]
    return [str(p) for p in paths if p.exists()]


def full_targets() -> List[str]:
    return [str(Path.home()), "/Applications"]


class ClamScanner:
    """Same interface as scanner.DefenderScanner."""

    def __init__(self):
        self.exe = find("clamscan")
        self.freshclam = find("freshclam")
        self.events: "queue.Queue[ScanEvent]" = queue.Queue()
        self._proc: Optional[subprocess.Popen] = None
        self._lock = threading.Lock()
        self.current: Optional[str] = None
        self.started_at: Optional[float] = None
        self.target = ""
        self._cancelled = False

    @property
    def available(self) -> bool:
        return self.exe is not None

    @property
    def busy(self) -> bool:
        return self.current is not None

    def start(self, kind: str, path: Optional[str] = None) -> bool:
        if not self.available or self.busy:
            return False
        if kind == CUSTOM and not path:
            return False
        if kind not in (QUICK, FULL, CUSTOM, UPDATE):
            raise ValueError(kind)
        self.current = kind
        self.started_at = time.time()
        self.target = path or ""
        self._cancelled = False
        threading.Thread(target=self._run, args=(kind, path), daemon=True).start()
        return True

    def cancel(self) -> None:
        with self._lock:
            proc = self._proc
        if proc is None:
            return
        self._cancelled = True
        try:
            proc.terminate()
        except Exception:
            pass

    # ------------------------------------------------------------------ running
    def _exec(self, cmd, on_line):
        try:
            proc = subprocess.Popen(cmd, stdout=subprocess.PIPE, stderr=subprocess.STDOUT,
                                    stdin=subprocess.DEVNULL, text=True, errors="replace")
        except OSError as e:
            on_line(str(e))
            return -1
        with self._lock:
            self._proc = proc
        try:
            for raw in proc.stdout:
                line = raw.strip()
                if line:
                    on_line(line)
            return proc.wait()
        finally:
            with self._lock:
                self._proc = None

    def _update(self, lines) -> int:
        if not self.freshclam:
            lines.append("freshclam was not found")
            return -1
        conf = _freshclam_conf()

        def line(t):
            lines.append(t)
            self.events.put(ScanEvent("line", t))
        return self._exec([self.freshclam, f"--config-file={conf}", f"--datadir={DB_DIR}",
                           "--stdout"], line)

    def _run(self, kind, path):
        started = time.time()
        lines: List[str] = []
        threats = 0
        infected = None
        label = LABELS[kind]
        code = 0
        if kind == UPDATE or not has_definitions():
            if kind != UPDATE:
                self.events.put(ScanEvent("line", "Downloading virus definitions first…"))
            code = self._update(lines)
            if kind == UPDATE or self._cancelled or (code not in (0, 1) and not has_definitions()):
                self._finish(kind, label, code if code != 1 else 0, lines, 0, started, update=True)
                return
        QUARANTINE.mkdir(parents=True, exist_ok=True)
        targets = [path] if kind == CUSTOM else quick_targets() if kind == QUICK else full_targets()
        cmd = [self.exe, f"--database={DB_DIR}", "--recursive", "--infected", "--stdout",
               f"--move={QUARANTINE}", f"--exclude-dir=^{re.escape(str(QUARANTINE))}",
               f"--exclude-dir=^{re.escape(str(DB_DIR))}"] + targets

        def line(t):
            nonlocal threats, infected
            lines.append(t)
            if t.endswith(" FOUND"):
                threats += 1
            m = re.match(r"Infected files:\s*(\d+)", t)
            if m:
                infected = int(m.group(1))
            self.events.put(ScanEvent("line", t))
        code = self._exec(cmd, line)
        if infected is not None:
            threats = max(threats, infected)
        # Defender's codes, which the widget understands: 0 clean, 2 threats, else error.
        if code == 1 or threats:
            mapped = 2
        elif code == 2 and infected == 0:
            mapped = 0          # finished, but some files could not be read
        else:
            mapped = code
        self._finish(kind, label, mapped, lines, threats, started)

    def _finish(self, kind, label, code, lines, threats, started, update=False):
        cancelled = self._cancelled and code not in (0, 2)
        if cancelled:
            ok, msg = False, f"{label} cancelled"
        elif update:
            ok = code == 0
            msg = "Virus definitions up to date" if ok else \
                f"{label} failed. {lines[-1] if lines else ''}".strip()
        elif code == 0:
            ok, msg = True, f"{label}: no threats found"
        elif code == 2:
            ok = False
            threats = threats or 1
            msg = f"{label}: {threats} threat(s) found and quarantined"
        else:
            ok = False
            msg = f"{label} failed (code {code}). {lines[-1] if lines else ''}".strip()
        self.current = None
        self.started_at = None
        self.events.put(ScanEvent("done", msg, ok, threats, kind, self.target, code,
                                  time.time() - started, cancelled))
