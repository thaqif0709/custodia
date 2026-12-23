"""Zip Slip checks: archives whose entries would land outside the folder they are unpacked in.

A booby-trapped zip (or tar) can hold an entry named "../../somewhere/file", an absolute
path, or a symbolic link that points outside the folder; a careless unpacker then writes
over files elsewhere on the computer. Many formats are zips inside (.jar, .apk, .whl, and
machine-learning models such as PyTorch .pt and Keras .keras), so the check goes by the
file's contents, not its name.

unsafe_entries(path) lists the entries that would escape, with the reason, and is used
both on the app's own update before it is unpacked and on new downloads.
"""
import posixpath
import re
import stat
import tarfile
import zipfile
from pathlib import Path
from typing import List, Optional, Tuple

MAX_LINK = 4096            # a symlink's target is stored as the entry's content
TAR_LIMIT = 2 << 30        # compressed tars are read through to list them: skip huge ones
_DRIVE = re.compile(r"^[A-Za-z]:")


def _escapes(name: str) -> Optional[str]:
    """Why an entry name would land outside the folder, or None when it stays inside."""
    n = name.replace("\\", "/")
    if n.startswith("/"):
        return "absolute path"
    if _DRIVE.match(n):
        return "drive path"
    if ".." in n.split("/"):
        return "goes up out of the folder (..)"
    return None


def _link_escapes(name: str, target: str) -> Optional[str]:
    """Why a symbolic link inside the archive would point outside the folder."""
    t = target.replace("\\", "/")
    if t.startswith("/") or _DRIVE.match(t):
        return f"link to an absolute path ({target})"
    where = posixpath.normpath(posixpath.join(posixpath.dirname(name.replace("\\", "/")), t))
    if where == ".." or where.startswith("../"):
        return f"link out of the folder ({target})"
    return None


def _zip(path: Path) -> List[Tuple[str, str]]:
    bad = []
    with zipfile.ZipFile(path) as z:
        for info in z.infolist():
            why = _escapes(info.filename)
            if why is None and stat.S_ISLNK(info.external_attr >> 16):
                if info.file_size > MAX_LINK:
                    why = "oversized link"
                else:
                    target = z.read(info).decode("utf-8", "replace")
                    why = _link_escapes(info.filename, target)
            if why:
                bad.append((info.filename, why))
    return bad


def _tar(path: Path) -> List[Tuple[str, str]]:
    bad = []
    with tarfile.open(path) as t:
        for m in t:
            why = _escapes(m.name)
            if why is None and (m.issym() or m.islnk()):
                # a hard link names another entry of the archive: same rule as a name
                why = (_link_escapes(m.name, m.linkname) if m.issym()
                       else _escapes(m.linkname) and f"hard link out of the folder ({m.linkname})")
            if why is None and (m.isdev() or m.isfifo()):
                why = "device file"
            if why:
                bad.append((m.name, why))
    return bad


def kind(path) -> Optional[str]:
    """'zip' or 'tar' when the file is one (by its contents), else None."""
    p = Path(path)
    try:
        if zipfile.is_zipfile(p):
            return "zip"
        if p.stat().st_size <= TAR_LIMIT and tarfile.is_tarfile(p):
            return "tar"
    except (OSError, EOFError, tarfile.TarError, ValueError):
        pass
    return None


def unsafe_entries(path) -> List[Tuple[str, str]]:
    """The entries of a zip or tar that would escape the folder it is unpacked in, each
    with the reason. [] for a safe archive or a file that isn't one. Raises OSError when
    the archive can't be read (damaged)."""
    k = kind(path)
    try:
        if k == "zip":
            return _zip(Path(path))
        if k == "tar":
            return _tar(Path(path))
    except (zipfile.BadZipFile, tarfile.TarError, EOFError, ValueError) as ex:
        raise OSError(f"damaged archive: {ex}") from ex
    return []


def describe(bad: List[Tuple[str, str]], n: int = 3) -> str:
    lines = [f"{name}: {why}" for name, why in bad[:n]]
    if len(bad) > n:
        lines.append(f"... and {len(bad) - n} more")
    return "\n".join(lines)
