"""Mac CI check: the spider's silk thread must float above other apps like the spider.
Runs Custodia from source with the spider, hangs a thread from it, brings another app
forward, then prints the window levels and takes a screenshot (shots/mac-7-silk.png)."""
import json
import subprocess
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
from custodia import config, widget  # noqa: E402

cfg = config.load()
TOP = "--not-on-top" not in sys.argv
cfg.update(character="spider", splash=False, mascot=True, mascot_topmost=TOP)
app = widget.CustodiaWidget(cfg)
m = app.mascot


def hang():
    m.silk_on, m.silk_x, m.silk_top = True, m.x, float(m.top)


def other_app():
    subprocess.run(["open", "-a", "Preview", "backdrop.png"])
    if not TOP:     # like clicking the spider: it comes in front of Preview again
        app.root.after(1200, lambda: m.win.lift())


def report():
    import Quartz
    wins = Quartz.CGWindowListCopyWindowInfo(Quartz.kCGWindowListOptionOnScreenOnly,
                                             Quartz.kCGNullWindowID)
    order = [(w.get("kCGWindowOwnerName"), w.get("kCGWindowName"), w.get("kCGWindowLayer"),
              dict(w["kCGWindowBounds"])) for w in wins]
    for o in order[:12]:
        print(o)
    subprocess.run(["screencapture", "-x", f"shots/mac-7-silk-{'top' if TOP else 'normal'}.png"])
    silk = [o for o in order if o[1] == "Custodia spider silk"]
    spider = [o for o in order if o[1] and o[1].startswith("Custodia spider") and o not in silk]
    level = 3 if TOP else 0
    ok = bool(silk) and bool(spider) and silk[0][2] == level and spider[0][2] == level
    if ok:
        # the thread sits right behind the spider: nothing of another app between them
        i, j = order.index(spider[0]), order.index(silk[0])
        between = [o for o in order[i + 1:j] if o[0] != "Custodia"]
        ok = i < j and not between
    if ok and TOP:
        preview = next((i for i, o in enumerate(order) if o[0] == "Preview"), 999)
        ok = order.index(silk[0]) < preview
    print("RESULT", "ok" if ok else "FAIL", json.dumps({"silk": silk, "spider": spider}))
    app.quit()
    sys.exit(0 if ok else 1)


app.root.after(4000, hang)
app.root.after(6000, other_app)
app.root.after(9000, report)
app.run()
