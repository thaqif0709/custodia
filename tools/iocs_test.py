"""CI check for the known-malware check (custodia/iocs.py). Plants harmless stand-in files
with the malware's file names in a throwaway home folder (and LOCALAPPDATA on Windows),
makes sure each is found, then runs the real check on this machine (it should find
nothing) and the download check.

    python tools/iocs_test.py [--as mac|win]     (--as: pretend to be that system, for Linux)
"""
import hashlib
import os
import sys
import tempfile
from pathlib import Path

tmp = Path(tempfile.mkdtemp())
real_home = os.path.expanduser("~")
os.environ["HOME"] = str(tmp / "home")              # ~ for the planted files
os.environ["USERPROFILE"] = str(tmp / "home")
os.environ["LOCALAPPDATA"] = str(tmp / "local")
os.environ["ProgramData"] = str(tmp / "programdata")

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
from custodia import iocs  # noqa: E402

if "--as" in sys.argv:
    want = sys.argv[sys.argv.index("--as") + 1]
    iocs.IS_MAC, iocs.IS_WIN = want == "mac", want == "win"

results = []


def check(name, ok, detail=""):
    results.append((name, ok))
    print("PASS" if ok else "FAIL", name, detail, flush=True)


def plant(p):
    p = Path(p)
    p.parent.mkdir(parents=True, exist_ok=True)
    p.write_text("harmless test file\n")
    return p


home = Path(os.environ["HOME"])
planted = [plant(home / ".config/sysmon/sysmon.py"), plant(home / ".config/.miasma")]
if iocs.IS_MAC:
    planted += [plant(home / ".mainhelper"),
                plant(home / "Library/LaunchAgents/com.nvm.protocal.plist")]
if iocs.IS_WIN:
    planted += [plant(tmp / "local/SomeVendor/dxgibudget.exe"),
                plant(tmp / "programdata/NodePackages/protocal.cjs")]
found = iocs.scan()
where = {os.path.normcase(os.path.abspath(f.where)) for f in found}
for p in planted:
    check(f"finds {p.relative_to(tmp)}", os.path.normcase(str(p)) in where)
check("nothing confirmed by fingerprint (they're stand-ins)", not any(f.confirmed for f in found))
fam = {f.family for f in found}
check("names the families", {"LiteLLM backdoor", "Miasma RAT"} <= fam, ", ".join(sorted(fam)))

# a fingerprint match: pretend the stand-in's hash is the known one
stand_in = plant(tmp / "dl/matrix-cache.bin")
digest = hashlib.sha256(stand_in.read_bytes()).hexdigest()
saved = iocs.HASHES["matrix-cache.bin"]
iocs.HASHES["matrix-cache.bin"] = (saved[0], digest, None)
f = iocs.check_download(stand_in)
check("a download whose fingerprint matches is confirmed", f is not None and f.confirmed)
iocs.HASHES["matrix-cache.bin"] = saved
f = iocs.check_download(stand_in)
check("a download with a malware file's name is flagged", f is not None and not f.confirmed)
check("an ordinary download passes", iocs.check_download(plant(tmp / "dl/photo.jpg")) is None)

# the real check on this machine: should find nothing, and must not crash
os.environ["HOME"] = os.environ["USERPROFILE"] = real_home
for k in ("LOCALAPPDATA", "ProgramData"):
    os.environ.pop(k, None)
if sys.platform == "win32":                         # put the real ones back
    import ctypes.wintypes  # noqa: F401
    os.environ["LOCALAPPDATA"] = os.path.join(real_home, "AppData", "Local")
    os.environ["ProgramData"] = os.environ.get("ALLUSERSPROFILE", r"C:\ProgramData")
if "--as" not in sys.argv:
    real = iocs.scan()
    print("this machine:", [x.describe() for x in real] or "no sign of known malware")
    check("the real check runs", True, f"{len(iocs.families())} families checked")

failed = [n for n, ok in results if not ok]
print("RESULT", "ok" if not failed else "FAIL " + ", ".join(failed))
sys.exit(1 if failed else 0)
