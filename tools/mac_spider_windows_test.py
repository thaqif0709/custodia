"""Mac CI check: the spider on a real window of another app. Runs Custodia from source with
the spider and a window from another process (tools/winlist_test.py --helper), then: webs up
to the window's underside, jumps onto its top, rides along when it moves, falls when it
closes. Saves shots/mac-8..11-*.png and shots/mac-spider-windows.gif."""
import os
import subprocess
import sys
import tempfile
import time
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))
from custodia import config, widget, winlist  # noqa: E402

cfg = config.load()
cfg.update(character="spider", splash=False, mascot=True, mascot_topmost=True, spider_windows=True)
app = widget.CustodiaWidget(cfg)
m = app.mascot
os.makedirs("shots", exist_ok=True)
fd, cmd = tempfile.mkstemp()
os.close(fd)
before = {w for w, _ in winlist.windows()}
helper = subprocess.Popen([sys.executable, str(ROOT / "tools/winlist_test.py"), "--helper", cmd])
results = []
frames = []
state = {"step": "wait-window", "t": time.monotonic(), "wid": None}


def check(name, ok, detail=""):
    results.append((name, ok))
    print(("PASS" if ok else "FAIL"), name, detail, flush=True)


def shot(name):
    subprocess.run(["screencapture", "-x", f"shots/{name}.png"])


def frame():
    p = f"/tmp/spider-frame-{len(frames):03d}.png"
    subprocess.run(["screencapture", "-x", "-t", "png", p])
    frames.append(p)


def freeze():
    m.mode, m.todo, m.speed = "stand", 0.0, 0.0
    m.until = time.monotonic() + 1000


def target():
    for w, r in winlist.windows():
        if w == state["wid"]:
            return r
    return None


def finish():
    try:
        open(cmd, "w").write("quit")
    except OSError:
        pass
    helper.kill()
    if frames:
        from PIL import Image
        imgs = []
        for p in frames:
            im = Image.open(p).convert("RGB")
            im.thumbnail((960, 960))
            imgs.append(im)
        imgs[0].save("shots/mac-spider-windows.gif", save_all=True, append_images=imgs[1:],
                     duration=350, loop=0)
    bad = [n for n, ok in results if not ok]
    print("RESULT", "ok" if not bad else "FAIL " + ", ".join(bad), flush=True)
    app.quit()
    os._exit(1 if bad else 0)


def tick():
    now = time.monotonic()
    step, el = state["step"], now - state["t"]

    def go(nxt):
        state["step"], state["t"] = nxt, now

    if step == "wait-window":
        new = [w for w, _ in winlist.windows() if w not in before]
        if new:
            state["wid"] = new[0]
            print("target window", new[0], target(), "work area", m.left, m.top, m.right, m.bottom)
            m.track = None
            freeze()
            x0, y0, x1, y1 = target()
            m.s = m._s_at(None, (x0 + x1) / 2, "floor")
            m.snap_x = m.snap_y = 0.0
            m._wins_t = -10
            go("climb")
        elif el > 15:
            check("other app's window found", False)
            finish()
            return
    elif step == "climb" and el > 1.5:
        p = m._ceiling_above(m.x, m.oy)
        check("finds the window above it", p is not None and p.wid == state["wid"])
        if p is None:
            finish()
            return
        m._climb_start(now, p)
        go("climbing")
    elif step == "climbing":
        if int(el * 3) != int((el - 0.1) * 3):
            frame()
        if m.mode == "stand" and m.track is not None:
            freeze()
            r = target()
            check("webbed up and hangs under the window", m.track.wid == state["wid"]
                  and abs(m.oy - r[3]) < 3, f"oy={m.oy:.0f} window bottom={r[3]:.0f}")
            frame()
            shot("mac-8-webbed-up")
            m.track = None                      # back to the floor, off to one side
            m.silk_on = False
            m.mode = "stand"
            m.s = m._s_at(None, m.right - 300, "floor")
            m.snap_x = m.snap_y = 0.0
            go("jump")
        elif el > 30:
            check("webbed up and hangs under the window", False, f"mode={m.mode}")
            finish()
            return
    elif step == "jump" and el > 1.5:
        ok = False
        for _ in range(60):
            if (m._jet_plan_window() and m._jet_track.wid == state["wid"]
                    and m._edge(m.jet_s, m._jet_track)[0] == 0):
                ok = True
                break
        check("plans a jump onto the window's top", ok)
        if not ok:
            finish()
            return
        m.mode, m.until = "crouch", now + 0.45
        go("jumping")
    elif step == "jumping":
        if int(el * 3) != int((el - 0.1) * 3):
            frame()
        if m.mode not in ("jet", "crouch") and m.track is not None:
            freeze()
            r = target()
            check("landed on top of the window", m.track.wid == state["wid"] and abs(m.oy - r[1]) < 3,
                  f"oy={m.oy:.0f} window top={r[1]:.0f}")
            frame()
            shot("mac-9-on-top")
            state["x"], state["r"] = m.x, r
            open(cmd, "w").write("move")
            go("moved")
        elif el > 10:
            check("landed on top of the window", False, f"mode={m.mode}")
            finish()
            return
    elif step == "moved" and el > 2.5:
        r0, r = state["r"], target()
        dx = r[0] - r0[0]
        frame()
        check("rode along when the window moved", r is not None and dx > 100
              and abs(m.x - state["x"] - dx) < 6 and abs(m.oy - r[1]) < 3,
              f"window moved {dx:.0f}, spider {m.x - state['x']:.0f}")
        shot("mac-10-rode-along")
        open(cmd, "w").write("quit")
        go("closed")
    elif step == "closed":
        if int(el * 3) != int((el - 0.1) * 3):
            frame()
        if m.mode == "land" and el > 0.3:
            check("fell when the window closed, and landed", m.track is None or m.track.wid != state["wid"],
                  f"oy={m.oy:.0f}")
            shot("mac-11-fell")
            go("done")
        elif el > 8:
            check("fell when the window closed, and landed", False, f"mode={m.mode}")
            go("done")
    elif step == "done" and el > 1.5:
        frame()
        finish()
        return
    app.root.after(100, tick)


app.root.after(3000, tick)
app.root.after(120000, finish)
app.run()
