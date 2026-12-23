"""CI check for the start-up watcher (custodia/autoruns.py), on the real start-up places of
the CI machine: Mac, a login agent in a throwaway home folder; Windows, a real Run registry
value, a Startup-folder file and a scheduled task. Each must be reported once it appears,
a changed command must be reported too, turning off must work, a kept item must not be
reported again, and Custodia's own start-at-login entry must never be reported."""
import os
import plistlib
import subprocess
import sys
import tempfile
from pathlib import Path

tmp = Path(tempfile.mkdtemp())
if sys.platform == "darwin":
    os.environ["HOME"] = str(tmp / "home")        # the agent goes in a throwaway home
sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
from custodia import autoruns, config, startup  # noqa: E402

config.config_dir = lambda: tmp / "config"         # its own known list
results = []


def check(name, ok, detail=""):
    results.append((name, ok))
    print("PASS" if ok else "FAIL", name, detail, flush=True)


new, items, first = autoruns.check()
check("first run takes what's there as known", first and new == [], f"{len(items)} items")
for i in items[:15]:
    print("   ", i.kind, "|", i.name, "|", i.runs[:90])
new, _, first = autoruns.check()
check("nothing reported when nothing changed", not first and new == [], str([i.name for i in new]))

cleanup = []
if sys.platform == "darwin":
    agents = Path.home() / "Library/LaunchAgents"
    agents.mkdir(parents=True, exist_ok=True)
    plant = agents / "com.example.test-agent.plist"

    def write(prog):
        with open(plant, "wb") as f:
            plistlib.dump({"Label": "com.example.test-agent", "ProgramArguments": [prog]}, f)
    write("/tmp/first-program")
    key = f"mac:{plant}"
elif sys.platform == "win32":
    import winreg
    sub = r"Software\Microsoft\Windows\CurrentVersion\Run"

    def write(prog):
        with winreg.CreateKeyEx(winreg.HKEY_CURRENT_USER, sub, 0, winreg.KEY_SET_VALUE) as k:
            winreg.SetValueEx(k, "CustodiaWatcherTest", 0, winreg.REG_SZ, prog)
    write(r"C:\Temp\first-program.exe")
    key = f"reg:HKCU\\{sub}\\CustodiaWatcherTest"
    cleanup.append(lambda: subprocess.run(["reg", "delete", "HKCU\\" + sub, "/v",
                                           "CustodiaWatcherTest", "/f"], capture_output=True))
else:
    print("RESULT skipped: the watcher runs on Windows and macOS")
    sys.exit(0)

try:
    new, _, _ = autoruns.check()
    hit = [i for i in new if i.key == key]
    check("a new start-up item is reported", len(hit) == 1, hit[0].describe() if hit else "")
    check("  and can be turned off (it's in the user's own area)", bool(hit) and hit[0].can_turn_off)
    autoruns.keep(hit)
    new, _, _ = autoruns.check()
    check("a kept item isn't reported again", not [i for i in new if i.key == key])
    write("/tmp/other-program" if sys.platform == "darwin" else r"C:\Temp\other-program.exe")
    new, _, _ = autoruns.check()
    hit = [i for i in new if i.key == key]
    check("a changed command is reported", len(hit) == 1 and "other-program" in hit[0].runs)
    done = autoruns.turn_off(hit[0])
    left = [i for i in autoruns.snapshot() if i.key == key]
    check("turning it off works", not left, done)

    if sys.platform == "win32":
        name = "CustodiaWatcherTestTask"
        r = subprocess.run(["schtasks", "/create", "/tn", name, "/tr", "notepad.exe",
                            "/sc", "daily", "/st", "23:59", "/f"], capture_output=True, text=True)
        cleanup.append(lambda: subprocess.run(["schtasks", "/delete", "/tn", name, "/f"],
                                              capture_output=True))
        new, _, _ = autoruns.check()
        hit = [i for i in new if i.key == f"task:\\{name}"]
        check("a new scheduled task is reported", len(hit) == 1 and "notepad" in hit[0].runs.lower(),
              r.stdout.strip() + (hit[0].describe() if hit else ""))
        if hit:
            check("  and can be disabled", "disabled" in autoruns.turn_off(hit[0]))
        folder = Path(os.environ["APPDATA"]) / "Microsoft/Windows/Start Menu/Programs/Startup"
        f = folder / "custodia-watcher-test.cmd"
        f.write_text("@echo off\n")
        cleanup.append(lambda: f.unlink(missing_ok=True))
        new, _, _ = autoruns.check()
        check("a new file in the Startup folder is reported",
              any(i.key == f"folder:{f}" for i in new))

    # Custodia's own start-at-login entry is never reported
    startup.set_enabled(True)
    cleanup.append(lambda: startup.set_enabled(False))
    new, _, _ = autoruns.check()
    check("Custodia's own start-at-login entry isn't reported",
          not [i for i in new if "custodia" in (i.name + i.runs).lower()
               and "test" not in i.name.lower()], str([i.name for i in new]))
finally:
    for c in reversed(cleanup):
        try:
            c()
        except Exception:
            pass

failed = [n for n, ok in results if not ok]
print("RESULT", "ok" if not failed else "FAIL " + ", ".join(failed))
sys.exit(1 if failed else 0)
