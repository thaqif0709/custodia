"""The desktop characters you can pick from. Each lives in its own module and
shares the ostrich's interface: Class(app, scale, topmost, x, direction) with
alarm(), say(), close(), x, dir, win, scanning, cpu_high, hover."""
from __future__ import annotations

import importlib

# key -> (menu label, module, class)
CHARACTERS = {
    "ostrich": ("Ostrich", "custodia.mascot", "Mascot"),
    "cat": ("Knight kitten", "custodia.cat", "Cat"),
    "spider": ("Mecha spider", "custodia.spider", "Spider"),
}
DEFAULT = "ostrich"


def _load(key):
    _label, mod, cls = CHARACTERS[key]
    try:
        return getattr(importlib.import_module(mod), cls)
    except Exception:  # missing or broken character module: skip it
        return None


def available():
    """[(key, label)] for every character that can actually be loaded."""
    return [(k, v[0]) for k, v in CHARACTERS.items() if _load(k) is not None]


def label(key: str) -> str:
    return CHARACTERS.get(key, CHARACTERS[DEFAULT])[0]


def create(key: str, app, scale=1.0, topmost=True, x=None, direction=None):
    cls = _load(key) if key in CHARACTERS else None
    if cls is None:
        cls = _load(DEFAULT)
    return cls(app, scale, topmost, x, direction)
