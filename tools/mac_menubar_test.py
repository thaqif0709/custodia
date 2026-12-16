"""Mac CI check: after a Tk interpreter with a Tk menu bar is destroyed (like the splash),
Custodia's root must own a plain Cocoa menu bar that Tk never replaces, and menu-tracking
notifications for Tk menus must not crash."""
import sys
import tkinter as tk

sys.path.insert(0, ".")
from custodia import macos  # noqa: E402
import AppKit  # noqa: E402
import objc  # noqa: E402

# 1. a first interpreter that installs a Tk menu bar, then goes away
first = tk.Tk()
bar = tk.Menu(first)
sub = tk.Menu(bar, tearoff=0)
sub.add_command(label="Item")
bar.add_cascade(label="File", menu=sub)
first.config(menu=bar)
first.update()
first.focus_force()
first.update()
first.destroy()
del first, bar, sub
import gc  # noqa: E402
gc.collect()

# 2. the app's root
root = tk.Tk()
macos.setup_tk(root)
root.update()
tk_menu = objc.lookUpClass("TKMenu")
lib = macos._libtk()
print("libtk found:", lib is not None)

# 3. a window that asks Tk for a menu bar must not get one
top = tk.Toplevel(root)
m = tk.Menu(top)
m.add_command(label="Nope")
top.config(menu=m)
top.update()
top.focus_force()
for _ in range(20):
    root.update()
main = AppKit.NSApp().mainMenu()
print("main menu class:", main.className() if main is not None else None)
ok = lib is not None and main is not None and not main.isKindOfClass_(tk_menu)

# 4. tracking notifications for a Tk menu object
nc = AppKit.NSNotificationCenter.defaultCenter()
note_obj = objc.lookUpClass("TKMenu").alloc().initWithTitle_("probe")
nc.postNotificationName_object_(AppKit.NSMenuDidBeginTrackingNotification, note_obj)
nc.postNotificationName_object_(AppKit.NSMenuDidEndTrackingNotification, note_obj)
for _ in range(10):
    root.update()
print("tracking notifications survived")
root.destroy()
print("RESULT", "ok" if ok else "FAIL")
sys.exit(0 if ok else 1)
