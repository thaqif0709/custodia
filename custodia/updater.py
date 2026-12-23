"""Updates for the packaged app (the Windows exe and the macOS .app).

Two channels, both GitHub releases of this repository:
  stable   the newest numbered release (v1.2.0 ...); a newer version number means an update.
  testing  the "latest-build" pre-release that every push rebuilds; a different commit
           (build-windows.txt / build-macos.txt next to the files) means an update.

An update is downloaded by the app itself, so neither Windows SmartScreen nor macOS
Gatekeeper asks about it again. The swap happens in a small script started just before the
app quits: it waits for the app to close, puts the new copy in place and starts it.
"""
import os
import shutil
import subprocess
import sys
import tempfile
import urllib.error
import urllib.parse
import urllib.request
from dataclasses import dataclass
from pathlib import Path
from typing import Callable, Optional

from custodia import __version__, signing

REPO = "thaqif0709/custodia"
DOWNLOAD = f"https://github.com/{REPO}/releases/download"
STABLE, TESTING = "stable", "testing"

try:                                    # written by the build (see the workflows)
    from custodia import _build as _b
    VERSION, COMMIT, CHANNEL = _b.VERSION, _b.COMMIT, _b.CHANNEL
except Exception:
    VERSION, COMMIT, CHANNEL = __version__, "", ""

IS_MAC = sys.platform == "darwin"
ASSET = "Custodia-macOS.zip" if IS_MAC else "Custodia.exe"
STAMP = "build-macos.txt" if IS_MAC else "build-windows.txt"


@dataclass
class Update:
    version: str        # what to show: "1.2.0", or "test build abc1234"
    url: str
    size: int
    channel: str
    sha256: str = ""    # from the update's signature: the download must match it


def supported() -> bool:
    """Only the packaged app on Windows or macOS can replace itself."""
    return bool(getattr(sys, "frozen", False)) and (IS_MAC or sys.platform == "win32") \
        and target() is not None


def target() -> Optional[Path]:
    """What gets replaced: the .app bundle on macOS, the exe on Windows."""
    exe = Path(sys.executable).resolve()
    if IS_MAC:
        for p in exe.parents:
            if p.suffix == ".app":
                return p
        return None
    return exe if exe.suffix.lower() == ".exe" else None


def describe() -> str:
    v = f"Custodia {VERSION}"
    if CHANNEL == TESTING and COMMIT:
        v += f" (test build {COMMIT[:7]})"
    return v


def _vtuple(v: str):
    out = []
    for part in v.lstrip("vV").split("-")[0].split("."):
        try:
            out.append(int(part))
        except ValueError:
            out.append(0)
    return tuple(out + [0] * (3 - len(out)))


_SSL = None


def _ssl_context():
    """Python in the packaged Mac app can't see macOS's certificates, so every HTTPS request
    failed with CERTIFICATE_VERIFY_FAILED. Use certifi's list (bundled with the app)."""
    global _SSL
    if _SSL is None:
        import ssl
        try:
            import certifi
            _SSL = ssl.create_default_context(cafile=certifi.where())
        except Exception:
            _SSL = ssl.create_default_context()
    return _SSL


def _get(url: str, timeout=20, method="GET", headers=None):
    h = {"User-Agent": "Custodia-updater"}
    h.update(headers or {})
    req = urllib.request.Request(url, headers=h, method=method)
    return urllib.request.urlopen(req, timeout=timeout, context=_ssl_context())


def _size(url: str) -> int:
    """The size of a release file, or 0 if it isn't there. Asks for its first byte: the
    file host refuses HEAD requests, and the reply to a range says the whole size."""
    try:
        with _get(url, headers={"Range": "bytes=0-0"}) as r:
            total = (r.headers.get("Content-Range") or "").rpartition("/")[2]
            if total.isdigit():
                return int(total)
            return int(r.headers.get("Content-Length") or 0) if r.status == 200 else 0
    except (OSError, ValueError):
        return 0


def _signed(update: Update, version: str) -> Update:
    """With signing set up, an update counts only with a valid signature for this very file
    and version; the fingerprint it names is checked again after the download."""
    if not signing.PUBLIC_KEY:
        return update
    try:
        with _get(update.url + ".sig") as r:
            sig = r.read(4096)
    except urllib.error.HTTPError as ex:
        if ex.code == 404:
            raise signing.SignatureError("the update isn't signed, so it won't be installed")
        raise
    update.sha256 = signing.verify(sig, ASSET, version)
    return update


def check(channel: str) -> Optional[Update]:
    """The update to install for this channel, or None when this copy is current.
    Network problems raise OSError (or ValueError for a garbled answer).

    Only plain github.com release links are used, never api.github.com: the API lets an app
    that doesn't sign in make 60 requests an hour per network, and a shared or busy network
    used that up ("HTTP Error 403: rate limit exceeded")."""
    if channel == TESTING:
        try:
            with _get(f"{DOWNLOAD}/latest-build/{STAMP}") as r:
                commit = r.read(200).decode("ascii", "ignore").strip()
        except urllib.error.HTTPError as ex:
            if ex.code == 404:              # no test build yet
                return None
            raise
        if not commit or commit == COMMIT:
            return None
        url = f"{DOWNLOAD}/latest-build/{ASSET}"
        return _signed(Update(f"test build {commit[:7]}", url, _size(url), TESTING), commit)
    try:
        # .../releases/latest redirects to .../releases/tag/v1.2.3
        with _get(f"https://github.com/{REPO}/releases/latest", method="HEAD") as r:
            final = r.geturl()
    except urllib.error.HTTPError as ex:
        if ex.code == 404:                  # nothing released yet
            return None
        raise
    if "/releases/tag/" not in final:
        return None
    tag = urllib.parse.unquote(final.rsplit("/releases/tag/", 1)[1].split("?")[0].strip("/"))
    if not tag:
        return None
    # A test build of the same version moves to the release too, so it lands on stable.
    newer = _vtuple(tag) > _vtuple(VERSION) or (
        _vtuple(tag) == _vtuple(VERSION) and CHANNEL != STABLE)
    if not newer:
        return None
    url = f"{DOWNLOAD}/{urllib.parse.quote(tag)}/{ASSET}"
    size = _size(url)
    if not size:                            # the release has no file for this system (yet)
        return None
    return _signed(Update(tag.lstrip("vV"), url, size, STABLE), tag.lstrip("vV"))


def download(update: Update, progress: Optional[Callable[[int, int], None]] = None) -> Path:
    """Download the update next to the app when possible (so the final move is a rename)."""
    dest_dir = target().parent
    if not os.access(dest_dir, os.W_OK):
        dest_dir = Path(tempfile.gettempdir())
    dest = dest_dir / (".Custodia-update.zip" if IS_MAC else "Custodia.update.exe")
    part = dest.with_name(dest.name + ".part")
    got = 0
    with _get(update.url, timeout=60) as r, open(part, "wb") as f:
        if not update.size:
            update.size = int(r.headers.get("Content-Length") or 0)
        while True:
            chunk = r.read(1 << 16)
            if not chunk:
                break
            f.write(chunk)
            got += len(chunk)
            if progress:
                progress(got, update.size)
    if update.size and got != update.size:
        part.unlink(missing_ok=True)
        raise OSError(f"download incomplete ({got} of {update.size} bytes)")
    if signing.PUBLIC_KEY or update.sha256:
        if not update.sha256 or signing.sha256_file(part) != update.sha256:
            part.unlink(missing_ok=True)
            raise signing.SignatureError("the downloaded update doesn't match its signature, "
                                         "so it won't be installed")
    os.replace(part, dest)
    return dest


def _clean_env():
    """The new copy must not inherit this one's PyInstaller unpack folder."""
    env = {k: v for k, v in os.environ.items()
           if not (k.startswith("_PYI") or k.startswith("_MEI"))}
    env["PYINSTALLER_RESET_ENVIRONMENT"] = "1"
    return env


def install(path: Path) -> None:
    """Start the swap. The caller must quit the app straight after this returns."""
    app, pid = target(), os.getpid()
    if IS_MAC:
        from custodia import archives
        bad = archives.unsafe_entries(path)      # Zip Slip: refuse before unpacking anything
        if bad or archives.kind(path) != "zip":
            path.unlink(missing_ok=True)
            raise OSError("the downloaded update is not safe to unpack:\n"
                          + (archives.describe(bad) if bad else "not a zip file"))
        stage = Path(tempfile.mkdtemp(prefix="custodia-update-"))
        subprocess.run(["/usr/bin/ditto", "-x", "-k", str(path), str(stage)], check=True)
        new = stage / "Custodia.app"
        if not (new / "Contents" / "MacOS" / "Custodia").exists():
            raise OSError("the downloaded update is not a Custodia app")
        path.unlink(missing_ok=True)
        script = stage / "swap.sh"
        script.write_text(f"""#!/bin/bash
while kill -0 {pid} 2>/dev/null; do sleep 0.3; done
rm -rf "{app}.old"
mv "{app}" "{app}.old" && mv "{new}" "{app}" && rm -rf "{app}.old" || mv "{app}.old" "{app}"
xattr -dr com.apple.quarantine "{app}" 2>/dev/null
open "{app}"
rm -rf "{stage}"
""")
        subprocess.Popen(["/bin/bash", str(script)], start_new_session=True, env=_clean_env(),
                         stdin=subprocess.DEVNULL, stdout=subprocess.DEVNULL,
                         stderr=subprocess.DEVNULL)
        return
    script = Path(tempfile.gettempdir()) / "custodia-update.cmd"
    script.write_text(f"""@echo off
set n=0
:wait
tasklist /fi "PID eq {pid}" | find "{pid}" >nul && (ping -n 2 127.0.0.1 >nul & goto wait)
:move
move /y "{path}" "{app}" >nul 2>&1
if not errorlevel 1 goto run
set /a n+=1
if %n% geq 60 goto run
ping -n 2 127.0.0.1 >nul
goto move
:run
start "" "{app}"
del "%~f0"
""")
    # The exe stays locked until PyInstaller's launcher (this process's parent) has exited
    # too, hence the retries on the move.
    flags = getattr(subprocess, "CREATE_NO_WINDOW", 0) | getattr(subprocess, "CREATE_NEW_PROCESS_GROUP", 0)
    subprocess.Popen(["cmd.exe", "/c", str(script)], creationflags=flags, env=_clean_env(),
                     stdin=subprocess.DEVNULL, stdout=subprocess.DEVNULL,
                     stderr=subprocess.DEVNULL, close_fds=True)


def cleanup() -> None:
    """Remove leftovers from an earlier update (called at start-up)."""
    try:
        t = target()
        if t is None:
            return
        for name in (".Custodia-update.zip", "Custodia.update.exe", ".Custodia-update.zip.part",
                     "Custodia.update.exe.part"):
            for d in (t.parent, Path(tempfile.gettempdir())):
                (d / name).unlink(missing_ok=True)
        if IS_MAC:
            shutil.rmtree(str(t) + ".old", ignore_errors=True)
    except Exception:
        pass
