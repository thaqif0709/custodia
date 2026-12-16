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
cfg.update(character="spider", splash=False, mascot=True, mascot_topmost=True)
app = widget.CustodiaWidget(cfg)
m = app.mascot


def hang():
    m.silk_on, m.silk_x, m.silk_top = True, m.x, float(m.top)


def other_app():
    subprocess.run(["open", "-a", "Preview", "backdrop.png"])


def report():
    import Quartz
    wins = Quartz.CGWindowListCopyWindowInfo(Quartz.kCGWindowListOptionOnScreenOnly,
                                             Quartz.kCGNullWindowID)
    order = [(w.get("kCGWindowOwnerName"), w.get("kCGWindowName"), w.get("kCGWindowLayer"),
              dict(w["kCGWindowBounds"])) for w in wins]
    for o in order[:12]:
        print(o)
    subprocess.run(["screencapture", "-x", "shots/mac-7-silk.png"])
    silk = [o for o in order if o[1] == "Custodia spider silk"]
    spider = [o for o in order if o[1] and o[1].startswith("Custodia spider") and o not in silk]
    ok = bool(silk) and silk[0][2] == 3 and spider and spider[0][2] == 3
    preview = next((i for i, o in enumerate(order) if o[0] == "Preview"), 999)
    ok = ok and order.index(silk[0]) < preview
    print("RESULT", "ok" if ok else "FAIL", json.dumps({"silk": silk, "spider": spider}))
    app.quit()
    sys.exit(0 if ok else 1)


app.root.after(4000, hang)
app.root.after(6000, other_app)
app.root.after(9000, report)
app.run()
