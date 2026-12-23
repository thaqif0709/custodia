"""Optional start at sign-in, no admin needed: the per-user Run registry key on Windows, a
per-user LaunchAgent on macOS."""
import os
import plistlib
import sys
from pathlib import Path

RUN_KEY = r"Software\Microsoft\Windows\CurrentVersion\Run"
VALUE_NAME = "Custodia"
AGENT_LABEL = "app.custodia.widget"
LABEL = "Open at login" if sys.platform == "darwin" else "Start with Windows"


def supported() -> bool:
    return sys.platform in ("win32", "darwin")


def _command() -> str:
    if getattr(sys, "frozen", False):  # PyInstaller exe
        return f'"{sys.executable}"'
    exe = sys.executable
    pythonw = os.path.join(os.path.dirname(exe), "pythonw.exe")
    if os.path.exists(pythonw):
        exe = pythonw
    script = os.path.abspath(os.path.join(os.path.dirname(__file__), "..", "custodia_app.py"))
    return f'"{exe}" "{script}"'


# ---------------------------------------------------------------- macOS
def _agent_path() -> Path:
    return Path.home() / "Library" / "LaunchAgents" / f"{AGENT_LABEL}.plist"


def _mac_program():
    if getattr(sys, "frozen", False):
        exe = Path(sys.executable)
        app = next((p for p in exe.parents if p.suffix == ".app"), None)
        if app is not None:   # start the bundle, so macOS treats it as the app it is
            return ["/usr/bin/open", "-a", str(app)]
        return [str(exe)]
    script = os.path.abspath(os.path.join(os.path.dirname(__file__), "..", "custodia_app.py"))
    return [sys.executable, script]


def _mac_set(enabled: bool) -> None:
    path = _agent_path()
    if not enabled:
        try:
            path.unlink()
        except FileNotFoundError:
            pass
        return
    path.parent.mkdir(parents=True, exist_ok=True)
    with open(path, "wb") as f:
        plistlib.dump({"Label": AGENT_LABEL, "ProgramArguments": _mac_program(),
                       "RunAtLoad": True, "ProcessType": "Interactive"}, f)


# ---------------------------------------------------------------- both
def is_enabled() -> bool:
    if sys.platform == "darwin":
        return _agent_path().exists()
    if sys.platform != "win32":
        return False
    import winreg
    try:
        with winreg.OpenKey(winreg.HKEY_CURRENT_USER, RUN_KEY) as k:
            winreg.QueryValueEx(k, VALUE_NAME)
            return True
    except OSError:
        return False


def set_enabled(enabled: bool) -> None:
    if sys.platform == "darwin":
        _mac_set(enabled)
        return
    if sys.platform != "win32":
        return
    import winreg
    # CreateKeyEx opens the key, or makes it on a fresh account that has none yet
    with winreg.CreateKeyEx(winreg.HKEY_CURRENT_USER, RUN_KEY, 0, winreg.KEY_SET_VALUE) as k:
        if enabled:
            winreg.SetValueEx(k, VALUE_NAME, 0, winreg.REG_SZ, _command())
        else:
            try:
                winreg.DeleteValue(k, VALUE_NAME)
            except OSError:
                pass
