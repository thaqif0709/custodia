"""Which way of showing a borderless Tk window works on this Mac? (CI experiment)"""
import subprocess
import sys
import time
import tkinter as tk

v = sys.argv[1]
if v == "second-root":                  # the widget's case: a Tk root made after another one
    t = tk.Tk(); t.update(); t.destroy()
root = tk.Tk()
if v == "show-first":                   # map it normally, then go borderless
    root.geometry("300x200+100+300"); root.update()
    root.overrideredirect(True); root.withdraw(); root.deiconify()
elif v == "after-start":                # go borderless once the event loop runs
    root.geometry("300x200+100+300")
    root.after(150, lambda: (root.overrideredirect(True), root.lift()))
else:
    root.overrideredirect(True)
root.attributes("-topmost", True)
root.geometry("300x200+100+300")
cv = tk.Canvas(root, width=300, height=200, bg="#ff2200", highlightthickness=0)
cv.pack()
cv.create_text(150, 100, text=v, font=("Helvetica", 24), fill="white")
root.after(1500, lambda: subprocess.run(["screencapture", "-x", f"shots/win-{v}.png"]))
root.after(1800, root.destroy)
root.mainloop()
print(v, "ok")
