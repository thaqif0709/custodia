"""Custodia the ostrich: a security-camera-headed ostrich that patrols the bottom of the screen.

It lives in its own borderless, always-on-top window whose background colour is made
transparent on Windows, so only the ostrich shows. Everything is drawn with Tk canvas
shapes (no image files), at about 20 frames per second.

Moods:
  wander  - strolls to a random spot, stops, pans its camera around, sometimes looks at you
  patrol  - a scan is running: walks slowly, red light blinking, scanning beam on the ground
  stare   - CPU is very busy: stops and stares at you with its red light on
  run     - an alert fired: sprints across the screen with a speech bubble
Click it to show/hide the widget; hover it for a quick stats bubble; right-click for the menu.
"""
import math
import random
import sys
import time
import tkinter as tk

KEY = "#ff00fe"          # transparent colour (never used in the drawing itself)
OUT = "#16181d"
FEATHER = "#2b2b30"
FEATHER_HI = "#45454d"
PLUME = "#f2efe8"
SKIN = "#dba591"
SKIN_DARK = "#b47f6c"
CAM = "#e9ebee"
CAM_SHADE = "#b4bac4"
CAM_DARK = "#1b1f27"
GLASS = "#6fa8ff"
LED_RED = "#ff3b30"
LED_GREEN = "#34c759"
BEAM = "#59d2ff"
BUBBLE = "#1d2027"
BUBBLE_EDGE = "#3a3f4b"
TEXT = "#e6e8eb"

FONT = "Segoe UI" if sys.platform == "win32" else "DejaVu Sans"
FPS_MS = 50
CAM_SCALE = 1.3   # camera head size relative to the body


def work_area(root):
    """(left, top, right, bottom) of the primary screen minus the taskbar."""
    if sys.platform == "win32":
        try:
            import ctypes
            from ctypes import wintypes
            r = wintypes.RECT()
            if ctypes.windll.user32.SystemParametersInfoW(0x30, 0, ctypes.byref(r), 0):
                return r.left, r.top, r.right, r.bottom
        except Exception:
            pass
    return 0, 0, root.winfo_screenwidth(), root.winfo_screenheight() - 40


def fullscreen_app_running() -> bool:
    """True while a game, video or presentation is full screen (then we hide)."""
    if sys.platform != "win32":
        return False
    try:
        import ctypes
        state = ctypes.c_int(0)
        ctypes.windll.shell32.SHQueryUserNotificationState(ctypes.byref(state))
        return state.value in (2, 3, 4)  # busy (fullscreen), D3D fullscreen, presentation
    except Exception:
        return False


def _circle(cx, cy, r, n=14):
    return [(cx + r * math.cos(2 * math.pi * i / n), cy + r * math.sin(2 * math.pi * i / n))
            for i in range(n)]


def _ellipse(cx, cy, rx, ry, tilt=0.0, n=22):
    ct, st = math.cos(tilt), math.sin(tilt)
    pts = []
    for i in range(n):
        a = 2 * math.pi * i / n
        x, y = rx * math.cos(a), ry * math.sin(a)
        pts.append((cx + x * ct - y * st, cy + x * st + y * ct))
    return pts


def _rect(x0, y0, x1, y1):
    return [(x0, y0), (x1, y0), (x1, y1), (x0, y1)]


def _rotate(pts, deg, ox=0.0, oy=0.0):
    a = math.radians(deg)
    ca, sa = math.cos(a), math.sin(a)
    return [(ox + x * ca - y * sa, oy + x * sa + y * ca) for x, y in pts]


def _leg_joint(hx, hy, fx, fy, l1, l2):
    """Two-bone IK. The joint bends backwards (lower x), like an ostrich's ankle."""
    dx, dy = fx - hx, fy - hy
    d = max(1e-3, min(math.hypot(dx, dy), l1 + l2 - 0.01))
    a = (l1 * l1 - l2 * l2 + d * d) / (2 * d)
    h = math.sqrt(max(l1 * l1 - a * a, 0.0))
    px, py = hx + a * dx / d, hy + a * dy / d
    ox, oy = -dy / d * h, dx / d * h
    j1, j2 = (px + ox, py + oy), (px - ox, py - oy)
    return j1 if j1[0] < j2[0] else j2


class Mascot:
    def __init__(self, app, scale: float = 1.0, topmost: bool = True, x=None, direction=None):
        self.app = app
        self.k = app.s * scale
        k = self.k
        self.W, self.H = int(190 * k), int(185 * k)
        self.win = tk.Toplevel(app.root)
        self.win.title("Custodia ostrich")
        self.win.overrideredirect(True)
        self.win.attributes("-topmost", bool(topmost))
        self.win.configure(bg=KEY)
        if sys.platform == "win32":
            self.win.attributes("-transparentcolor", KEY)
        self.c = tk.Canvas(self.win, width=self.W, height=self.H, bg=KEY,
                           highlightthickness=0, bd=0, cursor="hand2")
        self.c.pack()
        self.c.bind("<ButtonRelease-1>", lambda e: app.toggle_widget())
        self.c.bind("<Button-3>", app._show_menu)
        self.c.bind("<Enter>", lambda e: setattr(self, "hover", True))
        self.c.bind("<Leave>", lambda e: setattr(self, "hover", False))

        self.left, _top, self.right, self.bottom = work_area(app.root)
        lo, hi = self._limits()
        self.x = min(max(x, lo), hi) if x is not None else random.uniform(lo, hi)
        self.dir = direction or random.choice((-1, 1))
        self.phase = 0.0
        self.amp = 0.0          # 0 = standing, 1 = full stride
        self.mode = "stand"
        self.until = time.monotonic() + 1.5
        self.target = None
        self.speed = 0.0
        self.peek = False       # looking at the viewer while standing
        self.hover = False
        self.scanning = False
        self.cpu_high = False
        self.alarm_until = 0.0
        self.alarm_text = ""
        self.say_until = 0.0
        self.say_text = ""
        self.hidden = False
        self.alive = True
        self._last = time.monotonic()
        self._last_geom = None
        self._next_fs_check = 0.0
        self._place()
        self._frame()

    # ---------- public hooks ----------
    def alarm(self, text: str, seconds: float = 5.0):
        self.alarm_text = text
        self.alarm_until = time.monotonic() + seconds

    def say(self, text: str, seconds: float = 4.0):
        """Show a speech bubble without changing what the ostrich is doing."""
        self.say_text = text
        self.say_until = time.monotonic() + seconds

    def close(self):
        self.alive = False
        try:
            self.win.destroy()
        except tk.TclError:
            pass

    # ---------- behaviour ----------
    def _limits(self):
        half = self.W / 2
        return self.left + half, self.right - half

    def _pick_target(self, min_dist):
        lo, hi = self._limits()
        for _ in range(10):
            t = random.uniform(lo, hi)
            if abs(t - self.x) >= min_dist:
                return t
        return lo if self.x - lo > hi - self.x else hi

    def _think(self, now):
        k = self.k
        if self.alarm_until > now:
            if self.mode != "run":
                self.mode = "run"
                lo, hi = self._limits()
                self.target = lo if self.x - lo > hi - self.x else hi
            if self.target is None:
                lo, hi = self._limits()
                self.target = lo if abs(self.x - hi) < 5 else hi
            self.speed = 170
            return
        if self.cpu_high:
            self.mode, self.target, self.speed = "stare", None, 0.0
            return
        if self.scanning:
            if self.mode != "patrol" or self.target is None:
                self.mode = "patrol"
                self.target = self._pick_target(80 * k)
            self.speed = 26
            return
        if self.mode in ("run", "stare", "patrol"):
            self.mode, self.target, self.speed = "stand", None, 0.0
            self.until = now + 1.5
            self.peek = False
        if self.mode == "walk" and self.target is None:
            self.mode = "stand"
            self.until = now + random.uniform(2.5, 7.0)
            self.peek = random.random() < 0.35
        if self.mode == "stand" and now >= self.until:
            self.mode = "walk"
            self.target = self._pick_target(120 * k)
            self.speed = 42

    def _frame(self):
        if not self.alive:
            return
        now = time.monotonic()
        dt = min(now - self._last, 0.1)
        self._last = now

        if now >= self._next_fs_check:
            self._next_fs_check = now + 2.0
            busy = fullscreen_app_running()
            if busy and not self.hidden:
                self.win.withdraw()
                self.hidden = True
            elif not busy and self.hidden:
                self.win.deiconify()
                self.hidden = False

        self._think(now)
        moving = False
        if self.target is not None and self.speed > 0:
            step = self.speed * self.k * dt
            dx = self.target - self.x
            if abs(dx) <= step:
                self.x = self.target
                self.target = None
            else:
                self.dir = 1 if dx > 0 else -1
                self.x += step * self.dir
                moving = True
            stride = (52 if self.mode == "run" else 38) * self.k
            self.phase += 2 * math.pi * step / stride
        goal = 1.0 if moving else 0.0
        self.amp += (goal - self.amp) * min(1.0, dt * 8)
        if not self.hidden:
            self._place()
            self._draw(now)
        self.win.after(FPS_MS, self._frame)

    def _place(self):
        geom = f"{self.W}x{self.H}+{int(self.x - self.W / 2)}+{int(self.bottom - self.H)}"
        if geom != self._last_geom:
            self.win.geometry(geom)
            self._last_geom = geom

    # ---------- drawing ----------
    def _draw(self, now):
        c = self.c
        k = self.k
        c.delete("all")
        cx, ground = self.W / 2, self.H - 2 * k
        d = self.dir

        def T(pts):
            out = []
            for x, y in pts:
                out += [cx + d * x * k, ground - y * k]
            return out

        def poly(pts, fill, outline=OUT, width=1.0, **kw):
            c.create_polygon(T(pts), fill=fill, outline=outline, width=max(1, width * k), **kw)

        def line(pts, fill, width, **kw):
            c.create_line(T(pts), fill=fill, width=max(1, width * k), capstyle="round",
                          joinstyle="round", **kw)

        running = self.mode == "run"
        amp = self.amp
        ph = self.phase
        bob = (2.2 if running else 1.3) * abs(math.sin(ph)) * amp
        lean = 7 * amp if running else 0.0

        # LED state
        if self.mode in ("stare", "run"):
            led = LED_RED
        elif self.scanning:
            led = LED_RED if int(now * 3) % 2 == 0 else CAM_SHADE
        else:
            led = LED_GREEN if (now % 2.0) < 0.25 else "#1f5f33"

        def leg(offset, color):
            stride = 19 if running else 13
            lift = 9 if running else 6
            p = ph + offset
            fx = -2 + amp * stride * math.sin(p)
            fy = amp * lift * max(0.0, math.cos(p))
            hx, hy = -3 + lean * 0.3, 50 + bob
            jx, jy = _leg_joint(hx, hy, fx, fy, 28, 27)
            line([(hx, hy), (jx, jy)], color, 4.5)
            line([(jx, jy), (fx, fy)], color, 3.0)
            line([(fx, fy), (fx + 7, fy + 0.5)], color, 2.6)
            line([(fx + 1, fy), (fx + 5, fy + 2.5)], color, 2.0)

        # far leg, neck, body, near leg, camera head
        leg(math.pi, SKIN_DARK)

        head_bob = 1.4 * math.sin(2 * ph) * amp
        ax, ay = 21 + lean * 1.6, 101 + bob + head_bob - lean * 0.9
        neck = [(11 + lean * 0.4, 64 + bob), (18 + lean * 0.8, 77 + bob),
                (17 + lean * 1.3, 90 + bob - lean * 0.4), (ax, ay)]
        line(neck, OUT, 7.4, smooth=True)
        line(neck, SKIN, 5.2, smooth=True)

        tilt = math.radians(-6 * amp if not running else -12)
        poly(_ellipse(-7, 61 + bob, 27, 15.5, tilt), FEATHER)
        poly(_ellipse(-9, 63 + bob, 15, 8, tilt), FEATHER_HI, outline="")
        for px, py, r in ((-33, 67, 5.5), (-36, 61, 4.5), (-31, 56, 3.8),
                          (-21, 58, 3.2), (-24, 62, 3.0)):
            poly(_circle(px, py + bob, r, 10), PLUME, outline="#c9c4b8")

        leg(0.0, SKIN)

        # scanning beam from the lens to the ground ahead
        if self.scanning and self.mode == "patrol":
            sweep = 50 + 18 * math.sin(now * 2.2)
            lens = (ax + 19 * CAM_SCALE, ay + 4 * CAM_SCALE)
            try:
                poly([lens, (sweep - 13, 0), (sweep + 13, 0)], BEAM, outline="", stipple="gray25")
            except tk.TclError:
                poly([lens, (sweep - 13, 0), (sweep + 13, 0)], BEAM, outline="")

        # camera head
        looking_at_you = self.mode == "stare" or (self.mode == "stand" and self.peek
                                                   and (now % 6.0) < 3.0)
        if looking_at_you:
            self._draw_camera_front(poly, ax, ay, led)
        else:
            if self.mode == "stand":
                pan = 14 * math.sin(now * 0.9) - 4
            elif running:
                pan = -10
            else:
                pan = -6 + 3 * math.sin(now * 1.3)
            self._draw_camera_side(poly, ax, ay, pan, led)

        # speech bubble
        text = None
        if self.alarm_until > now and self.alarm_text:
            text = self.alarm_text
        elif self.say_until > now and self.say_text:
            text = self.say_text
        elif self.hover:
            text = self.app.mascot_stats()
        elif self.mode == "stare":
            text = "CPU is working hard…"
        if text:
            self._bubble(text, cx + d * (ax + 4) * k, ground - (ay + 22) * k)

    @staticmethod
    def _draw_camera_side(poly, ax, ay, pan, led):
        def place(pts):
            pts = [(x * CAM_SCALE, y * CAM_SCALE) for x, y in pts]
            return [(ax + x, ay + y) for x, y in _rotate(pts, pan)]
        poly(place(_rect(-2.5, -4, 2.5, 1)), CAM_DARK)                   # mount bracket
        poly(place(_rect(-11, 0, 14, 11)), CAM)                          # housing
        poly(place(_rect(-11, 0, 14, 3)), CAM_SHADE, outline="")         # underside shade
        poly(place(_rect(-13, 11, 17, 13.5)), CAM_SHADE)                 # sun shield
        poly(place(_rect(14, 1.5, 18.5, 9.5)), CAM_SHADE)                # lens hood
        poly(place(_circle(19, 5.5, 3.4, 12)), CAM_DARK)                 # lens
        poly(place(_circle(19.8, 6.6, 1.1, 8)), GLASS, outline="")       # glint
        poly(place(_circle(-7, 6, 1.5, 8)), led, outline="")             # status light

    @staticmethod
    def _draw_camera_front(poly, ax, ay, led):
        def place(pts):
            return [(ax + x * CAM_SCALE, ay + y * CAM_SCALE) for x, y in pts]
        poly(place(_rect(-2.5, -4, 2.5, 1)), CAM_DARK)
        poly(place(_rect(-10, 0, 10, 14)), CAM)
        poly(place(_rect(-12, 14, 12, 16.5)), CAM_SHADE)
        poly(place(_circle(0, 7, 5.6, 16)), CAM_SHADE)
        poly(place(_circle(0, 7, 4.2, 16)), CAM_DARK)
        poly(place(_circle(0, 7, 2.2, 12)), "#2d3646", outline="")
        poly(place(_circle(1.4, 8.4, 1.1, 8)), GLASS, outline="")
        poly(place(_circle(7.2, 11.5, 1.4, 8)), led, outline="")

    def _bubble(self, text, hx, hy):
        c, k = self.c, self.k
        tid = c.create_text(0, 0, text=text, fill=TEXT, font=(FONT, 8, "bold"),
                            width=self.W - 16 * k, justify="center", anchor="s")
        x0, y0, x1, y1 = c.bbox(tid)
        w, h = x1 - x0, y1 - y0
        pad = 5 * k
        bx = min(max(hx, w / 2 + pad + 2), self.W - w / 2 - pad - 2)
        by = max(hy, h + pad * 2 + 2)
        c.coords(tid, bx, by - pad)
        r = c.create_rectangle(bx - w / 2 - pad, by - h - pad * 2, bx + w / 2 + pad, by,
                               fill=BUBBLE, outline=BUBBLE_EDGE)
        tail_x = min(max(hx, bx - w / 2), bx + w / 2)
        t = c.create_polygon(tail_x - 4 * k, by - 1, tail_x + 4 * k, by - 1, hx, by + 6 * k,
                             fill=BUBBLE, outline=BUBBLE_EDGE)
        c.tag_raise(r)
        c.tag_raise(tid)
        c.tag_lower(t, r)
