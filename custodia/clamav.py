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


CHECKED = DB_DIR / "last-check"   # touched whenever freshclam got through to the server
_UPDATE_LOCK = threading.Lock()    # one freshclam at a time (the scan's and the daily one)


def definitions_age_days() -> Optional[int]:
    """Days since the definitions were last known to be current. freshclam leaves the files
    alone when there is nothing new, so their date alone made current definitions look old;
    a successful check counts too."""
    files = list(DB_DIR.glob("daily.c[lv]d"))
    if not files:
        return None
    newest = max(f.stat().st_mtime for f in files)
    try:
        newest = max(newest, CHECKED.stat().st_mtime)
    except OSError:
        pass
    return max(0, int((time.time() - newest) // 86400))


def _mark_checked(code: int) -> None:
    if code in (0, 1):                 # 0 = updated, 1 = already up to date
        try:
            CHECKED.touch()
        except OSError:
            pass


def update_quietly(on_done=None) -> bool:
    """Bring the definitions up to date in the background, without a scan or any window.
    Only when there are definitions already (the first download is ~300 MB and happens
    before the first scan). Returns False when it didn't start."""
    exe = find("freshclam")
    if not exe or not has_definitions() or _UPDATE_LOCK.locked():
        return False

    def work():
        code = -1
        if _UPDATE_LOCK.acquire(blocking=False):
            try:
                conf = _freshclam_conf()
                code = subprocess.run([exe, f"--config-file={conf}", f"--datadir={DB_DIR}",
                                       "--stdout"], stdin=subprocess.DEVNULL,
                                      capture_output=True, timeout=1800).returncode
            except (OSError, subprocess.SubprocessError):
                code = -1
            finally:
                _mark_checked(code)
                _UPDATE_LOCK.release()
        if on_done:
            on_done(code)
    threading.Thread(target=work, daemon=True, name="clamav-update").start()
    return True


def _freshclam_conf() -> Path:
    DB_DIR.mkdir(parents=True, exist_ok=True)
    conf = DB_DIR / "freshclam.conf"
    text = f"DatabaseDirectory {DB_DIR}\nDatabaseMirror database.clamav.net\n"
    if not conf.exists() or conf.read_text() != text:
        conf.write_text(text)
    return conf


QUICK_DAYS = 30          # the quick scan reads files changed in the last month


def quick_targets() -> List[str]:
    home = Path.home()
    paths = [home / "Downloads", home / "Desktop", home / "Documents",
             home / "Library" / "LaunchAgents", Path("/Library/LaunchAgents"),
             Path("/Library/LaunchDaemons"), Path("/tmp")]
    return [str(p) for p in paths if p.exists()]


def _quick_files(stop) -> List[str]:
    """Files a quick scan reads: everything that starts at login, plus anything changed in
    the last QUICK_DAYS days in the usual landing places (Downloads, Desktop, ...)."""
    cutoff = time.time() - QUICK_DAYS * 86400
    out = []
    for top in quick_targets():
        always = "Launch" in top
        for root, dirs, files in os.walk(top, onerror=lambda e: None):
            if stop():
                return out
            dirs[:] = [d for d in dirs if not d.startswith(".")]
            for f in files:
                p = os.path.join(root, f)
                try:
                    st = os.lstat(p)
                except OSError:
                    continue
                if not (st.st_mode & 0o170000 == 0o100000):      # regular files only
                    continue
                if always or st.st_mtime >= cutoff or st.st_ctime >= cutoff:
                    out.append(p)
    return out


def full_targets() -> List[str]:
    return [str(Path.home()), "/Applications"]


def full_excludes() -> List[str]:
    """Folders a full scan skips: caches, and cloud folders whose files would be downloaded
    just to be read (iCloud Drive, Dropbox, OneDrive, Google Drive...)."""
    home = Path.home()
    lib = home / "Library"
    return [str(p) for p in (lib / "Caches", lib / "CloudStorage", lib / "Mobile Documents",
                             lib / "Containers" / "com.apple.CloudDocs.MobileDocumentsFileProvider",
                             home / ".Trash")]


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
        self.progress = ""          # e.g. "1,234 files · report.pdf", shown while it runs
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
        self.progress = ""
        self._cancelled = False
        threading.Thread(target=self._run, args=(kind, path), daemon=True).start()
        return True

    def cancel(self) -> None:
        if self.busy:
            self._cancelled = True
        with self._lock:
            proc = self._proc
        if proc is None:
            return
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
        with _UPDATE_LOCK:                 # waits for a background update to finish
            code = self._exec([self.freshclam, f"--config-file={conf}", f"--datadir={DB_DIR}",
                               "--stdout"], line)
        _mark_checked(code)
        return code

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
            self.progress = "downloading virus definitions…"
            code = self._update(lines)
            if kind == UPDATE or self._cancelled or (code not in (0, 1) and not has_definitions()):
                self._finish(kind, label, code if code != 1 else 0, lines, 0, started, update=True)
                return
        QUARANTINE.mkdir(parents=True, exist_ok=True)
        cmd = [self.exe, f"--database={DB_DIR}", "--recursive", "--stdout",
               f"--move={QUARANTINE}", f"--exclude-dir=^{re.escape(str(QUARANTINE))}",
               f"--exclude-dir=^{re.escape(str(DB_DIR))}"]
        list_file = None
        if kind == QUICK:
            self.progress = "finding recent files…"
            files = _quick_files(lambda: self._cancelled)
            if self._cancelled:
                self._finish(kind, label, -1, lines, 0, started)
                return
            if not files:
                self._finish(kind, label, 0, lines, 0, started)
                return
            list_file = BASE / "quick-scan-files.txt"
            list_file.write_text("\n".join(files) + "\n", errors="replace")
            cmd.append(f"--file-list={list_file}")
            total = len(files)
        else:
            if kind == FULL:
                cmd += [f"--exclude-dir=^{re.escape(d)}" for d in full_excludes()]
            cmd += [path] if kind == CUSTOM else full_targets()
            total = 0
        scanned = 0
        last_show = 0.0
        self.progress = "starting…"

        def line(t):
            nonlocal threats, infected, scanned, last_show
            if t.endswith(": OK") or t.endswith(": Empty file") or t.endswith(": Excluded"):
                scanned += 1
                now = time.time()
                if now - last_show > 0.4:
                    last_show = now
                    name = os.path.basename(t.rsplit(": ", 1)[0])
                    if len(name) > 30:
                        name = name[:28] + "\u2026"
                    count = f"{scanned:,} of {total:,} files" if total else f"{scanned:,} files"
                    self.progress = f"{count} \u00B7 {name}"
                return
            lines.append(t)
            if t.endswith(" FOUND"):
                threats += 1
                scanned += 1
            m = re.match(r"Infected files:\s*(\d+)", t)
            if m:
                infected = int(m.group(1))
            self.events.put(ScanEvent("line", t))
        code = self._exec(cmd, line)
        if list_file is not None:
            try:
                list_file.unlink()
            except OSError:
                pass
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
        self.progress = ""
        self.events.put(ScanEvent("done", msg, ok, threats, kind, self.target, code,
                                  time.time() - started, cancelled))
