"""Run the splash with parts switched off and screenshot it mid-way (CI experiment)."""
import subprocess
import sys
import threading
import time
import tkinter as tk

from custodia import glassui, macos, splash

v = sys.argv[1]
if "noclear" in v:            # skip the see-through window
    glassui.round_corners = lambda *a, **k: None
if "noalpha" in v:            # skip the fade
    orig = tk.Tk.attributes
    tk.Tk.attributes = lambda self, *a: None if a and a[0] == "-alpha" else orig(self, *a)
n = [0]
render = splash.Painter.render


def counted(self, *a, **k):
    n[0] += 1
    if n[0] == 45:
        threading.Thread(target=lambda: subprocess.run(
            ["screencapture", "-x", f"shots/splash-{v}.png"]), daemon=True).start()
    return render(self, *a, **k)


splash.Painter.render = counted
splash.run({}, {"wait": lambda: time.sleep(1.0)})
print(v, "frames", n[0])
