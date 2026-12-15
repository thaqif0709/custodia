"""Protection status. On macOS: XProtect, the firewall and ClamAV's definitions (see
fetch_mac). On Windows: Defender real-time protection, definition age, firewall,
and any third-party antivirus registered with Windows Security Center.

Read with one hidden PowerShell call every few minutes (it takes a second or two),
on a background thread so the widget never stalls.
"""
import json
import subprocess
import sys
import threading
import time
from dataclasses import dataclass, field
from typing import List, Optional, Tuple

_PS = r"""
$ErrorActionPreference = 'SilentlyContinue'
$o = [ordered]@{}
$mp = Get-MpComputerStatus
if ($mp) {
  $o.rt  = [bool]$mp.RealTimeProtectionEnabled
  $o.av  = [bool]$mp.AntivirusEnabled
  $o.age = [long]$mp.AntivirusSignatureAge
}
$fw = Get-NetFirewallProfile
if ($fw) { $o.fw = @($fw | ForEach-Object { @{ n = [string]$_.Name; e = ([string]$_.Enabled -eq 'True') } }) }
$avs = Get-CimInstance -Namespace root/SecurityCenter2 -ClassName AntiVirusProduct
$o.avs = @($avs | ForEach-Object { @{ n = [string]$_.displayName; e = (($_.productState -band 0x1000) -ne 0) } })
$o | ConvertTo-Json -Compress -Depth 4
"""

REFRESH_SECONDS = 300
STALE_DEFINITIONS_DAYS = 3


@dataclass
class SecurityStatus:
    realtime: Optional[bool] = None          # Defender real-time protection
    defender_on: Optional[bool] = None       # Defender antivirus engine enabled
    sig_age_days: Optional[int] = None       # age of Defender virus definitions
    firewall_off: List[str] = field(default_factory=list)   # profiles that are off
    firewall_known: bool = False
    other_av: List[Tuple[str, bool]] = field(default_factory=list)  # (name, enabled), non-Defender
    checked_at: float = 0.0
    av_label: str = "Real-time"              # what the real-time check is called
    defs_label: str = "Defs"
    firewall_alerts: bool = True             # macOS ships with its firewall off: don't nag

    @property
    def third_party_active(self) -> Optional[str]:
        for name, enabled in self.other_av:
            if enabled:
                return name
        return None

    @property
    def av_ok(self) -> Optional[bool]:
        if self.third_party_active:
            return True
        if self.realtime is None:
            return None
        return bool(self.realtime)

    @property
    def defs_ok(self) -> Optional[bool]:
        if self.third_party_active or self.sig_age_days is None:
            return None
        return self.sig_age_days <= STALE_DEFINITIONS_DAYS

    @property
    def firewall_ok(self) -> Optional[bool]:
        return (not self.firewall_off) if self.firewall_known else None

    @property
    def problems(self) -> List[str]:
        out = []
        if self.av_ok is False:
            out.append("Real-time virus protection is OFF")
        if self.firewall_ok is False and self.firewall_alerts:
            out.append("Firewall is OFF for: " + ", ".join(self.firewall_off))
        if self.defs_ok is False:
            out.append(f"Virus definitions are {self.sig_age_days} days old")
        return out


def parse(raw: str) -> SecurityStatus:
    st = SecurityStatus(checked_at=time.time())
    try:
        data = json.loads(raw) if raw.strip() else {}
    except ValueError:
        return st
    if not isinstance(data, dict):
        return st
    if "rt" in data:
        st.realtime = bool(data["rt"])
    if "av" in data:
        st.defender_on = bool(data["av"])
    age = data.get("age")
    if isinstance(age, int) and 0 <= age < 10000:  # 4294967295 means "never updated"
        st.sig_age_days = age
    fw = data.get("fw")
    if isinstance(fw, list) and fw:
        st.firewall_known = True
        st.firewall_off = [str(p.get("n")) for p in fw if isinstance(p, dict) and not p.get("e")]
    for av in data.get("avs") or []:
        if isinstance(av, dict) and av.get("n") and "defender" not in str(av["n"]).lower():
            st.other_av.append((str(av["n"]), bool(av.get("e"))))
    return st


def fetch_mac() -> SecurityStatus:
    """XProtect (always on, built into macOS), the application firewall, and the age of
    ClamAV's definitions when ClamAV is installed."""
    import os
    st = SecurityStatus(checked_at=time.time(), av_label="XProtect", defs_label="ClamAV defs",
                        firewall_alerts=False)
    st.realtime = os.path.isdir("/Library/Apple/System/Library/CoreServices/XProtect.bundle") \
        or os.path.isdir("/System/Library/CoreServices/XProtect.bundle") or None
    try:
        out = subprocess.run(["/usr/libexec/ApplicationFirewall/socketfilterfw",
                              "--getglobalstate"], capture_output=True, text=True, timeout=10,
                             errors="replace").stdout.lower()
        if "enabled" in out or "disabled" in out:
            st.firewall_known = True
            st.firewall_off = [] if "enabled" in out else ["macOS"]
    except (OSError, subprocess.SubprocessError):
        pass
    try:
        from custodia import clamav
        if clamav.find("clamscan"):
            st.sig_age_days = clamav.definitions_age_days()
    except Exception:
        pass
    return st


def fetch() -> Optional[SecurityStatus]:
    if sys.platform == "darwin":
        return fetch_mac()
    if sys.platform != "win32":
        return None
    try:
        out = subprocess.run(
            ["powershell.exe", "-NoProfile", "-NonInteractive", "-ExecutionPolicy", "Bypass",
             "-Command", _PS],
            capture_output=True, text=True, timeout=60, errors="replace",
            creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0),
        ).stdout
    except (OSError, subprocess.SubprocessError):
        return None
    return parse(out)


class SecurityMonitor:
    """Refreshes the status every few minutes; `on_update(status)` runs on the worker thread."""

    def __init__(self, on_update):
        self._on_update = on_update
        self._wake = threading.Event()
        self.latest: Optional[SecurityStatus] = None
        if sys.platform in ("win32", "darwin"):
            threading.Thread(target=self._loop, daemon=True).start()

    def refresh_now(self):
        self._wake.set()

    def _loop(self):
        while True:
            st = fetch()
            if st is not None:
                self.latest = st
                self._on_update(st)
            self._wake.wait(REFRESH_SECONDS)
            self._wake.clear()
