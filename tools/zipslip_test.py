"""CI check for the Zip Slip guards: custodia/archives.py (updater and downloads) and the
check in install-mac.sh. Builds booby-trapped zips and tars and makes sure each is caught,
and that safe ones (links that stay inside, like the Mac app's own) pass.

    python tools/zipslip_test.py [ZIP_THAT_MUST_PASS ...]

Any zip named on the command line (the freshly built Custodia-macOS.zip) must pass both
checks, or updates would be refused."""
import io
import os
import shutil
import stat
import subprocess
import sys
import tarfile
import tempfile
import zipfile
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))
from custodia import archives  # noqa: E402

tmp = Path(tempfile.mkdtemp())
results = []


def check(name, ok, detail=""):
    results.append((name, ok))
    print("PASS" if ok else "FAIL", name, detail, flush=True)


def mk(name, entries):
    p = tmp / name
    with zipfile.ZipFile(p, "w") as w:
        for n, data, link in entries:
            i = zipfile.ZipInfo(n)
            i.create_system = 3
            i.external_attr = ((stat.S_IFLNK | 0o777) if link else (stat.S_IFREG | 0o644)) << 16
            w.writestr(i, data)
    return p


BAD = {
    "dotdot.zip": [("Custodia.app/ok", "x", 0), ("Custodia.app/../../evil.sh", "x", 0)],
    "absolute.zip": [("/tmp/evil", "x", 0)],
    "backslash.zip": [("..\\..\\evil.dll", "x", 0)],
    "drive.zip": [("C:/Windows/evil.dll", "x", 0)],
    "link-out.zip": [("Custodia.app/Contents/l", "../../../../etc", 1)],
    "link-absolute.zip": [("Custodia.app/l", "/etc/passwd", 1)],
    "model.pt": [("archive/data.pkl", "x", 0), ("archive/../../../.bashrc", "x", 0)],
}
GOOD = {
    "link-inside.zip": [("Custodia.app/Contents/l", "../Resources/x", 1),
                        ("Custodia.app/Resources/x", "y", 0)],
    "plain.zip": [("Custodia.app/Contents/Info.plist", "x", 0)],
}
for n, e in BAD.items():
    bad = archives.unsafe_entries(mk(n, e))
    check(f"caught {n}", bool(bad), archives.describe(bad, 1))
for n, e in GOOD.items():
    bad = archives.unsafe_entries(mk(n, e))
    check(f"passed {n}", not bad, archives.describe(bad, 1))

t = tmp / "slip.tar.gz"
with tarfile.open(t, "w:gz") as tf:
    tf.addfile(tarfile.TarInfo("../evil"), io.BytesIO(b""))
    i = tarfile.TarInfo("lnk")
    i.type, i.linkname = tarfile.SYMTYPE, "/etc"
    tf.addfile(i)
bad = archives.unsafe_entries(t)
check("caught slip.tar.gz (both entries)", len(bad) == 2, archives.describe(bad))
(tmp / "note.txt").write_text("hello")
check("a plain file isn't an archive", archives.kind(tmp / "note.txt") is None
      and archives.unsafe_entries(tmp / "note.txt") == [])

# the same cases through install-mac.sh's check (bash, zipinfo and unzip: Mac and Linux)
script = (ROOT / "install-mac.sh").read_text()
start = script.index("# Zip Slip:")
end = script.index("\nif pgrep")
part = "\n".join(l for l in script[start:end].splitlines() if not l.startswith("Z="))
if shutil.which("bash") and shutil.which("zipinfo") and shutil.which("unzip"):
    def sh_ok(p):
        r = subprocess.run(["bash", "-c", "set -euo pipefail\n" + part + "\necho passed"],
                           env={**os.environ, "Z": str(p)}, capture_output=True, text=True)
        return r.returncode == 0 and "passed" in r.stdout, (r.stdout + r.stderr).strip()
    for n in BAD:
        if n.endswith(".zip"):
            ok, out = sh_ok(tmp / n)
            check(f"install-mac.sh refuses {n}", not ok, out)
    for n in GOOD:
        ok, out = sh_ok(tmp / n)
        check(f"install-mac.sh accepts {n}", ok, out)
    for z in sys.argv[1:]:
        ok, out = sh_ok(z)
        check(f"install-mac.sh accepts {Path(z).name}", ok, out)
else:
    print("skipped the install-mac.sh part: no bash/zipinfo/unzip here")

for z in sys.argv[1:]:
    bad = archives.unsafe_entries(z)
    check(f"the updater accepts {Path(z).name}", archives.kind(z) == "zip" and not bad,
          archives.describe(bad))

shutil.rmtree(tmp, ignore_errors=True)
failed = [n for n, ok in results if not ok]
print("RESULT", "ok" if not failed else "FAIL " + ", ".join(failed))
sys.exit(1 if failed else 0)
