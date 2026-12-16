"""Sir Whiskers the knight kitten: a tiny armoured kitten that patrols the bottom of the screen.

A second Custodia character with the same job (and the same public API) as the ostrich in
mascot.py. It is a chibi, fluffy fawn kitten with big dark glossy eyes and a serious little
pout, standing upright in engraved steel plate: rounded pauldrons, gauntlets, a chainmail
skirt with plate tassets, leather belts, armoured boots and an off-white cape. It has a pink
satin bow by one ear and an oversized longsword that it holds upright in both paws. It lives
in its own borderless window whose background colour is transparent on Windows, and
everything is drawn with Tk canvas shapes (no image files) at about 20 frames per second.

Moods:
  wander  - strolls to a random spot, stops and does knightly things: salutes, polishes the
            blade, practises a few swings, rests the sword point on the ground and leans on
            it, fixes its bow, yawns, sits down with the sword across its lap (and naps if
            nothing happens), or stands braced in a hard wind with its cape flapping
  patrol  - a scan is running: marches with the softly glowing sword held out
  stare   - CPU is very busy: stands guard, sword upright, and stares at you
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

from custodia import macos
from custodia.mascot import (BUBBLE, BUBBLE_EDGE, DRAG_START, DUST, FONT, FPS_MS, GRAVITY, KEY,
                             SHADOW, TEXT, _circle, _ellipse, _lerp, _rect, _rotate, _smooth, _taper,
                             area_at, fullscreen_app_running, Hover,
                             work_area)

OUT = "#3a2c22"            # warm dark outline
FUR = "#dbbd94"            # fluffy fawn coat
FUR_HI = "#f0e0c6"         # greyish-cream highlights
FUR_SH = "#c3a179"         # the one shadow tone
FUR_DARK = "#a5835c"       # tabby marks
FUR_FAR = "#c3a47d"
CREAM = "#f8efe0"          # muzzle, chin, chest ruff, tail tip
EAR_PINK = "#f3b4b6"
EAR_SCALE = 0.62          # small, cute ears: short...
EAR_SCALE_X = 1.12        # ...but wide and rounded
BOW_SIZE = 0.72           # the bow, relative to its original size
BOW_TILT = -20.0          # degrees: the bow sits tipped, left loop up
NOSE = "#e8968f"
NOSE_DK = "#c06f6b"
BOW = "#f7b0c6"            # soft satin pink
BOW_HI = "#fde2eb"
BOW_SH = "#de86a4"
BLUSH = "#f2a29b"
EYE = "#14151d"            # big glossy dark eyes
EYE_GLOSS = "#3b4470"
WHITE = "#ffffff"
MOUTH = "#7a2f3a"
TONGUE = "#f58f9f"
STEEL = "#c9cfd8"
STEEL_HI = "#f5f7fa"
STEEL_SH = "#929cab"
STEEL_FAR = "#a4adba"
STEEL_DK = "#687281"       # engraving and plate edges
MAIL = "#77808e"
MAIL_HI = "#b3bbc7"
GOLD = "#dcab3c"
GOLD_SH = "#a87a1c"
CAPE = "#f4eede"           # off-white cloth
CAPE_SH = "#d9cfb8"
LEATHER = "#7b4b2c"
LEATHER_HI = "#a06d46"
BLADE = "#eef2f7"
BLADE_SH = "#aab4c2"
GLOW = "#59d2ff"
GLOW_HI = "#c9f1ff"
SPARK = "#ffd75e"
WIND = "#cfdbe6"           # faint streaks in the windswept idle
LEAF = "#9cc46a"

ZOOM = 1.25               # model units -> pixels at scale 1
DRAG_MODES = ("held", "fall", "land")
HELD_QUIPS = ("Unhand me, villain!", "I am a knight!", "Mrrp!", "Put me down!", "Hey!",
              "This is undignified!", "Not the cape!", "I shall tell the king!")
SHAKE_QUIPS = ("My armour is rattling!", "Dizzy…", "Mrrrow!")
FALL_QUIPS = ("Mraaow!", "For honour!", "Eep!")
LAND_QUIPS = ("Hmph.", "Rude.", "I meant to do that.", "A knight always lands on their feet.",
              "No treats for you.")

# ---- skeleton (model units: x forward, y up from the ground) ----
HIP_Y = 20.0              # standing hip height; the body pivots at the hip
THIGH, SHIN = 7.2, 11.2   # short stubby legs; the long shin shows off the greave
TOE = 7.0                 # ankle to boot tip
WALK_STRIDE, RUN_STRIDE = 25.0, 52.0
WALK_DUTY, RUN_DUTY = 0.62, 0.36
UPPER, FORE = 7.5, 7.5    # arm bones
REACH = UPPER + FORE - 0.3
SH_NEAR, SH_FAR = (-1.5, 17.5), (4.0, 18.0)     # shoulders, body-local (hip at 0,0)
NECK = (1.0, 21.0)
SCRUFF = (-7.0, 20.5)     # back of the armour collar: where it is held
CAPE_ROOT = (-6.5, 20.0)
TAIL_ROOT = (-7.0, 1.0)
HEAD_RX, HEAD_RY = 21.0, 17.5
LIFT_HELD = 15.0
BLADE_LEN = 44.0          # an oversized longsword: the blade is taller than its head
SIT_Y = 6.8
GRIP = (13.8, -4.5, 74.0)  # the usual pose: sword upright in front, both paws on the grip

# ---- static armour geometry, body-local ----
PELVIS = _ellipse(0, 1.5, 9.5, 6.4, 0, 14)
MAIL_SKIRT = [(-10.6, -4.2), (-9.6, 5.2), (10.2, 5.2), (12.2, -4.2), (9.2, -5.6), (6.2, -4.4),
              (3.2, -5.6), (0.2, -4.4), (-2.8, -5.6), (-5.8, -4.4), (-8.6, -5.6)]
MAIL_ROWS = tuple([(-9.6 - 0.1 * r + 1.45 * i, y + (0.75 if i % 2 else -0.75)) for i in range(15)]
                  for r, y in enumerate((2.6, -0.2, -3.0)))
TASSETS = ([(2.4, 5.4), (10.4, 5.4), (11.0, -0.4), (6.7, -3.4), (2.5, -0.4)],
           [(-9.2, 5.4), (-1.0, 5.4), (-0.6, -0.8), (-5.0, -3.8), (-9.6, -0.8)])
BELT = [(-10.2, 7.2), (1.0, 6.2), (11.6, 7.6), (11.6, 4.8), (1.0, 3.4), (-10.2, 4.4)]
BUCKLE = [(4.6, 7.2), (8.0, 7.5), (8.0, 4.0), (4.6, 3.7)]
CUIRASS = [(-9.6, 5.0), (-11.4, 12.0), (-9.6, 19.0), (-3.5, 22.4), (5.0, 22.4), (10.8, 19.0),
           (13.2, 12.5), (11.6, 5.4), (1.0, 4.0)]
CUIRASS_SH = [(-9.0, 6.4), (-10.0, 12), (-8.4, 18.2), (-5.0, 18.0), (-6.2, 12), (-5.6, 6.2)]
FILIGREE = ([(4.2, 19.0), (6.6, 13.0), (5.6, 7.4)],
            [(8.6, 16.4), (10.4, 14.4), (9.2, 12.4), (7.8, 13.6), (8.8, 14.8)],
            [(-1.6, 15.0), (0.2, 13.2), (-1.0, 11.4), (-2.4, 12.6), (-1.4, 13.6)])
COWL = [(-11.0, 16.4), (-9.6, 21.6), (-3.5, 24.0), (2.5, 23.0), (-2.0, 20.4), (-7.0, 18.0)]
RUFF = [(-1.0, 22.0), (0.2, 17.0), (2.4, 18.2), (4.0, 13.6), (6.4, 16.4), (8.6, 11.6),
        (10.4, 15.8), (12.8, 13.6), (13.4, 17.6), (15.6, 17.2), (14.6, 22.0)]

# everything the pose is made of; each value is eased towards its goal every frame
POSE = dict(
    by=HIP_Y, lean=0.0, sit=0.0, march=0.0, wide=0.0,
    hox=0.5, hoy=16.5, roll=0.0, lx=0.25, ly=0.0, gx=0.0, gy=0.0,
    ear=0.0, lid=0.1, slant=0.2, happy=0.0, pup=1.0, mouth=0.0, tongue=0.0,
    sgx=GRIP[0], sgy=GRIP[1], sang=GRIP[2],  # sword grip (from the near shoulder) and angle
    fhx=1.0, fhy=-12.0, fbl=1.0, fbd=-1.6, fbow=0.0,   # other paw: on the sword by default
    tlift=4.0, tcurl=88.0, tswish=9.0, tfreq=1.7, tpuff=0.0,
    cape=0.0, bowwig=0.0, glow=0.0, fluff=0.0, wind=0.0, stag=0.0,
)
FAST = dict(lid=20.0, mouth=13.0, sgx=13.0, sgy=13.0, sang=13.0, fbd=20.0, ear=13.0, lx=10.0,
            ly=10.0, gx=12.0, gy=12.0, bowwig=20.0, tongue=14.0, fbow=10.0, fbl=10.0, stag=22.0)
IDLES = (("look", 3.0), ("salute", 2.0), ("polish", 2.0), ("swings", 1.6), ("lean", 2.2),
         ("bow", 1.6), ("yawn", 1.2), ("sit", 2.2), ("windswept", 2.6))
IDLE_SECONDS = dict(look=(2.5, 5.0), salute=(3.3, 3.3), polish=(6.2, 6.2), swings=(3.7, 3.7),
                    lean=(5.0, 8.0), bow=(3.5, 3.5), yawn=(2.8, 2.8), sit=(5.0, 9.0),
                    nap=(18.0, 34.0), windswept=(4.5, 7.0))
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
    """Big round long-haired kitten head: pointed cheek tufts and a little tuft on top."""
    pts = []
    n = 72
    for i in range(n):
        deg = 360.0 * i / n
        a = math.radians(deg)
        f = 1.0 + 0.012 * abs(math.sin(7 * a))
        for c0, half, teeth, depth in ((204, 27, 3, 0.17), (336, 27, 3, 0.17), (92, 15, 2, 0.07)):
            t = (deg - c0) / half
            if abs(t) < 1:
                saw = abs(((t + 1) / 2 * teeth) % 1.0 - 0.5) * 2
                f += depth * (0.4 + 0.6 * (1 - saw)) * (1 - t * t)
        y = HEAD_RY * f * math.sin(a)
        if y > 0:
            y *= 0.95
        pts.append((HEAD_RX * f * math.cos(a), y))
    return pts


HEAD_SHAPE = _head_shape()
HEAD_SHADE = ([(HEAD_RX * 0.965 * math.cos(math.radians(d)), HEAD_RY * 0.955 * math.sin(math.radians(d)))
               for d in range(196, 345, 12)]
              + [(HEAD_RX * 0.9 * math.cos(math.radians(d)), HEAD_RY * 0.72 * math.sin(math.radians(d)))
                 for d in range(340, 199, -14)])


class Cat:
    def __init__(self, app, scale: float = 1.0, topmost: bool = True, x=None, direction=None):
        self.app = app
        self.k = app.base_s * scale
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
        self.gust = 0.0         # how hard the wind is blowing right now (windswept idle)
        self._stag_t0 = -10.0   # last time a gust made it stagger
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
        # carried onto another display: walk and land on that one
        self.left, self.top, self.right, self.bottom = area_at(self.app.root, *self._cursor)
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
        wind_gust = 0.0
        # idle life: the head wanders a little and the tail swishes
        s = math.sin(now * 0.8)
        look = 0.42 + 0.3 * math.copysign(_smooth(abs(s) * 1.5), s)

        G0, G1, G2 = GRIP

        def sword(w, x, y, ang):
            """Blend the sword hand from the usual upright hold towards another pose."""
            g["sgx"], g["sgy"], g["sang"] = _lerp(G0, x, w), _lerp(G1, y, w), _lerp(G2, ang, w)

        def lap(w):
            """Sitting on the ground, sword across the lap."""
            g["by"] = _lerp(g["by"], SIT_Y, w)
            g["sit"] = w
            sword(w, hipx + 5.5 - shx, hipy + 6.6 - shy, 3.0)
            g["fbd"] = _lerp(-1.6, 7.0, w)
            g["lean"] = -4 * w
            g["tlift"], g["tcurl"] = _lerp(g["tlift"], 4.0, w), _lerp(g["tcurl"], 80.0, w)

        if mode == "stand":
            it = now - self.stand_t0
            idle = self.idle
            g["lx"] = look
            g["sang"] = G2 + 2 * math.sin(now * 1.1)
            if idle == "salute":
                # sword up high, then swept down and a little bow of the head
                w1 = _smooth((it - 0.3) / 0.45) * _smooth((3.2 - it) / 0.4)
                w2 = _smooth((it - 1.8) / 0.3) * _smooth((3.0 - it) / 0.4)
                g["sgx"], g["sgy"] = G0 - 3.5 * w2, _lerp(G1, 3.0, w1) - 6 * w2
                g["sang"] = _lerp(G2, 77, w1) - 104 * w2
                g["fbl"] = 1 - w2
                g["ly"], g["lx"] = 0.5 * w1 - 0.9 * w2, 0.05
                g["lean"] = -3 * w1 + 9 * w2
                g["lid"] = g["happy"] = 1.0 if w2 > 0.5 else 0.0
                g["tlift"] = 16 + 40 * w1
                g["fhx"], g["fhy"] = -2, -10.5
            elif idle == "polish":
                w = _env(it, 0.3, 5.9)
                done = _smooth((it - 4.9) / 0.3)
                ww = w * (1 - done)
                sword(ww, 4.0, -6.5, 8.0)
                g["fbd"] = _lerp(-1.6, 9.0 + 4.0 * math.sin(2 * math.pi * 1.25 * it), ww)
                g["lx"], g["ly"] = _lerp(look, 0.6, w), -0.75 * ww
                g["gy"] = -0.8 * ww
                g["tongue"] = 0.7 * ww
                g["lean"] = 4 * ww
                if 5.1 < it < 5.8:
                    g["lid"] = g["happy"] = 1.0
            elif idle == "swings":
                u = (it - 0.4) % 0.95
                if 0.4 <= it < 0.4 + 3 * 0.95:
                    if u < 0.45:
                        w = _smooth(u / 0.4)
                        sword(w, 2.0, 5.0, 128.0)
                        g["lean"] = -5 * w
                    else:
                        w = _smooth((u - 0.45) / 0.12)
                        back = _smooth((u - 0.8) / 0.15)
                        g["sgx"] = _lerp(_lerp(2, 12.5, w), G0, back)
                        g["sgy"] = _lerp(_lerp(5, -6, w), G1, back)
                        g["sang"] = _lerp(_lerp(128, -26, w), G2, back)
                        g["lean"] = 10 * w * (1 - back)
                        g["mouth"] = 0.35 * w * (1 - back)
                    g["slant"], g["lid"], g["ear"] = 0.7, 0.14, 0.3
                    g["lx"], g["wide"] = 0.55, 1.0
                    g["tlift"], g["tpuff"] = 60, 0.25
            elif idle == "lean":
                # point on the ground out in front, both paws on the hilt, leaning on it
                w = _env(it, 0.3, self.until - self.stand_t0 - 0.2, 0.5, 0.5)
                ang = -44.0
                sword(w, hipx + 9.0 - shx, (BLADE_LEN + 3.6) * math.sin(math.radians(-ang)) + 0.8 - shy, ang)
                g["lean"] = 8 * w
                g["tswish"], g["tfreq"] = 16, 2.0
                g["hoy"] = POSE["hoy"] - 1.0 * w
                g["roll"] = 5 * w * math.sin(now * 0.7)
                if self.peek:
                    self._watch(g, w)
            elif idle == "bow":
                w = _env(it, 0.3, 3.2)
                g["fbow"], g["fbl"] = w, 1 - w
                g["bowwig"] = w * math.sin(2 * math.pi * 2.4 * it)
                g["ly"], g["gy"], g["lx"] = 0.3 * w, 0.9 * w, 0.25 - 0.25 * w
                sword(w, 12.0, -5.0, 66.0)
                g["roll"] = -11 * w                 # tips its head towards the paw
                g["hoy"] = POSE["hoy"] - 1.8 * w
            elif idle == "yawn":
                w = _env(it, 0.4, 2.3, 0.5, 0.4)
                g["mouth"], g["lid"], g["ear"] = w, 1.0 if w > 0.35 else POSE["lid"], 0.55 * w
                g["tongue"] = 0.6 * w
                g["hoy"], g["ly"], g["roll"] = POSE["hoy"] + 1.5 * w, 0.5 * w, 3 * w
                g["lean"] = -5 * w
                g["tlift"] = 16 + 35 * w
            elif idle == "windswept":
                # a hard wind from the front: braced behind the sword, cape streaming out behind
                w = _env(it, 0.2, self.until - self.stand_t0 - 0.1, 0.7, 0.7)
                gust = 0.58 + 0.34 * math.sin(1.9 * it) + 0.24 * math.sin(3.1 * it + 1.0) \
                    + 0.14 * math.sin(5.3 * it + 2.0)
                gust = max(0.0, min(1.25, gust)) * w
                if gust > 1.0 and it - self._stag_t0 > 2.0 and w > 0.9:
                    self._stag_t0 = it       # the strongest gusts push it back half a step
                st = it - self._stag_t0
                stag = math.sin(math.pi * st / 0.4) if 0 <= st < 0.4 else 0.0
                wind_gust = gust
                g["wind"], g["stag"] = w, stag
                g["wide"] = w
                g["lean"] = (5 + 3.5 * gust) * w - 5 * stag + 1.2 * gust * math.sin(it * 7.0)
                g["hoy"] = POSE["hoy"] - 1.4 * w - 0.6 * gust
                g["hox"] = POSE["hox"] - 1.0 * stag
                g["lx"], g["ly"], g["gy"] = 0.3, -0.3 * w, -0.2 * w
                g["lid"], g["slant"] = 0.1 + (0.3 + 0.2 * gust) * w, 0.2 + 0.35 * w
                g["ear"] = (0.3 + 0.3 * gust) * w
                g["roll"] = -2.5 * w - 2 * stag
                g["sang"] = G2 + 2.0 * gust * math.sin(it * 6.0) - 3 * stag
                g["cape"] = -(36 + 30 * gust) * w
                g["bowwig"] = 0.5 * gust * math.sin(it * 19.0)
                g["fluff"] = 0.5 * w
                if stag > 0.3:
                    g["mouth"] = 0.2
            elif idle in ("sit", "nap"):
                w = _smooth(it / 0.6) * _smooth((self.until - now) / 0.6)
                lap(w)
                if idle == "nap":
                    zz = _smooth((it - 1.5) / 1.2) * w
                    g["lid"] = 1.0 if zz > 0.3 else 0.4 * w
                    g["hoy"] = POSE["hoy"] - 3.2 * zz + 0.7 * zz * math.sin(now * 1.3)
                    g["ly"], g["lx"], g["roll"] = -0.7 * zz, 0.4, -7 * zz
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
            if self.hover and idle != "polish":
                self._watch(g)
                if idle != "nap":
                    g["lid"] = POSE["lid"]
                g["happy"] = 0.0
        elif mode == "walk":
            g["lx"] = look
            g["sang"] = G2 + 2.5 * math.sin(4 * math.pi * self.phase)
            g["lean"] = 2.0
            if self.hover:
                self._watch(g)
        elif mode == "patrol":
            # on patrol: marching, sword held out and softly glowing, eyes sweeping
            g["march"], g["glow"] = 1.0, 1.0
            sword(1.0, 13.8, 0.5, 71 + 3 * math.sin(now * 2.0))
            g["lx"], g["gx"] = 0.3 + 0.3 * math.sin(now * 1.4), 0.9 * math.sin(now * 1.4)
            g["slant"], g["lid"] = 0.35, 0.1
            g["tlift"], g["tcurl"] = 62, 55
            if self.hover:
                self._watch(g)
        elif mode == "stare":
            # on guard: sword upright in both paws, staring straight at you
            g["wide"] = 1.0
            sword(1.0, 13.6, -3.5, 78 + 1.5 * math.sin(now * 3))
            self._watch(g, 0.5)
            g["lx"] *= 0.3
            g["ear"], g["slant"], g["lid"] = 0.8, 0.8, 0.2
            g["roll"] = 3 * math.sin(now * 0.7)
            g["tswish"], g["tfreq"], g["tlift"], g["tpuff"] = 24, 4.2, 25, 0.3
            g["lean"] = 3
        elif mode == "run":
            g["lean"] = 16.0
            sword(1.0, 13.5, 0.5, 44 + 5 * math.sin(4 * math.pi * self.phase))
            g["hoy"] = POSE["hoy"] + 0.5
            g["lx"], g["ear"], g["pup"] = 0.55, 0.7, 1.25
            g["mouth"] = 0.55 + 0.2 * math.sin(now * 9)
            g["slant"] = 0.5
            g["tlift"], g["tcurl"], g["tpuff"], g["tswish"] = 8, 25, 1.0, 5
            g["cape"] = -55.0
            g["fbl"], g["fhx"], g["fhy"] = 0.0, -7, -6
            g["fluff"] = 0.6
        elif mode == "held":
            ht = now - self.drag_t0
            kick = self.kick_amp * math.sin(2 * math.pi * self.kick_ph)
            g["lean"] = 20 + 4 * kick
            g["hox"], g["hoy"] = 2.0 + self.dir * self.lag * 0.3, POSE["hoy"] - 2.0
            # the sword waves about, the free paw flails
            g["sang"] = 58 + 38 * math.sin(now * 5.2) * (0.35 + 0.65 * self.kick_amp)
            g["sgx"], g["sgy"] = 12 + 2 * math.sin(now * 5.2 + 1), -1 + 4 * math.sin(now * 3.1)
            g["fbl"] = 0.0
            g["fhx"] = 8 + 4 * math.sin(now * 6.3)
            g["fhy"] = -5 + 5 * math.sin(now * 4.4 + 1) * (0.4 + 0.6 * self.kick_amp)
            g["ear"], g["pup"], g["lid"], g["slant"] = 0.75, 1.25, 0.0, 0.0
            if 3.4 < ht % 5.6 < 4.6:
                self._watch(g)
                g["slant"], g["lid"] = 0.8, 0.15
            else:
                sw = math.sin(ht * 1.15 - 0.4)
                g["lx"] = 0.3 + 0.35 * math.copysign(_smooth(abs(sw) * 1.6), sw)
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
            sword(1.0, 9.0, 9.0, 75.0)
            g["fbl"], g["fhx"], g["fhy"] = 0.0, -9.0, 8.0
            g["ear"], g["pup"], g["mouth"], g["lid"], g["slant"] = 0.9, 1.4, 0.7, 0.0, 0.0
            g["lx"], g["ly"], g["gy"] = 0.5, -0.6, -1.0
            g["tlift"], g["tcurl"], g["tpuff"] = 70, 20, 1.0
            g["cape"] = 95.0
            g["fluff"] = 1.0
            rate = 12.0
        elif mode == "land":
            t = now - self.land_t0
            if t < 0.55:
                g["lean"] = 12 * (1 - _smooth(t / 0.5))
                g["wide"] = 1.0
                sword(1.0, 12.0, -6.0, -8.0)
                g["fbl"], g["fhx"], g["fhy"] = 0.0, -9.0, -6.0
                g["ear"], g["pup"], g["lid"], g["slant"] = 0.8, 1.3, 0.0, 0.0
                g["hoy"] = POSE["hoy"] - 2.5 * self.land_s * (1 - _smooth(t / 0.4))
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
                g["fbow"], g["fbl"] = w, 1 - w
                g["bowwig"] = w * math.sin(2 * math.pi * 2.6 * t)
                g["lid"] = 1.0 if w > 0.3 else POSE["lid"]
                g["ly"], g["roll"], g["lx"] = 0.2 * w, -11 * w, 0.25 - 0.25 * w
                g["hoy"] = POSE["hoy"] - 1.8 * w
                sword(w, 12.0, -5.0, 66.0)
                g["tswish"], g["tfreq"] = 18, 3.0
            elif t < 3.3:
                # harrumph
                w = _env(t, 2.75, 3.3, 0.15, 0.2)
                g["lean"] = -7 * w
                g["hoy"] = POSE["hoy"] + 1.5 * w
                g["lid"], g["ly"], g["lx"] = 1.0, 0.5 * w, 0.45
                g["ear"] = 0.3
            else:
                # glare at whoever did that, sword upright in both paws
                self._watch(g)
                g["slant"], g["lid"], g["ear"] = 0.9, 0.22, 0.6
                sword(1.0, 13.6, -3.5, 78.0)
                g["wide"] = 0.6
                g["tswish"], g["tfreq"], g["tlift"] = 24, 4.0, 25
                g["lean"] = 4

        # blinks and ear flicks happen whatever else is going on
        if now >= self._blink_at:
            g["lid"], g["happy"] = 1.0, 0.0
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
        self.gust += (wind_gust - self.gust) * min(1.0, dt * 12)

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
                return hx + 8 + 3 * math.sin(f), hy - 16 + 3 * math.cos(f), math.radians(15 + 25 * math.sin(f))
            return hx - 7 + 3 * math.sin(f), hy - 15 + 3 * math.cos(f), math.radians(50 + 25 * math.sin(f))
        f = 2 * math.pi * self.kick_ph + (0.0 if near else math.pi)
        a = self.kick_amp
        jx = hx + (1.5 if near else -0.5) + a * 6.5 * math.sin(f) + self.dir * self.lag
        jy = hy - 18.0 + a * 5.0 * max(0.0, math.cos(f)) ** 1.5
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

        tip = S(3.6 + BLADE_LEN)

        # ---- arms ----
        def arm(sh, hand, near, part, stretch=1.0):
            """part: 0 = whole arm, 1 = upper only, 2 = paw and the end of the gauntlet.
            stretch lengthens both bones (a cartoon reach, so the paw never detaches)."""
            el = _ik(sh[0], sh[1], hand[0], hand[1], UPPER * stretch, FORE * stretch, -1)
            fur, steel, paw = (FUR, STEEL, FUR_HI) if near else (FUR_FAR, STEEL_FAR, FUR)
            up = _taper(sh, el, 6.6, 6.0)
            e2 = (_lerp(el[0], hand[0], 0.5), _lerp(el[1], hand[1], 0.5)) if part == 2 else el
            fo = _taper(e2, hand, 6.6, 5.6)
            cuff = _taper(el, (_lerp(el[0], hand[0], 0.3), _lerp(el[1], hand[1], 0.3)), 8.0, 7.0)
            if part != 2:
                poly(up, OUT, width=2.0)
            if part != 1:
                poly(fo, OUT, width=2.0)
                poly(_circle(hand[0], hand[1], 3.4, 10), OUT, width=2.0)
            if part != 2:
                poly(up, fur, outline="")
            if part != 1:
                poly(fo, steel, outline="")
                if part == 0:
                    poly(cuff, steel)
                poly(_circle(hand[0], hand[1], 3.4, 10), paw, outline="")
            return el

        head = sk["head"]
        roll = p["roll"] + self.shake * 9 * math.sin(now * 40 + 1)
        fx, fy = p["lx"] * 5.4, p["ly"] * 2.6 - 1.4
        bow_local = (9.6 - p["lx"] * 2.0, 11.0)   # at the base of the front ear
        bx_, by_ = _rotate([bow_local], roll)[0]
        bow_at = (head[0] + bx_, head[1] + by_)

        sf = sk["sf"]
        fh = [sf[0] + p["fhx"] + amp * 3.0 * math.sin(2 * math.pi * ph), sf[1] + p["fhy"]]
        if p["fbl"] > 0.01:
            bx2, by2 = S(p["fbd"], 0.4)
            fh = [_lerp(fh[0], bx2, p["fbl"]), _lerp(fh[1], by2, p["fbl"])]
        if p["fbow"] > 0.01:
            fh = [_lerp(fh[0], bow_at[0] + 2.6, p["fbow"]), _lerp(fh[1], bow_at[1] - 2.0, p["fbow"])]
        dd = math.hypot(fh[0] - sf[0], fh[1] - sf[1])
        far_front = p["fbow"] > 0.12       # reaching up to the bow: the arm goes in front of the head
        far_stretch = 1.0
        if dd > REACH and far_front:
            far_stretch = min(2.1, dd / REACH)
        if dd > REACH * far_stretch:
            d0 = math.hypot(fh[0] - sf[0], fh[1] - sf[1])
            rr = REACH * far_stretch
            fh = [sf[0] + (fh[0] - sf[0]) * rr / d0, sf[1] + (fh[1] - sf[1]) * rr / d0]

        # ---- legs ----
        def leg(offset, near):
            steel = STEEL if near else STEEL_FAR
            fur = FUR if near else FUR_FAR
            gx, gy, toes = self._foot(ph + offset)
            hx, hy = hipx + (-1.2 if near else 2.0), hipy + (0.0 if near else 0.4)
            stand_x = (-4.2 if near else 4.8) + p["wide"] * (-2.5 if near else 3.0)
            fxx = hipx + _lerp(stand_x, gx, amp)
            fyy = amp * gy
            th = math.radians(amp * toes)
            tipx, tipy = fxx + 4.8, fyy + 3.0
            jx, jy = tipx - TOE * math.cos(th), tipy + TOE * math.sin(th)
            if not near and p["stag"] > 0.01:    # a braced half-step back in a gust
                jx, jy = jx - 2.2 * p["stag"], jy + 2.8 * p["stag"]
                th += 0.3 * p["stag"]
            st = p["sit"]
            if st > 0.001:            # sitting: legs out in front, toes up
                sjx, sjy = hipx + (15.5 if near else 17.0), 3.9 + (0.0 if near else 0.6)
                jx, jy = _lerp(jx, sjx, st), _lerp(jy, sjy, st)
                th = _lerp(th, math.radians(-62 + 5 * math.sin(now * 1.4 + (0 if near else 1.5))), st)
            if dg > 0.001:
                djx, djy, dth = self._dangle_foot(near, hx, hy, now)
                jx, jy, th = _lerp(jx, djx, dg), _lerp(jy, djy, dg), _lerp(th, dth, dg)
            ct, st_ = math.cos(th), math.sin(th)
            kx, ky = _ik(hx, hy, jx, jy, THIGH, SHIN, 1)

            def F(a, b):
                """Foot frame: a along the sole towards the toe, b up from the ankle joint."""
                return jx + a * ct + b * st_, jy - a * st_ + b * ct

            dk = STEEL_DK if near else STEEL_SH
            poly(_taper((hx, hy), (kx, ky), 9.4, 8.0), fur)
            # greave: a rounded shin plate, wider at the calf
            sx_, sy_ = (jx - kx) / SHIN, (jy - ky) / SHIN
            nx_, ny_ = sy_, -sx_                                   # towards the front of the shin
            if nx_ < 0:
                nx_, ny_ = -nx_, -ny_
            g0 = (kx + sx_ * 1.0, ky + sy_ * 1.0)
            g1 = (jx - sx_ * 0.3, jy - sy_ * 0.3)
            gm = (_lerp(g0[0], g1[0], 0.4), _lerp(g0[1], g1[1], 0.4))
            poly([(g0[0] - nx_ * 4.0, g0[1] - ny_ * 4.0), (gm[0] - nx_ * 4.9, gm[1] - ny_ * 4.9),
                  (g1[0] - nx_ * 3.4, g1[1] - ny_ * 3.4), (g1[0] + nx_ * 3.6, g1[1] + ny_ * 3.6),
                  (gm[0] + nx_ * 4.4, gm[1] + ny_ * 4.4), (g0[0] + nx_ * 4.2, g0[1] + ny_ * 4.2)], steel)
            if near:
                poly([(gm[0] - nx_ * 4.4, gm[1] - ny_ * 4.4), (g1[0] - nx_ * 3.0, g1[1] - ny_ * 3.0),
                      (g1[0] - nx_ * 1.2, g1[1] - ny_ * 1.2), (g0[0] - nx_ * 1.8, g0[1] - ny_ * 1.8),
                      (g0[0] - nx_ * 3.6, g0[1] - ny_ * 3.6)], STEEL_SH, outline="")   # calf in shade
                line([(g0[0] + nx_ * 2.4 + sx_ * 2.2, g0[1] + ny_ * 2.4 + sy_ * 2.2),
                      (g1[0] + nx_ * 2.0 - sx_ * 2.4, g1[1] + ny_ * 2.0 - sy_ * 2.4)], STEEL_HI, 1.3)
            # sabaton: heel, instep, overlapping lames and a rounded, slightly pointed toe cap
            poly([F(-4.3, -3.0), F(-4.6, 0.6), F(-3.6, 4.0), F(0.8, 4.3), F(3.4, 3.2), F(6.2, 2.1),
                  F(8.6, 0.5), F(9.6, -1.4), F(8.8, -3.0)], steel)
            poly([F(-4.3, -3.0), F(-4.3, -1.7), F(9.4, -1.7), F(8.8, -3.0)], dk, outline="")   # sole
            line([F(0.8, 4.0), F(2.2, 1.0), F(2.0, -1.6)], dk, 0.8, smooth=True)   # lames
            line([F(3.8, 2.8), F(5.0, 0.6), F(4.8, -1.6)], dk, 0.8, smooth=True)
            poly(_circle(jx - 0.6 * ct, jy + 0.8, 2.1, 8), steel)                # ankle plate
            # knee cop with a little fan on the outer side
            poly([(kx + nx_ * 2.0 - sx_ * 2.8, ky + ny_ * 2.0 - sy_ * 2.8),
                  (kx + nx_ * 6.8 - sx_ * 1.4, ky + ny_ * 6.8 - sy_ * 1.4),
                  (kx + nx_ * 6.2 + sx_ * 2.2, ky + ny_ * 6.2 + sy_ * 2.2),
                  (kx + nx_ * 2.0 + sx_ * 2.8, ky + ny_ * 2.0 + sy_ * 2.8)], steel)
            poly(_circle(kx, ky, 3.9, 10), steel)
            if near:
                line([F(6.4, 1.6), F(7.3, -0.2), F(7.1, -1.6)], dk, 0.8, smooth=True)  # toe cap
                line([F(7.4, 0.7), F(8.6, -0.5)], STEEL_HI, 1.1)
                poly(_circle(kx, ky, 1.0, 6), dk, outline="")                    # rivet
                line([(g0[0] - nx_ * 3.6 + sx_ * 1.6, g0[1] - ny_ * 3.6 + sy_ * 1.6),
                      (g0[0] + nx_ * 3.8 + sx_ * 1.6, g0[1] + ny_ * 3.8 + sy_ * 1.6)], dk, 0.8)  # rim

        # ---- back to front ----
        if not far_front:
            arm(sf, fh, False, 0)
        leg(0.5, False)

        # cape: off-white cloth from the collar, flowing out behind
        crx, cry = B([CAPE_ROOT])[0]
        ca = math.radians(247 + p["cape"] - 1.2 * self.tail - 16 * amp * (1 - rb)
                          + 3 * math.sin(now * 1.3) + (1.6 * d * self.lag if mode == "held" else 0))
        cl = 26.0 - 9 * p["sit"]
        cdx, cdy = math.cos(ca), math.sin(ca)
        cnx, cny = -cdy, cdx
        flut = math.sin(now * (9 if rb > 0.3 or mode in ("held", "fall") else 2.2))

        def C(along, across):
            y = cry + cdy * along + cny * across
            return crx + cdx * along + cnx * across, max(y, 1.2) if grounded else y

        wind = p["wind"]
        if wind > 0.3:
            # windswept: the cape streams out and ripples, a wave running from collar to hem
            gs = self.gust
            wt = now - self.stand_t0
            L = cl + 5.0 * wind
            amp_w = (1.6 + 3.6 * gs) * wind
            om = 15.0 + 7.0 * gs
            upper, lower, mid = [], [], []
            for i in range(7):
                f = i / 6
                wave = amp_w * f * math.sin(om * wt - 5.2 * f)
                flap = amp_w * 0.55 * f * f * math.sin(om * 1.7 * wt - 9.0 * f + 1.0)   # hem flutter
                hw = 4.6 + 7.4 * f ** 0.8
                lift = -3.0 * gs * f * f          # billows up in the gusts
                upper.append(C(L * f, wave + flap - hw * 0.55 + lift))
                lower.append(C(L * f * (0.93 + 0.05 * math.sin(om * wt - 4 * f)), wave - flap + hw + lift))
                mid.append(C(L * f, wave + hw * 0.3 + lift))
            top0, top1 = B([(-1.5, 23.0)])[0], B([(-10.0, 15.0)])[0]
            upper[0], lower[0] = top0, top1
            hem = C(L + 1.5 + 1.5 * math.sin(om * 1.7 * wt), amp_w * math.sin(om * wt - 5.2) + 2.0 - 3.0 * gs)
            poly(upper + [hem] + lower[::-1], CAPE, smooth=True)
            poly(mid[1:] + lower[:0:-1], CAPE_SH, outline="", smooth=True)
            line(upper[2:6], CAPE_SH, 1.1, smooth=True)
            line([mid[3], lower[4], lower[5]], CAPE, 1.2, smooth=True)
        else:
            hem0, hemm, hem1 = C(cl + flut, -12.5), C(cl - 2.0, -2.5 + flut), C(cl + 1.0 - flut, 7.0)
            top0, top1 = B([(-1.5, 23.0)])[0], B([(-10.0, 16.0)])[0]
            cape = [top0, C(9, -8.0), hem0, C(cl - 1.2, -7.5), hemm, C(cl - 1.0, 2.5), hem1, C(10, 5.5),
                    top1]
            poly(cape, CAPE)
            poly([C(4, -1.5), C(10, -3.5), C(cl - 3.0, -2.5 + flut), hem1, C(10, 5.2), top1], CAPE_SH,
                 outline="")
            line([C(7, -5.5), C(cl * 0.55, -8.0), C(cl - 3.5, -8.5)], CAPE_SH, 1.2, smooth=True)

        poly(B(PELVIS), FUR)
        leg(0.0, True)
        # chainmail skirt with plate tassets over it
        ts = 1 - 0.5 * p["sit"]
        poly(B([(x, y * ts if y < 0 else y) for x, y in MAIL_SKIRT]), MAIL)
        for row in MAIL_ROWS:
            line(B([(x, y * ts if y < 0 else y) for x, y in row]), MAIL_HI, 0.8)
        for i, plate in enumerate(TASSETS):
            pl = [(x, y * ts if y < 0 else y) for x, y in plate]
            poly(B(pl), STEEL)
            mx_ = (pl[0][0] + pl[1][0]) / 2
            line(B([(mx_ - 1.8, 2.2), (mx_, 0.0), (mx_ + 1.8, 2.2)]), STEEL_DK, 0.8)
            line(B([(pl[0][0] + 1.0, 4.2), (pl[0][0] + 1.3, 0.4 * ts)]), STEEL_HI, 1.0)
        br = sk["breath"]
        cuir = [(x * (1 + 0.012 * br), y + br * (y / 23.0)) for x, y in CUIRASS]
        poly(B(cuir), STEEL, smooth=True)
        poly(B(CUIRASS_SH), STEEL_SH, outline="", smooth=True)
        line(B([(8.6, 18.4), (11.0, 13.0), (10.6, 8.5)]), STEEL_HI, 1.6, smooth=True)
        for i, curl in enumerate(FILIGREE):
            line(B(curl), STEEL_DK, 0.8, smooth=True)
        poly(B(_taper((-8.6, 19.0), (11.6, 8.6), 2.4, 2.4)), LEATHER)       # shoulder strap
        poly(B(BELT), LEATHER)
        line(B([(-9.4, 6.4), (1.0, 5.4), (4.2, 5.8)]), LEATHER_HI, 0.9)
        poly(B(_taper((-9.0, 4.2), (5.6, -2.2 * ts), 2.2, 2.2)), LEATHER)   # sword belt
        poly(B(BUCKLE), GOLD, outline=GOLD_SH)
        poly(B(_rect(5.6, 4.9, 7.0, 6.3)), LEATHER, outline="")
        for rx_, ry_ in ((-7.6, 9.4), (-6.6, 16.6), (11.2, 10.6)):          # rivets
            poly(B(_circle(rx_, ry_, 0.75, 6)), STEEL_DK, outline="")
        poly(B(COWL), CAPE)
        fl_ = 1 + 0.06 * fluff
        poly(B([(7 + (x - 7) * fl_, 22 + (y - 22) * fl_) for x, y in RUFF]), CREAM)
        # jingle marks when the armour rattles
        if self.shake > 0.3 or (mode == "held" and self.kick_amp > 0.75 and int(now * 8) % 2 == 0):
            for sx_, sy_, a_ in ((-16, 16, 150), (17.5, 15, 30), (-14, 5, 200)):
                bx1, by1 = B([(sx_, sy_)])[0]
                a_ = math.radians(a_)
                line([(bx1, by1), (bx1 + 3 * math.cos(a_), by1 + 3 * math.sin(a_))], SPARK, 1.2)

        self._draw_head(poly, line, head, roll, fx, fy, now)
        self._draw_bow(poly, line, bow_at, roll + BOW_TILT + 12 * p["bowwig"],
                       p["wind"] * (0.4 + 0.6 * self.gust), now)
        if far_front:                      # the whole arm, shoulder to paw, over the cheek
            arm(sf, fh, False, 0, far_stretch * 1.16)     # bent, elbow out past the cheek

        # ---- sword arm and sword ----
        sn = sk["sn"]
        el = _ik(sn[0], sn[1], grip[0], grip[1], UPPER, FORE, -1)
        up = _taper(sn, el, 6.8, 6.2)
        fo = _taper(el, grip, 6.8, 5.8)
        poly(up, OUT, width=2.0)
        poly(fo, OUT, width=2.0)
        poly(up, FUR, outline="")
        poly(fo, STEEL, outline="")
        glow = p["glow"]
        bl = 3.6 + BLADE_LEN
        if glow > 0.3:
            r = 4.2 + 0.8 * math.sin(now * 3.0)
            stip([S(2.0, r), S(bl - 3, r * 0.8), S(bl + 3.0), S(bl - 3, -r * 0.8), S(2.0, -r)],
                 GLOW, "gray50")
        poly([S(-4.6, 1.1), S(3.0, 1.1), S(3.0, -1.1), S(-4.6, -1.1)], LEATHER)
        poly(_circle(*S(-5.8), 2.4, 9), GOLD, outline=GOLD_SH)
        blade = [S(3.4, 2.5), S(bl - 6.0, 2.1), tip, S(bl - 6.0, -2.1), S(3.4, -2.5)]
        poly(blade, GLOW_HI if glow > 0.5 else BLADE)
        poly([S(3.6, 0.0), S(bl - 1.2, 0.0), S(bl - 6.0, -1.9), S(3.6, -2.3)],
             GLOW if glow > 0.5 else BLADE_SH, outline="")                  # one cel-shaded bevel
        line([S(5.5, 1.2), S(bl - 9, 1.0)], WHITE, 0.9)
        poly([S(2.0, 8.2), S(3.0, 8.8), S(4.0, 8.2), S(4.4, 1.5), S(4.4, -1.5), S(4.0, -8.2),
              S(3.0, -8.8), S(2.0, -8.2), S(1.8, 0.0)], GOLD, outline=GOLD_SH)
        poly(_circle(*S(3.1), 1.0, 6), GOLD_SH, outline="")
        if p["fbl"] > 0.6 and p["fbd"] < 1.0:      # the other paw, lower on the grip
            poly(_circle(*S(p["fbd"] - 1.4, 0.2), 3.2, 10), FUR, outline=OUT)
        poly(_circle(grip[0], grip[1], 3.5, 10), FUR_HI)
        line([S(-1.6, -1.2), S(-1.6, 1.4)], FUR_SH, 0.8)
        line([S(0.4, -1.4), S(0.4, 1.6)], FUR_SH, 0.8)
        cuff = _taper(el, (_lerp(el[0], grip[0], 0.3), _lerp(el[1], grip[1], 0.3)), 8.4, 7.2)
        poly(cuff, STEEL)
        line([(_lerp(el[0], grip[0], 0.42), _lerp(el[1], grip[1], 0.42) + 1.6),
              (_lerp(el[0], grip[0], 0.8), _lerp(el[1], grip[1], 0.8) + 1.4)], STEEL_HI, 1.1)
        # big rounded pauldron: a lower lame, the dome, engraving and rivets
        pa = math.radians(-sk["lean"]) + 0.12

        def P(pts):
            return [(sn[0] + x, sn[1] + y) for x, y in _rotate(pts, math.degrees(pa))]
        poly(P(_ellipse(-1.4, -2.4, 5.6, 3.6, 0, 12)), STEEL_SH)
        poly(P(_ellipse(-1.2, 1.2, 6.9, 5.7, 0, 16)), STEEL)
        line(P([(-6.4, -1.6), (-1.2, -3.4), (4.4, -1.2)]), STEEL_DK, 0.9, smooth=True)
        line(P([(-5.0, 3.8), (-1.8, 5.4), (1.8, 4.8)]), STEEL_HI, 1.6, smooth=True)
        line(P([(-2.6, 1.6), (-0.4, 2.6), (1.0, 1.0), (-0.4, -0.4), (-1.6, 0.8)]), STEEL_DK, 0.8, smooth=True)
        for rx_, ry_ in ((-6.0, 0.2), (3.6, 0.6)):
            poly(P(_circle(rx_, ry_, 0.75, 6)), STEEL_DK, outline="")

        # polishing cloth on the blade
        if p["fbl"] > 0.5 and mode == "stand" and self.idle == "polish" and p["fbd"] > 3:
            cx_, cy_ = fh
            poly([(cx_ - 2.8, cy_ + 2.8), (cx_ + 2.8, cy_ + 3.2), (cx_ + 3.2, cy_ - 2.4),
                  (cx_ + 0.5, cy_ - 3.8), (cx_ - 2.6, cy_ - 2.6)], WHITE, smooth=True)
            it = now - self.stand_t0
            if it > 2.0:                     # it's getting shiny
                tw = abs(math.sin(now * 4.0))
                poly(_star(*S(bl - 12, 0.5), 1.4 + 2.2 * tw, now), WHITE, outline=SPARK)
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
                inner = [(_lerp(grip[0], q[0], 0.82), _lerp(grip[1], q[1], 0.82)) for q in (tip, t1_, t0_)]
                stip([t0_, t1_, tip] + inner, GLOW_HI, "gray50")

        # sparkles round a glowing sword
        if glow > 0.5:
            for i in range(3):
                tw = math.sin(now * 3.4 + i * 2.1)
                if tw > 0:
                    qx, qy = S(10 + 14 * i + 2 * math.sin(now + i), (5.5 + i) * (1 if i % 2 else -1))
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

        # wind streaks and a leaf blowing past (windswept idle)
        if wind > 0.5:
            gs = self.gust
            wt = now - self.stand_t0
            for i, (yy, per, ph0) in enumerate(((24.0, 0.9, 0.0), (49.0, 1.15, 0.45), (70.0, 0.8, 0.7))):
                u = (wt / per + ph0) % 1.0
                if gs > 0.5 and u < 0.8:
                    x0 = 66 - 150 * u
                    ln = 9 + 9 * gs
                    y0 = yy + 2 * math.sin(u * 6 + i)
                    c.create_line(T([(x0, y0), (x0 - ln * 0.5, y0 + 0.8), (x0 - ln, y0)], raw=True),
                                  fill=WIND, width=max(1, 0.9 * k), smooth=True)
            u = (wt / 2.1 + 0.3) % 1.0
            lx_, ly_ = 70 - 150 * u, 30 + 16 * math.sin(u * 9) + 10 * u
            la = math.radians(wt * 400)
            ca_, sa_ = math.cos(la) * 3.2, math.sin(la) * 3.2
            poly([(lx_ - ca_, ly_ - sa_), (lx_ - sa_ * 0.45, ly_ + ca_ * 0.45), (lx_ + ca_, ly_ + sa_),
                  (lx_ + sa_ * 0.45, ly_ - ca_ * 0.45)], LEAF, raw=True)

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
        for i, (bx, sgn) in enumerate(((-10.6, -1), (10.4, 1))):
            bx -= lx * 2.0
            wd = 7.0 * (1 - 0.2 * lx * sgn)
            back = p["ear"] * 48 + (16 * flick if i == self._flick_ear else 0.0)
            ang = -sgn * back * 0.9 - sgn * 8
            # small, rounded kitten ears (scaled down from the base shape)
            es, esx = EAR_SCALE, EAR_SCALE_X
            outer = _rotate([(x * esx, y * es) for x, y in
                             ((-wd, -3.0), (-wd * 0.62, 7.0), (-wd * 0.2, 12.6), (sgn * 1.4, 13.6),
                              (wd * 0.3, 11.8), (wd * 0.62, 7.0), (wd, -3.0))], ang)
            inner = _rotate([(x * esx, y * es) for x, y in
                             ((-wd * 0.48, -1.0), (-wd * 0.1, 8.6), (sgn * 1.1, 9.6),
                              (wd * 0.3, 8.0), (wd * 0.48, -1.0))], ang)
            tuft = _rotate([(x * esx, y * es) for x, y in
                            ((-wd * 0.5, -1.0), (-sgn * 0.6, 5.6), (wd * 0.1, 0.6), (sgn * 1.9, 4.2),
                             (wd * 0.5, -1.0))], ang)
            poly(place([(bx + x, 11.0 + y) for x, y in outer]), FUR, smooth=True)
            poly(place([(bx + x, 11.0 + y) for x, y in inner]), EAR_PINK, outline="", smooth=True)
            poly(place([(bx + x, 11.0 + y) for x, y in tuft]), FUR_HI, outline="")
        fl = 1 + 0.04 * p["fluff"]
        ruf = p["wind"] * (0.25 + 0.6 * self.gust)
        if ruf > 0.02:                   # long fur ruffling in the wind, swept back a little
            poly(place([(x * fl - ruf * (0.5 + 0.9 * math.sin(now * 21 + i * 1.3)) * (abs(x) / HEAD_RX),
                         y * fl + ruf * 0.5 * math.sin(now * 17 + i * 2.1))
                        for i, (x, y) in enumerate(HEAD_SHAPE)]), FUR)
        else:
            poly(place([(x * fl, y * fl) for x, y in HEAD_SHAPE]), FUR)
        poly(place(HEAD_SHADE), FUR_SH, outline="")                # the one shadow tone
        # lighter fur on the brow, darker tabby marks on the forehead
        poly(place(_ellipse(fx * 0.8, 9.2, 9.5, 4.6, 0, 14)), FUR_HI, outline="")
        for sx in (-4.0, 0.0, 4.0):
            x0 = fx * 0.8 + sx
            poly(place([(x0 - 1.1, 15.6 - abs(sx) * 0.25), (x0 + 1.1, 15.6 - abs(sx) * 0.25),
                        (x0 + sx * 0.08, 9.6 + abs(sx) * 0.35)]), FUR_DARK, outline="")
        # muzzle and blush
        mx, my = fx * 1.25, fy - 5.6
        poly(place(_ellipse(mx, my, 8.6, 5.4, 0, 16)), CREAM, outline="")
        for sgn in (-1, 1):
            poly(place(_ellipse(fx + sgn * 12.6, fy - 3.4, 3.2, 1.7, 0, 10)), BLUSH, outline="")

        # eyes: big, round, dark and glossy
        lid, slant, happy = p["lid"], p["slant"], p["happy"]
        big = 0.93 + 0.07 * min(1.4, p["pup"])
        for sgn in (-1, 1):
            ex0 = fx + sgn * 8.0 + p["gx"] * 0.5
            ey0 = fy + 1.8 + p["gy"] * 0.4
            rx = 4.5 * big * (1 - 0.24 * max(0.0, lx * sgn))
            ry = 5.0 * big
            if lid > 0.8:
                if happy > 0.5:
                    line(place([(ex0 - rx, ey0 - 0.8), (ex0, ey0 + 1.8), (ex0 + rx, ey0 - 0.8)]),
                         EYE, 1.6, smooth=True)
                else:
                    line(place([(ex0 - rx, ey0 + 0.3), (ex0, ey0 - 1.5), (ex0 + rx, ey0 + 0.3)]),
                         EYE, 1.6, smooth=True)
            else:
                poly(place(_ellipse(ex0, ey0, rx, ry, 0, 16)), EYE)
                poly(place(_ellipse(ex0 + p["gx"] * 0.5, ey0 - 2.0 + p["gy"] * 0.4, rx * 0.66, ry * 0.42,
                                    0, 10)), EYE_GLOSS, outline="")
                hx_, hy_ = ex0 + p["gx"] * 0.9, ey0 + p["gy"] * 0.8
                poly(place(_circle(hx_ - 1.4, hy_ + 2.0, 1.55, 8)), WHITE, outline="")
                poly(place(_circle(hx_ + 1.5, hy_ - 1.6, 0.8, 6)), WHITE, outline="")
                if lid > 0.04 or slant > 0.04:
                    # eyelid: a flat sulky top edge that slants towards the nose when cross
                    top = ey0 + ry + 1.0
                    base = ey0 + ry - lid * 2 * ry
                    inn = base - slant * 2.6
                    out = base + slant * 1.2
                    xo, xi = ex0 + sgn * (rx + 0.9), ex0 - sgn * (rx + 0.9)
                    poly(place([(xo, top), (xi, top), (xi, inn), (xo, out)]), FUR_HI, outline="")
                    line(place([(xi, inn), (xo, out)]), OUT, 1.4)
            if happy < 0.5:                  # determined little brows
                fur_ = 0.3 + slant - 0.8 * max(0.0, p["pup"] - 1.0) * 2
                line(place([(ex0 - sgn * 3.6, ey0 + ry + 1.5 - fur_ * 1.5),
                            (ex0 + sgn * 1.6, ey0 + ry + 2.6 + fur_ * 0.3)]), FUR_DARK, 1.5)

        # nose, pouty mouth, whiskers
        nx, ny = fx * 1.35, fy - 3.3
        m = p["mouth"]
        if m > 0.08:
            poly(place(_ellipse(nx, ny - 2.8 - 2.4 * m, 1.7 + 2.3 * m, 0.8 + 3.3 * m, 0, 12)), MOUTH)
            if m > 0.3:
                poly(place(_ellipse(nx, ny - 3.6 - 3.7 * m, 1.0 + 1.4 * m, 0.5 + 1.2 * m, 0, 8)),
                     TONGUE, outline="")
            if m > 0.45:                     # tiny fangs
                for sgn in (-1, 1):
                    poly(place([(nx + sgn * (1.0 + 1.4 * m), ny - 2.2), (nx + sgn * (0.3 + 1.4 * m), ny - 2.2),
                                (nx + sgn * (0.7 + 1.4 * m), ny - 3.8)]), WHITE, outline="")
        else:
            line(place([(nx, ny - 1.4), (nx, ny - 2.6)]), OUT, 0.9)
            line(place([(nx - 2.2, ny - 4.3), (nx, ny - 2.6), (nx + 2.2, ny - 4.3)]), OUT, 1.1)
            if p["tongue"] > 0.3:
                poly(place(_ellipse(nx + 0.3, ny - 4.4, 1.3, 1.5 * p["tongue"], 0, 8)), TONGUE,
                     outline=NOSE_DK)
        poly(place([(nx - 1.8, ny + 0.6), (nx + 1.8, ny + 0.6), (nx, ny - 1.5)]), NOSE, outline=NOSE_DK)
        for sgn in (-1, 1):
            wx = mx + sgn * 7.4
            for dy, a_ in ((1.0, 10), (-1.0, -8)):
                a2 = math.radians(a_ + 3 * math.sin(now * 2.3 + dy))
                line(place([(wx, my + dy), (wx + sgn * 9.5 * math.cos(a2), my + dy + 9.5 * math.sin(a2))]),
                     CREAM, 1.0)
                line(place([(wx, my + dy), (wx + sgn * 9.5 * math.cos(a2), my + dy + 9.5 * math.sin(a2))]),
                     FUR_DARK, 0.6)

    @staticmethod
    def _draw_bow(poly, line, at, ang, wind=0.0, now=0.0):
        """The pink satin bow on top of the head, next to one ear. Its ribbon tails
        stream out behind and flutter in a wind."""
        def place(pts):
            return [(at[0] + x * BOW_SIZE, at[1] + y * BOW_SIZE) for x, y in _rotate(pts, ang + 10)]
        for sgn in (-1, 1):                                                  # ribbon tails
            tails = place([(sgn * 0.8, -0.8), (sgn * 3.4, -7.4), (sgn * 4.6, -5.8), (sgn * 6.0, -6.6),
                           (sgn * 3.2, -0.6)])
            if wind > 0.02:
                fl = math.sin(now * 23 + sgn)
                tails[1:4] = [(x - wind * (4.6 + 1.2 * fl + sgn), y + wind * (2.2 + 1.6 * fl))
                              for x, y in tails[1:4]]
            poly(tails, BOW_SH)
        for sgn in (-1, 1):
            loop = [(sgn * 0.8, 1.0), (sgn * 5.0, 5.0), (sgn * 8.6, 3.8), (sgn * 9.0, -0.8),
                    (sgn * 6.8, -3.6), (sgn * 1.0, -1.2)]
            poly(place(loop), BOW)
            poly(place([(sgn * 2.2, -0.2), (sgn * 6.0, -2.0), (sgn * 6.8, -3.0), (sgn * 3.0, -1.4)]),
                 BOW_SH, outline="")
            line(place([(sgn * 4.6, 3.5), (sgn * 7.2, 2.9)]), BOW_HI, 1.4)
        poly(place(_ellipse(0, 0, 2.4, 2.8, 0, 10)), BOW)
        line(place([(-0.7, 1.1), (0.6, 1.3)]), BOW_HI, 1.0)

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
