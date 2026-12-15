"""Sir Whiskers the knight kitten: a tiny armoured kitten that patrols the bottom of the screen.

A second Custodia character with the same job (and the same public API) as the ostrich in
mascot.py. It walks upright on two armoured boots, wears a breastplate, pauldrons, gauntlets
and a short cape, carries a small sword and has a pink bow by one ear. It lives in its own
borderless window whose background colour is transparent on Windows, and everything is drawn
with Tk canvas shapes (no image files) at about 20 frames per second.

Moods:
  wander  - strolls to a random spot, stops and does knightly things: salutes, polishes the
            blade, practises a few swings, plants the sword and leans on it, fixes its bow,
            yawns, sits down with the sword across its lap (and naps if nothing happens)
  patrol  - a scan is running: marches with the softly glowing sword held up
  stare   - CPU is very busy: stops, sword at the ready, and stares at you
  run     - an alert fired: charges across the screen, sword raised, with a speech bubble
Click it to show/hide the widget; hover it for a quick stats bubble (it looks at the cursor);
right-click for the menu. Grab it and drag to pick it up by the back of its armour: it dangles
and kicks, waves the sword and protests, and when let go it twists in the air like any cat,
lands on both boots with a clank, shakes itself, fixes its bow, harrumphs and glares at the
cursor before getting back to work.
"""
import math
import random
import sys
import time
import tkinter as tk

from custodia.mascot import (BUBBLE, BUBBLE_EDGE, DRAG_START, DUST, FONT, FPS_MS, GRAVITY, KEY,
                             SHADOW, TEXT, _circle, _ellipse, _lerp, _rotate, _smooth, _taper,
                             fullscreen_app_running, work_area)

OUT = "#3f2a1c"            # warm dark outline
COAT = "#f6a550"           # orange tabby
COAT_HI = "#ffc680"
COAT_DARK = "#d8782a"      # stripes
COAT_FAR = "#d98a3d"
CREAM = "#fff3e0"
CREAM_SH = "#f1d9bb"
PINK = "#ff8fb0"           # nose, ears
PINK_DARK = "#e0668c"
BOW = "#ff6fa8"
BOW_HI = "#ffc4dc"
BOW_SH = "#d9487f"
BLUSH = "#ff9c80"
EYE = "#2a1a12"
IRIS = "#8ccf4d"
IRIS_HI = "#c5ee7c"
WHITE = "#ffffff"
MOUTH = "#7a2f3a"
TONGUE = "#ff8ea3"
STEEL = "#d3dae4"
STEEL_HI = "#ffffff"
STEEL_SH = "#9aa6b6"
STEEL_FAR = "#aab3c1"
STEEL_DK = "#6d7888"
GOLD = "#edb93c"
GOLD_SH = "#b9831c"
CAPE = "#4f7fd6"
CAPE_SH = "#3a60ad"
CAPE_HI = "#86aaf0"
LEATHER = "#7a4a2a"
BLADE = "#eef2f7"
BLADE_SH = "#aab4c2"
GLOW = "#59d2ff"
GLOW_HI = "#c9f1ff"
SPARK = "#ffd75e"

ZOOM = 1.25               # model units -> pixels at scale 1
DRAG_MODES = ("held", "fall", "land")
HELD_QUIPS = ("Unhand me, villain!", "I am a knight!", "Mrrp!", "Put me down!", "Hey!",
              "This is undignified!", "Not the cape!", "I shall tell the king!")
SHAKE_QUIPS = ("My armour is rattling!", "Dizzy…", "Mrrrow!")
FALL_QUIPS = ("Mraaow!", "For honour!", "Eep!")
LAND_QUIPS = ("Hmph.", "Rude.", "I meant to do that.", "A knight always lands on his feet.",
              "No treats for you.")

# ---- skeleton (model units: x forward, y up from the ground) ----
HIP_Y = 20.0              # standing hip height; the body pivots at the hip
THIGH, SHIN = 10.0, 10.5
TOE = 7.0                 # ankle to boot tip
WALK_STRIDE, RUN_STRIDE = 25.0, 52.0
WALK_DUTY, RUN_DUTY = 0.62, 0.36
UPPER, FORE = 7.5, 7.5    # arm bones
REACH = UPPER + FORE - 0.3
SH_NEAR, SH_FAR = (-1.0, 18.0), (3.5, 18.5)     # shoulders, body-local (hip at 0,0)
NECK = (1.0, 22.0)
SCRUFF = (-6.0, 21.5)     # back of the armour collar: where it is held
CAPE_ROOT = (-6.0, 20.5)
TAIL_ROOT = (-6.5, 1.0)
HEAD_RX, HEAD_RY = 19.0, 16.0
LIFT_HELD = 15.0
BLADE_LEN = 27.0
SIT_Y = 6.8

# ---- static armour geometry, body-local ----
PELVIS = _ellipse(0, 1.5, 8.5, 6.2, 0, 14)
FAULD = [(-9.6, -2.8), (-8.6, 5.6), (9.2, 5.6), (10.6, -2.8), (5.5, -3.6), (0, -3.2), (-5, -3.6)]
TABARD = [(1.5, 5.0), (8.4, 5.0), (8.8, -6.0), (5.2, -8.6), (1.6, -6.0)]
CUIRASS = [(-8.6, 4.2), (-10.2, 11.5), (-8.6, 19.5), (-3.0, 23.2), (4.5, 23.2), (9.6, 19.5),
           (12.0, 12.5), (10.4, 4.6), (1.0, 3.2)]
CUIRASS_SH = [(-8.0, 5.5), (-9.0, 12), (-7.4, 18.6), (-4.4, 18.4), (-5.4, 12), (-4.8, 5.4)]
EMBLEM = (_ellipse(4.6, 11.2, 2.1, 1.7, 0, 10), _circle(2.5, 13.5, 0.95, 7),
          _circle(4.6, 14.6, 0.95, 7), _circle(6.7, 13.5, 0.95, 7))

# everything the pose is made of; each value is eased towards its goal every frame
POSE = dict(
    by=HIP_Y, lean=0.0, sit=0.0, march=0.0, wide=0.0,
    hox=1.5, hoy=15.0, roll=0.0, lx=0.45, ly=0.0, gx=0.0, gy=0.0,
    ear=0.0, lid=0.0, slant=0.0, happy=0.0, pup=1.0, mouth=0.0, tongue=0.0,
    sgx=7.0, sgy=-8.0, sang=28.0,            # sword grip (from the near shoulder) and angle
    fhx=1.0, fhy=-12.5, fbl=0.0, fbd=12.0, fbow=0.0,   # free hand
    tlift=42.0, tcurl=75.0, tswish=9.0, tfreq=1.7, tpuff=0.0,
    cape=0.0, bowwig=0.0, glow=0.0, fluff=0.0,
)
FAST = dict(lid=20.0, mouth=13.0, sgx=13.0, sgy=13.0, sang=13.0, fbd=20.0, ear=13.0, lx=10.0,
            ly=10.0, gx=12.0, gy=12.0, bowwig=20.0, tongue=14.0, fbow=10.0, fbl=10.0)
IDLES = (("look", 3.0), ("salute", 2.0), ("polish", 2.0), ("swings", 1.6), ("lean", 2.2),
         ("bow", 1.6), ("yawn", 1.2), ("sit", 2.2))
IDLE_SECONDS = dict(look=(2.5, 5.0), salute=(3.3, 3.3), polish=(6.2, 6.2), swings=(3.7, 3.7),
                    lean=(5.0, 8.0), bow=(3.5, 3.5), yawn=(2.8, 2.8), sit=(5.0, 9.0),
                    nap=(18.0, 34.0))
NAP_AFTER = 75.0          # seconds of peace and quiet before it may doze off
LAND_END = 4.7


def _ik(ax, ay, bx, by, l1, l2, side):
    """Two-bone IK from a to b. side=+1 puts the joint to the left of a->b (a knee that
    bends forwards), -1 to the right (an elbow that bends back and down)."""
    dx, dy = bx - ax, by - ay
    d = max(1e-3, min(math.hypot(dx, dy), l1 + l2 - 0.01))
    a = (l1 * l1 - l2 * l2 + d * d) / (2 * d)
    h = math.sqrt(max(l1 * l1 - a * a, 0.0))
    return (ax + a * dx / d - side * dy / d * h, ay + a * dy / d + side * dx / d * h)


def _env(t, t0, t1, rise=0.4, fall=0.4):
    """0 -> 1 -> 0 envelope: eases in after t0 and out before t1."""
    return _smooth((t - t0) / rise) * _smooth((t1 - t) / fall)


def _star(cx, cy, r, rot=0.0):
    pts = []
    for i in range(8):
        a = rot + math.pi * i / 4
        rr = r if i % 2 == 0 else r * 0.36
        pts.append((cx + rr * math.cos(a), cy + rr * math.sin(a)))
    return pts


def _head_shape():
    """Big round kitten head with a fluffy cheek tuft on each side."""
    pts = []
    for i in range(30):
        a = 2 * math.pi * i / 30
        f = 1.0
        for a0 in (math.radians(203), math.radians(337)):
            dd = (a - a0) / 0.2
            f += 0.13 * math.exp(-dd * dd)
        y = HEAD_RY * f * math.sin(a)
        if y > 0:
            y *= 0.95
        pts.append((HEAD_RX * f * math.cos(a), y))
    return pts


HEAD_SHAPE = _head_shape()


class Cat:
    def __init__(self, app, scale: float = 1.0, topmost: bool = True, x=None, direction=None):
        self.app = app
        self.k = app.s * scale
        k = self.k
        self.z = k * ZOOM
        self.W, self.H = int(190 * k), int(198 * k)
        self._clock = time.monotonic
        self.win = tk.Toplevel(app.root)
        self.win.title("Custodia knight kitten")
        self.win.overrideredirect(True)
        self.win.attributes("-topmost", bool(topmost))
        self.win.configure(bg=KEY)
        if sys.platform == "win32":
            self.win.attributes("-transparentcolor", KEY)
        self.c = tk.Canvas(self.win, width=self.W, height=self.H, bg=KEY,
                           highlightthickness=0, bd=0, cursor="hand2")
        self.c.pack()
        self.c.bind("<ButtonPress-1>", self._on_press)
        self.c.bind("<B1-Motion>", self._on_motion)
        self.c.bind("<ButtonRelease-1>", self._on_release)
        self.c.bind("<Button-3>", app._show_menu)
        self.c.bind("<Enter>", lambda e: setattr(self, "hover", True))
        self.c.bind("<Leave>", lambda e: setattr(self, "hover", False))

        self.left, self.top, self.right, self.bottom = work_area(app.root)
        self.wy = float(self.bottom)     # screen y of the window's bottom edge
        lo, hi = self._limits()
        self.x = min(max(x, lo), hi) if x is not None else random.uniform(lo, hi)
        self.dir = direction or random.choice((-1, 1))
        self.phase = 0.0        # step cycles walked so far (driven by distance covered)
        self.amp = 0.0          # 0 = standing, 1 = full stride
        self.mode = "stand"
        now = self._clock()
        self.until = now + 1.5
        self.target = None
        self.speed = 0.0
        self.vel = 0.0
        self.peek = False       # watching the cursor while idle
        self.idle = "look"
        self.stand_t0 = now
        self._queue = []        # idle actions to do next
        self._quiet_since = now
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
        self.p = dict(POSE)
        self.runb = 0.0         # 0 = walking gait, 1 = running gait
        self.shake = 0.0        # shaking itself off
        self.tail = self.tail_v = 0.0     # tail / cape spring (degrees) and its speed
        self._bob_prev = 0.0
        self._vel_prev = 0.0
        self._blink_at = now + 3.0
        self._blink_len = 0.13
        self._flick_at = now + 4.0
        self._flick_ear = 0
        self._last = now
        self._last_geom = None
        self._px = int(self.x - self.W / 2)
        self._next_fs_check = 0.0
        self._tips = []         # recent sword-tip positions, for the swoosh
        self._sk = None
        # grab and drag
        self._press = None
        self.dragging = False
        self.drag_t0 = 0.0
        self.grab = (0.0, 0.0)
        self._pivot = (self.W / 2, self.H / 2)
        self._cursor = (0, 0)
        self._lost_since = None
        self.fvx = self.fvy = 0.0
        self.wvx = self.wvy = 0.0
        self._wprev = (self.x, self.wy)
        self.swing = self.swing_v = 0.0
        self.lag = self.lag_v = 0.0
        self.lift = 0.0
        self.squash = 0.0
        self.dangle = 0.0
        self.kick_ph = 0.0
        self.kick_amp = 0.0
        self._burst_until = 0.0
        self._next_burst = 0.0
        self.spin = 0.0         # mid-air twist (degrees)
        self.spin_t0 = 0.0
        self.spin_len = 0.0
        self.spin_dir = 1.0
        self.land_t0 = 0.0
        self.land_s = 0.0
        self.dust_t0 = -100.0
        self.dust_s = 0.0
        self._glaring = False
        self.quip_text = ""
        self.quip_until = 0.0
        self._next_quip = 0.0
        self._skeleton(now)
        self._place()
        self._frame()

    # ---------- public hooks ----------
    def alarm(self, text: str, seconds: float = 5.0):
        self.alarm_text = text
        self.alarm_until = self._clock() + seconds

    def say(self, text: str, seconds: float = 4.0):
        """Show a speech bubble without changing what the kitten is doing."""
        self.say_text = text
        self.say_until = self._clock() + seconds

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

    def _stand(self, now, seconds=None, idle=None, peek=None):
        self.mode, self.target, self.speed = "stand", None, 0.0
        if idle is None:
            if now - self._quiet_since > NAP_AFTER and random.random() < 0.6:
                idle = "nap"
            else:
                r = random.uniform(0, sum(w for _, w in IDLES))
                for idle, w in IDLES:
                    r -= w
                    if r <= 0:
                        break
        if seconds is None:
            seconds = random.uniform(*IDLE_SECONDS[idle])
        self.idle = idle
        self.until = now + seconds
        self.stand_t0 = now
        self.peek = (random.random() < 0.45) if peek is None else peek
        if idle == "nap":
            self._queue = ["yawn"]
            self._quiet_since = now + seconds

    def _think(self, now):
        k = self.k
        busy = self.alarm_until > now or self.cpu_high or self.scanning
        if busy or self.hover:
            self._quiet_since = now
        if self.alarm_until > now:
            if self.mode != "run":
                self.mode = "run"
                lo, hi = self._limits()
                self.target = lo if self.x - lo > hi - self.x else hi
            if self.target is None:
                lo, hi = self._limits()
                self.target = lo if abs(self.x - hi) < 5 else hi
            self.speed = 165
            return
        if self.cpu_high:
            self.mode, self.target, self.speed = "stare", None, 0.0
            return
        if self.scanning:
            if self.mode != "patrol" or self.target is None:
                self.mode = "patrol"
                self.target = self._pick_target(80 * k)
            self.speed = 25
            return
        if self.mode in ("run", "stare", "patrol"):
            self._queue = []
            self._stand(now, 1.5, "look", False)
        if self.mode == "walk" and self.target is None:
            self._stand(now)
        if self.mode == "stand":
            if self.hover:
                if self.idle == "nap":      # woken up
                    self._queue = []
                    self._stand(now, 3.0, "sit", True)
                self.until = max(self.until, now + 0.7)
            if now >= self.until:
                if self._queue:
                    self._stand(now, idle=self._queue.pop(0))
                elif self.idle != "look" and random.random() < 0.3:
                    self._stand(now, idle="look")
                elif self.idle == "look" and random.random() < 0.25:
                    self._stand(now)
                else:
                    self.mode = "walk"
                    self.target = self._pick_target(120 * k)
                    self.speed = 38

    # ---------- grab and drag ----------
    def _on_press(self, e):
        self._press = (e.x_root, e.y_root)
        self.dragging = False

    def _on_motion(self, e):
        if self._press is None:
            return
        self._cursor = (e.x_root, e.y_root)
        now = self._clock()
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
            self._drop(self._clock())
        else:
            self._quiet_since = self._clock()
            self.app.toggle_widget()

    def _quip(self, options, seconds):
        choices = [q for q in options if q != self.quip_text] or list(options)
        self.quip_text = random.choice(choices)
        self.quip_until = self._clock() + seconds

    def _pick_up(self, now):
        self.dragging = True
        self.mode, self.target, self.speed, self.vel = "held", None, 0.0, 0.0
        self._queue = []
        self.drag_t0 = now
        self._lost_since = None
        self.spin = 0.0
        left, top = int(self.x - self.W / 2), int(self.wy - self.H)
        self.grab = (self._cursor[0] - left, self._cursor[1] - top)
        self._pivot = self.grab
        self.kick_amp = 1.0
        self._next_burst = now + random.uniform(3.0, 6.0)
        self._wprev = (self.x, self.wy)
        if random.random() < 0.75:
            self._quip(HELD_QUIPS, 1.9)
        self._next_quip = now + random.uniform(3.5, 7.0)
        try:
            self.c.configure(cursor="fleur")
        except tk.TclError:
            pass

    def _scruff(self):
        """Where the back of the collar is on the canvas (before any swing)."""
        sk = self._sk
        sx, sy = self._body_pt(sk, SCRUFF)
        return self.W / 2 + self.dir * sx * self.z, self.H - 4 * self.k - sy * self.z

    def _follow(self, now):
        """Keep the grab point under the cursor; it slides to the collar just after pickup."""
        if self.mode != "held":
            return
        w = _smooth((now - self.drag_t0) / 0.3)
        sx, sy = self._scruff()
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
        # enough air time for the classic cat twist?
        g = GRAVITY * k
        t_fall = (-self.fvy + math.sqrt(self.fvy * self.fvy + 2 * g * rem)) / g
        self.spin = 0.0
        self.spin_t0 = now
        self.spin_len = min(0.5, t_fall - 0.13) if t_fall >= 0.34 else 0.0
        self.spin_dir = -self.dir if self.fvx * self.dir > 120 * k else self.dir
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
        self.spin = 0.0
        self._glaring = False
        self._quiet_since = now

    def _button_lost(self, now):
        """Windows can swallow the button-up (e.g. a focus change mid-drag). Check the
        real button state so the kitten is never left stuck to the cursor."""
        if sys.platform != "win32":
            return False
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
            goal = min(1.0, 0.3 + 0.7 * frantic + 0.5 * burst + sp / 1500)
            self.kick_amp += (goal - self.kick_amp) * min(1.0, dt * 5)
            self.kick_ph += (1.2 + 4.4 * frantic + 3.0 * burst + min(3.0, sp / 400)) * dt
            if now >= self._next_quip:
                self._next_quip = now + random.uniform(4.0, 8.0)
                if random.random() < 0.55:
                    self._quip(HELD_QUIPS, 1.9)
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
            if self.spin_len > 0:
                self.spin = 360.0 * self.spin_dir * _smooth((now - self.spin_t0) / self.spin_len)
                if now - self.spin_t0 >= self.spin_len:
                    self.spin, self.spin_len = 0.0, 0.0
            if rem <= 0:
                self._land(now, min(1.0, max(0.3, self.fvy / (1100 * k))))
            else:
                # reach the legs down just before touching the ground
                t_hit = rem / self.fvy if self.fvy > 0 else 1.0
                w = _smooth(1 - t_hit / 0.16)
                high = 36.0 if self.spin_len > 0 else LIFT_HELD - 3
                lift_goal, lift_rate = _lerp(high, 1.0, w), 9 + 40 * w
                dangle_goal = 1 - w
                self.kick_ph += 9 * dt
        if self.mode == "land":
            t, s = now - self.land_t0, self.land_s
            # knees take the impact, a little rebound, then settle
            if t < 0.09:
                dip = -7.5 * s * math.sin(math.pi / 2 * t / 0.09)
            elif t < 0.36:
                dip = _lerp(-7.5 * s, 1.6 * s, _smooth((t - 0.09) / 0.27))
            elif t < 0.56:
                dip = 1.6 * s * (1 - _smooth((t - 0.36) / 0.2))
            else:
                dip = 0.0
            self.lift = dip
            self.squash = 0.14 * dip / 7.5 if dip < 0 else 0.03 * dip / 1.6
            if t >= 3.3 and not self._glaring:
                self._glaring = True
                try:
                    ptr_x, _ = self.win.winfo_pointerxy()
                    if abs(ptr_x - self.x) > 12 * k:
                        self.dir = 1 if ptr_x > self.x else -1
                except tk.TclError:
                    pass
                self._quip(LAND_QUIPS, 1.5)
            if t >= LAND_END or (t > 0.6 and self.alarm_until > now):
                self.lift = self.squash = 0.0
                self._stand(now, random.uniform(1.2, 2.5), "look", False)
        else:
            self.lift += (lift_goal - self.lift) * min(1.0, dt * lift_rate)
            self.squash = 0.0
        self.dangle += (dangle_goal - self.dangle) * min(1.0, dt * (10 if dangle_goal else 22))
        if self.mode == "fall" and dangle_goal < self.dangle:
            self.dangle = dangle_goal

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
        self.lag = max(-9.0, min(9.0, self.lag + self.lag_v * dt))

    def _frame(self):
        if not self.alive:
            return
        self._step(self._clock())
        self.win.after(FPS_MS, self._frame)

    def _step(self, now):
        dt = min(max(now - self._last, 0.0), 0.1)
        self._last = now

        if now >= self._next_fs_check:
            self._next_fs_check = now + 2.0
            busy = fullscreen_app_running()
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
            if self.mode in ("fall", "land"):
                self._pivot = self._scruff()
            if not self.hidden:
                self._place()
                self._draw(now)
            return
        self.wy = float(self.bottom)
        self._wprev = (self.x, self.wy)
        self.wvx = self.wvy = self.swing = self.swing_v = self.lag = self.lag_v = 0.0
        self.lift = self.squash = self.dangle = self.spin = 0.0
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
            self.phase = WALK_DUTY * 0.5
        self.runb += ((1.0 if self.mode == "run" else 0.0) - self.runb) * min(1.0, dt * 6)
        # The step cycle follows the whole pixels the window really moved, so a planted
        # boot stays exactly where it is on the screen.
        px = int(self.x - self.W / 2)
        stride = _lerp(WALK_STRIDE, RUN_STRIDE, self.runb) * self.z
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

    def _place(self):
        geom = f"{self.W}x{self.H}+{int(self.x - self.W / 2)}+{int(self.wy - self.H)}"
        if geom != self._last_geom:
            self.win.geometry(geom)
            self._last_geom = geom

    def _gaze(self):
        """Direction from the head to the mouse pointer, each axis in -1..1 (x = forwards)."""
        try:
            ptx, pty = self.win.winfo_pointerxy()
        except tk.TclError:
            return 0.0, 0.0
        hx, hy = self._sk["head"]
        sx = self.x + self.dir * hx * self.z
        sy = self.wy - 4 * self.k - hy * self.z
        r = 130 * self.k
        return (max(-1.0, min(1.0, (ptx - sx) * self.dir / r)), max(-1.0, min(1.0, (sy - pty) / r)))

    def _watch(self, g, amount=1.0):
        gx, gy = self._gaze()
        g["lx"] = max(-0.6, min(0.75, 0.8 * gx)) * amount + g["lx"] * (1 - amount)
        g["ly"] = 0.9 * gy * amount + g["ly"] * (1 - amount)
        g["gx"], g["gy"] = 1.1 * gx * amount, 1.0 * gy * amount

    def _animate(self, now, dt):
        """Work out the pose this frame wants, and ease towards it."""
        mode = self.mode
        g = dict(POSE)
        sk = self._sk
        shx, shy = sk["sn"]          # near shoulder last frame (for sword poses fixed in space)
        hipx, hipy = sk["hip"]
        shake = 0.0
        rate = 9.0
        # idle life: the head wanders a little and the tail swishes
        s = math.sin(now * 0.8)
        look = 0.42 + 0.3 * math.copysign(_smooth(abs(s) * 1.5), s)

        def plant(w, x):
            """Sword stood on its tip in front, hand on the grip."""
            g["sgx"] = _lerp(g["sgx"], hipx + x - shx, w)
            g["sgy"] = _lerp(g["sgy"], BLADE_LEN + 3.4 - shy, w)
            g["sang"] = _lerp(g["sang"], -90.0, w)

        def lap(w):
            """Sitting on the ground, sword across the lap."""
            g["by"] = _lerp(g["by"], SIT_Y, w)
            g["sit"] = w
            g["sgx"] = _lerp(g["sgx"], hipx + 5.5 - shx, w)
            g["sgy"] = _lerp(g["sgy"], hipy + 6.3 - shy, w)
            g["sang"] = _lerp(g["sang"], 4.0, w)
            g["fbl"], g["fbd"] = w, 7.0
            g["lean"] = -4 * w
            g["tlift"], g["tcurl"] = _lerp(g["tlift"], 4.0, w), _lerp(g["tcurl"], 80.0, w)

        if mode == "stand":
            it = now - self.stand_t0
            idle = self.idle
            g["lx"] = look
            if idle == "salute":
                w1 = _smooth((it - 0.3) / 0.45) * _smooth((3.2 - it) / 0.4)
                w2 = _smooth((it - 1.8) / 0.3) * _smooth((3.0 - it) / 0.4)
                g["sgx"], g["sgy"] = _lerp(7, 13.5, w1) - 3 * w2, _lerp(-8, 3.5, w1) - 12 * w2
                g["sang"] = _lerp(28, 72, w1) - 108 * w2
                g["ly"], g["lx"] = 0.5 * w1 - 0.9 * w2, 0.5
                g["lean"] = -3 * w1 + 9 * w2
                g["lid"] = g["happy"] = 1.0 if w2 > 0.5 else 0.0
                g["tlift"] = 42 + 30 * w1
                g["fhx"], g["fhy"] = 1 - 3 * w1, -12.5 + 2 * w1
            elif idle == "polish":
                w = _env(it, 0.3, 5.9)
                g["sgx"], g["sgy"] = _lerp(7, 4.5, w), _lerp(-8, -6.5, w)
                g["sang"] = _lerp(28, 9, w)
                g["fbl"] = w
                g["fbd"] = 14 + 7.5 * math.sin(2 * math.pi * 1.25 * it)
                done = _smooth((it - 4.9) / 0.3)
                g["lx"], g["ly"] = _lerp(look, 0.62, w), -0.75 * w * (1 - done)
                g["gy"] = -0.8 * w * (1 - done)
                g["tongue"] = 0.7 * w * (1 - done)
                g["lean"] = 4 * w
                if done > 0:
                    g["fbl"] = w * (1 - done)
                    g["sang"] = _lerp(9, 50, done * w)
                    g["sgx"], g["sgy"] = _lerp(4.5, 11, done * w), _lerp(-6.5, -3, done * w)
                    g["lid"] = g["happy"] = 1.0 if 5.1 < it < 5.8 else 0.0
            elif idle == "swings":
                u = (it - 0.4) % 0.95
                on = 0.4 <= it < 0.4 + 3 * 0.95
                if on:
                    if u < 0.45:
                        w = _smooth(u / 0.4)
                        g["sgx"], g["sgy"], g["sang"] = _lerp(7, 2, w), _lerp(-8, 5, w), _lerp(28, 128, w)
                        g["lean"] = -5 * w
                    else:
                        w = _smooth((u - 0.45) / 0.12)
                        back = _smooth((u - 0.8) / 0.15)
                        g["sgx"] = _lerp(_lerp(2, 12.5, w), 7, back)
                        g["sgy"] = _lerp(_lerp(5, -6, w), -8, back)
                        g["sang"] = _lerp(_lerp(128, -28, w), 28, back)
                        g["lean"] = 10 * w * (1 - back)
                        g["mouth"] = 0.35 * w * (1 - back)
                    g["slant"], g["lid"], g["ear"] = 0.6, 0.12, 0.3
                    g["lx"], g["wide"] = 0.6, 1.0
                    g["tlift"], g["tpuff"] = 60, 0.25
                    g["fhx"], g["fhy"] = -4, -10
            elif idle == "lean":
                w = _env(it, 0.3, self.until - self.stand_t0 - 0.2, 0.5, 0.5)
                plant(w, 14.5)
                g["lean"] = 9 * w
                g["fbl"], g["fbd"] = w, -1.0
                g["tswish"], g["tfreq"] = 16, 2.0
                g["hoy"] = 15 - 1.0 * w
                g["roll"] = 5 * w * math.sin(now * 0.7)
                if self.peek:
                    self._watch(g, w)
            elif idle == "bow":
                w = _env(it, 0.3, 3.2)
                g["fbow"] = w
                g["bowwig"] = w * math.sin(2 * math.pi * 2.4 * it)
                g["ly"], g["gy"], g["lx"] = 0.45 * w, 0.9 * w, 0.4
                g["sang"], g["sgx"] = _lerp(28, -15, w), _lerp(7, 5, w)
                g["roll"] = -4 * w
                g["mouth"] = 0.0
                g["lid"] = 0.3 * w
            elif idle == "yawn":
                w = _env(it, 0.4, 2.3, 0.5, 0.4)
                g["mouth"], g["lid"], g["ear"] = w, 1.0 if w > 0.35 else 0.0, 0.55 * w
                g["tongue"] = 0.6 * w
                g["hoy"], g["ly"], g["roll"] = 15 + 1.5 * w, 0.5 * w, 3 * w
                g["lean"] = -5 * w
                g["fhx"], g["fhy"] = 1 + 6 * w, -12.5 + 14 * w       # paw politely to the mouth
                g["tlift"] = 42 + 25 * w
            elif idle in ("sit", "nap"):
                w = _smooth(it / 0.6) * _smooth((self.until - now) / 0.6)
                lap(w)
                if idle == "nap":
                    zz = _smooth((it - 1.5) / 1.2) * w
                    g["lid"] = 1.0 if zz > 0.3 else 0.4 * w
                    g["hoy"] = 15 - 3.2 * zz + 0.7 * zz * math.sin(now * 1.3)
                    g["ly"], g["lx"], g["roll"] = -0.7 * zz, 0.5, -7 * zz
                    g["ear"] = 0.25 * zz
                    g["tswish"], g["tfreq"] = 3, 0.8
                    g["lean"] = -4 * w + 7 * zz
                else:
                    g["tswish"], g["tfreq"] = 14, 1.5
                    if self.peek:
                        self._watch(g, w)
                        g["roll"] = 7 * w * math.sin(now * 0.6)
                    if 2.2 < it < 3.0:          # slow, contented blink
                        g["lid"] = g["happy"] = 1.0
            else:
                if self.peek and it > 0.6 and now < self.until - 0.4:
                    self._watch(g)
                g["sang"] = 28 + 4 * math.sin(now * 1.1)
            if self.hover and idle != "polish":
                self._watch(g)
                g["lid"] = min(g["lid"], 0.0) if idle != "nap" else g["lid"]
                g["happy"] = 0.0
        elif mode == "walk":
            g["lx"] = look
            g["sang"] = 30 + 4 * math.sin(4 * math.pi * self.phase)
            g["lean"] = 2.0
            if self.hover:
                self._watch(g)
        elif mode == "patrol":
            # on patrol: marching, sword up and softly glowing, eyes sweeping
            g["march"], g["glow"] = 1.0, 1.0
            g["sgx"], g["sgy"], g["sang"] = 13.0, -3.0, 58 + 3 * math.sin(now * 2.0)
            g["lx"], g["gx"] = 0.45 + 0.3 * math.sin(now * 1.4), 0.9 * math.sin(now * 1.4)
            g["slant"], g["lid"] = 0.25, 0.08
            g["fhx"], g["fhy"] = -3, -11
            g["tlift"], g["tcurl"] = 62, 55
            if self.hover:
                self._watch(g)
        elif mode == "stare":
            g["wide"] = 1.0
            g["sgx"], g["sgy"], g["sang"] = 11.0, -4.5, 40 + 2 * math.sin(now * 3)
            g["lx"], g["ly"] = 0.0, 0.0
            self._watch(g, 0.5)
            g["lx"] *= 0.4
            g["ear"], g["slant"], g["lid"], g["pup"] = 0.8, 0.7, 0.18, 0.6
            g["roll"] = 3 * math.sin(now * 0.7)
            g["tswish"], g["tfreq"], g["tlift"], g["tpuff"] = 24, 4.2, 25, 0.3
            g["fhx"], g["fhy"] = 5, -7
            g["lean"] = 3
        elif mode == "run":
            g["lean"] = 16.0
            g["sgx"], g["sgy"], g["sang"] = 13.5, 0.5, 44 + 5 * math.sin(4 * math.pi * self.phase)
            g["hox"], g["hoy"] = 0.5, 15.5
            g["lx"], g["ear"], g["pup"] = 0.62, 0.7, 1.25
            g["mouth"] = 0.55 + 0.2 * math.sin(now * 9)
            g["slant"] = 0.35
            g["tlift"], g["tcurl"], g["tpuff"], g["tswish"] = 8, 25, 1.0, 5
            g["cape"] = -62.0
            g["fhx"], g["fhy"] = -7, -6
            g["fluff"] = 0.6
        elif mode == "held":
            ht = now - self.drag_t0
            kick = self.kick_amp * math.sin(2 * math.pi * self.kick_ph)
            g["lean"] = 20 + 4 * kick
            g["hox"], g["hoy"] = 2.5 + self.dir * self.lag * 0.3, 13.0
            # the sword waves about, the free paw flails
            g["sang"] = 55 + 42 * math.sin(now * 5.2) * (0.35 + 0.65 * self.kick_amp)
            g["sgx"], g["sgy"] = 11 + 2 * math.sin(now * 5.2 + 1), -1 + 4 * math.sin(now * 3.1)
            g["fhx"] = 8 + 4 * math.sin(now * 6.3)
            g["fhy"] = -5 + 5 * math.sin(now * 4.4 + 1) * (0.4 + 0.6 * self.kick_amp)
            g["ear"], g["pup"] = 0.75, 1.2
            front = 3.4 < ht % 5.6 < 4.6
            if front:
                self._watch(g)
                g["slant"], g["lid"] = 0.6, 0.15
            else:
                sw = math.sin(ht * 1.15 - 0.4)
                g["lx"] = 0.35 + 0.35 * math.copysign(_smooth(abs(sw) * 1.6), sw)
                g["ly"] = -0.5
                g["gy"] = -0.8
            g["mouth"] = 0.5 if self.quip_until > now else 0.12
            g["roll"] = 7 * math.sin(now * 2.1)
            g["tlift"], g["tcurl"], g["tpuff"] = -55, -45, 0.8
            g["tswish"], g["tfreq"] = 20, 3.4
            g["cape"] = 12 * math.sin(now * 4)
            g["fluff"] = 1.0
        elif mode == "fall":
            g["lean"] = 6.0
            g["sgx"], g["sgy"], g["sang"] = 9.0, 9.0, 75.0
            g["fhx"], g["fhy"] = -9.0, 8.0
            g["ear"], g["pup"], g["mouth"] = 0.9, 1.3, 0.7
            g["lx"], g["ly"], g["gy"] = 0.55, -0.6, -1.0
            g["tlift"], g["tcurl"], g["tpuff"] = 70, 20, 1.0
            g["cape"] = 95.0
            g["fluff"] = 1.0
            rate = 12.0
        elif mode == "land":
            t = now - self.land_t0
            if t < 0.55:
                g["lean"] = 12 * (1 - _smooth(t / 0.5))
                g["wide"] = 1.0
                g["sgx"], g["sgy"], g["sang"] = 12.0, -6.0, -8.0
                g["fhx"], g["fhy"] = -9.0, -6.0
                g["ear"], g["pup"] = 0.8, 1.2
                g["hoy"] = 15 - 2.5 * self.land_s * (1 - _smooth(t / 0.4))
                g["tlift"], g["tpuff"] = 75, 1.0
                g["cape"] = 40 * (1 - _smooth(t / 0.5))
                g["fluff"] = 1.0
                rate = 14.0
            elif t < 1.2:
                # shake it off: armour rattles
                shake = math.sin(math.pi * (t - 0.55) / 0.65)
                g["lid"], g["ear"] = 1.0, 0.4
                g["tpuff"], g["fluff"] = 0.6, 0.6
            elif t < 2.75:
                # fix the bow, eyes shut, very dignified
                w = _env(t, 1.2, 2.75, 0.3, 0.3)
                g["fbow"] = w
                g["bowwig"] = w * math.sin(2 * math.pi * 2.6 * t)
                g["lid"] = 1.0 if w > 0.3 else 0.0
                g["ly"], g["roll"] = 0.3 * w, -4 * w
                g["sang"], g["sgx"] = _lerp(28, -18, w), 5.0
                g["tswish"], g["tfreq"] = 18, 3.0
            elif t < 3.3:
                # harrumph
                w = _env(t, 2.75, 3.3, 0.15, 0.2)
                g["lean"] = -7 * w
                g["hoy"] = 15 + 1.5 * w
                g["lid"], g["ly"], g["lx"] = 1.0, 0.5 * w, 0.55
                g["ear"] = 0.3
                g["sang"] = 15
            else:
                # glare at whoever did that
                self._watch(g)
                g["slant"], g["lid"], g["ear"], g["pup"] = 0.8, 0.2, 0.6, 0.7
                g["sgx"], g["sgy"], g["sang"] = 12.0, -4.0, 22.0
                g["wide"] = 0.6
                g["fhx"], g["fhy"] = -5, -8                         # paw on hip
                g["tswish"], g["tfreq"], g["tlift"] = 24, 4.0, 25
                g["lean"] = 4

        # blinks and ear flicks happen whatever else is going on
        if now >= self._blink_at:
            g["lid"] = 1.0
            if now >= self._blink_at + self._blink_len:
                slow = random.random() < 0.2 and mode == "stand"
                self._blink_len = 0.55 if slow else 0.13
                self._blink_at = now + random.uniform(2.5, 6.0)
        if now >= self._flick_at + 0.22:
            self._flick_at = now + random.uniform(2.5, 7.0)
            self._flick_ear = random.randrange(2)

        p = self.p
        for key, goal in g.items():
            p[key] += (goal - p[key]) * min(1.0, dt * FAST.get(key, rate))
        self.shake += (shake - self.shake) * min(1.0, dt * 14)

        # tail and cape: a loose spring kicked by the body's bounce and by speeding up/slowing
        bob = self._bob()
        dt = max(dt, 1e-3)
        kick = -0.9 * (bob - self._bob_prev) / dt - 0.045 * (self.vel - self._vel_prev) / dt
        self._bob_prev, self._vel_prev = bob, self.vel
        goal = max(-28.0, min(28.0, kick))
        self.tail_v += (95 * (goal - self.tail) - 7.5 * self.tail_v) * dt
        self.tail = max(-40.0, min(40.0, self.tail + self.tail_v * dt))
        self._skeleton(now)

    # ---------- skeleton ----------
    def _bob(self):
        """Body height change through the step: up over a planted leg when walking,
        down on landing and up in the air when running."""
        duty = _lerp(WALK_DUTY, RUN_DUTY, self.runb)
        swing = math.cos(4 * math.pi * (self.phase - duty / 2))
        return self.amp * (swing * _lerp(0.9, -2.0, self.runb) - 0.7 - 1.2 * self.runb)

    def _foot(self, u):
        """Boot-sole position (relative to the neutral spot), and how far the toes point
        down, for step-cycle position u (0..1)."""
        rb = self.runb
        duty = _lerp(WALK_DUTY, RUN_DUTY, rb)
        reach = duty * _lerp(WALK_STRIDE, RUN_STRIDE, rb)   # ground covered while planted
        u %= 1.0
        if u < duty:
            t = u / duty
            # planted: slides back exactly as fast as the body moves forward
            return reach * (0.5 - t), 0.0, 30 * _smooth((t - 0.72) / 0.28)
        s = (u - duty) / (1 - duty)
        x = reach * (_smooth(s) - 0.5) - rb * 4 * math.sin(math.pi * s) * (1 - s)
        y = (_lerp(4.2, 9.0, rb) + 4.5 * self.p["march"]) * math.sin(math.pi * s ** 0.85)
        toes = 30 * (1 - s) ** 2 + _lerp(26, 46, rb) * math.sin(math.pi * s) - 14 * s ** 3 * (1 - s) * 4
        return x, y, toes

    @staticmethod
    def _body_pt(sk, pt):
        x, y = pt[0] * sk["sqx"], pt[1] * sk["sqy"]
        return sk["hip"][0] + x * sk["cb"] - y * sk["sb"], sk["hip"][1] + x * sk["sb"] + y * sk["cb"]

    def _skeleton(self, now):
        """Hip, shoulders, head and hands for this frame (model units)."""
        p = self.p
        amp = self.amp
        rest = (1 - amp) * (1 - self.dangle) * (1 - p["sit"])
        sway = rest * 1.0 * math.sin(now * 0.55)
        jit = self.shake * math.sin(now * 40)
        breath = (1 - amp) * 0.5 * math.sin(now * (1.7 + 3 * p["fluff"]))
        bob = self._bob()
        hx = sway + 1.5 * self.runb + jit * 0.8
        hy = p["by"] + bob + self.lift - rest * 0.4 * abs(sway)
        lean = p["lean"] + amp * 1.5 * math.sin(4 * math.pi * self.phase) + jit * 3
        a = math.radians(-lean)
        sk = dict(hip=(hx, hy), cb=math.cos(a), sb=math.sin(a), sqy=1 + self.squash,
                  sqx=1 - 0.6 * self.squash, lean=lean, bob=bob, breath=breath)
        sk["sn"] = self._body_pt(sk, (SH_NEAR[0], SH_NEAR[1] + breath))
        sk["sf"] = self._body_pt(sk, (SH_FAR[0], SH_FAR[1] + breath))
        nx, ny = self._body_pt(sk, NECK)
        # the head stays level while the body bobs under it
        sk["head"] = (nx + p["hox"] + amp * 0.6 * math.sin(4 * math.pi * self.phase + 0.6),
                      ny + p["hoy"] - 0.6 * bob + breath * 0.6)
        # sword hand
        gx, gy = p["sgx"], p["sgy"]
        if amp > 0.01 and self.mode == "walk":
            gx += amp * 1.5 * math.sin(2 * math.pi * self.phase + math.pi)
        d = math.hypot(gx, gy)
        if d > REACH:
            gx, gy = gx * REACH / d, gy * REACH / d
        sk["grip"] = (sk["sn"][0] + gx, sk["sn"][1] + gy)
        sk["sang"] = p["sang"] + jit * 6
        self._sk = sk
        return sk

    def _dangle_foot(self, near, hx, hy, now):
        """Ankle position and toe angle (radians) of a leg hanging free."""
        if self.mode == "fall":
            f = now * 14 + (0.0 if near else 2.3)
            if self.spin_len > 0:      # tucked up for the twist
                return hx + (5 if near else -3) + 2 * math.sin(f), hy - 12 + 2 * math.cos(f), 0.6
            if near:
                return hx + 8 + 3 * math.sin(f), hy - 15 + 3 * math.cos(f), math.radians(15 + 25 * math.sin(f))
            return hx - 7 + 3 * math.sin(f), hy - 14 + 3 * math.cos(f), math.radians(50 + 25 * math.sin(f))
        f = 2 * math.pi * self.kick_ph + (0.0 if near else math.pi)
        a = self.kick_amp
        jx = hx + (1.5 if near else -0.5) + a * 6.5 * math.sin(f) + self.dir * self.lag
        jy = hy - 17.5 + a * 5.5 * max(0.0, math.cos(f)) ** 1.5
        return jx, jy, math.radians(62 + 22 * a * math.sin(f + 1.0))

    # ---------- drawing ----------
    def _draw(self, now):
        c = self.c
        k, z = self.k, self.z
        c.delete("all")
        cx, ground = self.W / 2, self.H - 4 * k
        d = self.dir
        p, sk = self.p, self._sk
        rot = abs(self.swing) > 1e-3
        cr, sr = math.cos(self.swing), math.sin(self.swing)
        gx0, gy0 = self._pivot
        spin = self.spin != 0.0
        if spin:
            sa = math.radians(self.spin)
            cs, ss = math.cos(sa), math.sin(sa)
            scx, scy = self._body_pt(sk, (0.0, 22.0))

        def T(pts, raw=False):
            out = []
            for x, y in pts:
                if spin and not raw:
                    dx, dy = x - scx, y - scy
                    x, y = scx + dx * cs - dy * ss, scy + dx * ss + dy * cs
                sx, sy = cx + d * x * z, ground - y * z
                if rot and not raw:     # swinging from the hand that holds it
                    dx, dy = sx - gx0, sy - gy0
                    sx, sy = gx0 + dx * cr + dy * sr, gy0 - dx * sr + dy * cr
                out += [sx, sy]
            return out

        def poly(pts, fill, outline=OUT, width=1.0, raw=False, **kw):
            c.create_polygon(T(pts, raw), fill=fill, outline=outline, width=max(1, width * k), **kw)

        def line(pts, fill, width, cap="round", **kw):
            c.create_line(T(pts), fill=fill, width=max(1, width * k), capstyle=cap,
                          joinstyle="round", **kw)

        def stip(pts, fill, pattern, raw=False):
            try:
                poly(pts, fill, outline="", raw=raw, stipple=pattern)
            except tk.TclError:
                poly(pts, fill, outline="", raw=raw)

        amp, ph, rb = self.amp, self.phase, self.runb
        mode = self.mode
        dg = self.dangle
        hipx, hipy = sk["hip"]
        fluff = p["fluff"]
        grounded = mode not in ("held", "fall")

        def B(pts):
            return [self._body_pt(sk, pt) for pt in pts]

        # ---- under everything: patrol glow and the ground shadow ----
        if p["glow"] > 0.3:
            pulse = 1 + 0.12 * math.sin(now * 3.0)
            stip(_ellipse(hipx + 6, 1.2, 25 * pulse, 2.6, 0, 16), GLOW, "gray50", raw=True)
            stip(_ellipse(hipx + 6, 1.2, 13 * pulse, 1.5, 0, 12), GLOW_HI, "gray50", raw=True)
        if grounded:
            sr_ = 13 + 4 * p["sit"] + 2 * amp
            try:
                c.create_oval(cx + d * (hipx + 1 + 5 * p["sit"] - sr_) * z, ground - 1.5 * k,
                              cx + d * (hipx + 1 + 5 * p["sit"] + sr_) * z, ground + 3 * k,
                              fill=SHADOW, outline="", stipple="gray50")
            except tk.TclError:
                pass

        # ---- sword geometry (drawn later) ----
        grip = sk["grip"]
        sa_ = math.radians(sk["sang"])
        ex, ey = math.cos(sa_), math.sin(sa_)
        nxs, nys = -ey, ex

        def S(along, across=0.0):
            return grip[0] + ex * along + nxs * across, grip[1] + ey * along + nys * across

        tip = S(3.4 + BLADE_LEN)

        # ---- arms ----
        def arm(sh, hand, near, part):
            """part: 0 = whole arm, 1 = upper only, 2 = forearm and paw only."""
            el = _ik(sh[0], sh[1], hand[0], hand[1], UPPER, FORE, -1)
            fur, steel = (COAT, STEEL) if near else (COAT_FAR, STEEL_FAR)
            up = _taper(sh, el, 5.6, 5.0)
            fo = _taper(el, hand, 5.4, 4.8)
            if part == 2:
                el = (_lerp(el[0], hand[0], 0.5), _lerp(el[1], hand[1], 0.5))
                fo = _taper(el, hand, 5.1, 4.8)
            cuff = _taper((_lerp(el[0], hand[0], 0.12), _lerp(el[1], hand[1], 0.12)),
                          (_lerp(el[0], hand[0], 0.3), _lerp(el[1], hand[1], 0.3)), 6.6, 6.4)
            if part != 2:
                poly(up, OUT, width=2.0)
                poly(_circle(el[0], el[1], 2.6, 8), OUT, width=2.0)
            if part != 1:
                poly(fo, OUT, width=2.0)
                poly(_circle(hand[0], hand[1], 3.2, 10), OUT, width=2.0)
            if part != 2:
                poly(up, fur, outline="")
                poly(_circle(el[0], el[1], 2.6, 8), steel, outline="")
            if part != 1:
                poly(fo, steel, outline="")
                poly(cuff, steel)
                poly(_circle(hand[0], hand[1], 3.2, 10), steel, outline="")
                if near:
                    line([(_lerp(el[0], hand[0], 0.45), _lerp(el[1], hand[1], 0.45) + 1.2),
                          (_lerp(el[0], hand[0], 0.85), _lerp(el[1], hand[1], 0.85) + 1.2)],
                         STEEL_HI, 1.0)

        head = sk["head"]
        roll = p["roll"] + self.shake * 9 * math.sin(now * 40 + 1)
        fx, fy = p["lx"] * 5.2, p["ly"] * 2.6 - 1.0
        bow_local = (11.5 - p["lx"] * 2.0, 13.5)
        bx_, by_ = _rotate([bow_local], roll)[0]
        bow_at = (head[0] + bx_, head[1] + by_)

        sf = sk["sf"]
        fh = [sf[0] + p["fhx"] + amp * (1 - rb) * 3.0 * math.sin(2 * math.pi * ph)
              + amp * rb * 3 * math.sin(2 * math.pi * ph),
              sf[1] + p["fhy"]]
        if p["fbl"] > 0.01:
            bx2, by2 = S(p["fbd"], 0.5)
            fh = [_lerp(fh[0], bx2, p["fbl"]), _lerp(fh[1], by2, p["fbl"])]
        if p["fbow"] > 0.01:
            fh = [_lerp(fh[0], bow_at[0] + 3.5, p["fbow"]), _lerp(fh[1], bow_at[1] - 2.5, p["fbow"])]
        dd = math.hypot(fh[0] - sf[0], fh[1] - sf[1])
        if dd > REACH and p["fbow"] < 0.3:
            fh = [sf[0] + (fh[0] - sf[0]) * REACH / dd, sf[1] + (fh[1] - sf[1]) * REACH / dd]
        far_front = p["fbow"] > 0.35

        # ---- legs ----
        def leg(offset, near):
            steel = STEEL if near else STEEL_FAR
            fur = COAT if near else COAT_FAR
            gx, gy, toes = self._foot(ph + offset)
            hx, hy = hipx + (-0.8 if near else 1.6), hipy + (0.0 if near else 0.4)
            stand_x = (-2.2 if near else 3.4) + p["wide"] * (-2.5 if near else 3.0)
            fxx = hipx + _lerp(stand_x, gx, amp)
            fyy = amp * gy
            th = math.radians(amp * toes)
            tipx, tipy = fxx + 4.6, fyy + 2.3
            jx, jy = tipx - TOE * math.cos(th), tipy + TOE * math.sin(th)
            st = p["sit"]
            if st > 0.001:            # sitting: legs out in front, toes up
                sjx, sjy = hipx + (15.5 if near else 17.0), 3.0 + (0.0 if near else 0.6)
                jx, jy = _lerp(jx, sjx, st), _lerp(jy, sjy, st)
                th = _lerp(th, math.radians(-62 + 5 * math.sin(now * 1.4 + (0 if near else 1.5))), st)
            if dg > 0.001:
                djx, djy, dth = self._dangle_foot(near, hx, hy, now)
                jx, jy, th = _lerp(jx, djx, dg), _lerp(jy, djy, dg), _lerp(th, dth, dg)
            ct, st_ = math.cos(th), math.sin(th)
            tip_ = (jx + TOE * ct, jy - TOE * st_)
            kx, ky = _ik(hx, hy, jx, jy, THIGH, SHIN, 1)
            parts = (
                (_taper((hx, hy), (kx, ky), 8.0, 6.6), fur),
                (_taper((kx, ky), (jx, jy), 6.8, 5.8), steel),          # greave
                (_circle(jx, jy, 3.3, 9), steel),                         # heel
                (_taper((jx - 0.8 * ct, jy + 0.8 * st_), tip_, 6.4, 3.6), steel),   # sabaton
                (_circle(tip_[0] - 0.4 * ct, tip_[1] + 0.4 * st_, 1.9, 7), steel),
                (_circle(kx, ky, 3.5, 9), steel),                         # knee cop
            )
            for pts, _ in parts:
                poly(pts, OUT, width=2.0)
            for pts, tone in parts:
                poly(pts, tone, outline="")
            if near:
                line([(kx + 1.2, ky - 2.5), (jx + 1.6, jy + 2.0)], STEEL_HI, 1.0)
                line([(_lerp(jx, tip_[0], 0.35) + 1.6 * st_, _lerp(jy, tip_[1], 0.35) + 1.6 * ct),
                      (_lerp(jx, tip_[0], 0.35) - 2.2 * st_, _lerp(jy, tip_[1], 0.35) - 2.2 * ct)],
                     STEEL_DK, 0.8)
                poly(_circle(kx, ky, 1.2, 6), GOLD, outline="")

        # ---- back to front ----
        if not far_front:
            arm(sf, fh, False, 0)
        else:
            arm(sf, fh, False, 1)
        leg(0.5, False)

        # cape: hangs from the collar, streams out behind at speed
        crx, cry = B([CAPE_ROOT])[0]
        ca = math.radians(249 + p["cape"] - 1.2 * self.tail - 14 * amp * (1 - rb)
                          + 3 * math.sin(now * 1.3) + (1.6 * d * self.lag if mode == "held" else 0))
        cl = 19.5
        cdx, cdy = math.cos(ca), math.sin(ca)
        cnx, cny = -cdy, cdx
        flut = math.sin(now * (9 if rb > 0.3 or mode in ("held", "fall") else 2.2))
        hem0 = (crx + cdx * cl - cnx * 8.5, cry + cdy * cl - cny * 8.5 + flut * 1.0)
        hem1 = (crx + cdx * (cl + 1.5) + cnx * 5.5, cry + cdy * (cl + 1.5) + cny * 5.5 - flut * 1.0)
        hemm = (crx + cdx * (cl - 1.5) - cnx * 0.5, cry + cdy * (cl - 1.5) - cny * 0.5)
        cape = [B([(-2.5, 22.5)])[0], (crx - cnx * 5.5 + cdx * 8, cry - cny * 5.5 + cdy * 8), hem0, hemm,
                hem1, (crx + cnx * 4.5 + cdx * 8, cry + cny * 4.5 + cdy * 8), B([(-8.5, 17.5)])[0]]
        poly(cape, CAPE)
        poly([cape[0], cape[1], hem0, hemm, (crx + cdx * 9, cry + cdy * 9)], CAPE_SH, outline="")
        line([hem0, hemm, hem1], GOLD, 1.2)

        # tail: a chain of segments that curls, swishes and puffs up
        trx, try_ = B([TAIL_ROOT])[0]
        n = 8
        ang0 = 180 - p["tlift"] + sk["lean"] * 0.4
        puff = p["tpuff"]
        pts = [(trx, try_)]
        for i in range(1, n + 1):
            f = i / n
            a2 = ang0 - p["tcurl"] * f + self.tail * f \
                + p["tswish"] * f * math.sin(now * p["tfreq"] * 2 - i * 0.55) \
                + (2.2 * d * self.lag * f if mode == "held" else 0.0)
            a2 = math.radians(a2)
            x2, y2 = pts[-1][0] + 3.3 * math.cos(a2), pts[-1][1] + 3.3 * math.sin(a2)
            if grounded and y2 < 1.8:
                y2 = 1.8
            pts.append((x2, y2))
        left, right = [], []
        for i, (x2, y2) in enumerate(pts):
            x0, y0 = pts[max(i - 1, 0)]
            x1, y1 = pts[min(i + 1, n)]
            ln = math.hypot(x1 - x0, y1 - y0) or 1.0
            f = i / n
            r = (2.3 + 2.0 * math.sin(math.pi * min(1.0, f * 1.15)) ** 0.8) * (1 + 0.75 * puff)
            if puff > 0.05 and 0 < i < n:
                r += puff * (0.9 if i % 2 else -0.5)
            tx, ty = -(y1 - y0) / ln, (x1 - x0) / ln
            left.append((x2 + tx * r, y2 + ty * r))
            right.append((x2 - tx * r, y2 - ty * r))
        endx, endy = pts[-1][0] - pts[-2][0], pts[-1][1] - pts[-2][1]
        cap_pt = (pts[-1][0] + endx * 0.9, pts[-1][1] + endy * 0.9)
        poly(left + [cap_pt] + right[::-1], COAT, smooth=True)
        for i in (2, 4):
            poly([left[i], left[i + 1], right[i + 1], right[i]], COAT_DARK, outline="", smooth=True)
        poly([left[n - 1], left[n], cap_pt, right[n], right[n - 1]], CREAM, outline="", smooth=True)

        poly(B(PELVIS), COAT)
        leg(0.0, True)
        poly(B(FAULD), STEEL)
        line(B([(-3.2, 5.0), (-3.8, -3.0)]), STEEL_SH, 0.9)
        ts = 1 - 0.75 * p["sit"]
        poly(B([(x, y * ts if y < 0 else y) for x, y in TABARD]), CAPE)
        line(B([(8.6, -5.6 * ts), (5.2, -8.1 * ts), (1.8, -5.6 * ts)]), GOLD, 1.1)
        br = sk["breath"]
        cuir = [(x * (1 + 0.012 * br), y + br * (y / 23.0)) for x, y in CUIRASS]
        poly(B(cuir), STEEL, smooth=True)
        poly(B(CUIRASS_SH), STEEL_SH, outline="", smooth=True)
        line(B([(7.6, 18.0), (9.6, 13.0), (9.2, 8.5)]), STEEL_HI, 1.5, smooth=True)
        line(B([(-8.4, 5.4), (1.0, 4.4), (10.0, 5.8)]), GOLD, 2.0)
        line(B([(-8.4, 4.4), (1.0, 3.4), (10.0, 4.8)]), GOLD_SH, 0.8)
        for i, pts_ in enumerate(EMBLEM):
            poly(B(pts_), GOLD, outline=GOLD_SH if i == 0 else "")
        # jingle marks when the armour rattles
        if self.shake > 0.3 or (mode == "held" and self.kick_amp > 0.75 and int(now * 8) % 2 == 0):
            for sx_, sy_, a_ in ((-15, 16, 150), (15.5, 15, 30), (-13, 6, 200)):
                bx1, by1 = B([(sx_, sy_)])[0]
                a_ = math.radians(a_)
                line([(bx1, by1), (bx1 + 3 * math.cos(a_), by1 + 3 * math.sin(a_))], SPARK, 1.2)

        self._draw_head(poly, line, head, roll, fx, fy, now)
        self._draw_bow(poly, line, bow_at, roll + 12 * p["bowwig"])
        if far_front:
            arm(sf, fh, False, 2)

        # ---- sword arm and sword ----
        sn = sk["sn"]
        el = _ik(sn[0], sn[1], grip[0], grip[1], UPPER, FORE, -1)
        up = _taper(sn, el, 5.8, 5.2)
        fo = _taper(el, grip, 5.6, 5.0)
        poly(up, OUT, width=2.0)
        poly(fo, OUT, width=2.0)
        poly(_circle(el[0], el[1], 2.8, 8), OUT, width=2.0)
        poly(up, COAT, outline="")
        poly(fo, STEEL, outline="")
        poly(_circle(el[0], el[1], 2.8, 8), STEEL, outline="")
        glow = p["glow"]
        if glow > 0.3:
            r = 3.2 + 0.7 * math.sin(now * 3.0)
            halo = [S(2.0, r), S(3.4 + BLADE_LEN - 2, r * 0.8), S(3.4 + BLADE_LEN + 2.5),
                    S(3.4 + BLADE_LEN - 2, -r * 0.8), S(2.0, -r)]
            stip(halo, GLOW, "gray50")
        poly([S(-3.4, 1.0), S(2.8, 1.0), S(2.8, -1.0), S(-3.4, -1.0)], LEATHER)
        poly(_circle(*S(-4.3), 1.9, 8), GOLD)
        blade = [S(3.0, 1.7), S(3.4 + BLADE_LEN - 4.5, 1.5), tip, S(3.4 + BLADE_LEN - 4.5, -1.5), S(3.0, -1.7)]
        poly(blade, GLOW_HI if glow > 0.5 else BLADE)
        line([S(5.0), S(3.4 + BLADE_LEN - 6)], GLOW if glow > 0.5 else BLADE_SH, 0.8)
        poly([S(2.3, 5.2), S(3.9, 5.2), S(3.9, -5.2), S(2.3, -5.2)], GOLD)
        poly(_circle(grip[0], grip[1], 3.3, 10), STEEL)
        line([(grip[0] - 1.2, grip[1] + 1.3), (grip[0] + 1.0, grip[1] + 1.6)], STEEL_HI, 1.0)
        cuff = _taper((_lerp(el[0], grip[0], 0.12), _lerp(el[1], grip[1], 0.12)),
                      (_lerp(el[0], grip[0], 0.32), _lerp(el[1], grip[1], 0.32)), 6.8, 6.6)
        poly(cuff, STEEL)
        # pauldron
        poly(_ellipse(sn[0] - 0.2, sn[1] + 0.6, 5.6, 4.7, math.radians(-sk["lean"]) + 0.15, 14), STEEL)
        line([(sn[0] - 4.4, sn[1] - 1.2), (sn[0] + 0.2, sn[1] - 3.2), (sn[0] + 4.6, sn[1] - 0.6)],
             GOLD, 1.2, smooth=True)
        line([(sn[0] - 1.5, sn[1] + 3.4), (sn[0] + 2.2, sn[1] + 3.0)], STEEL_HI, 1.2)

        # polishing cloth on the blade
        if p["fbl"] > 0.5 and mode == "stand" and self.idle == "polish":
            poly([S(p["fbd"] - 2.6, 2.6), S(p["fbd"] + 2.6, 2.9), S(p["fbd"] + 3.0, -2.2),
                  S(p["fbd"] + 0.5, -3.6), S(p["fbd"] - 2.4, -2.4)], CREAM, smooth=True)
            it = now - self.stand_t0
            if it > 2.0:                     # it's getting shiny
                tw = abs(math.sin(now * 4.0))
                poly(_star(*S(3.4 + BLADE_LEN - 3, 0.5), 1.4 + 2.2 * tw, now), WHITE, outline=SPARK)
        if mode == "stand" and self.idle == "polish" and 4.9 < now - self.stand_t0 < 5.9:
            tw = math.sin(math.pi * (now - self.stand_t0 - 4.9))
            poly(_star(tip[0], tip[1], 5.0 * tw, now * 2), WHITE, outline=SPARK)

        # swoosh behind a fast blade
        self._tips.append(tip)
        del self._tips[:-3]
        if len(self._tips) == 3 and mode == "stand" and self.idle == "swings" \
                and tip[1] < self._tips[0][1] - 4:
            t0_, t1_ = self._tips[0], self._tips[1]
            if math.hypot(tip[0] - t0_[0], tip[1] - t0_[1]) > 9:
                inner = [(_lerp(grip[0], q[0], 0.55), _lerp(grip[1], q[1], 0.55)) for q in (tip, t1_, t0_)]
                stip([t0_, t1_, tip] + inner, GLOW_HI, "gray50")

        # sparkles round a glowing sword
        if glow > 0.5:
            for i in range(3):
                tw = math.sin(now * 3.4 + i * 2.1)
                if tw > 0:
                    qx, qy = S(8 + 8.5 * i + 2 * math.sin(now + i), (4.5 + i) * (1 if i % 2 else -1))
                    poly(_star(qx, qy, 0.8 + 2.0 * tw, now * 0.8 + i), GLOW_HI, outline=GLOW)

        # dust and sparks kicked up by a landing
        de = (now - self.dust_t0) / 0.7
        if 0 <= de < 1:
            gr = 1 - (1 - de) ** 2.5
            fade = 1 - _smooth((de - 0.5) / 0.5)
            s = self.dust_s
            for i, (sd, sp, sz, yy) in enumerate(((-1, 21, 4.4, 1.6), (1, 23, 4.8, 2.0),
                                                  (-1, 11, 3.7, 4.4), (1, 12, 4.0, 4.8),
                                                  (-1, 30, 2.9, 1.2), (1, 32, 3.0, 1.2))):
                r = sz * (0.55 + 0.75 * gr) * fade * (0.6 + 0.4 * s)
                if r < 0.5:
                    continue
                pts_ = _circle(hipx + 1 + sd * (5 + sp * gr * (0.5 + 0.5 * s)), yy + 4 * gr, r, 10)
                if de > 0.55:
                    stip(pts_, DUST[i % 2], "gray50", raw=True)
                else:
                    poly(pts_, DUST[i % 2], outline="", raw=True)
            if de < 0.6:                     # clank!
                for i, (sd, a_) in enumerate(((-1, 150), (1, 35), (-1, 120), (1, 62))):
                    a_ = math.radians(a_)
                    rr = (6 + 26 * gr) * (0.6 + 0.4 * s)
                    poly(_star(hipx + 1 + sd * 4 + rr * math.cos(a_), 2 + rr * math.sin(a_) * 0.8,
                               2.6 * (1 - de / 0.6) + 0.4, now * 6 + i), SPARK, outline="", raw=True)

        # dreaming
        if mode == "stand" and self.idle == "nap" and now - self.stand_t0 > 2.5 \
                and now < self.until - 1.0:
            for i in range(3):
                u = ((now * 0.42) + i / 3) % 1.0
                zx = head[0] + 15 + 9 * u + 2 * math.sin(now * 2 + i)
                zy = head[1] + 14 + 20 * u
                sz = 1.6 + 2.6 * u
                if u < 0.92:
                    zp = [(zx - sz, zy + sz), (zx + sz, zy + sz), (zx - sz, zy - sz), (zx + sz, zy - sz)]
                    # letters must not mirror with the walking direction
                    if d < 0:
                        zp = [(2 * zx - x, y) for x, y in zp]
                    line(zp, OUT, 2.6)
                    line(zp, GLOW_HI, 1.2)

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
        elif mode == "stare":
            text = "CPU is working hard…"
        if text:
            top = max(head[1] + HEAD_RY + 13, tip[1] + 3 if abs(tip[0] - head[0]) < 16 else 0)
            bx, by = T([(head[0] + 1, top)], raw=spin)
            self._bubble(text, bx, by)

    def _draw_head(self, poly, line, head, roll, fx, fy, now):
        p = self.p
        ax, ay = head
        lx = p["lx"]

        def place(pts):
            return [(ax + x, ay + y) for x, y in _rotate(pts, roll)]

        # ears (behind the head): they fold back when cross, and flick now and then
        flick = 0.0
        ft = now - self._flick_at
        if 0 <= ft < 0.22:
            flick = math.sin(math.pi * ft / 0.22)
        for i, (bx, sgn) in enumerate(((-11.0, -1), (10.5, 1))):
            bx -= lx * 2.0
            wd = 6.2 * (1 - 0.22 * lx * sgn)
            back = p["ear"] * 48 + (16 * flick if i == self._flick_ear else 0.0)
            outer = _rotate([(-wd, -3.0), (sgn * 1.6, 14.5), (wd, -3.0)], -sgn * back * 0.9 - sgn * 14)
            inner = _rotate([(-wd * 0.52, -1.0), (sgn * 1.3, 10.2), (wd * 0.52, -1.0)],
                            -sgn * back * 0.9 - sgn * 14)
            poly(place([(bx + x, 11.5 + y) for x, y in outer]), COAT)
            poly(place([(bx + x, 11.5 + y) for x, y in inner]), PINK, outline="")
        fl = 1 + 0.035 * p["fluff"]
        poly(place([(x * fl, y * fl) for x, y in HEAD_SHAPE]), COAT)
        # tabby stripes on the forehead and cheeks
        for sx in (-3.6, 0.0, 3.6):
            x0 = fx * 0.75 + sx
            poly(place([(x0 - 1.0, 14.6 - abs(sx) * 0.22), (x0 + 1.0, 14.6 - abs(sx) * 0.22),
                        (x0 + sx * 0.05, 9.4 + abs(sx) * 0.35)]), COAT_DARK, outline="")
        for sgn in (-1, 1):
            ex0 = sgn * 17.6
            if abs(fx * 0.3 + ex0) < 18.6:
                line(place([(ex0, 1.5), (ex0 - sgn * 3.6, 0.6)]), COAT_DARK, 1.2)
                line(place([(ex0 - sgn * 0.4, -1.6), (ex0 - sgn * 3.2, -2.0)]), COAT_DARK, 1.2)
        # muzzle and blush
        mx, my = fx * 1.25, fy - 5.6
        poly(place(_ellipse(mx, my, 7.4, 4.9, 0, 16)), CREAM, outline="")
        for sgn in (-1, 1):
            poly(place(_ellipse(fx + sgn * 11.2, fy - 3.2, 2.7, 1.5, 0, 10)), BLUSH, outline="")

        # eyes
        lid, slant, happy = p["lid"], p["slant"], p["happy"]
        for sgn in (-1, 1):
            ex0 = fx + sgn * 7.3
            ey0 = fy + 2.0
            rx = 3.7 * (1 - 0.26 * max(0.0, lx * sgn))
            ry = 4.8
            if lid > 0.8:
                if happy > 0.5:
                    line(place([(ex0 - rx, ey0 - 0.8), (ex0, ey0 + 1.6), (ex0 + rx, ey0 - 0.8)]),
                         EYE, 1.5, smooth=True)
                else:
                    line(place([(ex0 - rx, ey0 + 0.3), (ex0, ey0 - 1.4), (ex0 + rx, ey0 + 0.3)]),
                         EYE, 1.5, smooth=True)
                continue
            poly(place(_ellipse(ex0, ey0, rx, ry, 0, 14)), EYE)
            poly(place(_ellipse(ex0, ey0 - 0.4, rx * 0.84, ry * 0.84, 0, 12)), IRIS, outline="")
            poly(place(_ellipse(ex0, ey0 - 2.2, rx * 0.6, ry * 0.36, 0, 10)), IRIS_HI, outline="")
            px_ = ex0 + p["gx"] * 0.9
            py_ = ey0 + p["gy"] * 0.9
            pr = min(1.0, 0.72 * p["pup"])
            poly(place(_ellipse(px_, py_, rx * pr * 0.82, ry * min(0.9, 0.78 + 0.1 * p["pup"]), 0, 12)),
                 EYE, outline="")
            poly(place(_circle(px_ - 1.1, py_ + 1.9, 1.25, 8)), WHITE, outline="")
            poly(place(_circle(px_ + 1.2, py_ - 1.7, 0.6, 6)), WHITE, outline="")
            if lid > 0.04 or slant > 0.04:
                # eyelid: covers the top of the eye, slanting down towards the nose when cross
                top = ey0 + ry + 1.0
                base = ey0 + ry - lid * 2 * ry
                inn = base - slant * 2.6
                out = base + slant * 1.2
                xo, xi = ex0 + sgn * (rx + 0.9), ex0 - sgn * (rx + 0.9)
                poly(place([(xo, top), (xi, top), (xi, inn), (xo, out)]), COAT, outline="")
                line(place([(xi, inn), (xo, out)]), OUT, 1.3)

        # nose, mouth, whiskers
        nx, ny = fx * 1.35, fy - 3.4
        m = p["mouth"]
        if m > 0.08:
            poly(place(_ellipse(nx, ny - 2.6 - 2.4 * m, 1.6 + 2.2 * m, 0.8 + 3.2 * m, 0, 12)), MOUTH)
            if m > 0.3:
                poly(place(_ellipse(nx, ny - 3.4 - 3.6 * m, 1.0 + 1.3 * m, 0.5 + 1.2 * m, 0, 8)),
                     TONGUE, outline="")
            if m > 0.45:                     # tiny fangs
                for sgn in (-1, 1):
                    poly(place([(nx + sgn * (1.0 + 1.3 * m), ny - 2.0), (nx + sgn * (0.3 + 1.3 * m), ny - 2.0),
                                (nx + sgn * (0.7 + 1.3 * m), ny - 3.6)]), WHITE, outline="")
        else:
            line(place([(nx - 2.9, ny - 2.2), (nx - 1.5, ny - 3.3), (nx, ny - 1.9), (nx + 1.5, ny - 3.3),
                        (nx + 2.9, ny - 2.2)]), OUT, 1.0, smooth=True)
            if p["tongue"] > 0.3:
                poly(place(_ellipse(nx + 0.3, ny - 3.9, 1.3, 1.5 * p["tongue"], 0, 8)), TONGUE,
                     outline=PINK_DARK)
        poly(place([(nx - 1.7, ny + 0.5), (nx + 1.7, ny + 0.5), (nx, ny - 1.5)]), PINK, outline=PINK_DARK)
        for sgn in (-1, 1):
            wx = mx + sgn * 6.4
            for dy, a_ in ((0.9, 9), (-1.1, -9)):
                a2 = math.radians(a_ + 3 * math.sin(now * 2.3 + dy))
                line(place([(wx, my + dy), (wx + sgn * 8.6 * math.cos(a2), my + dy + 8.6 * math.sin(a2))]),
                     OUT, 0.7)

    @staticmethod
    def _draw_bow(poly, line, at, ang):
        """The pink bow by the ear."""
        def place(pts):
            return [(at[0] + x, at[1] + y) for x, y in _rotate(pts, ang + 8)]
        for sgn in (-1, 1):
            poly(place([(sgn * 1.4, -0.6), (sgn * 3.6, -5.8), (sgn * 5.6, -5.0), (sgn * 3.4, -0.9)]),
                 BOW_SH)                                                 # ribbon tails
        for sgn in (-1, 1):
            loop = [(sgn * 0.8, 0.9), (sgn * 4.6, 4.6), (sgn * 7.9, 3.6), (sgn * 8.3, -0.6),
                    (sgn * 6.4, -3.4), (sgn * 1.0, -1.1)]
            poly(place(loop), BOW)
            poly(place([(sgn * 2.2, 0.0), (sgn * 5.6, -1.7), (sgn * 6.4, -2.6), (sgn * 3.0, -1.2)]),
                 BOW_SH, outline="")
            line(place([(sgn * 4.4, 3.2), (sgn * 6.6, 2.7)]), BOW_HI, 1.2)
        poly(place(_ellipse(0, 0, 2.3, 2.6, 0, 10)), BOW)
        line(place([(-0.7, 1.0), (0.5, 1.2)]), BOW_HI, 1.0)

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
