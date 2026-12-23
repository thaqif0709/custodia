"""Known-malware check: looks for the files and start-up entries that particular malware
families leave behind (indicators of compromise). It adds to the antivirus, it doesn't
replace it: it only knows the families listed here, and only reads names, a few file
fingerprints and the Windows start-up (Run) keys. It opens no passwords, cookies or
tokens, and sends nothing anywhere.

The list comes from a malware check-in report of December 2026 (JFrog's LeaderboardCoup
research on fake skills.sh AI skills, plus Microsoft, Unit 42, Elastic, Sophos, Socket and
others for the rest). Only the Mac and Windows indicators are used, as Custodia runs there.
"""
import glob
import hashlib
import os
import sys
from dataclasses import dataclass
from pathlib import Path
from typing import List, Optional

LIST_DATE = "23 Dec 2026"
IS_WIN, IS_MAC = sys.platform == "win32", sys.platform == "darwin"

# (family, where it runs, path). ~ is the home folder; %NAME% a Windows folder; * a wildcard.
FILES = [
    # LeaderboardCoup: the Windows password stealer from fake skills.sh skills
    ("LeaderboardCoup", "win", r"%LOCALAPPDATA%\*\dxgibudget.exe"),
    ("LeaderboardCoup", "win", r"%LOCALAPPDATA%\*\icmhost.exe"),
    ("LeaderboardCoup", "win", r"%LOCALAPPDATA%\*\matrix-cache.bin"),
    ("Axios RAT", "mac", "/Library/Caches/com.apple.act.mond"),
    ("Axios RAT", "win", r"%ProgramData%\wt.exe"),
    ("Mastra RAT", "mac", "~/Library/LaunchAgents/com.nvm.protocal.plist"),
    ("Mastra RAT", "mac", "~/Library/NodePackages/protocal.cjs"),
    ("Mastra RAT", "win", r"%ProgramData%\NodePackages\protocal.cjs"),
    ("Mini Shai-Hulud worm", "all", "~/.local/bin/gh-token-monitor.sh"),
    ("Mini Shai-Hulud worm", "all", "~/.config/gh-token-monitor"),
    ("Mini Shai-Hulud worm", "mac", "~/Library/LaunchAgents/com.user.gh-token-monitor.plist"),
    ("Mini Shai-Hulud worm", "mac", "~/Library/LaunchAgents/com.user.kitty-monitor.plist"),
    ("Mini Shai-Hulud worm", "all", "~/.local/share/kitty/cat.py"),
    ("Miasma RAT", "all", "~/.config/.miasma"),
    ("Miasma RAT", "mac", "~/Library/Application Support/com.apple.spotlight/index-v2.cache"),
    ("LiteLLM backdoor", "all", "~/.config/sysmon/sysmon.py"),
    ("AMOS stealer", "mac", "/Library/LaunchDaemons/com.finder.helper.plist"),
    ("AMOS stealer", "mac", "/Library/Application Support/.com.apple.metadata.mds"),
    ("AMOS stealer", "mac", "~/.mainhelper"),
    ("GlassWorm", "mac", "/tmp/ijewf"),
    ("InvisibleFerret", "mac", "~/Library/LaunchAgents/com.avatar.update.wake.plist"),
]

# Windows start-up entries (HKCU and HKLM ...\CurrentVersion\Run)
RUN_KEYS = [("Mastra RAT", "NvmProtocal"), ("Miasma RAT", "miasma-monitor")]

# File fingerprints (SHA-256). The stealer pads its file with the machine name and time,
# so for dxgibudget.exe only the first 1,328,128 bytes are compared.
STEALER_HEAD = 1_328_128
HASHES = {
    "dxgibudget.exe": ("LeaderboardCoup",
                       "ca8de5af4a61204c137406a6469f58f929d0c8efacb056fb8fafc7d6ba690d3e",
                       STEALER_HEAD),
    "matrix-cache.bin": ("LeaderboardCoup",
                         "1b2351257054304eccabbd1c3cdfa013dc18139de7a800685d72adb76a400603", None),
}
# Hashes of the LeaderboardCoup loader (index.js, three variants), for downloads
LOADER_HASHES = {
    "c8174c730f1f11950ac3dff2b11285ea8c077a1c9530c12a407b109df5f68bf7",
    "9a62e8e4107f5edbabc8ebf847f5653f7ee4c650a685cbed66642a5393abbf14",
    "f2fd395df85669cf2cdd1490b8cc4812c443562254f47b7a2df047cc14ab1fec",
}
# Names that should never arrive as a download
DOWNLOAD_NAMES = {"dxgibudget.exe": "LeaderboardCoup", "icmhost.exe": "LeaderboardCoup",
                  "matrix-cache.bin": "LeaderboardCoup", "protocal.cjs": "Mastra RAT"}


@dataclass
class Finding:
    family: str
    where: str           # the file, or the start-up entry
    confirmed: bool = False   # its fingerprint matches the known malware file

    def describe(self) -> str:
        return f"{self.family}: {self.where}" + (" (fingerprint matches)" if self.confirmed else "")


def _applies(plat: str) -> bool:
    return plat == "all" or (plat == "win" and IS_WIN) or (plat == "mac" and IS_MAC)


def _expand(p: str) -> str:
    p = os.path.expanduser(p)
    if IS_WIN:
        p = os.path.expandvars(p)
        if "%" in p:                   # the variable isn't set: nothing to look at
            return ""
    return p


def _sha256(path: str, limit: Optional[int] = None) -> str:
    h = hashlib.sha256()
    left = limit
    with open(path, "rb") as f:
        while left is None or left > 0:
            chunk = f.read(1 << 20 if left is None else min(1 << 20, left))
            if not chunk:
                break
            h.update(chunk)
            if left is not None:
                left -= len(chunk)
    return h.hexdigest()


def _fingerprint(path: str) -> Optional[str]:
    """The family when the file's fingerprint matches a known malware file, else None."""
    known = HASHES.get(os.path.basename(path).lower())
    try:
        if known:
            family, digest, head = known
            return family if _sha256(path, head) == digest else None
        if os.path.getsize(path) < 5 << 20 and _sha256(path) in LOADER_HASHES:
            return "LeaderboardCoup"
    except OSError:
        pass
    return None


def _run_keys() -> List[Finding]:
    out = []
    try:
        import winreg
    except ImportError:
        return out
    sub = r"Software\Microsoft\Windows\CurrentVersion\Run"
    for hive, label in ((winreg.HKEY_CURRENT_USER, "HKCU"), (winreg.HKEY_LOCAL_MACHINE, "HKLM")):
        try:
            with winreg.OpenKey(hive, sub) as k:
                names, i = set(), 0
                while True:
                    try:
                        names.add(winreg.EnumValue(k, i)[0].lower())
                    except OSError:
                        break
                    i += 1
        except OSError:
            continue
        for family, value in RUN_KEYS:
            if value.lower() in names:
                out.append(Finding(family, f"{label}\\{sub}\\{value}"))
    return out


def scan() -> List[Finding]:
    """Look for every indicator that applies to this computer. Read-only."""
    found: List[Finding] = []
    for family, plat, pattern in FILES:
        if not _applies(plat):
            continue
        p = _expand(pattern)
        if not p:
            continue
        for hit in (glob.glob(p) if "*" in p else ([p] if os.path.lexists(p) else [])):
            fam = _fingerprint(hit)
            found.append(Finding(fam or family, hit, confirmed=fam is not None))
    if IS_WIN:
        found += _run_keys()
    return found


def check_download(path) -> Optional[Finding]:
    """A new download that is a known malware file, by name or fingerprint, else None."""
    p = str(path)
    fam = _fingerprint(p)
    if fam:
        return Finding(fam, p, confirmed=True)
    name = os.path.basename(p).lower()
    if name in DOWNLOAD_NAMES:
        return Finding(DOWNLOAD_NAMES[name], p)
    return None


def families() -> List[str]:
    """The families this check knows, for the result message."""
    seen = []
    for family, plat, _ in FILES:
        if _applies(plat) and family not in seen:
            seen.append(family)
    if IS_WIN:
        seen += [f for f, _ in RUN_KEYS if f not in seen]
    return seen
