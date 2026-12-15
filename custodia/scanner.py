"""On-demand malware scanning through Microsoft Defender's command-line tool (MpCmdRun.exe).

Custodia does not ship its own antivirus engine: writing a trustworthy one is a
multi-year job. Defender is already on every Windows 10/11 PC, has up-to-date
signatures, and quarantines what it finds, so we drive it instead.

Exit codes from `MpCmdRun -Scan`: 0 = no threats, 2 = threats found (Defender
handles them according to your Windows Security settings), anything else = error
(commonly: Defender is turned off because another antivirus is installed).
"""
import glob
import os
import queue
import re
import subprocess
import sys
import threading
import time
from dataclasses import dataclass
from typing import Optional

QUICK, FULL, CUSTOM, UPDATE = "quick", "full", "custom", "update"

LABELS = {
    QUICK: "Quick scan",
    FULL: "Full scan",
    CUSTOM: "Custom scan",
    UPDATE: "Signature update",
}


def _version_key(path: str):
    ver = os.path.basename(os.path.dirname(path))
    return [int(p) if p.isdigit() else 0 for p in re.split(r"[.-]", ver)]


def find_mpcmdrun() -> Optional[str]:
    if sys.platform != "win32":
        return None
    program_data = os.environ.get("ProgramData", r"C:\ProgramData")
    # Newer Defender platforms live here and are updated more often than Program Files.
    platform = glob.glob(os.path.join(program_data, "Microsoft", "Windows Defender",
                                      "Platform", "*", "MpCmdRun.exe"))
    if platform:
        return max(platform, key=_version_key)
    program_files = os.environ.get("ProgramFiles", r"C:\Program Files")
    legacy = os.path.join(program_files, "Windows Defender", "MpCmdRun.exe")
    return legacy if os.path.exists(legacy) else None


@dataclass
class ScanEvent:
    kind: str          # "line" | "done"
    text: str = ""
    ok: bool = True    # for "done": False if threats found or error
    threats: int = 0
    scan: str = ""     # which operation: QUICK / FULL / CUSTOM / UPDATE
    target: str = ""   # path, for custom scans
    code: int = 0      # MpCmdRun exit code
    duration: float = 0.0   # seconds the operation ran
    cancelled: bool = False  # stopped with cancel()


class DefenderScanner:
    def __init__(self):
        self.exe = find_mpcmdrun()
        self.events: "queue.Queue[ScanEvent]" = queue.Queue()
        self._proc: Optional[subprocess.Popen] = None
        self._lock = threading.Lock()
        self.current: Optional[str] = None
        self.started_at: Optional[float] = None

    @property
    def available(self) -> bool:
        return self.exe is not None

    @property
    def busy(self) -> bool:
        return self.current is not None

    def start(self, kind: str, path: Optional[str] = None) -> bool:
        if not self.available or self.busy:
            return False
        if kind == QUICK:
            args = ["-Scan", "-ScanType", "1"]
        elif kind == FULL:
            args = ["-Scan", "-ScanType", "2"]
        elif kind == CUSTOM:
            if not path:
                return False
            args = ["-Scan", "-ScanType", "3", "-File", os.path.normpath(path)]
        elif kind == UPDATE:
            args = ["-SignatureUpdate"]
        else:
            raise ValueError(kind)
        self.current = kind
        self.started_at = time.time()
        self.target = path or ""
        self._cancelled = False
        threading.Thread(target=self._run, args=(kind, args), daemon=True).start()
        return True

    def cancel(self) -> None:
        with self._lock:
            proc = self._proc
        if proc is None:
            return
        self._cancelled = True
        try:  # Ask Defender to stop the scan it is running for us, then end the client.
            subprocess.run([self.exe, "-Cancel"], timeout=15,
                           stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL,
                           creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0))
        except Exception:
            pass
        try:
            proc.terminate()
        except Exception:
            pass

    def _run(self, kind: str, args):
        threats = 0
        lines = []
        started = time.time()
        try:
            proc = subprocess.Popen(
                [self.exe] + args,
                stdout=subprocess.PIPE,
                stderr=subprocess.STDOUT,
                stdin=subprocess.DEVNULL,
                text=True,
                errors="replace",
                creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0),
            )
            with self._lock:
                self._proc = proc
            for raw in proc.stdout:
                line = raw.strip()
                if not line:
                    continue
                lines.append(line)
                m = re.search(r"found\s+(\d+)\s+threats?", line, re.I)
                if m:
                    threats = max(threats, int(m.group(1)))
                self.events.put(ScanEvent("line", line))
            code = proc.wait()
        except OSError as e:
            code = -1
            lines.append(str(e))
        finally:
            with self._lock:
                self._proc = None

        label = LABELS[kind]
        cancelled = getattr(self, "_cancelled", False) and code not in (0, 2)
        if cancelled:
            ok, msg = False, f"{label} cancelled"
        elif kind == UPDATE:
            ok = code == 0
            msg = "Signatures up to date" if ok else f"{label} failed (code {code})"
        elif code == 0:
            ok, msg = True, f"{label}: no threats found"
        elif code == 2:
            ok = False
            threats = threats or 1
            msg = f"{label}: {threats} threat(s) found - see Windows Security"
        else:
            ok = False
            hint = lines[-1] if lines else ""
            msg = f"{label} failed (code {code}). {hint}".strip()
        self.current = None
        self.started_at = None
        self.events.put(ScanEvent("done", msg, ok, threats, kind, self.target, code,
                                  time.time() - started, cancelled))


def open_windows_security() -> None:
    """Open where quarantined items are: Windows Security's protection history, or on the Mac
    Custodia's own Quarantine folder."""
    if sys.platform == "win32":
        try:
            os.startfile("windowsdefender://threat/")
        except OSError:
            pass
    elif sys.platform == "darwin":
        from custodia import clamav, macos
        clamav.QUARANTINE.mkdir(parents=True, exist_ok=True)
        macos.open_path(clamav.QUARANTINE)


# Words for the user, so messages name the right engine and place on each system.
if sys.platform == "darwin":
    ENGINE = "ClamAV"
    SECURITY_APP = "the Quarantine folder"
    NOT_FOUND = ("ClamAV was not found.\n\nmacOS has no scanner other apps can use, so Custodia "
                 "scans with ClamAV, the free open-source antivirus. Install it with Homebrew:\n\n"
                 "    brew install clamav\n\nthen restart Custodia. It downloads the virus "
                 "definitions itself the first time you scan.")
    NOT_FOUND_SHORT = "ClamAV not installed - run: brew install clamav"
    HANDLED = ("ClamAV moved the infected files to Custodia's Quarantine folder, which is "
               "opening now. Delete them there, or move a file back if you trust it.")
else:
    ENGINE = "Microsoft Defender"
    SECURITY_APP = "Windows Security"
    NOT_FOUND = ("Microsoft Defender (MpCmdRun.exe) was not found.\n\n"
                 "If you use another antivirus, Defender's scanner is switched off "
                 "and you should scan with that product instead.")
    NOT_FOUND_SHORT = "Microsoft Defender not found - scanning unavailable"
    HANDLED = ("Microsoft Defender has handled the detected items according to your settings. "
               "Open Windows Security \u2192 Protection history to review them.")

if sys.platform == "darwin":
    def DefenderScanner():  # noqa: F811 - the Mac scans with ClamAV (imported late: it uses us)
        from custodia.clamav import ClamScanner
        return ClamScanner()
