"""Run the spider against stand-in windows whose positions this script controls, and check
each way of getting on and off them. Works anywhere Tk does (Linux under Xvfb in this repo's
checks; the Mac test uses real windows instead).

    python tools/spider_windows_sim.py [--shots DIR] [--wander SECONDS]
"""
import argparse
import math
import os
import random
import sys
import time
import tkinter as tk

sys.path.insert(0, ".")
from custodia import spider as spider_mod, winlist  # noqa: E402

ap = argparse.ArgumentParser()
ap.add_argument("--shots", default="")
ap.add_argument("--wander", type=float, default=40.0)
args = ap.parse_args()
random.seed(7)

FAKE = {}           # id -> [x0, y0, x1, y1]; dict order = front to back
VIEWS = {}


def fake_windows():
    return [(w, tuple(r)) for w, r in FAKE.items()]


def fake_window(wid):
    if wid not in FAKE:
        return None
    ids = list(FAKE)
    i = ids.index(wid)
    return tuple(FAKE[wid]), [tuple(FAKE[j]) for j in ids[:i]]


winlist.windows = fake_windows
# The checks below are laid out for a 1440x960 screen; CI machines can be smaller.
spider_mod.work_area = lambda root: (0, 0, 1440, 960)
winlist.window = fake_window
spider_mod.winlist = winlist

errors = []
root = tk.Tk()
root.withdraw()
root.report_callback_exception = lambda *a: errors.append(a)


class App:
    base_s = 1.0
    cfg = {"spider_windows": True}

    def __init__(self, root):
        self.root = root

    def _show_menu(self, e=None):
        pass

    def toggle_widget(self):
        pass

    def mascot_stats(self):
        return "RAM 40%"


def add(wid, rect):
    FAKE[wid] = list(rect)
    t = tk.Toplevel(root)
    t.overrideredirect(True)
    t.configure(bg="#5b6170")
    tk.Label(t, text=f"window {wid}", bg="#5b6170", fg="white").pack(pady=8)
    VIEWS[wid] = t
    place(wid)


def place(wid):
    x0, y0, x1, y1 = FAKE[wid]
    VIEWS[wid].geometry(f"{int(x1 - x0)}x{int(y1 - y0)}+{int(x0)}+{int(y0)}")


def close(wid):
    FAKE.pop(wid, None)
    VIEWS.pop(wid).destroy()


def pump(sec):
    end = time.time() + sec
    while time.time() < end:
        root.update()
        time.sleep(0.01)


def until(cond, sec, what):
    end = time.time() + sec
    while time.time() < end:
        root.update()
        if cond():
            return True
        time.sleep(0.01)
    print("  timed out waiting for:", what)
    return False


shot_n = [0]


def shot(name):
    if not args.shots:
        return
    os.makedirs(args.shots, exist_ok=True)
    shot_n[0] += 1
    os.system(f"import -window root {args.shots}/{shot_n[0]:02d}-{name}.png")


results = []


def check(name, ok, detail=""):
    results.append((name, ok))
    print(("PASS" if ok else "FAIL"), name, detail)


app = App(root)
sp = spider_mod.Spider(app, 1.0, True, x=500, direction=1)
k = sp.k
print("area", sp.left, sp.top, sp.right, sp.bottom)
B = sp.B

# --- 1. web up to the underside of a window above it ---
add(1, (300, 260, 1000, 640))
pump(1.2)
sp._wins_t = -10
pump(0.2)
sp.mode = "stand"
sp.until = time.monotonic() + 100
p = sp._ceiling_above(sp.x, sp.oy)
check("finds the window above", p is not None and p.wid == 1)
sp._climb_start(time.monotonic(), p)
until(lambda: sp.mode == "silk" and sp.silk_state == "up", 3, "climbing")
pump(1.0)
shot("climbing")
ok = until(lambda: sp.mode == "stand" and sp.track is not None, 25, "hanging under window 1")
check("webbed up and hangs under the window", ok and sp.track.wid == 1 and sp._edge()[0] == 2,
      f"oy={sp.oy:.0f} window bottom=640")
check("  upside down at the window's underside", abs(sp.oy - 640) < 3 and abs(abs(sp.rot) - 3.14159) < 0.3)
shot("under-window")

# --- 2. walks round the window: stops where another window covers the edge ---
add(2, (850, 150, 1250, 420))                      # in front: covers window 1's right part
FAKE_order = {2: FAKE.pop(2)}
FAKE_order.update(FAKE)
FAKE.clear()
FAKE.update(FAKE_order)
VIEWS[2].lift()
pump(0.5)
sp.s = sp._s_at(sp.track, 700, "floor")           # put it on top of window 1
sp.mode, sp.dir = "walk", 1
sp.todo, sp.speed = 2000 * k, 60
pump(0.3)
until(lambda: sp.todo <= 0, 20, "stopping at the covered part")
x_stop = sp.x
check("stops before the window in front", x_stop < 850 - 10, f"stopped at x={x_stop:.0f}")
shot("stopped-at-front-window")

# --- 3. jet onto the top of window 2 ---
sp.mode = "stand"
sp.until = time.monotonic() + 100
sp._wins_t = -10
pump(0.2)
got = False
for _ in range(40):
    if sp._jet_plan_window() and sp._jet_track.wid == 2 and sp._edge(sp.jet_s, sp._jet_track)[0] == 0:
        got = True
        break
check("plans a jump onto window 2's top", got)
sp.mode, sp.until = "crouch", time.monotonic() + 0.45
until(lambda: sp.mode == "jet", 3, "take-off")
pump(0.6)
shot("jumping")
ok = until(lambda: sp.mode not in ("jet", "crouch") and sp.track is not None, 8, "landing on window 2")
check("landed on top of window 2", ok and sp.track.wid == 2 and abs(sp.oy - 150) < 3,
      f"oy={sp.oy:.0f}")
pump(1.0)
shot("on-window-2")

# --- 4. rides along when the window moves ---
sp.mode, sp.until = "stand", time.monotonic() + 100
x_before = sp.x
for i in range(20):
    FAKE[2][0] += 10
    FAKE[2][2] += 10
    FAKE[2][1] += 4
    FAKE[2][3] += 4
    place(2)
    pump(0.05)
pump(0.4)
check("moved with the window", abs((sp.x - x_before) - 200) < 6 and abs(sp.oy - FAKE[2][1]) < 3,
      f"dx={sp.x - x_before:.0f} oy={sp.oy:.0f} top={FAKE[2][1]}")
shot("rode-along")

# --- 5. the window closes: falls, lands on whatever is under it ---
close(2)
until(lambda: sp.mode in ("fall", "catch"), 2, "falling")
check("falls when the window closes", sp.mode in ("fall", "catch"))
ok = until(lambda: sp.mode == "land", 6, "landing")
under = sp.track
check("lands on the floor or window 1 below", ok and (under is None or under.wid == 1),
      f"track={'floor' if under is None else under.wid} oy={sp.oy:.0f}")
pump(3.6)

# --- 6. lets itself down from the screen top onto a window ---
for w in list(FAKE):
    close(w)
add(3, (200, 560, 1100, 880))
sp._wins_t = -10
pump(0.3)
sp.track = None
sp.mode, sp.until = "stand", time.monotonic() + 100
sp.s = sp._s_at(None, 640, "ceiling")
sp.snap_x = sp.snap_y = 0.0
pump(0.6)
sp._silk_start(time.monotonic())
check("thread will land on window 3", sp.silk_land is not None and sp.silk_land.wid == 3)
until(lambda: sp.silk_state == "dangle", 15, "dangling")
sp.until = time.monotonic()
sp._spin_at = 1e18
sp.spin = 0.0
until(lambda: sp.silk_state != "dangle", 2, "going on")
sp.silk_state = "down"
shot("silk-down")
ok = until(lambda: sp.mode == "stand", 15, "standing on window 3")
check("let itself down onto window 3", ok and sp.track is not None and sp.track.wid == 3
      and abs(sp.oy - 560) < 3, f"oy={sp.oy:.0f}")
shot("on-window-3")

# --- 6b. walks over the corner and down the side ---
sp.mode, sp.dir = "walk", 1
sp.s = sp._s_at(sp.track, 1000, "floor")
sp.todo, sp.speed = 260 * k, 60
pump(0.2)
steps, frames = [], []
last_xy = [sp.x, sp.y]
t_end = time.time() + 12
while sp.todo > 0 and time.time() < t_end:
    root.update()
    steps.append(math.hypot(sp.x - last_xy[0], sp.y - last_xy[1]))
    if os.environ.get("CORNER_DEBUG") and steps[-1] > 0:
        print(f"  step {steps[-1]:.1f} s={sp.s:.0f} edge={sp._edge()[0]} rot={sp.rot:.2f}")
    last_xy[:] = sp.x, sp.y
    if args.shots and len(steps) % 6 == 0:
        frames.append(f"/tmp/corner-{len(frames):03d}.png")
        os.system(f"import -window root -crop 360x300+880+420 {frames[-1]}")
    time.sleep(0.01)
check("rounds the corner smoothly (no hop)", max(steps[1:]) < 6 * k,
      f"biggest step between frames {max(steps[1:]):.1f}px")
if frames:
    from PIL import Image
    ims = [Image.open(f).convert("RGB") for f in frames]
    ims[0].save(f"{args.shots}/corner.gif", save_all=True, append_images=ims[1:], duration=60, loop=0)
check("walked round the corner onto the side", sp._edge()[0] == 1 and abs(sp.ox - 1100) < 2
      and abs(sp.rot - 1.5708) < 0.2, f"edge={sp._edge()[0]} x={sp.ox:.0f} rot={sp.rot:.2f}")
shot("down-the-side")
sp.mode, sp.dir = "walk", -1
sp.todo, sp.speed = 600 * k, 90
until(lambda: sp.todo <= 0, 12, "walking back")
sp.mode, sp.until = "stand", time.monotonic() + 100

# --- 7. dropped by the user over a window: lands on it ---
sp._pick_up(time.monotonic())
sp._cursor = (650, 300)
pump(0.5)
sp.dragging = False
sp._press = None
sp._drop(time.monotonic())
ok = until(lambda: sp.mode == "land", 6, "landing after a drop")
check("a drop lands on the window under it", ok and sp.track is not None and sp.track.wid == 3,
      f"track={None if sp.track is None else sp.track.wid}")
pump(3.6)

# --- 8. wander with a few windows around, moving and closing them now and then ---
add(4, (120, 300, 620, 600))
add(5, (700, 420, 1300, 760))
FAKE_order = {4: FAKE.pop(4), 5: FAKE.pop(5)}
FAKE_order.update(FAKE)
FAKE.clear()
FAKE.update(FAKE_order)
seen = {"window": 0, "floor": 0, "modes": set(), "events": {}}
last = (None, None)
end = time.time() + args.wander
t_next = time.time() + 5
while time.time() < end:
    root.update()
    seen["modes"].add(sp.mode)
    ev = None
    if sp.mode == "silk" and sp.silk_state == "shoot":
        ev = "web up to a window"
    elif sp.mode == "silk" and sp.silk_state == "out":
        ev = "thread down from " + ("a window" if sp.silk_perch is not None else "the screen top")
    elif sp.mode == "jet":
        ev = "jet to " + ("a window" if sp._jet_track is not None else "a screen edge")
    elif sp.mode not in spider_mod.FREE_MODES and sp.track is not None:
        ev = ("walk on a window's " + ("top", "side", "underside", "side")[sp._edge()[0]])
    if ev and (ev, sp.mode) != last:
        seen["events"][ev] = seen["events"].get(ev, 0) + 1
    last = (ev, sp.mode)
    if sp.mode not in spider_mod.FREE_MODES:
        seen["window" if sp.track is not None else "floor"] += 1
    if time.time() > t_next and FAKE:
        t_next = time.time() + 5
        wid = random.choice(list(FAKE))
        FAKE[wid][0] += random.choice((-60, 60))
        FAKE[wid][2] = FAKE[wid][0] + random.choice((500, 600))
        place(wid)
    time.sleep(0.01)
print("wander modes:", sorted(seen["modes"]), "frames on windows:", seen["window"],
      "on screen edges:", seen["floor"])
for ev, n in sorted(seen["events"].items()):
    print(f"  {ev}: {n}")
check("no errors while wandering", not errors, f"{len(errors)} errors")
for e in errors[:3]:
    import traceback
    traceback.print_exception(*e)
sp.close()
root.destroy()
bad = [n for n, ok in results if not ok]
print("RESULT", "ok" if not bad else "FAIL " + ", ".join(bad))
sys.exit(1 if bad else 0)
