"""CI check for custodia.winlist on the real system (Mac or Windows): a window of another
process must be found where it is, followed when it moves, and reported gone when it closes.

    python tools/winlist_test.py            # runs the check
    python tools/winlist_test.py --helper F # the other process: a window that obeys file F
"""
import os
import subprocess
import sys
import tempfile
import time

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

if len(sys.argv) > 2 and sys.argv[1] == "--helper":
    import tkinter as tk
    cmd_file = sys.argv[2]
    r = tk.Tk()
    r.title("winlist test window")
    r.geometry("600x300+200+120")
    tk.Label(r, text="winlist test window").pack(expand=True)
    seen = [""]

    def poll():
        try:
            c = open(cmd_file).read().strip()
        except OSError:
            c = ""
        if c != seen[0]:
            seen[0] = c
            if c == "move":
                r.geometry("600x300+400+180")
            elif c == "quit":
                r.destroy()
                return
        r.after(100, poll)

    r.after(100, poll)
    r.mainloop()
    sys.exit(0)

from custodia import winlist  # noqa: E402

if sys.platform not in ("win32", "darwin"):
    print("RESULT skipped: window positions are only read on Windows and macOS")
    sys.exit(0)

if sys.platform == "win32":
    import ctypes
    try:
        ctypes.windll.shcore.SetProcessDpiAwareness(2)     # as Custodia does
    except Exception:
        pass

before = {w for w, _ in winlist.windows()}
fd, cmd = tempfile.mkstemp()
os.close(fd)
helper = subprocess.Popen([sys.executable, os.path.abspath(__file__), "--helper", cmd])
fails = []


def find():
    """The helper's window: the one that wasn't there before it started."""
    new = [(w, r) for w, r in winlist.windows() if w not in before]
    return new[0] if new else (None, None)


time.sleep(4)
wid, rect = find()
print("windows:", winlist.windows()[:8])
print("helper window:", wid, rect)
if wid is None:
    fails.append("helper window not found")
else:
    one = winlist.window(wid)
    print("window():", one)
    if one is None or one[0] != rect:
        fails.append("window() disagrees with windows()")
    open(cmd, "w").write("move")
    time.sleep(1.5)
    moved = winlist.window(wid)
    print("after move:", moved)
    if moved is None:
        fails.append("lost the window after it moved")
    else:
        dx, dy = moved[0][0] - rect[0], moved[0][1] - rect[1]
        scale = dx / 200.0
        print(f"moved by {dx:.0f},{dy:.0f} (scale {scale:.2f})")
        if not (dx > 100 and abs(dy - 60 * scale) < 6):
            fails.append(f"move not seen right: {dx},{dy}")
    open(cmd, "w").write("quit")
    time.sleep(1.5)
    gone = winlist.window(wid)
    print("after close:", gone)
    if gone is not None:
        fails.append("closed window still reported")
helper.kill()
os.remove(cmd)
print("RESULT", "ok" if not fails else "FAIL " + "; ".join(fails))
sys.exit(1 if fails else 0)
