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
Grab it and drag to pick it up by the scruff: it dangles and kicks (swinging when you move
it fast), complains, and when let go falls back to the taskbar, lands in a puff of dust,
shakes itself off and glares at the cursor before getting back to work.
"""
import math
import random
import sys
import time
import tkinter as tk

from custodia import macos

KEY = macos.TRANSPARENT if macos.IS_MAC else "#ff00fe"  # see-through colour (never drawn with)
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
LED_AMBER = "#ffb020"
BEAM = "#59d2ff"
BUBBLE = "#1d2027"
BUBBLE_EDGE = "#3a3f4b"
TEXT = "#e6e8eb"
FEATHERS = ("#202024", "#28282d", "#303037")   # body feather rows, low to high
WING = ("#2b2b31", "#36363e")
RIM = "#5b5b68"            # light catching the feather tips
WING_RIM = "#6f6f7e"
PLUME_SHADE = "#dcd6c9"
PLUME_EDGE = "#a9a294"
SKIN_HI = "#f0c6b5"
SKIN_FAR = "#b8836f"
SKIN_FAR_EDGE = "#6e463a"
SCALE = "#bd8571"
CLAW = "#3b302d"
CAM_HI = "#ffffff"
CAM_MID = "#8d95a2"
LENS_IN = "#2d3646"
SHADOW = "#0e1014"
DUST = ("#a89c88", "#c8bfae")

FONT = ("Segoe UI" if sys.platform == "win32" else "Helvetica Neue" if sys.platform == "darwin"
        else "DejaVu Sans")
FPS_MS = 50
CAM_SCALE = 1.3   # camera head size relative to the body
DRAG_START = 5    # pixels the mouse must move with the button down before it's a drag
GRAVITY = 2600.0  # screen pixels / s^2 when dropped
DRAG_MODES = ("held", "fall", "land")
HELD_QUIPS = ("Hey!", "Put me down!", "I'm on duty!", "Unhand me!", "Whoa!",
              "Not the feathers!", "I can walk, you know.")
SHAKE_QUIPS = ("Stop shaking me!", "Dizzy\u2026")
FALL_QUIPS = ("Waaah!", "Whoaaa!", "Incoming!")
LAND_QUIPS = ("Hmph.", "Rude.", "I saw that.", "Back on patrol.", "Was that necessary?")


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
    if sys.platform == "darwin":
        area = macos.work_area()
        if area:
            return area
    return 0, 0, root.winfo_screenwidth(), root.winfo_screenheight() - 40


def _win_screen_areas():
    """Work areas of every monitor on Windows, the primary first."""
    import ctypes
    from ctypes import wintypes

    class MONITORINFO(ctypes.Structure):
        _fields_ = [("cbSize", wintypes.DWORD), ("rcMonitor", wintypes.RECT),
                    ("rcWork", wintypes.RECT), ("dwFlags", wintypes.DWORD)]

    proc_t = ctypes.WINFUNCTYPE(ctypes.c_int, wintypes.HMONITOR, wintypes.HDC,
                                ctypes.POINTER(wintypes.RECT), wintypes.LPARAM)
    user32 = ctypes.windll.user32
    out = []

    def found(hmon, _hdc, _rect, _data):
        info = MONITORINFO()
        info.cbSize = ctypes.sizeof(MONITORINFO)
        if user32.GetMonitorInfoW(hmon, ctypes.byref(info)):
            r = info.rcWork
            item = (r.left, r.top, r.right, r.bottom)
            if info.dwFlags & 1:            # MONITORINFOF_PRIMARY
                out.insert(0, item)
            else:
                out.append(item)
        return 1

    user32.EnumDisplayMonitors(None, None, proc_t(found), 0)
    return out


_AREAS = {"t": -10.0, "list": []}


def screen_areas(root):
    """Work area of every display, (left, top, right, bottom) each, the main one first.
    Cached for a few seconds, so a plugged-in monitor shows up quickly."""
    now = time.monotonic()
    if now - _AREAS["t"] > 3.0 or not _AREAS["list"]:
        areas = None
        try:
            if sys.platform == "win32":
                areas = _win_screen_areas()
            elif sys.platform == "darwin":
                areas = macos.screen_areas()
        except Exception:
            areas = None
        _AREAS["list"] = areas or [work_area(root)]
        _AREAS["t"] = now
    return _AREAS["list"]


def area_at(root, x, y):
    """The work area of the display under (x, y), or of the nearest one."""
    areas = screen_areas(root)
    for a in areas:
        if a[0] <= x < a[2] and a[1] <= y < a[3]:
            return a

    def gap(a):
        dx = max(a[0] - x, 0, x - a[2])
        dy = max(a[1] - y, 0, y - a[3])
        return dx * dx + dy * dy
    return min(areas, key=gap)


HOVER_REST = 3.0   # a pointer resting on a character this long stops counting as hovering


class Hover:
    """Is the mouse pointer on the character? Asked every frame instead of using
    enter/leave events, which macOS doesn't send reliably to a menu-bar app's windows.
    A pointer left resting (or that the character walked under) stops counting after
    HOVER_REST seconds, so a character never waits under an idle mouse forever."""

    def __init__(self):
        self.last = None
        self.moved = -1e9

    def __call__(self, cv, now) -> bool:
        try:
            px, py = cv.winfo_pointerxy()
            if (px, py) != self.last:
                self.last, self.moved = (px, py), now
            if now - self.moved > HOVER_REST:
                return False
            x, y = px - cv.winfo_rootx(), py - cv.winfo_rooty()
            if not (0 <= x < cv.winfo_width() and 0 <= y < cv.winfo_height()):
                return False
            return bool(cv.find_overlapping(x - 1, y - 1, x + 1, y + 1))
        except tk.TclError:
            return False


def fullscreen_app_running(point=None) -> bool:
    """True while a game, video or presentation is full screen (then we hide). With point
    (screen x, y), only a full-screen app on the display holding that point counts."""
    if sys.platform == "darwin":
        return macos.fullscreen_app_running(point)
    if sys.platform != "win32":
        return False
    try:
        import ctypes
        from ctypes import wintypes
        state = ctypes.c_int(0)
        ctypes.windll.shell32.SHQueryUserNotificationState(ctypes.byref(state))
        if state.value not in (2, 3, 4):  # busy (fullscreen), D3D fullscreen, presentation
            return False
        if point is None:
            return True
        user32 = ctypes.windll.user32
        user32.MonitorFromPoint.restype = wintypes.HANDLE
        user32.MonitorFromPoint.argtypes = [wintypes.POINT, wintypes.DWORD]
        user32.MonitorFromWindow.restype = wintypes.HANDLE
        user32.MonitorFromWindow.argtypes = [wintypes.HWND, wintypes.DWORD]
        fg = user32.GetForegroundWindow()
        if not fg:
            return True
        mine = user32.MonitorFromPoint(wintypes.POINT(int(point[0]), int(point[1])), 2)
        return user32.MonitorFromWindow(fg, 2) == mine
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


def _blob(cx, cy, rx, ry, tilt=0.0, lobes=0, depth=0.0, n=40):
    """A fluffy ball: an ellipse with a scalloped edge all the way round."""
    ct, st = math.cos(tilt), math.sin(tilt)
    pts = []
    for i in range(n):
        a = 2 * math.pi * i / n
        f = 1.0 + depth * abs(math.sin(lobes * a / 2))
        x, y = rx * f * math.cos(a), ry * f * math.sin(a)
        pts.append((cx + x * ct - y * st, cy + x * st + y * ct))
    return pts


def _feather_row(cx, cy, rx, ry, tilt, edge, lobes, depth, shift=0.0, per=5):
    """One row of overlapping feathers on an oval body: everything above a scalloped
    lower edge. edge is how far down the oval the row hangs (-1 = right to the bottom)."""
    ct, st = math.cos(tilt), math.sin(tilt)
    pts = [(math.cos(math.pi * i / 16), math.sin(math.pi * i / 16)) for i in range(17)]
    n = lobes * per
    for i in range(1, n):
        s = -1 + 2 * i / n
        v = edge - depth * abs(math.sin(math.pi * (lobes * i / n + shift)))
        pts.append((s - 0.05 * (1 - s * s), v * math.sqrt(1 - s * s)))
    return [(cx + x * rx * ct - y * ry * st, cy + x * rx * st + y * ry * ct) for x, y in pts]


def _plume(length, width, droop, n=6):
    """A soft drooping feather lying along +x from the origin (broad towards the tip)."""
    top, bot = [], []
    for i in range(n + 1):
        t = i / n
        x, yc = length * t, -droop * t * t
        hw = width * math.sin(math.pi * t ** 1.4) ** 0.8 if 0 < t < 1 else 0.0
        top.append((x, yc + hw))
        bot.append((x, yc - hw))
    return top + bot[-2:0:-1]


def _taper(p0, p1, w0, w1):
    """A limb segment from p0 to p1 that is w0 wide at p0 and w1 wide at p1."""
    dx, dy = p1[0] - p0[0], p1[1] - p0[1]
    d = math.hypot(dx, dy) or 1.0
    nx, ny = -dy / d / 2, dx / d / 2
    return [(p0[0] + nx * w0, p0[1] + ny * w0), (p1[0] + nx * w1, p1[1] + ny * w1),
            (p1[0] - nx * w1, p1[1] - ny * w1), (p0[0] - nx * w0, p0[1] - ny * w0)]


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


def _lerp(a, b, t):
    return a + (b - a) * t


def _smooth(t):
    t = min(1.0, max(0.0, t))
    return t * t * (3 - 2 * t)


# ---- skeleton (model units: x forward, y up from the ground) ----
HIP = (-3.0, 52.0)        # where the legs meet the body; the body pivots here
THIGH, SHIN = 24.5, 29.0  # drumstick and tarsus lengths
TOE = 11.0
WALK_STRIDE, RUN_STRIDE = 38.0, 76.0   # ground covered per full step cycle
WALK_DUTY, RUN_DUTY = 0.62, 0.36       # part of the cycle a foot spends on the ground
HEAD = (22.0, 108.0)
LIFT_HELD = 20.0          # how far the hip rises while dangling, so the feet fit
SCRUFF = (11.0, 27.0)     # body-local point it is held by (top of the back, at the neck)

# ---- static feather geometry, relative to HIP (built once) ----
_BODY = (-4.0, 12.0, 28.0, 16.5, 0.10)
BODY_ROWS = (
    _feather_row(*_BODY, -0.90, 6, 0.20, 0.0),
    _feather_row(*_BODY, -0.28, 5, 0.34, 0.5),
    _feather_row(*_BODY, 0.34, 4, 0.34, 0.0),
)
BODY_C = (-4.0, 12.0)


def _rim(row, inset=0.9):
    """The scalloped lower edge of a feather row, nudged inside it (for a highlight)."""
    return [(x, y + inset) for x, y in row[19:-2]]


BODY_RIMS = tuple(_rim(r) for r in BODY_ROWS[1:])
THIGH_TUFT = _feather_row(-1, 2.5, 8.5, 5.5, 0.25, -0.8, 3, 0.35)
RUFF = (_blob(17.5, 24, 6.6, 4.0, 0.35, 8, 0.24, 40),
        _blob(18.2, 25.3, 4.4, 2.4, 0.35, 5, 0.24, 26))
NECK_BASE = (16.5, 21.0)
TAIL_BASE = (-27.0, 17.0)
# (angle, feather, shaded?) - drawn in this order, the middle ones on top
TAIL = ((120, _plume(12, 4.2, 3), True), (234, _plume(12, 4.2, 1), True),
        (141, _plume(16, 4.8, 4), False), (215, _plume(15, 4.8, 2), True),
        (160, _plume(19, 5.2, 5), False), (197, _plume(18, 5.0, 3), False),
        (179, _plume(20, 5.4, 4), False))
WING_ROOT = (10.0, 18.0)
WING_PLUMES = tuple(_rotate(_plume(ln, w, dr), ang, bx, by) for ang, ln, w, dr, bx, by in (
    (243, 10, 3.8, 0, -17, -5), (226, 13, 4.4, 1, -20, -4.5), (209, 16, 4.8, 2, -22, -3.5),
    (193, 17, 4.6, 3, -23, -2)))
_WING = (-11.0, -1.5, 14.5, 7.0, 0.16)
WING_COVERTS = (
    _feather_row(*_WING, -0.80, 4, 0.34, 0.0),
    _feather_row(*_WING, 0.05, 3, 0.42, 0.5),
)
WING_RIMS = tuple(_rim(r, 0.8) for r in WING_COVERTS)


class Mascot:
    def __init__(self, app, scale: float = 1.0, topmost: bool = True, x=None, direction=None):
        self.app = app
        self.k = app.base_s * scale
        k = self.k
        self.W, self.H = int(190 * k), int(198 * k)
        self.win = tk.Toplevel(app.root)
        self.win.title("Custodia ostrich")
        self.win.overrideredirect(True)
        self.win.attributes("-topmost", bool(topmost))
        self.win.configure(bg=KEY)
        if sys.platform == "win32":
            self.win.attributes("-transparentcolor", KEY)
        elif sys.platform == "darwin":
            self.win.attributes("-transparent", True)
        self.c = tk.Canvas(self.win, width=self.W, height=self.H, bg=KEY,
                           highlightthickness=0, bd=0, cursor="hand2")
        self.c.pack()
        macos.see_through(self.c)
        self.c.bind("<ButtonPress-1>", self._on_press)
        self.c.bind("<B1-Motion>", self._on_motion)
        self.c.bind("<ButtonRelease-1>", self._on_release)
        self.c.bind("<Button-3>", app._show_menu)
        if sys.platform == "darwin":
            self.c.bind("<Button-2>", app._show_menu)
        self.win.after(400, lambda: macos.float_everywhere(self.win, topmost=bool(topmost)))
        self._hover_check = Hover()      # self.hover is updated every frame

        self.left, self.top, self.right, self.bottom = work_area(app.root)
        self.wy = float(self.bottom)     # screen y of the window's bottom edge
        lo, hi = self._limits()
        self.x = min(max(x, lo), hi) if x is not None else random.uniform(lo, hi)
        self.dir = direction or random.choice((-1, 1))
        self.phase = 0.0        # step cycles walked so far (driven by distance covered)
        self.amp = 0.0          # 0 = standing, 1 = full stride
        self.mode = "stand"
        now = time.monotonic()
        self.until = now + 1.5
        self.target = None
        self.speed = 0.0
        self.vel = 0.0          # eased walking speed actually used
        self.peek = False       # looking at the viewer while standing
        self.idle = "look"      # what it does while standing: look / peck / ruffle / tilt
        self.stand_t0 = now
        self.hover = False
        self.scanning = False
        self.cpu_high = False
        self.alarm_until = 0.0
        self.alarm_text = ""
        self.say_until = 0.0
        self.say_text = ""
        self.hidden = False
        self.alive = True
        # smoothed pose
        self.runb = 0.0         # 0 = walking gait, 1 = running gait
        self.hx, self.hy = HEAD
        self.cam_pitch = 0.0
        self.body_pitch = 0.0
        self.turn = 0.0         # 0 = camera in profile, 1 = camera facing the viewer
        self.roll = 0.0
        self.ruffle = 0.0
        self.tail = 0.0         # tail-plume spring (degrees) and its speed
        self.tail_v = 0.0
        self._bob_prev = 0.0
        self._vel_prev = 0.0
        self._blink_at = now + 3.0
        self._last = now
        self._last_geom = None
        self._px = int(self.x - self.W / 2)
        self._next_fs_check = 0.0
        # grab and drag
        self._press = None      # where button 1 went down, until it comes back up
        self.dragging = False
        self.drag_t0 = 0.0
        self.grab = (0.0, 0.0)  # canvas point that was under the cursor when picked up
        self._pivot = (self.W / 2, self.H / 2)   # canvas point the body swings about
        self._cursor = (0, 0)
        self._lost_since = None
        self.fvx = self.fvy = 0.0                # falling velocity (screen px/s)
        self.wvx = self.wvy = 0.0                # smoothed window velocity
        self._wprev = (self.x, self.wy)
        self.swing = self.swing_v = 0.0          # pendulum angle (rad, + = feet to the right)
        self.lag = self.lag_v = 0.0              # extra leg/neck lag (model units, screen sign)
        self.lift = 0.0         # hip raised (dangling) or lowered (landing squat)
        self.squash = 0.0       # body squash (-) / stretch (+)
        self.puff = 0.0         # feathers puffed up in alarm
        self.dangle = 0.0       # 0 = legs on the ground, 1 = legs hanging free
        self.kick_ph = 0.0
        self.kick_amp = 0.0
        self._burst_until = 0.0
        self._next_burst = 0.0
        self.land_t0 = 0.0
        self.land_s = 0.0
        self.dust_t0 = -100.0
        self.dust_s = 0.0
        self.glare_pitch = 0.0
        self._glaring = False
        self.quip_text = ""
        self.quip_until = 0.0
        self._next_quip = 0.0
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

    def _stand(self, now, seconds, peek=False):
        self.mode, self.target, self.speed = "stand", None, 0.0
        self.until = now + seconds
        self.stand_t0 = now
        self.peek = peek
        self.idle = "look"
        if not peek and seconds >= 3.6:
            self.idle = random.choice(("look", "look", "peck", "peck", "ruffle", "tilt"))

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
            self._stand(now, 1.5)
        if self.mode == "walk" and self.target is None:
            self._stand(now, random.uniform(2.5, 7.0), random.random() < 0.35)
        if self.mode == "stand" and now >= self.until:
            self.mode = "walk"
            self.target = self._pick_target(120 * k)
            self.speed = 42

    # ---------- grab and drag ----------
    def _on_press(self, e):
        self._press = (e.x_root, e.y_root)
        self.dragging = False

    def _on_motion(self, e):
        if self._press is None:
            return
        self._cursor = (e.x_root, e.y_root)
        now = time.monotonic()
        if not self.dragging:
            if math.hypot(e.x_root - self._press[0], e.y_root - self._press[1]) < DRAG_START:
                return
            self._pick_up(now)
        self._follow(now)

    def _on_release(self, e):
        self._press = None
        if self.dragging:
            self.dragging = False
            self._cursor = (e.x_root, e.y_root)
            self._drop(time.monotonic())
        else:
            self.app.toggle_widget()

    def _quip(self, options, seconds):
        choices = [q for q in options if q != self.quip_text] or list(options)
        self.quip_text = random.choice(choices)
        self.quip_until = time.monotonic() + seconds

    def _pick_up(self, now):
        self.dragging = True
        self.mode, self.target, self.speed, self.vel = "held", None, 0.0, 0.0
        self.drag_t0 = now
        self._lost_since = None
        left, top = int(self.x - self.W / 2), int(self.wy - self.H)
        self.grab = (self._cursor[0] - left, self._cursor[1] - top)
        self._pivot = self.grab
        self.kick_amp = 1.0
        self._next_burst = now + random.uniform(3.0, 6.0)
        self._wprev = (self.x, self.wy)
        if random.random() < 0.75:
            self._quip(HELD_QUIPS, 1.8)
        self._next_quip = now + random.uniform(3.5, 7.0)
        try:
            self.c.configure(cursor="fleur")
        except tk.TclError:
            pass

    def _scruff(self, now):
        """Where the scruff of the neck is on the canvas (unrotated)."""
        px, py, pitch = self._hip(now)
        a = math.radians(pitch)
        sx, sy = SCRUFF
        mx = px + sx * math.cos(a) - sy * math.sin(a)
        my = py + sx * math.sin(a) + sy * math.cos(a)
        return self.W / 2 + self.dir * mx * self.k, self.H - 4 * self.k - my * self.k

    def _follow(self, now):
        """Keep the grab point under the cursor; it slides to the scruff just after pickup."""
        if self.mode != "held":
            return
        # carried onto another display: walk and land on that one
        self.left, self.top, self.right, self.bottom = area_at(self.app.root, *self._cursor)
        w = _smooth((now - self.drag_t0) / 0.3)
        sx, sy = self._scruff(now)
        gx, gy = _lerp(self.grab[0], sx, w), _lerp(self.grab[1], sy, w)
        self._pivot = (gx, gy)
        left = min(max(self._cursor[0] - gx, self.left), self.right - self.W)
        top = min(max(self._cursor[1] - gy, self.top - 36 * self.k), self.bottom - self.H)
        self.x, self.wy = left + self.W / 2, top + self.H
        if not self.hidden:
            self._place()

    def _drop(self, now):
        try:
            self.c.configure(cursor="hand2")
        except tk.TclError:
            pass
        k = self.k
        rem = self.bottom - self.wy
        if rem < 8 * k:          # already standing on the taskbar: no fall
            self._land(now, 0.3)
            return
        self.mode = "fall"
        self.fvx = max(-900.0, min(900.0, self.wvx * 0.7))
        self.fvy = max(-450.0, min(350.0, self.wvy * 0.5))
        if rem > 150 * k and random.random() < 0.45:
            self._quip(FALL_QUIPS, 1.2)

    def _land(self, now, strength):
        self.mode = "land"
        self.land_t0 = self.dust_t0 = now
        self.land_s = self.dust_s = strength
        self.wy = float(self.bottom)
        lo, hi = self._limits()
        self.x = min(max(self.x, lo), hi)
        self.fvx = self.fvy = 0.0
        self._glaring = False

    def _button_lost(self, now):
        """Windows can swallow the button-up (e.g. a focus change mid-drag). Check the
        real button state so the ostrich is never left stuck to the cursor."""
        if sys.platform == "darwin":
            down = macos.mouse_button_down()
            if down is None:
                return False
        elif sys.platform != "win32":
            return False
        else:
            try:
                import ctypes
                u = ctypes.windll.user32
                vk = 2 if u.GetSystemMetrics(23) else 1   # SM_SWAPBUTTON -> physical button
                down = u.GetAsyncKeyState(vk) & 0x8000
            except Exception:
                return False
        if down:
            self._lost_since = None
            return False
        if self._lost_since is None:
            self._lost_since = now
        return now - self._lost_since > 0.3

    def _drag_step(self, now, dt):
        """Held / falling / landing: no walking, just the physics and the timeline."""
        k = self.k
        self.target, self.speed, self.vel = None, 0.0, 0.0
        if self.mode == "held" and self._button_lost(now):
            self._press, self.dragging = None, False
            self._drop(now)
        lift_goal, lift_rate, dangle_goal = 0.0, 9.0, 0.0
        if self.mode == "held":
            self._follow(now)
            ht = now - self.drag_t0
            if now >= self._next_burst:
                self._burst_until = now + 0.9
                self._next_burst = now + random.uniform(3.5, 7.0)
            burst = 1.0 if now < self._burst_until else 0.0
            sp = math.hypot(self.wvx, self.wvy) / k
            frantic = math.exp(-ht / 1.4)
            goal = min(1.0, 0.35 + 0.65 * frantic + 0.5 * burst + sp / 1500)
            self.kick_amp += (goal - self.kick_amp) * min(1.0, dt * 5)
            self.kick_ph += (1.4 + 4.6 * frantic + 3.0 * burst + min(3.0, sp / 400)) * dt
            if now >= self._next_quip:
                self._next_quip = now + random.uniform(4.0, 8.0)
                if random.random() < 0.55:
                    self._quip(HELD_QUIPS, 1.8)
            if sp > 1800 and self.quip_until < now:
                self._quip(SHAKE_QUIPS, 1.5)
                self._next_quip = now + 4.0
            lift_goal, dangle_goal = LIFT_HELD, 1.0
        elif self.mode == "fall":
            self.fvy = min(self.fvy + GRAVITY * k * dt, 2400 * k)
            self.fvx *= math.exp(-1.5 * dt)
            lo, hi = self._limits()
            self.x += self.fvx * dt
            if not lo <= self.x <= hi:
                self.x, self.fvx = min(max(self.x, lo), hi), 0.0
            self.wy += self.fvy * dt
            rem = self.bottom - self.wy
            if rem <= 0:
                self._land(now, min(1.0, max(0.3, self.fvy / (1100 * k))))
            else:
                # reach the legs down just before touching the ground
                t_hit = rem / self.fvy if self.fvy > 0 else 1.0
                w = _smooth(1 - t_hit / 0.16)
                lift_goal, lift_rate = _lerp(LIFT_HELD - 4, 1.0, w), 9 + 40 * w
                dangle_goal = 1 - w
                self.kick_ph += 9 * dt
        if self.mode == "land":
            t, s = now - self.land_t0, self.land_s
            # knees take the impact, a little rebound, then settle
            if t < 0.09:
                dip = -13 * s * math.sin(math.pi / 2 * t / 0.09)
            elif t < 0.36:
                u = (t - 0.09) / 0.27
                dip = _lerp(-13 * s, 2.5 * s, _smooth(u))
            elif t < 0.56:
                dip = 2.5 * s * (1 - _smooth((t - 0.36) / 0.2))
            else:
                dip = 0.0
            self.lift = dip
            self.squash = 0.13 * dip / 13 if dip < 0 else 0.03 * dip / 2.5
            if t >= 1.65 and not self._glaring:
                self._glaring = True
                try:
                    ptr_x, _ = self.win.winfo_pointerxy()
                    if abs(ptr_x - self.x) > 12 * k:
                        self.dir = 1 if ptr_x > self.x else -1
                except tk.TclError:
                    pass
                if random.random() < 0.5:
                    self._quip(LAND_QUIPS, 1.6)
            if self._glaring:
                try:
                    ptr_x, ptr_y = self.win.winfo_pointerxy()
                    camx = self.x + self.dir * (self.hx + 8) * k
                    camy = self.wy - 4 * k - (self.hy + 6) * k
                    ang = math.degrees(math.atan2(camy - ptr_y, max(abs(ptr_x - camx), 1.0)))
                    self.glare_pitch = max(-45.0, min(55.0, ang))
                except tk.TclError:
                    pass
            if t >= 3.1 or (t > 0.6 and self.alarm_until > now):
                self.lift = self.squash = 0.0
                self._stand(now, random.uniform(1.2, 2.5))
        else:
            self.lift += (lift_goal - self.lift) * min(1.0, dt * lift_rate)
            self.squash = 0.0
        self.dangle += (dangle_goal - self.dangle) * min(1.0, dt * (10 if dangle_goal else 22))
        if self.mode == "fall" and dangle_goal < self.dangle:
            self.dangle = dangle_goal
        if self.mode in ("fall", "land"):
            self._pivot = self._scruff(now)

        # how fast the window is moving, and the pendulum swing that drives
        dt = max(dt, 1e-3)
        vx, vy = (self.x - self._wprev[0]) / dt, (self.wy - self._wprev[1]) / dt
        self._wprev = (self.x, self.wy)
        a = min(1.0, dt * 12)
        nvx = self.wvx + (vx - self.wvx) * a
        drive = (nvx - self.wvx) / dt if self.mode == "held" else 0.0
        self.wvx = nvx
        self.wvy += (vy - self.wvy) * a
        damp = {"held": 4.0, "fall": 5.0}.get(self.mode, 14.0)
        self.swing_v += (-30 * self.swing - damp * self.swing_v - drive * 0.0033 / k) * dt
        self.swing = max(-0.45, min(0.45, self.swing + self.swing_v * dt))
        self.lag_v += (-90 * self.lag - (damp + 3) * self.lag_v - drive * 0.1 / k) * dt
        self.lag = max(-14.0, min(14.0, self.lag + self.lag_v * dt))

    def _frame(self):
        if not self.alive:
            return
        now = time.monotonic()
        dt = min(now - self._last, 0.1)
        self._last = now
        self.hover = not self.hidden and self._hover_check(self.c, now)

        if now >= self._next_fs_check:
            self._next_fs_check = now + 2.0
            busy = fullscreen_app_running(((self.left + self.right) / 2,
                                           (self.top + self.bottom) / 2))
            if busy and not self.hidden:
                if self.mode == "held":
                    self._press, self.dragging = None, False
                    self._drop(now)
                self.win.withdraw()
                self.hidden = True
            elif not busy and self.hidden:
                self.win.deiconify()
                self.hidden = False

        k = self.k
        if self.mode in DRAG_MODES:
            self._drag_step(now, dt)
            self.amp += (0.0 - self.amp) * min(1.0, dt * 8)
            self.runb += (0.0 - self.runb) * min(1.0, dt * 6)
            self._px = int(self.x - self.W / 2)
            self._animate(now, dt)
            if not self.hidden:
                self._place()
                self._draw(now)
            self.win.after(FPS_MS, self._frame)
            return
        self.wy = float(self.bottom)
        self._wprev = (self.x, self.wy)
        self.wvx = self.wvy = self.swing = self.swing_v = self.lag = self.lag_v = 0.0
        self.lift = self.squash = self.dangle = 0.0
        self._think(now)
        moving = False
        if self.target is not None and self.speed > 0:
            dx = self.target - self.x
            # ease in from a standstill, ease out when arriving
            want = min(self.speed, max(14.0, abs(dx) / k * 5.0))
            self.vel += (want - self.vel) * min(1.0, dt * 7)
            step = self.vel * k * dt
            if abs(dx) <= step:
                self.x = self.target
                self.target = None
            else:
                self.dir = 1 if dx > 0 else -1
                self.x += step * self.dir
                moving = True
        if not moving:
            self.vel = 0.0
        if moving and self.amp < 0.05:
            # start a walk with the near foot planted about where it is standing
            self.phase = WALK_DUTY * (0.5 - 2.5 / (WALK_DUTY * WALK_STRIDE))
        self.runb += ((1.0 if self.mode == "run" else 0.0) - self.runb) * min(1.0, dt * 6)
        # The step cycle follows the whole pixels the window really moved, so a planted
        # foot stays exactly where it is on the screen.
        px = int(self.x - self.W / 2)
        stride = _lerp(WALK_STRIDE, RUN_STRIDE, self.runb) * k
        self.phase += abs(px - self._px) / stride
        self._px = px
        goal = 1.0 if moving else 0.0
        self.amp += (goal - self.amp) * min(1.0, dt * 8)
        if abs(goal - self.amp) < 0.01:
            self.amp = goal
        self._animate(now, dt)
        if not self.hidden:
            self._place()
            self._draw(now)
        self.win.after(FPS_MS, self._frame)

    def _place(self):
        geom = f"{self.W}x{self.H}+{int(self.x - self.W / 2)}+{int(self.wy - self.H)}"
        if geom != self._last_geom:
            self.win.geometry(geom)
            self._last_geom = geom

    def _animate(self, now, dt):
        """Work out where the head, camera and body want to be, and ease towards it."""
        mode = self.mode
        hx, hy = HEAD
        pitch, body, roll, ruffle = -3.0, 0.0, 0.0, 0.0
        front = False
        if mode == "stand":
            tt = now - self.stand_t0
            it = tt - 0.9                      # time into the idle action
            if self.hover or (self.peek and tt > 0.7 and now < self.until - 0.5):
                front = True
                roll = 11 * math.sin(now * 0.8) * _smooth(abs(math.sin(now * 0.4)) * 2)
                hy += 1.0
            elif self.idle == "peck" and 0 < it < 2.5:
                w = _smooth(it / 0.55) * _smooth((2.5 - it) / 0.55)
                dip = max(0.0, math.sin((it - 0.6) * 2 * math.pi * 2.3)) if 0.6 < it < 1.9 else 0.0
                hx, hy = _lerp(hx, 39, w), _lerp(hy, 31 - 5 * dip, w)
                pitch, body = _lerp(pitch, -60 - 6 * dip, w), -13 * w
            elif self.idle == "ruffle" and 0 < it < 1.2:
                ruffle = math.sin(math.pi * it / 1.2)
                pitch, hy = 6.0, hy - 1.5 * ruffle
            elif self.idle == "tilt" and 0 < it < 2.6:
                w = _smooth(it / 0.4) * _smooth((2.6 - it) / 0.4)
                pitch, hx, hy = 3 + 19 * w, hx - 2 * w, hy + 2 * w
            else:
                # slow pan with little holds, like a camera on a sweep
                s = math.sin(now * 0.9)
                pitch = -3 + 13 * math.copysign(_smooth(abs(s) * 1.5), s)
        elif mode == "stare":
            front = True
            roll = 3 * math.sin(now * 0.7)
            hx, hy = hx - 1, hy + 1.5
        elif mode == "patrol":
            hx, hy = hx + 5, hy - 6
            pitch, body = -34 + 6 * math.sin(now * 2.2), -4.0
        elif mode == "run":
            hx, hy, pitch, body = hx + 17, hy - 15, -7.0, -12.0
        elif mode == "held":
            # dangling: tail end hangs low, camera nervously looks around and down
            ht = now - self.drag_t0
            hx, hy = hx + 7 + self.dir * self.lag * 0.5, hy - 11
            body = 17 + 3 * self.kick_amp * math.sin(2 * math.pi * self.kick_ph)
            s = math.sin(ht * 1.15 - 0.4)
            pitch = -42 + 30 * math.copysign(_smooth(abs(s) * 1.6), s)
            front = 3.4 < ht % 5.6 < 4.4
            roll = 8 * math.sin(now * 2.1)
        elif mode == "fall":
            hx, hy, pitch, body = hx + 7, hy - 3, -58.0, -8.0
        elif mode == "land":
            t = now - self.land_t0
            if t < 0.6:
                hx, hy, pitch, body = hx + 4, hy - 6 * self.land_s, -30.0, -9.0
            elif t < 1.65:
                ruffle = math.sin(math.pi * (t - 0.6) / 1.05)
                pitch, hy = 6.0, hy - 1.5 * ruffle
            else:
                # glare at whoever did that
                hx, hy, pitch, body = hx + 7, hy + 1, self.glare_pitch, -5.0
        else:
            hx, hy = hx + 2, hy - 1
            pitch, body = -6 + 3 * math.sin(now * 1.3), -3.0
        a = min(1.0, dt * 9)
        self.hx += (hx - self.hx) * a
        self.hy += (hy - self.hy) * a
        self.cam_pitch += (pitch - self.cam_pitch) * a
        self.body_pitch += (body - self.body_pitch) * a
        self.roll += (roll - self.roll) * a
        self.ruffle += (ruffle - self.ruffle) * min(1.0, dt * 14)
        self.turn += ((1.0 if front else 0.0) - self.turn) * min(1.0, dt * 11)
        self.puff += ((1.0 if mode in ("held", "fall") else 0.0) - self.puff) * min(1.0, dt * 6)

        # tail plumes: a loose spring kicked by the body's bounce and by speeding up/slowing
        bob = self._bob()
        dt = max(dt, 1e-3)
        kick = -0.55 * (bob - self._bob_prev) / dt - 0.035 * (self.vel - self._vel_prev) / dt
        self._bob_prev, self._vel_prev = bob, self.vel
        goal = max(-28.0, min(28.0, kick - 16 * self.runb - 22 * self.dangle * (mode == "fall")))
        self.tail_v += (95 * (goal - self.tail) - 7.5 * self.tail_v) * dt
        self.tail += self.tail_v * dt
        self.tail = max(-40.0, min(40.0, self.tail))

    def _hip(self, now):
        """Hip position (model units) and body pitch for this frame."""
        amp, rb = self.amp, self.runb
        shake = self.ruffle * math.sin(now * 38)
        # idle life: slow weight shift from leg to leg and a breath
        rest = (1 - amp) * (1 - self.dangle)
        sway = rest * 1.4 * math.sin(now * 0.55)
        breath = (1 - amp) * 0.6 * math.sin(now * (1.7 + 4 * self.puff))
        px = HIP[0] + sway + 2.0 * rb
        py = HIP[1] + self._bob() + breath - rest * 0.5 * abs(sway) + self.lift
        pitch = self.body_pitch + amp * 1.6 * math.sin(4 * math.pi * self.phase) + shake * 1.2
        return px, py, pitch

    def _dangle_foot(self, near, hx, hy, now):
        """Toe-joint position and toe angle (radians) of a leg hanging free."""
        if self.mode == "fall":
            # legs spread and flailing
            f = now * 14 + (0.0 if near else 2.3)
            if near:
                return hx + 21 + 6 * math.sin(f), hy - 38 + 6 * math.cos(f), math.radians(20 + 30 * math.sin(f))
            return hx - 19 + 6 * math.sin(f), hy - 36 + 6 * math.cos(f), math.radians(60 + 30 * math.sin(f))
        # paddling: alternate kicks, toes curled under
        f = 2 * math.pi * self.kick_ph + (0.0 if near else math.pi)
        a = self.kick_amp
        jx = hx + (4.0 if near else 0.0) + a * 12 * math.sin(f) + self.dir * self.lag
        jy = hy - 48 + a * 13 * max(0.0, math.cos(f)) ** 1.5
        return jx, jy, math.radians(100 + 22 * a * math.sin(f + 1.0))

    def _bob(self):
        """Body height change through the step: up over a planted leg when walking,
        down on landing and up in the air when running."""
        duty = _lerp(WALK_DUTY, RUN_DUTY, self.runb)
        swing = math.cos(4 * math.pi * (self.phase - duty / 2))
        return self.amp * (swing * _lerp(1.2, -2.6, self.runb) - 1.0 - 1.5 * self.runb)

    def _foot(self, u):
        """Toe-pad position (relative to the neutral spot), and how far the toes point
        down, for step-cycle position u (0..1)."""
        rb = self.runb
        duty = _lerp(WALK_DUTY, RUN_DUTY, rb)
        reach = duty * _lerp(WALK_STRIDE, RUN_STRIDE, rb)   # ground covered while planted
        u %= 1.0
        if u < duty:
            t = u / duty
            # planted: slides back exactly as fast as the body moves forward
            return reach * (0.5 - t), 0.0, 28 * _smooth((t - 0.72) / 0.28)
        s = (u - duty) / (1 - duty)
        x = reach * (_smooth(s) - 0.5) - rb * 7 * math.sin(math.pi * s) * (1 - s)
        y = _lerp(6.5, 15.0, rb) * math.sin(math.pi * s ** 0.85)
        toes = 28 * (1 - s) ** 2 + _lerp(30, 48, rb) * math.sin(math.pi * s) - 12 * s ** 3 * (1 - s) * 4
        return x, y, toes

    # ---------- drawing ----------
    def _draw(self, now):
        c = self.c
        k = self.k
        c.delete("all")
        cx, ground = self.W / 2, self.H - 4 * k
        d = self.dir
        rot = abs(self.swing) > 1e-3
        cr, sr = math.cos(self.swing), math.sin(self.swing)
        gx, gy = self._pivot

        def T(pts):
            out = []
            for x, y in pts:
                sx, sy = cx + d * x * k, ground - y * k
                if rot:     # swinging from the hand that holds it
                    dx, dy = sx - gx, sy - gy
                    sx, sy = gx + dx * cr + dy * sr, gy - dx * sr + dy * cr
                out += [sx, sy]
            return out

        def poly(pts, fill, outline=OUT, width=1.0, **kw):
            c.create_polygon(T(pts), fill=fill, outline=outline, width=max(1, width * k), **kw)

        def line(pts, fill, width, **kw):
            c.create_line(T(pts), fill=fill, width=max(1, width * k), capstyle="round",
                          joinstyle="round", **kw)

        amp, ph, rb = self.amp, self.phase, self.runb
        ruf = self.ruffle
        shake = ruf * math.sin(now * 38)
        bob = self._bob()
        mode = self.mode
        dg = self.dangle
        px, py, pitch = self._hip(now)
        ar = math.radians(pitch)
        cb, sb = math.cos(ar), math.sin(ar)
        sqy = 1 + self.squash
        sqx = 1 - 0.6 * self.squash

        def B(pts, sc=1.0, o=BODY_C):
            """Body-local points -> model space (optionally puffed up around the body centre)."""
            if sc != 1.0:
                pts = [(o[0] + (x - o[0]) * sc, o[1] + (y - o[1]) * sc) for x, y in pts]
            if sqy != 1.0:
                pts = [(x * sqx, y * sqy) for x, y in pts]
            return [(px + x * cb - y * sb, py + x * sb + y * cb) for x, y in pts]

        # LED state
        if mode == "held":
            led = LED_AMBER if int(now * 4) % 2 == 0 else LED_RED
        elif mode == "fall" or (mode == "land" and self._glaring):
            led = LED_RED
        elif mode == "land":
            led = LED_AMBER
        elif self.mode in ("stare", "run"):
            led = LED_RED
        elif self.scanning:
            led = LED_RED if int(now * 3) % 2 == 0 else CAM_SHADE
        else:
            led = LED_GREEN if (now % 2.0) < 0.25 else "#1f5f33"

        feet = []

        def leg(offset, near):
            skin = SKIN if near else SKIN_FAR
            gx, gy, toes = self._foot(ph + offset)
            stand_x = 2.6 if near else -2.8
            fx = HIP[0] + _lerp(stand_x, gx, amp)
            fy = amp * gy
            th = math.radians(amp * toes)
            ct, st = math.cos(th), math.sin(th)
            tip = (fx + 9.0, fy + 2.2)
            jx, jy = tip[0] - TOE * ct, tip[1] + TOE * st      # toe-base joint
            if fy <= 0.01 and dg < 0.3 and not rot:
                feet.append(fx + 3)
            hx, hy = px + (0 if near else 2.2), py + (0 if near else 0.8)
            if dg > 0.001:                                     # hanging free
                djx, djy, dth = self._dangle_foot(near, hx, hy, now)
                jx, jy, th = _lerp(jx, djx, dg), _lerp(jy, djy, dg), _lerp(th, dth, dg)
                ct, st = math.cos(th), math.sin(th)
                tip = (jx + TOE * ct, jy - TOE * st)
            ax_, ay_ = _leg_joint(hx, hy, jx, jy, THIGH, SHIN)
            # drumstick: thick and muscular up top, narrow at the ankle
            ux, uy = (ax_ - hx) / THIGH, (ay_ - hy) / THIGH
            m = (hx + ux * 10 - uy * 1.5, hy + uy * 10 + ux * 1.5)
            small = (jx + 6.2 * math.cos(th - 0.5), jy - 6.2 * math.sin(th - 0.5))
            parts = (
                _taper((hx, hy), m, 13.5, 11.5), _taper(m, (ax_, ay_), 11.5, 4.6),
                _taper((ax_, ay_), (jx, jy), 4.2, 3.4),          # tarsus
                _circle(ax_, ay_, 2.9, 10),                      # knobby ankle
                _taper((jx, jy), small, 3.0, 2.0),               # small outer toe
                _taper((jx, jy), tip, 4.8, 3.2),                 # big toe
                _circle(jx, jy, 2.6, 8),                         # toe joint
            )
            claw = [(tip[0] - 0.8 * ct + 1.5 * st, tip[1] + 0.8 * st + 1.5 * ct),
                    (tip[0] + 3.4 * ct - 1.4 * st, tip[1] - 3.4 * st - 1.4 * ct),
                    (tip[0] - 0.8 * ct - 1.6 * st, tip[1] + 0.8 * st - 1.6 * ct)]
            for pts in parts:                 # one dark silhouette, then the skin on top,
                poly(pts, OUT, width=2.0)     # so the joints show no seams
            poly(claw, OUT, width=2.0)
            for pts in parts:
                poly(pts, skin, outline="")
            poly(claw, CLAW, outline="")
            sx, sy = (jx - ax_) / SHIN, (jy - ay_) / SHIN
            if near:
                line([(m[0] + 2.2, m[1] + 1.0), (ax_ + 1.4, ay_ + 5.0)], SKIN_HI, 1.4)
                nx, ny = (-sy, sx) if -sy > 0 else (sy, -sx)
                for t in (0.3, 0.44, 0.58, 0.72, 0.86):   # scale bands down the shin
                    bx, by = ax_ + sx * SHIN * t, ay_ + sy * SHIN * t
                    line([(bx + nx * 1.7, by + ny * 1.7), (bx + nx * 0.1, by + ny * 0.1)], SCALE, 0.9)

        # head: stays level while the body bobs under it (birds do this)
        ax = self.hx + amp * 0.9 * math.sin(4 * math.pi * ph + 0.6)
        ay = self.hy + 0.22 * bob + self.lift

        tail_ang = self.tail + shake * 7
        if mode == "held":      # nervous flicking, and dragged along behind
            tail_ang += self.puff * 10 * math.sin(now * 8.5) * (0.4 + 0.6 * self.kick_amp)
            tail_ang += 1.4 * d * self.lag
        tbx, tby = TAIL_BASE

        def tail():
            for i, (ang, feather, shaded) in enumerate(TAIL):
                a2 = ang + tail_ang * (0.55 + 0.09 * i) + 2.5 * math.sin(now * 1.3 + i)
                poly(B(_rotate(feather, a2, tbx, tby)), PLUME_SHADE if shaded else PLUME,
                     outline=PLUME_EDGE)

        # ---- back to front: shadow, far leg, tail, neck, body, near leg, wing, head ----
        leg(0.5, False)
        tail()

        # neck: a tapering S-curve from the ruff up to the camera mount
        nb = B([NECK_BASE])[0]
        low = _smooth((78 - ay + self.lift) / 45)    # head down near the ground
        c1 = (nb[0] + 14 - 2 * low, nb[1] + 7 - 5 * low)
        c2 = (ax - 14 + 6 * low, ay - 13 + 20 * low)
        mid, left, right = [], [], []
        for i in range(9):
            t = i / 8
            u = 1 - t
            x = u * u * u * nb[0] + 3 * u * u * t * c1[0] + 3 * u * t * t * c2[0] + t * t * t * ax
            y = u * u * u * nb[1] + 3 * u * u * t * c1[1] + 3 * u * t * t * c2[1] + t * t * t * ay
            mid.append((x, y))
        for i, (x, y) in enumerate(mid):
            x0, y0 = mid[max(i - 1, 0)]
            x1, y1 = mid[min(i + 1, 8)]
            ln = math.hypot(x1 - x0, y1 - y0) or 1.0
            hw = _lerp(4.0, 2.6, i / 8)
            nx, ny = -(y1 - y0) / ln * hw, (x1 - x0) / ln * hw
            left.append((x + nx, y + ny))
            right.append((x - nx, y - ny))
        poly(left + right[::-1], SKIN)
        line([(x * 0.7 + mx * 0.3, y * 0.7 + my * 0.3)
              for (x, y), (mx, my) in list(zip(right, mid))[1:8]], SKIN_HI, 1.1)

        puff = 1 + 0.10 * ruf + 0.07 * self.puff
        for row, tone in zip(BODY_ROWS, FEATHERS):
            poly(B(row, puff), tone)
        for rim in BODY_RIMS:
            line(B(rim, puff), RIM, 0.9)
        for blob, tone in zip(RUFF, (PLUME_SHADE, PLUME)):
            poly(B(blob, 1 + 0.14 * ruf + 0.12 * self.puff, NECK_BASE), tone, outline=PLUME_EDGE)

        leg(0.0, True)
        poly(B(THIGH_TUFT), FEATHERS[0])

        # wing: lifts and flutters when running, shivers on a ruffle
        flap = 0.0
        if mode == "held":      # little nervous flaps
            flap = -self.puff * (9 + 9 * math.sin(now * 13)) * (0.5 + 0.5 * self.kick_amp)
        elif mode == "fall":    # wings thrown out
            flap = -dg * (48 + 16 * math.sin(now * 21))
        elif mode == "land":
            flap = -30 * (1 - _smooth((now - self.land_t0) / 0.45))
        wa = math.radians(amp * 2.2 * math.sin(4 * math.pi * ph + 1.0) - 0.25 * self.tail
                          + rb * (13 + 5 * math.sin(4 * math.pi * ph)) + ruf * 9 + shake * 5 + flap)
        cw, sw = math.cos(wa), math.sin(wa)
        wx, wy = WING_ROOT

        def Wg(pts):
            return B([(wx + x * cw - y * sw, wy + x * sw + y * cw) for x, y in pts])

        for i, feather in enumerate(WING_PLUMES):
            poly(Wg(feather), PLUME_SHADE if i % 2 == 0 else PLUME, outline=PLUME_EDGE)
        for blob, rim, tone in zip(WING_COVERTS, WING_RIMS, WING):
            poly(Wg(blob), tone)
            line(Wg(rim), WING_RIM, 0.9)

        # soft ground shadow under the planted feet (shrinks when airborne)
        if feet:
            sx = sum(feet) / len(feet)
            sr = 15 + 4 * len(feet)
            try:
                c.tag_lower(c.create_oval(
                    cx + d * (sx - sr) * k, ground - 1.5 * k, cx + d * (sx + sr) * k,
                    ground + 3 * k, fill=SHADOW, outline="", stipple="gray50"))
            except tk.TclError:
                pass

        # dust kicked up by a landing
        de = (now - self.dust_t0) / 0.7
        if 0 <= de < 1:
            g = 1 - (1 - de) ** 2.5
            fade = 1 - _smooth((de - 0.5) / 0.5)
            s = self.dust_s
            for i, (sd, sp, sz, yy) in enumerate(((-1, 27, 5.5, 2.0), (1, 29, 6.0, 2.5),
                                                  (-1, 14, 4.6, 5.5), (1, 15, 5.0, 6.0),
                                                  (-1, 38, 3.6, 1.5), (1, 40, 3.8, 1.5))):
                r = sz * (0.55 + 0.75 * g) * fade * (0.6 + 0.4 * s)
                if r < 0.6:
                    continue
                pts = _circle(HIP[0] + 2 + sd * (6 + sp * g * (0.5 + 0.5 * s)), yy + 5 * g, r, 10)
                try:
                    poly(pts, DUST[i % 2], outline="", **({"stipple": "gray50"} if de > 0.55 else {}))
                except tk.TclError:
                    poly(pts, DUST[i % 2], outline="")

        # camera head
        blink = False
        if now >= self._blink_at:
            blink = True
            if now >= self._blink_at + 0.13:
                self._blink_at = now + random.uniform(2.5, 6.0)
        turn = self.turn
        if turn < 0.5:
            lens = self._draw_camera_side(poly, line, ax, ay, self.cam_pitch,
                                          1 - 1.5 * turn, led, blink)
            # scanning beam from the lens to the ground ahead
            if self.scanning and self.mode == "patrol":
                reach = min(lens[0] + 10 + 7 * math.sin(now * 2.2), self.W / 2 / k - 14)
                beam = [lens, (reach - 12, 0), (reach + 12, 0)]
                try:
                    poly(beam, BEAM, outline="", stipple="gray25")
                except tk.TclError:
                    poly(beam, BEAM, outline="")
        else:
            self._draw_camera_front(poly, ax, ay, self.roll, 0.25 + 1.5 * (turn - 0.5), led, blink)

        # speech bubble
        text = None
        if self.alarm_until > now and self.alarm_text:
            text = self.alarm_text
        elif self.say_until > now and self.say_text:
            text = self.say_text
        elif self.quip_until > now and self.quip_text:
            text = self.quip_text
        elif self.hover and mode not in DRAG_MODES:
            text = self.app.mascot_stats()
        elif self.mode == "stare":
            text = "CPU is working hard…"
        if text:
            bx, by = T([(ax + 4, max(ay, 92) + 31)])
            self._bubble(text, bx, by)

    @staticmethod
    def _draw_camera_side(poly, line, ax, ay, pitch, sx, led, blink):
        """Profile view. Returns where the lens is, for the scanning beam."""
        def place(pts):
            pts = [(x * sx * CAM_SCALE, y * CAM_SCALE) for x, y in pts]
            return [(ax + x, ay + y) for x, y in _rotate(pts, pitch)]
        # cable from the back of the camera down into the neck
        line(place([(-12.5, 5), (-15.5, 3), (-13, -2.5), (-3, -3.2)]), CAM_DARK, 1.2, smooth=True)
        poly(place(_rect(-3.4, -3.6, 3.4, 1)), CAM_DARK)                 # mount yoke
        poly(place(_circle(0, -3.0, 2.9, 10)), CAM_MID)                  # ball joint
        poly(place(_circle(0, -3.0, 1.0, 6)), CAM_DARK, outline="")
        poly(place(_rect(-13.5, 1.8, -11, 9.4)), CAM_MID)                # rear cap
        poly(place([(-11, 1), (-10, 0), (13, 0), (14, 1), (14, 10), (13, 11), (-10, 11),
                    (-11, 10)]), CAM)                                    # housing
        poly(place(_rect(-10.4, 0.6, 13.4, 3.0)), CAM_SHADE, outline="")  # underside shade
        poly(place(_rect(-10.2, 8.6, 13.2, 10.0)), CAM_HI, outline="")   # top bevel light
        line(place([(5, 3.2), (5, 8.4)]), CAM_SHADE, 0.9)                # body seam
        poly(place(_rect(14, 1.4, 18.4, 9.6)), CAM_SHADE)                # lens barrel
        poly(place(_rect(15.3, 0.9, 16.7, 10.1)), CAM_MID)               # focus ring
        poly(place([(-13.5, 10.6), (18.5, 10.6), (21, 11.6), (21, 12.6), (18.5, 13.6),
                    (-13.5, 13.6)]), CAM_SHADE)                          # sun shield
        poly(place(_rect(-12.5, 12.4, 19, 13.1)), CAM, outline="")
        poly(place(_circle(19, 5.5, 3.7, 14)), CAM_DARK)                 # lens
        if blink:
            poly(place(_circle(19, 5.5, 2.6, 10)), CAM_MID, outline="")  # shutter closed
        else:
            poly(place(_circle(19.2, 5.5, 2.5, 10)), LENS_IN, outline="")
            poly(place(_circle(19.9, 6.5, 1.2, 8)), GLASS, outline="")   # glint
            poly(place(_rect(20.3, 6.9, 20.9, 7.5)), CAM_HI, outline="")
        poly(place(_circle(-6.5, 5.6, 2.1, 10)), CAM_DARK, outline="")   # status light
        poly(place(_circle(-6.5, 5.6, 1.4, 8)), led, outline="")
        return place([(19, 4.5)])[0]

    @staticmethod
    def _draw_camera_front(poly, ax, ay, roll, sx, led, blink):
        sx = min(1.0, sx)

        def place(pts):
            pts = [(x * sx * CAM_SCALE, y * CAM_SCALE) for x, y in pts]
            return [(ax + x, ay + y) for x, y in _rotate(pts, roll)]
        poly(place(_rect(-3.4, -3.6, 3.4, 1)), CAM_DARK)                 # mount yoke
        poly(place(_circle(0, -3.0, 2.9, 10)), CAM_MID)
        poly(place(_circle(0, -3.0, 1.0, 6)), CAM_DARK, outline="")
        poly(place([(-10, 1), (-9, 0), (9, 0), (10, 1), (10, 14), (-10, 14)]), CAM)
        poly(place(_rect(-9.4, 0.6, -7.6, 13.4)), CAM_SHADE, outline="")  # side bevels
        poly(place(_rect(7.6, 0.6, 9.4, 13.4)), CAM_SHADE, outline="")
        poly(place([(-12, 13.5), (12, 13.5), (12, 15.6), (10.5, 16.8), (-10.5, 16.8),
                    (-12, 15.6)]), CAM_SHADE)                            # sun shield
        poly(place(_rect(-10.5, 15.3, 10.5, 16.1)), CAM, outline="")
        poly(place(_circle(0, 7, 6.0, 18)), CAM_SHADE)                   # lens bezel
        poly(place(_circle(0, 7, 4.7, 16)), CAM_DARK)
        if blink:
            poly(place(_circle(0, 7, 3.6, 14)), CAM_MID, outline="")     # shutter closed
            poly(place(_rect(-3.4, 6.7, 3.4, 7.3)), CAM_DARK, outline="")
        else:
            poly(place(_circle(0, 7, 3.4, 14)), LENS_IN, outline="")
            poly(place(_circle(0, 7, 1.7, 10)), CAM_DARK, outline="")
            poly(place(_circle(1.6, 8.6, 1.3, 8)), GLASS, outline="")    # glint
            poly(place(_rect(2.0, 9.0, 2.8, 9.8)), CAM_HI, outline="")
        for ix in (-2.6, 0, 2.6):                                        # little IR lamps
            poly(place(_rect(ix - 0.5, 1.2, ix + 0.5, 2.2)), CAM_DARK, outline="")
        poly(place(_circle(7.0, 11.4, 1.9, 10)), CAM_DARK, outline="")   # status light
        poly(place(_circle(7.0, 11.4, 1.3, 8)), led, outline="")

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
