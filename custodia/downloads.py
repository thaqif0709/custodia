"""Watch the Downloads folder and report each new file once it has finished downloading.

Polls the folder every few seconds (no extra dependencies, negligible CPU). A file is
"finished" when it is not a browser temp file (.crdownload, .part, ...) and its size and
modified time have not changed for a few polls. New folders (e.g. something you just
unzipped) are reported once their contents stop changing.

Files that were already there when Custodia started are left alone.
"""
import os
import sys
import threading
from pathlib import Path
from typing import Callable, Dict, Optional

POLL_SECONDS = 3.0
STABLE_POLLS = 2           # file unchanged for ~6 s
STABLE_POLLS_DIR = 3       # folder unchanged for ~9 s
TEMP_SUFFIXES = (".crdownload", ".part", ".partial", ".download", ".tmp", ".opdownload",
                 ".!ut", ".aria2", ".dtapart")

_FOLDERID_DOWNLOADS = "{374DE290-123F-4565-9164-39C4925E467B}"


def default_downloads_dir() -> Path:
    """The user's real Downloads folder, even if they moved it to another drive."""
    if sys.platform == "win32":
        try:
            import ctypes
            from ctypes import wintypes

            class GUID(ctypes.Structure):
                _fields_ = [("Data1", wintypes.DWORD), ("Data2", wintypes.WORD),
                            ("Data3", wintypes.WORD), ("Data4", ctypes.c_ubyte * 8)]

            guid = GUID()
            ctypes.oledll.ole32.CLSIDFromString(_FOLDERID_DOWNLOADS, ctypes.byref(guid))
            path_ptr = ctypes.c_wchar_p()
            ctypes.windll.shell32.SHGetKnownFolderPath(ctypes.byref(guid), 0, None,
                                                       ctypes.byref(path_ptr))
            try:
                if path_ptr.value:
                    return Path(path_ptr.value)
            finally:
                ctypes.windll.ole32.CoTaskMemFree(path_ptr)
        except Exception:
            pass
    return Path.home() / "Downloads"


def _ignored(name: str) -> bool:
    low = name.lower()
    return (low.endswith(TEMP_SUFFIXES) or low.startswith(("~$", ".")) or low == "desktop.ini")


class DownloadsWatcher:
    def __init__(self, folder: Path, on_ready: Callable[[str], None],
                 on_denied: Optional[Callable[[], None]] = None):
        self.folder = Path(folder)
        self._on_ready = on_ready
        # macOS answers "Operation not permitted" until Custodia is allowed into Downloads
        self._on_denied = on_denied
        self.denied = False
        self._stop = threading.Event()
        # name -> [signature, stable_count, reported]
        self._state: Dict[str, list] = {}
        self._baseline()
        threading.Thread(target=self._loop, daemon=True).start()

    def stop(self):
        self._stop.set()

    def _signature(self, entry) -> Optional[tuple]:
        try:
            if entry.is_dir(follow_symlinks=False):
                names = []
                total = 0
                for root, dirs, files in os.walk(entry.path):
                    for f in files:
                        names.append(f)
                        try:
                            total += os.path.getsize(os.path.join(root, f))
                        except OSError:
                            pass
                    if len(names) > 5000:
                        break
                pending = any(_ignored(n) for n in names)
                return ("d", len(names), total, pending)
            st = entry.stat(follow_symlinks=False)
            return ("f", st.st_size, st.st_mtime_ns)
        except OSError:
            return None

    def _scan(self):
        """The folder's entries, or None if it can't be read."""
        try:
            with os.scandir(self.folder) as it:
                entries = list(it)
        except PermissionError:
            if not self.denied:
                self.denied = True
                if self._on_denied:
                    self._on_denied()
            return None
        except OSError:
            return None
        if self.denied:             # access was granted meanwhile
            self.denied = False
            for e in entries:       # what's there now counts as already present
                self._state.setdefault(e.name, [None, 0, True])
        return entries

    def _baseline(self):
        for e in self._scan() or ():
            self._state[e.name] = [None, 0, True]

    def _loop(self):
        while not self._stop.wait(POLL_SECONDS):
            self.poll()

    def poll(self):
        entries = self._scan()
        if entries is None:
            return
        present = set()
        for e in entries:
            present.add(e.name)
            st = self._state.setdefault(e.name, [None, 0, False])
            if st[2] or _ignored(e.name):
                continue
            sig = self._signature(e)
            if sig is None:
                continue
            if sig == st[0]:
                st[1] += 1
            else:
                st[0], st[1] = sig, 0
            is_dir = sig[0] == "d"
            if is_dir and sig[3]:
                continue  # still extracting / downloading inside
            if is_dir and sig[1] == 0:
                continue  # empty folder, nothing to scan yet
            if st[1] >= (STABLE_POLLS_DIR if is_dir else STABLE_POLLS):
                st[2] = True
                self._on_ready(e.path)
        for name in list(self._state):
            if name not in present:
                del self._state[name]
