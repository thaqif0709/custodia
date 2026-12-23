"""Scan history: one JSON object per line in %APPDATA%\\Custodia\\scan-history.jsonl.

Every finished scan is recorded: manual scans, auto-scanned downloads and
definition updates. The file is capped at MAX_ENTRIES so it never grows large.
"""
from __future__ import annotations

import datetime as dt
import json
import os
import re
import sys
from pathlib import Path
from typing import List, Optional

from custodia.config import config_dir

MAX_ENTRIES = 500

# result values
CLEAN = "clean"
THREATS = "threats"
REMOVED = "removed"      # a download vanished mid-scan, almost always quarantined
FAILED = "failed"
CANCELLED = "cancelled"
UPDATED = "updated"

KINDS = {"quick": "Quick scan", "full": "Full scan", "custom": "Custom scan",
         "download": "Download", "update": "Definitions", "malware": "Malware check",
         "startup": "Start-up item"}


def path() -> Path:
    return config_dir() / "scan-history.jsonl"


def add(kind: str, result: str, *, target: str = "", threats: int = 0,
        duration: float = 0.0, text: str = "", when: Optional[dt.datetime] = None) -> dict:
    entry = {
        "time": (when or dt.datetime.now()).isoformat(timespec="seconds"),
        "kind": kind,
        "result": result,
        "target": target or "",
        "threats": int(threats or 0),
        "duration": round(float(duration or 0.0), 1),
        "text": text or "",
    }
    try:
        p = path()
        p.parent.mkdir(parents=True, exist_ok=True)
        with open(p, "a", encoding="utf-8") as f:
            f.write(json.dumps(entry, ensure_ascii=False) + "\n")
        _trim(p)
    except OSError:
        pass
    return entry


def _trim(p: Path) -> None:
    # rewrite only once the file is well past the cap, so most adds are a plain append
    # (scans are rare and the file is small, so counting lines each time is cheap)
    try:
        lines = p.read_text(encoding="utf-8").splitlines()
        if len(lines) <= MAX_ENTRIES * 1.2:
            return
        tmp = p.with_suffix(".tmp")
        tmp.write_text("\n".join(lines[-MAX_ENTRIES:]) + "\n", encoding="utf-8")
        os.replace(tmp, p)
    except OSError:
        pass


def load(limit: Optional[int] = None) -> List[dict]:
    """Entries newest first. Unreadable lines are skipped."""
    try:
        lines = path().read_text(encoding="utf-8").splitlines()
    except OSError:
        return []
    out = []
    for line in reversed(lines):
        try:
            e = json.loads(line)
        except ValueError:
            continue
        if isinstance(e, dict) and "time" in e and "result" in e:
            out.append(e)
    # newest first by time (the file is in write order; clocks can move)
    out.sort(key=lambda e: str(e.get("time", "")), reverse=True)
    return out[:limit] if limit else out


def clear() -> None:
    try:
        path().unlink()
    except OSError:
        pass


def open_file() -> None:
    p = path()
    if not p.exists():
        return
    if sys.platform == "win32":
        try:
            os.startfile(str(p))
        except OSError:
            pass
    elif sys.platform == "darwin":
        from custodia import macos
        macos.open_path(p)


def describe(e: dict) -> str:
    """Short line such as 'Quick scan · clean' or 'setup.exe · 1 threat'."""
    name, what = describe_parts(e)
    return f"{name} · {what}"


def describe_parts(e: dict):
    """(what was scanned, outcome), e.g. ('setup.exe', '1 threat')."""
    kind = e.get("kind", "")
    name = KINDS.get(kind, kind.title() or "Scan")
    target = e.get("target") or ""
    if kind in ("download", "custom") and target:
        name = re.split(r"[\\/]", target.rstrip("\\/"))[-1] or target
    r = e.get("result")
    n = int(e.get("threats") or 0)
    what = {CLEAN: "clean", FAILED: "failed", CANCELLED: "cancelled", UPDATED: "up to date",
            REMOVED: "quarantined",
            THREATS: f"{n} threat{'s' if n != 1 else ''}" if n else "threats"}.get(r, r or "")
    return name, what


def fmt_duration(secs: float) -> str:
    secs = int(round(secs or 0))
    if secs <= 0:
        return ""
    if secs < 60:
        return f"{secs} s"
    if secs < 3600:
        return f"{secs // 60} min {secs % 60:02d} s" if secs < 600 else f"{secs // 60} min"
    return f"{secs // 3600} h {secs % 3600 // 60:02d} min"


def fmt_when(iso: str, now: Optional[dt.datetime] = None) -> str:
    try:
        t = dt.datetime.fromisoformat(iso)
    except (TypeError, ValueError):
        return ""
    now = now or dt.datetime.now()
    day = (now.date() - t.date()).days
    hm = t.strftime("%H:%M")
    if day == 0:
        return f"Today {hm}"
    if day == 1:
        return f"Yesterday {hm}"
    if 1 < day < 7:
        return f"{t.strftime('%a')} {hm}"
    return f"{t.day} {t.strftime('%b')} {hm}"
