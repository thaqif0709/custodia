"""Start-up watcher: notices when something new is set to start on its own.

Most password stealers and remote-control trojans make themselves start with the computer,
so a new start-up item you didn't expect is one of the best early signs of malware, even
of malware nobody has catalogued yet. This module takes a snapshot of the start-up places,
remembers the first one as known, and reports anything new or changed after that.

  Mac      ~/Library/LaunchAgents, /Library/LaunchAgents, /Library/LaunchDaemons, and the
           user's crontab
  Windows  the Run and RunOnce registry keys (yours and the computer's), the Startup
           folders, scheduled tasks outside Microsoft's own folder, services whose program
           lives outside Windows, and Winlogon's Shell and Userinit

Read-only, except turn_off(), which only acts on items in the user's own area and keeps a
copy in Custodia's Quarantine folder so it can be put back.
"""
import json
import os
import plistlib
import shutil
import subprocess
import sys
import time
from dataclasses import asdict, dataclass
from pathlib import Path
from typing import Dict, List, Optional, Tuple

from custodia import config

IS_WIN, IS_MAC = sys.platform == "win32", sys.platform == "darwin"
_NO_WINDOW = getattr(subprocess, "CREATE_NO_WINDOW", 0)


@dataclass
class Item:
    key: str            # stable id: where it is
    kind: str           # what sort of start-up item, in words
    name: str
    runs: str           # what it starts
    where: str          # the file or registry place, to show the user
    can_turn_off: bool = False

    def describe(self) -> str:
        return f"{self.kind}: {self.name}\n    runs {self.runs or '?'}\n    in {self.where}"


def supported() -> bool:
    return IS_WIN or IS_MAC


def _ours(item: Item) -> bool:
    """Custodia's own "start at login" entry."""
    t = f"{item.name} {item.runs} {item.where}".lower()
    return "app.custodia.widget" in t or "custodia.app" in t or (
        IS_WIN and item.name.lower() == "custodia")


# ------------------------------------------------------------------ Mac
def _plist_runs(p: Path) -> str:
    try:
        with open(p, "rb") as f:
            d = plistlib.load(f)
    except Exception:
        return "(unreadable)"
    if not isinstance(d, dict):
        return "(unreadable)"
    args = d.get("ProgramArguments")
    if isinstance(args, list) and args:
        return " ".join(str(a) for a in args)[:400]
    return str(d.get("Program") or "")[:400]


def _mac() -> List[Item]:
    out = []
    home = Path.home()
    places = [(home / "Library/LaunchAgents", "Login agent (yours)", True),
              (Path("/Library/LaunchAgents"), "Login agent (all users)", False),
              (Path("/Library/LaunchDaemons"), "Background service", False)]
    for folder, kind, mine in places:
        try:
            entries = sorted(folder.iterdir())
        except OSError:
            continue
        for p in entries:
            if p.name.startswith(".") or not p.is_file():
                continue
            out.append(Item(f"mac:{p}", kind, p.stem, _plist_runs(p), str(p), mine))
    try:
        r = subprocess.run(["crontab", "-l"], capture_output=True, text=True, timeout=10)
        if r.returncode == 0:
            for line in r.stdout.splitlines():
                line = line.strip()
                if line and not line.startswith("#"):
                    out.append(Item(f"cron:{line}", "Scheduled command (crontab)",
                                    line.split()[5] if len(line.split()) > 5 else line,
                                    line[:400], "your crontab (crontab -l)"))
    except (OSError, subprocess.SubprocessError):
        pass
    return out


# ------------------------------------------------------------------ Windows
RUN_KEYS = [r"Software\Microsoft\Windows\CurrentVersion\Run",
            r"Software\Microsoft\Windows\CurrentVersion\RunOnce",
            r"Software\WOW6432Node\Microsoft\Windows\CurrentVersion\Run",
            r"Software\WOW6432Node\Microsoft\Windows\CurrentVersion\RunOnce"]
WINLOGON = r"Software\Microsoft\Windows NT\CurrentVersion\Winlogon"


def _reg_values(hive, sub) -> List[Tuple[str, str]]:
    import winreg
    out = []
    try:
        with winreg.OpenKey(hive, sub) as k:
            i = 0
            while True:
                try:
                    name, value, _ = winreg.EnumValue(k, i)
                except OSError:
                    break
                out.append((name, str(value)))
                i += 1
    except OSError:
        pass
    return out


def _win_registry() -> List[Item]:
    import winreg
    out = []
    for hive, label, mine in ((winreg.HKEY_CURRENT_USER, "HKCU", True),
                              (winreg.HKEY_LOCAL_MACHINE, "HKLM", False)):
        for sub in RUN_KEYS:
            for name, value in _reg_values(hive, sub):
                where = f"{label}\\{sub}"
                out.append(Item(f"reg:{where}\\{name}", "Starts at sign-in (registry)" if mine
                                else "Starts for every user (registry)", name or "(Default)",
                                value[:400], where, mine))
    for name, value in _reg_values(winreg.HKEY_LOCAL_MACHINE, WINLOGON):
        if name in ("Shell", "Userinit"):
            out.append(Item(f"winlogon:{name}", "Windows sign-in program", name, value[:400],
                            f"HKLM\\{WINLOGON}"))
    return out


def _startup_folders() -> List[Item]:
    out = []
    for env, kind, mine in (("APPDATA", "Startup folder (yours)", True),
                            ("ProgramData", "Startup folder (all users)", False)):
        base = os.environ.get(env)
        if not base:
            continue
        folder = Path(base) / "Microsoft/Windows/Start Menu/Programs/Startup"
        try:
            entries = sorted(folder.iterdir())
        except OSError:
            continue
        for p in entries:
            if p.name.lower() == "desktop.ini":
                continue
            out.append(Item(f"folder:{p}", kind, p.name, str(p), str(folder), mine))
    return out


def _tasks() -> List[Item]:
    """Scheduled tasks outside \\Microsoft\\ (Windows adds and updates its own all the time)."""
    out = []
    try:
        r = subprocess.run(["schtasks", "/query", "/fo", "csv", "/v", "/nh"], capture_output=True,
                           text=True, timeout=60, creationflags=_NO_WINDOW, errors="replace")
    except (OSError, subprocess.SubprocessError):
        return out
    import csv
    seen = set()
    for row in csv.reader(r.stdout.splitlines()):
        if len(row) < 9 or not row[1].startswith("\\") or row[1].startswith("\\Microsoft\\"):
            continue
        name = row[1]
        if name in seen:               # one row per trigger: keep the first
            continue
        seen.add(name)
        out.append(Item(f"task:{name}", "Scheduled task", name.lstrip("\\"), row[8][:400],
                        "Task Scheduler", True))
    return out


def _services() -> List[Item]:
    """Services whose program lives outside the Windows folder."""
    import winreg
    out = []
    root = r"SYSTEM\CurrentControlSet\Services"
    windir = os.environ.get("SystemRoot", r"C:\Windows").lower()
    try:
        k = winreg.OpenKey(winreg.HKEY_LOCAL_MACHINE, root)
    except OSError:
        return out
    with k:
        i = 0
        while True:
            try:
                name = winreg.EnumKey(k, i)
            except OSError:
                break
            i += 1
            try:
                with winreg.OpenKey(k, name) as s:
                    image = str(winreg.QueryValueEx(s, "ImagePath")[0])
                    start = int(winreg.QueryValueEx(s, "Start")[0])
            except (OSError, ValueError):
                continue
            low = os.path.expandvars(image).strip('"').lower()
            if start > 2 or low.startswith(windir) or low.startswith("\\systemroot") \
                    or low.startswith("system32") or low.startswith("\\??\\" + windir):
                continue          # not started on its own, or part of Windows
            out.append(Item(f"service:{name}", "Service (starts with Windows)", name,
                            image[:400], f"HKLM\\{root}\\{name}"))
    return out


def snapshot() -> List[Item]:
    if IS_MAC:
        items = _mac()
    elif IS_WIN:
        items = _win_registry() + _startup_folders() + _tasks() + _services()
    else:
        items = []
    return [i for i in items if not _ours(i)]


# ------------------------------------------------------------------ known list
def _known_path() -> Path:
    return config.config_dir() / "startup-items.json"


def load_known() -> Optional[Dict[str, dict]]:
    try:
        return json.loads(_known_path().read_text("utf-8"))
    except (OSError, ValueError):
        return None


def save_known(known: Dict[str, dict]) -> None:
    p = _known_path()
    p.parent.mkdir(parents=True, exist_ok=True)
    tmp = p.with_suffix(".tmp")
    tmp.write_text(json.dumps(known, indent=1), "utf-8")
    os.replace(tmp, p)


def changes(items: List[Item], known: Dict[str, dict]) -> List[Item]:
    """Items that are new, or start something different from before."""
    return [i for i in items if i.key not in known or known[i.key].get("runs") != i.runs]


def accept(items: List[Item], known: Dict[str, dict], current: List[Item]) -> Dict[str, dict]:
    """Remember these as known; forget items that are gone."""
    keys = {i.key for i in current}
    known = {k: v for k, v in known.items() if k in keys}
    for i in items:
        known[i.key] = asdict(i)
    return known


def check() -> Tuple[List[Item], List[Item], bool]:
    """(new or changed items, the full current list, first run). On the first run the
    current items are taken as known and nothing is reported."""
    items = snapshot()
    known = load_known()
    if known is None:
        save_known(accept(items, {}, items))
        return [], items, True
    new = changes(items, known)
    # forget removed items straight away, so one that comes back is reported again
    gone = {k for k in known if k not in {i.key for i in items}}
    if gone:
        save_known({k: v for k, v in known.items() if k not in gone})
    return new, items, False


def keep(items: List[Item]) -> None:
    known = load_known() or {}
    save_known(accept(items, known, snapshot()))


# ------------------------------------------------------------------ turning off
def _quarantine() -> Path:
    if IS_MAC:
        base = Path.home() / "Library/Application Support/Custodia/Quarantine"
    else:
        base = config.config_dir() / "Quarantine"
    q = base / "startup-items" / time.strftime("%Y%m%d-%H%M%S")
    q.mkdir(parents=True, exist_ok=True)
    return q


def turn_off(item: Item) -> str:
    """Stop an item in the user's own area from starting, keeping a copy in Quarantine.
    Returns what was done; raises OSError when it couldn't."""
    if not item.can_turn_off:
        raise OSError("this one is system-wide: it needs an administrator to change")
    q = _quarantine()
    (q / "item.json").write_text(json.dumps(asdict(item), indent=1), "utf-8")
    if item.key.startswith("mac:"):
        p = Path(item.where)
        try:                                                      # stop it if it's running
            subprocess.run(["launchctl", "bootout", f"gui/{os.getuid()}", str(p)],
                           capture_output=True, timeout=20)
        except (OSError, subprocess.SubprocessError):
            pass
        shutil.move(str(p), str(q / p.name))
        return f"moved to {q}"
    if item.key.startswith("folder:"):
        p = Path(item.runs)
        shutil.move(str(p), str(q / p.name))
        return f"moved to {q}"
    if item.key.startswith("reg:HKCU"):
        import winreg
        sub = item.where.split("\\", 1)[1]
        with winreg.OpenKey(winreg.HKEY_CURRENT_USER, sub, 0, winreg.KEY_SET_VALUE) as k:
            winreg.DeleteValue(k, item.name if item.name != "(Default)" else "")
        return f"removed from the registry (its command is saved in {q})"
    if item.key.startswith("task:"):
        r = subprocess.run(["schtasks", "/change", "/tn", "\\" + item.name, "/disable"],
                           capture_output=True, text=True, timeout=30, creationflags=_NO_WINDOW)
        if r.returncode != 0:
            raise OSError((r.stderr or r.stdout).strip() or "Task Scheduler refused")
        return "disabled in Task Scheduler (it can be enabled again there)"
    raise OSError("Custodia can't turn this kind off")


def reveal(item: Item) -> None:
    """Show where the item is: its file in Finder or Explorer."""
    target = item.runs if item.key.startswith("folder:") else item.where
    try:
        if IS_MAC and os.path.exists(target):
            subprocess.Popen(["open", "-R", target])
        elif IS_WIN and os.path.exists(target):
            subprocess.Popen(["explorer", "/select,", target], creationflags=_NO_WINDOW)
    except OSError:
        pass
