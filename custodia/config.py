"""Small JSON config stored in %APPDATA%\\Custodia (or ~/.config/custodia elsewhere)."""
import json
import os
import sys
from pathlib import Path

DEFAULTS = {
    "x": None,
    "y": None,
    "topmost": True,
    "alpha": 0.92,
    "interval_ms": 1000,
    "compact": False,
    "width": 248,           # widget width at 100% size (the corner grip changes it)
    "height": None,         # widget height at 100% size; None fits everything (corner grip)
    "zoom": 1.0,            # widget size: text and everything (Ctrl/Cmd + scroll)
    "text_size": 1.2,       # text only: 1.0 small ... 1.2 standard ... 2.0 huge
    "glass": True,          # frosted-glass backgrounds (hides Custodia from screen capture)
    "tray": True,
    "splash": True,         # animated card in the middle of the screen while starting
    "mascot": True,
    "character": "ostrich",  # ostrich | cat | spider
    "mascot_size": 1.0,
    "mascot_topmost": True,  # False: other windows can cover the character
    "auto_scan_downloads": True,
    "downloads_dir": None,  # None = Windows' Downloads folder
    "alerts": True,
    "alert_cpu": 95,        # % sustained for a minute
    "alert_ram": 90,        # % sustained for a minute
    "alert_disk_free": 10,  # % free on the Windows drive
    "alert_cpu_temp": 90,   # deg C for 30 s (only with an accurate sensor source)
    "alert_gpu_temp": 87,   # deg C for 30 s
    "last_scan": None,  # {"kind": str, "time": iso str, "result": str, "ok": bool}
}


def config_dir() -> Path:
    if sys.platform == "win32":
        base = Path(os.environ.get("APPDATA", Path.home()))
        return base / "Custodia"
    if sys.platform == "darwin":
        return Path.home() / "Library" / "Application Support" / "Custodia"
    return Path(os.environ.get("XDG_CONFIG_HOME", Path.home() / ".config")) / "custodia"


def load() -> dict:
    cfg = dict(DEFAULTS)
    try:
        with open(config_dir() / "config.json", encoding="utf-8") as f:
            data = json.load(f)
        if isinstance(data, dict):
            cfg.update({k: v for k, v in data.items() if k in DEFAULTS})
    except (OSError, ValueError):
        pass
    return cfg


def save(cfg: dict) -> None:
    try:
        d = config_dir()
        d.mkdir(parents=True, exist_ok=True)
        tmp = d / "config.json.tmp"
        with open(tmp, "w", encoding="utf-8") as f:
            json.dump(cfg, f, indent=2)
        os.replace(tmp, d / "config.json")
    except OSError:
        pass
