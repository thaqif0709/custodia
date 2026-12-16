"""Mac CI check: Custodia showing a window by itself (like the spider's silk thread) must
not take the keyboard from the app in front. --no-guard shows Tk's own behaviour."""
import subprocess
import sys
import time
import tkinter as tk

sys.path.insert(0, ".")
from custodia import macos  # noqa: E402
import AppKit  # noqa: E402

guard = "--no-guard" not in sys.argv


def front():
    asn = subprocess.run(["lsappinfo", "front"], capture_output=True, text=True).stdout.strip()
    info = subprocess.run(["lsappinfo", "info", "-only", "bundleid", asn],
                          capture_output=True, text=True).stdout
    return info.split("=")[-1].strip().strip('"')


def pump(sec):
    end = time.time() + sec
    while time.time() < end:
        root.update()
        time.sleep(0.05)


root = tk.Tk()
root.overrideredirect(True)
root.geometry("120x80+40+40")
if guard:
    macos.setup_tk(root)
pump(1)
subprocess.run(["open", "-a", "Preview", "backdrop.png"])
pump(4)
other = front()
print("in front before:", other)
stolen = 0
for i in range(5):
    t = tk.Toplevel(root)
    t.overrideredirect(True)
    t.geometry(f"4x300+{300 + i * 20}+100")
    t.configure(bg="white")
    t.withdraw()
    pump(0.3)
    t.deiconify()             # what the silk thread does each time the spider drops
    pump(1.0)
    now = front()
    print(f"after showing window {i}: {now}")
    stolen += now != other
    t.destroy()
    pump(0.3)
print("focus taken", stolen, "of 5 times")
ok = True
if guard:
    ok = stolen == 0 and other != "" and "Preview" in other
    with macos.allow_activation():    # a dialog may still come to the front
        pump(1.5)
    came = front()
    print("with allow_activation:", came)
    ok = ok and came != other
root.destroy()
subprocess.run(["osascript", "-e", 'quit app "Preview"'])
print("RESULT", "ok" if ok else "FAIL")
sys.exit(0 if ok else 1)
