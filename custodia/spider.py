"""Custodia the mecha spider: a little cyberpunk security drone that crawls round the desktop.

Like the ostrich it lives in its own small borderless window whose background colour is
made transparent on Windows, and everything is drawn with Tk canvas shapes at about 20
frames per second. Unlike the ostrich it is not tied to the taskbar: it walks along the
top of the taskbar, climbs the screen edges, crawls along the top edge upside down, lets
itself down on a silk thread, and now and then crosses the desktop on its jump jets.
It also knows where other apps' windows are (custodia.winlist): it webs up to the underside
of one, jets or drops onto one, walks along its top, down its sides and hangs under it,
rides along when the window moves and falls off when it closes.

Moods:
  wander  - crawls a stretch of the screen edge, stops, and does something: sweeps its eye
            cluster about, cleans/calibrates a leg, rears up for a look round, vents steam,
            twitches its antenna, pulses its neon, hops, or spins a web in a top corner
  patrol  - a scan is running: creeps along with a laser sweeping the surface ahead
  stare   - CPU is very busy: stops, rears up and stares at you
  run     - an alert fired: skitters along the edge, neon flashing red, with a speech bubble
Click it to show/hide the widget; hover it for a quick stats bubble; right-click for the menu.
Grab it and drag to pick it up: the legs curl and flail (it swings when you move it fast)
and it complains. Let go and it falls - sometimes firing a silk line to catch itself and
lower down, otherwise landing on its feet in a puff of dust and sparks - then shakes
itself off, recalibrates its legs and glares at the cursor before getting back to work.
"""
import math
import random
import sys
import time
import tkinter as tk

from custodia import macos, winlist
from custodia.mascot import (BUBBLE, BUBBLE_EDGE, DRAG_START, FONT, FPS_MS, GRAVITY, KEY,
                             TEXT, area_at, fullscreen_app_running, Hover,
                             work_area)

# ---- palette: gunmetal armour, cyan neon, hot-pink optics ----
OUT = "#0a0c10"
ARM_D = "#1b1f27"          # belly / shaded armour
ARM = "#333a47"
ARM_M = "#4a5468"
ARM_L = "#637089"
POD_C = "#7886a1"
ARM_HI = "#8f9db5"         # bevel highlights
CHROME = "#cfd8e6"
FAR_1, FAR_2 = "#1a1e26", "#242a34"     # legs on the far side
JOINT = "#10131a"
JOINT_HI = "#6f7b93"
LENS_DARK = "#05070a"
SILK = "#d5ecf7"
SILK_DIM = "#7f98a8"
SHADOW = "#0e1014"
STEAM = ("#9fb4c4", "#c3d2dc")
DUST = ("#8b93a0", "#b4bbc6")
SPARK = ("#ffe680", "#ffffff", "#ffb020")
CYAN = (25, 227, 255)
PINK = (255, 61, 154)
GREEN = (166, 255, 61)     # scanning
RED = (255, 45, 45)
AMBER = (255, 176, 32)
DARK = (27, 31, 39)
WHITE = (255, 255, 255)

DRAG_MODES = ("held", "fall", "catch", "land")
FREE_MODES = ("held", "fall", "catch", "silk", "jet")
HELD_QUIPS = ("Unhand me!", "Warning: unauthorised lift", "Hey!", "Put me down!",
              "Ground contact lost", "Gyro error!", "I'm on duty!", "Eight legs. Zero consent.")
SHAKE_QUIPS = ("Stabilisers offline!", "Stop shaking me!")
FALL_QUIPS = ("Altitude critical!", "Waaah!", "Brace!")
CATCH_QUIPS = ("Silk deployed.", "Got it.", "Line secured.")
LAND_QUIPS = ("Recalibrating…", "Rude.", "Incident logged.", "I saw that.",
              "Back on patrol.")
IDLES = ("look", "look", "clean", "sweep", "pulse", "rear", "hop", "antenna", "vent",
         "calibrate")

# ---- skeleton (model units: x forward, y up from the surface it stands on) ----
BH = 19.0                  # height of the body centre (the waist) above the surface
CHORD = 30.0               # the body rides on a chord this far either side: rounds corners
#        hip (body-local)  femur tibia rest-x  knee winding
LEG = (((10.0, -5.5), 37.0, 31.0, 63.0, 1),   # long femur: the knee clears the head
       ((4.5, -6.5), 24.0, 35.0, 27.0, 1),
       ((-1.0, -6.5), 24.0, 35.0, -19.0, -1),
       ((-6.5, -5.5), 28.0, 42.0, -46.0, -1))
# the eight legs: (pair 0..3 front to back, side +1 near / -1 far, step-cycle offset);
# alternating tetrapod: near 1,3 step with far 2,4
LEGS = ((0, 1, 0.00), (1, 1, 0.50), (2, 1, 0.06), (3, 1, 0.56),
        (0, -1, 0.53), (1, -1, 0.03), (2, -1, 0.59), (3, -1, 0.09))
WALK_STRIDE, RUN_STRIDE = 27.0, 44.0
WALK_DUTY, RUN_DUTY = 0.62, 0.5
SCRUFF = (-12.0, BH + 19.0)      # where it is held (top of the abdomen, behind the waist)
SPINNERET = (-44.5, BH + 0.7)   # where the silk comes out
HEAD = (24.5, 3.5)              # body-local pivot of the sensor pod
LENS = (9.6, 1.4)               # main lens, relative to the pod pivot
EYES = ((5.2, 5.4, 1.8), (11.6, -3.0, 1.5), (4.4, -0.8, 1.4), (1.2, 4.0, 1.1))


EDGE_ANG = (0.0, math.pi / 2, math.pi, -math.pi / 2)   # window outside: top, right, under, left
_CUR = object()                  # "the track it is on now"
MASK_STEP = 6.0


class Perch:
    """The outside of another app's window as a track: along the top left to right, down the
    right side, back along the underside, up the left side (the window is on the right of
    the way it walks, so it stands on the top and hangs under the bottom)."""

    def __init__(self, wid, rect):
        self.wid = wid
        self.mask = None            # which bits of the edge are uncovered
        self.mask_key = None
        self.set(rect)

    def set(self, rect):
        self.x0, self.y0, self.x1, self.y1 = rect
        self.w, self.h = max(self.x1 - self.x0, 1.0), max(self.y1 - self.y0, 1.0)
        self.per = 2 * (self.w + self.h)

    def rect(self):
        return self.x0, self.y0, self.x1, self.y1

    def pt(self, s):
        w, h = self.w, self.h
        s %= self.per
        if s < w:
            return self.x0 + s, self.y0
        s -= w
        if s < h:
            return self.x1, self.y0 + s
        s -= h
        if s < w:
            return self.x1 - s, self.y1
        return self.x0, self.y1 - (s - w)


def _hex(rgb):
    r, g, b = (max(0, min(255, int(v + 0.5))) for v in rgb)
    if (r, g, b) == (255, 0, 254):      # never the transparent key colour
        b = 250
    return f"#{r:02x}{g:02x}{b:02x}"


def _mix(a, b, t):
    return (a[0] + (b[0] - a[0]) * t, a[1] + (b[1] - a[1]) * t, a[2] + (b[2] - a[2]) * t)


def _lerp(a, b, t):
    return a + (b - a) * t


def _smooth(t):
    t = min(1.0, max(0.0, t))
    return t * t * (3 - 2 * t)


def _bell(t, length, edge):
    """0 -> 1 -> 0 over [0, length] with smooth edges."""
    return _smooth(t / edge) * _smooth((length - t) / edge)


def _angdiff(a, b):
    """Shortest signed way from angle b to angle a (radians)."""
    return (a - b + math.pi) % (2 * math.pi) - math.pi


def _circle(cx, cy, r, n=12):
    return [(cx + r * math.cos(2 * math.pi * i / n), cy + r * math.sin(2 * math.pi * i / n))
            for i in range(n)]


def _arc(cx, cy, rx, ry, a0, a1, tilt=0.0, n=8):
    """Points along an ellipse from angle a0 to a1 (degrees)."""
    ct, st = math.cos(math.radians(tilt)), math.sin(math.radians(tilt))
    pts = []
    for i in range(n + 1):
        a = math.radians(a0 + (a1 - a0) * i / n)
        x, y = rx * math.cos(a), ry * math.sin(a)
        pts.append((cx + x * ct - y * st, cy + x * st + y * ct))
    return pts


def _rect(x0, y0, x1, y1):
    return [(x0, y0), (x1, y0), (x1, y1), (x0, y1)]


def _rotate(pts, deg, ox=0.0, oy=0.0):
    a = math.radians(deg)
    ca, sa = math.cos(a), math.sin(a)
    return [(ox + x * ca - y * sa, oy + x * sa + y * ca) for x, y in pts]


def _taper(p0, p1, w0, w1):
    dx, dy = p1[0] - p0[0], p1[1] - p0[1]
    d = math.hypot(dx, dy) or 1.0
    nx, ny = -dy / d / 2, dx / d / 2
    return [(p0[0] + nx * w0, p0[1] + ny * w0), (p1[0] + nx * w1, p1[1] + ny * w1),
            (p1[0] - nx * w1, p1[1] - ny * w1), (p0[0] - nx * w0, p0[1] - ny * w0)]


def _ik(hx, hy, fx, fy, l1, l2):
    """Two-bone IK. Returns both knee positions (counter-clockwise one first, seen with
    y up) and the foot actually reached (the target pulled into range)."""
    dx, dy = fx - hx, fy - hy
    d0 = math.hypot(dx, dy) or 1e-3
    d = max(abs(l1 - l2) + 0.6, min(d0, l1 + l2 - 0.05))
    ux, uy = dx / d0, dy / d0
    a = (l1 * l1 - l2 * l2 + d * d) / (2 * d)
    h = math.sqrt(max(l1 * l1 - a * a, 0.0))
    px, py = hx + a * ux, hy + a * uy
    return ((px - uy * h, py + ux * h), (px + uy * h, py - ux * h),
            (hx + ux * d, hy + uy * d))


# ---- static body geometry, relative to the waist (built once) ----
_AB = (-22.0, 7.0, 21.0, 14.0, 11.0)        # abdomen: centre, radii, tilt
_TH = (8.5, 1.0, 14.5, 9.5, -4.0)          # thorax


def _shell(e, a0, a1, inner=0.22, drop=0.0, n=7):
    """An armour plate: the band of an oval between two angles, down to an inner line."""
    cx, cy, rx, ry, tilt = e
    return (_arc(cx, cy, rx, ry, a0, a1, tilt, n)
            + _arc(cx, cy - drop, rx * 0.97, ry * inner, a1, a0, tilt, n))


ABDOMEN = _arc(*_AB[:4], 0, 360, _AB[4], 22)[:-1]
AB_PLATES = (_shell(_AB, 118, 176), _shell(_AB, 66, 124), _shell(_AB, 12, 72))
AB_HI = _arc(_AB[0], _AB[1], _AB[2] * 0.84, _AB[3] * 0.78, 48, 150, _AB[4], 9)
AB_STRIPE = _arc(_AB[0], _AB[1] - 1.6, _AB[2] * 0.93, _AB[3] * 0.16, 18, 168, _AB[4], 8)
AB_MARK = [(-27.5, 2.6), (-20.5, 3.6), (-23.6, 0.4), (-19.6, -2.6), (-26.6, -3.6),
           (-23.6, 0.4)]                  # hourglass
VENTS = tuple([(x, y), (x + 2.0, y + 4.6)] for x, y in ((-38.0, 9.4), (-34.6, 11.4),
                                                         (-31.2, 13.0)))
VENT_AT = (-35.0, 17.0)
SPIN_NOZZLE = [(-39.5, -1.6), (-44.5, -0.6), (-45.0, 2.0), (-40.5, 3.8)]
JETS = ((-28.0, -6.2), (-15.5, -8.2))      # jump-jet ports under the abdomen
THORAX = _arc(*_TH[:4], 0, 360, _TH[4], 18)[:-1]
TH_SHELL = _shell(_TH, 14, 168, 0.2, 0.5, 9)
TH_HI = _arc(_TH[0], _TH[1], _TH[2] * 0.82, _TH[3] * 0.76, 50, 140, _TH[4], 7)
LEDS = ((3.0, -2.3), (7.0, -2.6), (11.0, -2.9))
POD = [(-3.4, -5.2), (6.2, -6.8), (12.4, -3.8), (14.2, 1.8), (10.8, 6.8), (2.2, 8.2),
       (-3.8, 4.8)]
POD_HI = [(-1.8, 5.2), (2.6, 6.8), (9.6, 5.6)]
POD_SEAM = [(0.4, -5.2), (1.2, 7.0)]
FANGS = ([(6.4, -6.0), (10.4, -5.4), (9.8, -11.6)], [(2.2, -5.4), (5.6, -6.0), (4.8, -10.4)])
ANT_BASE = (3.0, 9.6)


class Spider:
    def __init__(self, app, scale: float = 1.0, topmost: bool = True, x=None, direction=None):
        self.app = app
        self.k = app.base_s * scale * 1.12      # model units are a little under a pixel
        k = self.k
        self.W = self.H = int(176 * k)
        self.topmost = bool(topmost)
        self.win = tk.Toplevel(app.root)
        self.win.title("Custodia spider")
        self.win.overrideredirect(True)
        self.win.attributes("-topmost", self.topmost)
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
        self.win.after(400, lambda: macos.float_everywhere(self.win, topmost=self.topmost))
        self._hover_check = Hover()      # self.hover is updated every frame

        self._set_area(work_area(app.root))
        lo, hi = 50 * k, max(self.pw - 50 * k, 51 * k)
        self.s = (min(max(x - self.L, lo), hi) if x is not None
                  else random.uniform(lo, hi))      # distance round the track from bottom-left
        self.dir = 1 if (direction or random.choice((-1, 1))) > 0 else -1
        now = time.monotonic()
        self.track = None            # None: the screen's edges; a Perch: a window's outside
        self._wins = []              # other apps' windows, front to back
        self._wins_t = -10.0
        self._deps_t = 0.0
        self._climb_wish = False
        self._climb_next = None
        self.mode = "stand"
        self.until = now + 1.5
        self.todo = 0.0         # pixels still to walk
        self.speed = 0.0
        self.vel = 0.0
        self.phase = WALK_DUTY / 2
        self.amp = 0.0
        self.runb = 0.0
        self.idle = "look"
        self.peek = False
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
        # the frame the model is drawn in: screen point of the surface under the body,
        # and the angle of that surface (0 floor, -90deg right wall, 180 ceiling, 90 left)
        self.ox, self.oy, ang = self._surface(self.s)
        self.rot = self.rot_base = ang
        self.snap_x = self.snap_y = 0.0      # eased-out offset after a change of frame
        self.bias = 63.0                     # how far the window sits in from the surface
        self.x, self.y = self.ox, self.oy - BH * k
        self.wx, self.wy = 0, 0              # window top-left
        self.turn_t0 = -10.0                 # when it last turned round
        self._face_ok = 0.0
        # smoothed pose
        self.pitch = 0.0        # body pitch, degrees, + = nose up
        self.lift_a = 0.0       # animated body height
        self.look = 0.0         # sensor pod pitch, degrees
        self.front = 0.0        # 1 = lenses looking straight at the viewer
        self.rearw = 0.0        # reared up on the back legs
        self.cleanw = 0.0       # front legs rubbing together
        self.calw = 0.0         # legs tapping one after another
        self.shiver = 0.0
        self.ventw = 0.0
        self.pulsew = 0.0
        self.sweepw = 0.0
        self.pingw = 0.0
        self.webw = 0.0
        self.crouchw = 0.0
        self.hop = 0.0
        self.ant = self.ant_v = 0.0          # antenna spring
        self._bob_prev = 0.0
        self.neon = CYAN
        self.eye = PINK
        self.dg = 0.0           # 0 = feet on the surface, 1 = legs free
        self.tuck = 0.0         # legs pulled in tight (jump jets)
        self.spin = 0.0         # turning on the thread
        self._blink_at = now + 3.0
        self._last = now
        self._last_geom = None
        self._next_fs_check = 0.0
        # grab and drag
        self._press = None
        self.dragging = False
        self.drag_t0 = 0.0
        self.grab_m = SCRUFF
        self.pin_m = (0.0, BH)               # model point pinned to ...
        self.pin_s = (self.x, self.y)        # ... this screen point, when off the surface
        self._cursor = (0, 0)
        self._lost_since = None
        self.fvx = self.fvy = 0.0
        self.wvx = self.wvy = 0.0
        self._wprev = self.pin_s
        self.swing = self.swing_v = 0.0
        self.lag = self.lag_v = 0.0
        self.lift = 0.0
        self.squash = 0.0
        self.kick_ph = 0.0
        self.kick_amp = 0.0
        self._burst_until = 0.0
        self._next_burst = 0.0
        self.land_t0 = -100.0
        self.land_s = 0.0
        self.dust_t0 = -100.0
        self.dust_s = 0.0
        self.settle_t0 = -100.0
        self.settle_s = 0.0
        self._glaring = False
        self._will_catch = False
        self.quip_text = ""
        self.quip_until = 0.0
        self._next_quip = 0.0
        # silk
        self.silk_state = ""
        self.silk_x = self.silk_y = self.silk_y0 = self.silk_goal = 0.0
        self.silk_t0 = 0.0
        self.silk_v = 0.0
        self.silk_top = float(self.top)      # top end of the thread (it shoots upwards)
        self.silk_on = False
        self._retract = None                 # (x, y_bottom, t0, y_top) while a cut thread reels in
        self.silk_perch = None               # window the thread hangs from (None: screen top)
        self.silk_land = None                # where it lands going down (None: the floor)
        self.thread = None
        self._thread_geom = None
        # jump jets
        self.jet = None                      # (x0, y0, x1, y1, rot0, rot1, t0, seconds, bulge)
        self.jet_s = 0.0
        self._jet_to = None
        self._jet_track = None
        self.rot_goal, self.rot_rate = 0.0, 7.0
        self._dg_goal = 0.0
        self._spin_at = 1e18
        self._silk_seg = None
        # corner web
        self.web = None
        self.web_corner = 0
        self.web_t0 = 0.0
        self.web_life = 0.0
        self._web_stage = None
        self._place()
        self._frame()

    # ---------- public hooks ----------
    def alarm(self, text: str, seconds: float = 5.0):
        self.alarm_text = text
        self.alarm_until = time.monotonic() + seconds

    def say(self, text: str, seconds: float = 4.0):
        """Show a speech bubble without changing what the spider is doing."""
        self.say_text = text
        self.say_until = time.monotonic() + seconds

    def close(self):
        self.alive = False
        for w in (self.thread, self.web, self.win):
            if w is not None:
                try:
                    w.destroy()
                except tk.TclError:
                    pass
        self.thread = self.web = None

    # ---------- the track round the screen ----------
    def _tr(self, tr):
        return self.track if tr is _CUR else tr

    def _per(self, tr=_CUR):
        tr = self._tr(tr)
        return self.per if tr is None else tr.per

    def _pt(self, s, tr=_CUR):
        """Screen point at distance s round the track (bottom-left, anticlockwise on
        screen: along the floor to the right, up the right edge, back along the top)."""
        tr = self._tr(tr)
        if tr is not None:
            return tr.pt(s)
        w, h = self.pw, self.ph
        s %= self.per
        if s < w:
            return self.L + s, self.B
        s -= w
        if s < h:
            return self.R, self.B - s
        s -= h
        if s < w:
            return self.R - s, self.T
        return self.L, self.T + (s - w)

    def _edge(self, s=None, tr=_CUR):
        """(edge, distance along it, its length): 0 floor, 1 right, 2 top, 3 left.
        On a window: 0 its top (a floor), 1 right side, 2 underside (a ceiling), 3 left."""
        tr = self._tr(tr)
        lens = (self.pw, self.ph, self.pw, self.ph) if tr is None else (tr.w, tr.h, tr.w, tr.h)
        s = (self.s if s is None else s) % sum(lens)
        for i, ln in enumerate(lens):
            if s < ln:
                return i, s, ln
            s -= ln
        return 0, 0.0, lens[0]

    def _surface(self, s, tr=_CUR):
        """Where the body rides at s: the middle of a chord, and the chord's angle. Round a
        window's outside corner it keeps to the edge and tips over the corner as it goes
        (it used to jump onto the corner point and spin there, a visible hop)."""
        tr = self._tr(tr)
        if tr is None:
            a = CHORD * self.k
            ax, ay = self._pt(s - a, None)
            bx, by = self._pt(s + a, None)
            return (ax + bx) / 2, (ay + by) / 2, math.atan2(by - ay, bx - ax)
        a = min(CHORD * self.k, tr.w / 2 - 1, tr.h / 2 - 1)
        per = tr.per
        for i, c in enumerate((0.0, tr.w, tr.w + tr.h, 2 * tr.w + tr.h)):
            d = (s - c + per / 2) % per - per / 2
            if abs(d) < a:
                x, y = tr.pt(s)
                return x, y, EDGE_ANG[i - 1] + math.pi / 2 * _smooth((d + a) / (2 * a))
        x, y = tr.pt(s)
        return x, y, EDGE_ANG[self._edge(s, tr)[0]]

    def _corner_pace(self):
        """Slower round a window's outside corner: the body swings over it as it turns, so
        at full pace it would whip round."""
        tr = self.track
        if tr is None:
            return 1.0
        a = min(CHORD * self.k, tr.w / 2 - 1, tr.h / 2 - 1)
        per = tr.per
        near = min(abs((self.s - c + per / 2) % per - per / 2)
                   for c in (0.0, tr.w, tr.w + tr.h, 2 * tr.w + tr.h))
        return _lerp(0.45, 1.0, _smooth((near - a * 0.5) / (a * 1.2)))

    def _s_at(self, tr, x, side):
        """Distance round a track to the point at screen x on its floor or its ceiling."""
        k = self.k
        if tr is None:
            if side == "floor":
                return min(max(x - self.L, 45 * k), self.pw - 45 * k)
            return self.pw + self.ph + min(max(self.R - x, 0.0), self.pw)
        m = min(CHORD * k + 4, tr.w / 2)
        if side == "floor":
            return min(max(x - tr.x0, m), tr.w - m)
        return tr.w + tr.h + min(max(tr.x1 - x, m), tr.w - m)

    # ---------- other apps' windows ----------
    def _windows_on(self):
        return bool(self.app.cfg.get("spider_windows", True))

    def _depends(self):
        """The windows it relies on right now: standing on, hanging from, flying to."""
        out = []
        if self.mode == "silk":
            out += [self.silk_perch, self.silk_land]
        elif self.mode == "catch":
            out.append(self.silk_land)
        elif self.mode == "jet":
            out.append(self._jet_track)
        elif self.mode not in ("held", "fall"):
            out.append(self.track)
        return [p for p in out if p is not None]

    def _poll_windows(self, now):
        """Keep track of the windows: the full list now and then (to pick where to go), and
        many times a second the ones it relies on, so it rides along when they move and
        lets go when one closes or gets covered."""
        if self.hidden:
            return
        on = self._windows_on()
        if now - self._wins_t >= 1.0:
            self._wins_t = now
            self._wins = winlist.windows() if on else []
        deps = self._depends()
        if not deps or now - self._deps_t < 0.1:
            return
        self._deps_t = now
        gone = set()
        for p in {id(p): p for p in deps}.values():
            got = winlist.window(p.wid) if on else None
            if got is None:
                gone.add(p.wid)
                continue
            rect, front = got
            if rect != p.rect():
                self._move_perch(p, rect)
                self._wins = [(w, rect if w == p.wid else r) for w, r in self._wins]
            key = (rect, tuple(front), self.left, self.top, self.right, self.bottom)
            if key != p.mask_key:
                p.mask, p.mask_key = self._mask(p, front), key
        if gone:                                  # forget them now, not at the next full list
            self._wins = [w for w in self._wins if w[0] not in gone]
        if self.silk_land is not None and self.silk_land.wid in gone:
            self.silk_land = None                 # what it was going to land on has gone
        need = (self.track if self.mode not in FREE_MODES else
                self.silk_perch if self.mode == "silk" else
                self._jet_track if self.mode == "jet" else None)
        if need is None:
            return
        if need.wid in gone or (self.mode not in FREE_MODES and not self._open(self.s)):
            self._fall_off(now)

    def _move_perch(self, p, rect):
        """A window it relies on moved or changed size: go with it."""
        ox0, oy1, w0 = p.x0, p.y1, p.w
        if p is self.track and self.mode not in FREE_MODES:
            e, along, ln = self._edge(self.s, p)
            p.set(rect)
            lens = (p.w, p.h, p.w, p.h)
            self.s = sum(lens[:e]) + along * lens[e] / max(ln, 1.0)
            return
        p.set(rect)
        if p is self.silk_perch and self.mode == "silk":
            dx = p.x0 - ox0
            if p.w != w0:              # resized: keep the thread under the window
                dx = min(max(self.silk_x + dx, p.x0 + 20 * self.k), p.x1 - 20 * self.k) - self.silk_x
            dy = p.y1 - oy1
            self.silk_x += dx
            self.silk_y += dy
            self.silk_y0 += dy
            self.silk_top += dy

    def _mask(self, p, front):
        """Which bits of a window's outside it can stand on: well inside the screen, and
        not under a window in front of it."""
        k = self.k
        body, feet = 26 * k, 4 * k
        L, T, R, B = self.left + 30 * k, self.top + 30 * k, self.right - 30 * k, self.bottom - 6 * k
        pad = 12 * k
        out = []
        n = max(4, int(p.per / MASK_STEP))
        for j in range(n):
            s = j * p.per / n
            x, y = p.pt(s)
            a = EDGE_ANG[self._edge(s, p)[0]]
            nx, ny = math.sin(a), -math.cos(a)
            bx, by = x + nx * body, y + ny * body
            fx, fy = x + nx * feet, y + ny * feet
            ok = L <= bx <= R and T <= by <= B
            if ok:
                for (x0, y0, x1, y1) in front:
                    if (x0 - pad <= bx <= x1 + pad and y0 - pad <= by <= y1 + pad) or \
                            (x0 <= fx <= x1 and y0 <= fy <= y1):
                        ok = False
                        break
            out.append(ok)
        return out

    def _open(self, s, tr=_CUR):
        tr = self._tr(tr)
        if tr is None or not tr.mask:
            return True
        n = len(tr.mask)
        return tr.mask[int((s % tr.per) / tr.per * n) % n]

    def _free_run(self, d, limit=2000.0):
        """How far it can walk from where it is, in direction d, before the edge is covered."""
        if self.track is None:
            return limit
        far = 0.0
        while far < limit and far < self.track.per:
            if not self._open(self.s + d * (far + MASK_STEP)):
                break
            far += MASK_STEP
        return far

    def _perch_for(self, i):
        wid, rect = self._wins[i]
        p = Perch(wid, rect)
        p.mask = self._mask(p, [r for _, r in self._wins[:i]])
        return p

    def _floor_below(self, x, y):
        """The highest surface under the point: the top of a window, or the floor.
        Returns (its y, its Perch or None)."""
        k = self.k
        best = (self.B, None)
        for i, (wid, (x0, y0, x1, y1)) in enumerate(self._wins):
            if not (y < y0 < best[0] and x0 + 40 * k <= x <= x1 - 40 * k):
                continue
            p = self._perch_for(i)
            if self._open(min(max(x - x0, 0.0), p.w), p):
                best = (y0, p)
        return best

    def _ceiling_above(self, x, y):
        """The underside of a window above the point that it could web up to, or None."""
        k = self.k
        best = None
        for i, (wid, (x0, y0, x1, y1)) in enumerate(self._wins):
            if not (x0 + 55 * k <= x <= x1 - 55 * k and y1 < y - 150 * k):
                continue
            if best is not None and y1 <= best.y1:
                continue
            p = self._perch_for(i)
            if self._open(self._s_at(p, x, "ceiling"), p):
                # nothing in front of the window may cross the thread's way up
                if all(not (fx0 <= x <= fx1 and fy0 < y and fy1 > y1)
                       for _, (fx0, fy0, fx1, fy1) in self._wins[:i]):
                    best = p
        return best

    def _floor_y(self, tr):
        return self.B if tr is None else tr.y0

    def _fall_off(self, now):
        """The window it was on (or hanging from) closed, moved away or got covered."""
        self._cut_thread(now)
        self.jet = None
        self.spin = 0.0
        self._drop(now)

    def _to_screen(self, mx, my):
        k, d = self.k, self.dir
        tx, ty = math.cos(self.rot), math.sin(self.rot)
        return (self.ox + k * (d * mx * tx + my * ty), self.oy + k * (d * mx * ty - my * tx))

    def _to_model(self, sx, sy):
        k = self.k
        tx, ty = math.cos(self.rot), math.sin(self.rot)
        vx, vy = (sx - self.ox) / k, (sy - self.oy) / k
        return self.dir * (vx * tx + vy * ty), vx * ty - vy * tx

    def _pointer_model(self):
        try:
            px, py = self.win.winfo_pointerxy()
        except tk.TclError:
            return None
        return self._to_model(px, py)

    # ---------- behaviour ----------
    def _face(self, d, now):
        """Turn round (takes a moment: see _turn)."""
        if d != self.dir:
            self.dir = d
            self.turn_t0 = now
            self.vel = 0.0

    def _turn(self, now):
        """cos and sin of how far round the last about-turn is (1, 0 = done)."""
        t = (now - self.turn_t0) / 0.42
        if t >= 1:
            return 1.0, 0.0
        a = math.pi * (1 - _smooth(t))
        return math.cos(a), math.sin(a)

    def _stand(self, now, seconds, idle="look", peek=False):
        self.mode, self.todo, self.speed = "stand", 0.0, 0.0
        self.until = now + seconds
        self.stand_t0 = now
        self.idle = idle
        self.peek = peek

    def _top_corner(self):
        """(corner s, signed distance to it) for the nearest top corner."""
        best = None
        for cs in (self.pw + self.ph, 2 * self.pw + self.ph):
            d = (cs - self.s + self.per / 2) % self.per - self.per / 2
            if best is None or abs(d) < abs(best[1]):
                best = (cs, d)
        return best

    def _arrive(self, now):
        k = self.k
        if self._climb_wish:
            self._climb_wish = False
            p = self._ceiling_above(self.x, self.oy) if self.track is None else None
            if p is not None and self._edge()[0] == 0:
                self._stand(now, 0.6)      # a look up first
                self.until = now + 0.6
                self._climb_next = p
                return
        cs, dist = self._top_corner()
        if (self.track is None and self.web is None and abs(dist) < 26 * k
                and random.random() < 0.75):
            self._stand(now, 5.6, "web")
            self.web_corner = 1 if cs < self.pw + self.ph + 1 else 0    # 1 = top right
            return
        secs = random.uniform(2.5, 7.0)
        if self._edge()[0] == 2:
            secs = 1.5 + secs * 0.4      # doesn't loiter over title bars along the top
        peek = random.random() < 0.2
        idle = random.choice(IDLES) if secs >= 3.6 and not peek else "look"
        if idle == "hop" and self._edge()[0] != 0:
            idle = "calibrate"       # only hops where there is gravity to land it
        self._stand(now, secs, idle, peek)

    def _next(self, now):
        k = self.k
        if self.track is not None:
            self._next_on_window(now)
            return
        edge, along, ln = self._edge()
        r = random.random()
        if edge == 2 and min(along, ln - along) > 130 * k and r < 0.24 and self._silk_room():
            self._silk_start(now)
            return
        if edge == 0 and r < 0.4 and self._wins:
            p = self._ceiling_above(self.x, self.oy)
            if p is not None:
                self._climb_start(now, p)
                return
            if self._walk_under_window(now):
                return
        if r > (0.86 if self._wins else 0.92) and self._jet_plan():
            self.mode, self.until = "crouch", now + 0.45
            return
        if random.random() < 0.3:
            self._face(-self.dir, now)
        self.mode = "walk"
        self.todo = random.uniform(120, 520) * k
        self.speed = 34
        cs, dist = self._top_corner()
        if self.web is None and 60 * k < dist * self.dir < 900 * k and random.random() < 0.3:
            self.todo = dist * self.dir      # head for the corner, to spin a web there

    def _walk_under_window(self, now):
        """Head along the floor to a spot under a window, to web up to it from there."""
        k = self.k
        spots = []
        for wid, (x0, y0, x1, y1) in self._wins:
            if x1 - x0 < 200 * k:
                continue
            x = random.uniform(x0 + 70 * k, x1 - 70 * k)
            if self.L + 50 * k < x < self.R - 50 * k and self._ceiling_above(x, self.B) is not None:
                spots.append(x)
        if not spots:
            return False
        x = random.choice(spots)
        d = 1 if x > self.x else -1
        if abs(x - self.x) < 40 * k:
            return False
        self._face(d, now)
        self.mode, self.todo, self.speed = "walk", abs(x - self.x), 34
        self._climb_wish = True
        return True

    def _silk_room(self):
        """Enough drop under it for the thread?"""
        x, y = self._to_screen(*SPINNERET)
        return self._floor_below(x, y)[0] - y > 230 * self.k

    def _next_on_window(self, now):
        """On a window: wander along it, drop off on a thread, or jet somewhere else."""
        k = self.k
        edge = self._edge()[0]
        r = random.random()
        if edge == 2 and r < 0.3 and min(self._free_run(1), self._free_run(-1)) > 60 * k \
                and self._silk_room():
            self._silk_start(now)
            return
        if r > 0.72 and self._jet_plan():
            self.mode, self.until = "crouch", now + 0.45
            return
        if self._free_run(self.dir) < 70 * k or random.random() < 0.3:
            self._face(-self.dir, now)
        room = self._free_run(self.dir) - 40 * k
        if room < 25 * k:
            if self._jet_plan():
                self.mode, self.until = "crouch", now + 0.45
            else:
                self._fall_off(now)        # boxed in: hop off
            return
        self.mode = "walk"
        self.todo = min(random.uniform(120, 420) * k, room)
        self.speed = 34

    def _think(self, now):
        k = self.k
        if self.alarm_until > now:
            if self.mode != "run":
                self.mode = "run"
                self.todo = random.uniform(350, 800) * k
            elif self.todo <= 0:
                self._face(-self.dir, now)
                self.todo = random.uniform(350, 800) * k
            self.speed = 165
            return
        if self.cpu_high:
            self.mode, self.todo, self.speed = "stare", 0.0, 0.0
            return
        if self.scanning:
            if self.mode != "patrol" or self.todo <= 0:
                if self.mode == "patrol" and random.random() < 0.4:
                    self._face(-self.dir, now)
                self.mode = "patrol"
                self.todo = random.uniform(140, 420) * k
            self.speed = 22
            return
        if self.mode in ("run", "stare", "patrol"):
            self._stand(now, 1.5)
        if self.mode == "walk" and self.todo <= 0:
            self._arrive(now)
        if self.mode == "crouch" and now >= self.until:
            self._jet_launch(now)
        elif self.mode == "stand" and now >= self.until:
            if self._climb_next is not None:
                p, self._climb_next = self._climb_next, None
                self._climb_start(now, p)
                return
            self._next(now)

    # ---------- off the surface: silk, jump jets ----------
    def _release(self, pin_m):
        """Let go of the surface, pinned by a model point at wherever it is right now."""
        self._climb_wish, self._climb_next = False, None
        self.pin_m = pin_m
        self.pin_s = self._to_screen(*pin_m)
        self.rot_base = self.rot_goal = self.rot
        self.swing = self.swing_v = 0.0
        self._wprev = self.pin_s
        self.todo, self.speed, self.vel = 0.0, 0.0, 0.0

    def _attach(self, s, now):
        """Back on the surface at s, without a visible jump."""
        ox, oy = self.ox, self.oy
        self.s = s % self._per()
        nx, ny, _ = self._surface(self.s)
        self.snap_x, self.snap_y = ox - nx, oy - ny
        self.swing = self.swing_v = self.lag = self.lag_v = 0.0
        self.spin = 0.0
        self.phase = WALK_DUTY / 2

    def _silk_start(self, now):
        """Let itself down on a thread from a ceiling: the screen's top or a window's underside."""
        k = self.k
        self.silk_perch = self.track
        self._release(SPINNERET)
        self.mode, self.silk_state = "silk", "out"
        self.silk_x, self.silk_y = self.pin_s
        self.silk_y0 = self.silk_y
        fy, self.silk_land = self._floor_below(self.silk_x, self.silk_y)
        gap = fy - self.silk_y
        self.silk_goal = self.silk_y + min(random.uniform(0.25, 0.62) * gap, gap - 110 * k)
        self.silk_top = self._anchor_y()
        self.silk_t0 = now
        self.silk_v = 0.0
        self.silk_on = True
        self._retract = None
        self.spin = 0.0

    def _climb_start(self, now, perch):
        """Shoot a thread up to the underside of a window and climb it."""
        k = self.k
        self.silk_perch = perch
        self.silk_land = self.track
        self._release(SPINNERET)
        self.mode, self.silk_state = "silk", "shoot"
        self.silk_x, self.silk_y = self.pin_s
        self.silk_y0 = perch.y1 + (BH + 0.7) * k     # its spinneret, once it hangs underneath
        self.silk_top = self.silk_y
        self.silk_t0 = now
        self.silk_v = 0.0
        self.silk_on = True
        self._retract = None
        self.spin = 0.0
        self._spin_at = 1e18

    def _anchor_y(self):
        return float(self.top) if self.silk_perch is None else self.silk_perch.y1

    def _cut_thread(self, now):
        if self.silk_on:
            self._retract = (self.silk_x, self.silk_y, now, self.silk_top)
        self.silk_on = False

    def _silk_floor(self):
        """How far down the thread end may go: no lower than the floor allows, and not
        that low until the body has swung round to land on its feet."""
        k = self.k
        fy = self._floor_y(self.silk_land)
        if abs(self.rot_base) < 0.5:
            return fy - SPINNERET[1] * k + 1.5
        return fy - 68 * k

    def _silk_step(self, now, dt):
        k = self.k
        st = self.silk_state
        hurry = self.alarm_until > now
        fast = 3.0 if hurry else 1.0
        bob = 0.0
        want = 0.0
        self.rot_goal, self.rot_rate, dg = math.pi / 2 * self.dir, 5.0, 1.0
        fy = self._floor_y(self.silk_land)
        if st == "shoot":                     # the line flies up; it is still standing
            u = (now - self.silk_t0) / 0.32
            self.silk_top = _lerp(self.silk_y, self._anchor_y(), _smooth(min(u, 1.0)))
            self.rot_goal, self.rot_rate = self.rot_base, 0.0
            if u >= 1.25:
                self.silk_state = "up"
                self.silk_top = self._anchor_y()
            self.pin_s = (self.silk_x, self.silk_y)
            self._dg_goal = 0.0
            return
        if st == "out":
            want = 70 * k * fast
            if self.silk_y >= self.silk_goal:
                self.silk_state = "dangle"
                busy = hurry or self.scanning or self.cpu_high
                self.until = now + (0.6 if busy else random.uniform(2.5, 5.0))
                self.silk_t0 = now
                self._spin_at = now + 1.0 if random.random() < 0.7 else 1e18
        elif st == "dangle":
            bob = 1.5 * math.sin((now - self.silk_t0) * 2.1)
            if hurry:
                self.until = min(self.until, now)
            if now >= self._spin_at and self.spin == 0.0:
                self.spin, self._spin_at = 1e-3, 1e18
            if now >= self.until and self.spin == 0.0:
                self.silk_state = "down" if random.random() < 0.38 else "up"
        elif st == "up":
            want = -58 * k * fast
            rem = self.silk_y - self.silk_y0
            if rem < 34 * k:
                self.rot_goal, self.rot_rate = math.pi, 7.0
            if rem <= 0:
                self.silk_y, want, self.silk_v = self.silk_y0, 0.0, 0.0
                if abs(_angdiff(math.pi, self.rot_base)) < 0.08:
                    self.silk_on = False
                    self.track = self.silk_perch
                    self._attach(self._s_at(self.track, self.x, "ceiling"), now)
                    self._stand(now, random.uniform(1.5, 3.0))
                    return
        elif st == "down":
            want = 95 * k * fast
            if fy - self.silk_y < 72 * k:
                self.rot_goal, self.rot_rate = 0.0, 6.0
                dg = 0.0
                if abs(self.rot_base) < 0.5:
                    want = max(30 * k, min(want, (fy - self.oy) * 5))
            if abs(self.rot_base) < 0.2 and self.oy >= fy - 1:
                self._cut_thread(now)
                self.track = self.silk_land
                self._attach(self._s_at(self.track, self.ox, "floor"), now)
                self.settle_t0, self.settle_s = now, 0.35
                self._stand(now, random.uniform(1.5, 3.5))
                return
        if self.spin > 0.0:                 # one slow turn on the thread
            self.spin += dt * 1.9 * fast
            if self.spin >= 2 * math.pi:
                self.spin = 0.0
        self.silk_v += (want - self.silk_v) * min(1.0, dt * 4)
        self.silk_y = min(self.silk_y + self.silk_v * dt, self._silk_floor())
        if st == "out" and self.silk_y >= fy - 110 * k:      # don't go down past what's below
            self.silk_goal = min(self.silk_goal, self.silk_y)
        sway = 0.07 * math.sin(now * 1.3) + 0.03 * math.sin(now * 2.9)
        self.rot_goal += sway * (1 if st != "up" or self.silk_y - self.silk_y0 > 34 * k else 0)
        self.pin_s = (self.silk_x, self.silk_y + bob * k)
        self._dg_goal = dg
        if st == "down" and fy - self.silk_y < 72 * k:      # feet reach for where it lands
            self.track = self.silk_land
            self.s = self._s_at(self.track, self.x, "floor")
        else:
            self.track = self.silk_perch
            self.s = self._s_at(self.track, self.x, "ceiling")

    def _jet_plan(self):
        """Pick somewhere to fly to: another screen edge or a window. False if nothing suits."""
        if self._wins and random.random() < (0.5 if self.track is not None else 0.65):
            if self._jet_plan_window():
                return True
        k = self.k
        e0 = self._edge()[0] if self.track is None else -1
        x0, y0 = self.x, self.y
        for _ in range(12):
            if self.track is None:
                s2 = (self.s + random.choice((-1, 1)) * random.uniform(0.16, 0.5) * self.per) % self.per
            else:
                s2 = random.uniform(0, self.per)
            e, along, ln = self._edge(s2, None)
            if e == e0 or min(along, ln - along) < 70 * k:
                continue
            sx, sy, ang = self._surface(s2, None)
            x1, y1 = sx + math.sin(ang) * BH * k, sy - math.cos(ang) * BH * k
            dist = math.hypot(x1 - x0, y1 - y0)
            if dist < 260 * k:
                continue
            self.jet_s = s2
            self._jet_track = None
            self._jet_to = (x1, y1, ang, dist)
            return True
        return False

    def _jet_plan_window(self):
        """Somewhere on the top (now and then a side) of a window it can see."""
        k = self.k
        x0, y0 = self.x, self.y
        order = list(range(len(self._wins)))
        random.shuffle(order)
        for i in order:
            if self.track is not None and self._wins[i][0] == self.track.wid:
                continue
            p = self._perch_for(i)
            for _ in range(6):
                e = 0 if random.random() < 0.75 else random.choice((1, 3))
                ln = p.w if e == 0 else p.h
                if ln < 170 * k:
                    continue
                s2 = (0.0, p.w, p.w + p.h, 2 * p.w + p.h)[e] + random.uniform(70 * k, ln - 70 * k)
                if not all(self._open(s2 + d * j * 15 * k, p) for d in (-1, 1) for j in range(4)):
                    continue
                sx, sy, ang = self._surface(s2, p)
                x1, y1 = sx + math.sin(ang) * BH * k, sy - math.cos(ang) * BH * k
                dist = math.hypot(x1 - x0, y1 - y0)
                if dist < 180 * k:
                    continue
                self.jet_s = s2
                self._jet_track = p
                self._jet_to = (x1, y1, ang, dist)
                return True
        return False

    def _jet_launch(self, now):
        x1, y1, ang, dist = self._jet_to
        self._release((0.0, BH))
        x0, y0 = self.pin_s
        secs = min(4.2, max(1.3, dist / (250 * self.k)))
        self.jet = (x0, y0, x1, y1, self.rot_base, _angdiff(ang, self.rot_base), now, secs,
                    random.choice((-1, 1)) * min(0.1 * dist, 70 * self.k))
        self.mode = "jet"

    def _jet_step(self, now, dt):
        x0, y0, x1, y1, r0, dr, t0, secs, bulge = self.jet
        if self._jet_track is not None:      # the window may have moved since take-off
            sx, sy, ang = self._surface(self.jet_s, self._jet_track)
            x1, y1 = sx + math.sin(ang) * BH * self.k, sy - math.cos(ang) * BH * self.k
        u = (now - t0) / secs
        if u >= 1:
            self.rot_base = self.rot = r0 + dr
            self.pin_s = (x1, y1)
            self.ox, self.oy = x1 - math.sin(self.rot) * BH * self.k, y1 + math.cos(self.rot) * BH * self.k
            self.track = self._jet_track
            self._attach(self.jet_s, now)
            self.settle_t0, self.settle_s = now, 0.6
            self.dust_t0, self.dust_s = now, 0.25
            self._stand(now, random.uniform(2.0, 4.0))
            return
        e = _smooth(u)
        d = math.hypot(x1 - x0, y1 - y0) or 1.0
        b = bulge * math.sin(math.pi * e)
        m = BH * self.k            # the curve must not swing out past the screen edge
        self.pin_s = (min(max(_lerp(x0, x1, e) - (y1 - y0) / d * b, self.L + m), self.R - m),
                      min(max(_lerp(y0, y1, e) + (x1 - x0) / d * b
                              + 2.5 * self.k * math.sin(now * 9) * math.sin(math.pi * e),
                              self.T + m), self.B - m))
        self.rot_base = r0 + dr * _smooth((u - 0.15) / 0.7)
        self.rot_goal, self.rot_rate = self.rot_base, 0.0
        self._dg_goal = 1.0 if u < 0.86 else 0.0
        self.s = self.jet_s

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
        gm = self._to_model(*self._cursor)
        self.grab_m = (max(-38.0, min(32.0, gm[0])), max(4.0, min(BH + 14.0, gm[1])))
        self._release(self.grab_m)
        self._cut_thread(now)
        self.mode = "held"
        self.jet = None
        self.spin = 0.0
        self.drag_t0 = now
        self._lost_since = None
        self.kick_amp = 1.0
        self._next_burst = now + random.uniform(3.0, 6.0)
        if random.random() < 0.75:
            self._quip(HELD_QUIPS, 1.8)
        self._next_quip = now + random.uniform(3.5, 7.0)
        try:
            self.c.configure(cursor="fleur")
        except tk.TclError:
            pass

    def _set_area(self, area):
        self.left, self.top, self.right, self.bottom = area
        # the track it walks: the work area, a few pixels in so the foot tips show
        m = 3 * self.k
        self.L, self.T, self.R, self.B = self.left + m, self.top + m, self.right - m, self.bottom - m
        self.pw, self.ph = max(self.R - self.L, 1.0), max(self.B - self.T, 1.0)
        self.per = 2 * (self.pw + self.ph)

    def _follow(self, now):
        """Keep the grab point under the cursor; it slides to the scruff just after pickup."""
        if self.mode != "held":
            return
        k = self.k
        area = area_at(self.app.root, *self._cursor)
        if area != (self.left, self.top, self.right, self.bottom):
            self._set_area(area)     # carried onto another display: it lives there now
        w = _smooth((now - self.drag_t0) / 0.3)
        self.pin_m = (_lerp(self.grab_m[0], SCRUFF[0], w), _lerp(self.grab_m[1], SCRUFF[1], w))
        self.pin_s = (min(max(self._cursor[0], self.left + 42 * k), self.right - 42 * k),
                      min(max(self._cursor[1], self.top + 14 * k), self.B - SCRUFF[1] * k))

    def _drop(self, now):
        try:
            self.c.configure(cursor="hand2")
        except tk.TclError:
            pass
        k = self.k
        self._update_frame(0.0)
        fy, ftr = self._floor_below(self.ox, self.oy - 10 * k)
        rem = fy - self.oy
        if rem < 8 * k and abs(self.rot) < 0.5:      # already standing on the taskbar or a window
            self._land(now, 0.3, ftr)
            return
        rot = self.rot
        self._release((0.0, BH))
        self.rot_base = rot
        self.mode = "fall"
        self.track = None
        self.silk_t0 = now
        self.fvx = max(-900.0, min(900.0, self.wvx * 0.7))
        self.fvy = max(-450.0, min(350.0, self.wvy * 0.5))
        self._will_catch = rem > 230 * k and random.random() < 0.55
        if rem > 150 * k and not self._will_catch and random.random() < 0.45:
            self._quip(FALL_QUIPS, 1.2)

    def _catch(self, now):
        """Falling: fire a silk line at the top of the screen and hang from it."""
        rot = self.rot
        self._release(SPINNERET)
        self.rot_base = rot
        self.mode, self.silk_state = "catch", "fire"
        self.silk_x, self.silk_y = self.pin_s
        self.silk_top = self.silk_y
        self.silk_perch = None
        self.silk_land = self._floor_below(self.silk_x, self.silk_y + BH * self.k)[1]
        self.silk_t0 = now
        self.silk_on = True
        self._retract = None
        self._quip(CATCH_QUIPS, 1.6)

    def _land(self, now, strength, tr=None):
        self.mode = "land"
        self.track = tr
        self._cut_thread(now)
        self.land_t0 = now
        self.land_s = strength
        if strength > 0.28:
            self.dust_t0, self.dust_s = now, strength
        self._attach(self._s_at(tr, self.ox, "floor"), now)
        self.snap_y = 0.0
        self.fvx = self.fvy = 0.0
        self._glaring = False

    def _button_lost(self, now):
        """Windows can swallow the button-up (e.g. a focus change mid-drag). Check the
        real button state so the spider is never left stuck to the cursor."""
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
        """Held / falling / caught on a thread: no walking, just the physics."""
        k = self.k
        if self.mode == "held" and self._button_lost(now):
            self._press, self.dragging = None, False
            self._drop(now)
            if self.mode == "land":
                return
        self.rot_goal, self.rot_rate, dg = 0.0, 7.0, 1.0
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
            self.kick_ph += (1.2 + 4.2 * frantic + 2.6 * burst + min(3.0, sp / 400)) * dt
            if now >= self._next_quip:
                self._next_quip = now + random.uniform(4.0, 8.0)
                if random.random() < 0.55:
                    self._quip(HELD_QUIPS, 1.8)
            if sp > 1800 and self.quip_until < now:
                self._quip(SHAKE_QUIPS, 1.5)
                self._next_quip = now + 4.0
        elif self.mode == "fall":
            self.fvy = min(self.fvy + GRAVITY * k * dt, 2400 * k)
            self.fvx *= math.exp(-1.5 * dt)
            x, y = self.pin_s
            x += self.fvx * dt
            lo, hi = self.left + 48 * k, self.right - 48 * k
            if not lo <= x <= hi:
                x, self.fvx = min(max(x, lo), hi), 0.0
            fy, ftr = self._floor_below(x, y + BH * k * 0.5)
            y += self.fvy * dt
            self.rot_rate = 9.0
            rem = fy - BH * k - y
            if self._will_catch and now - self.silk_t0 > 0.24 and rem > 150 * k:
                self.pin_s = (x, y)
                self._update_frame(0.0)
                self._catch(now)
            elif rem <= 0:
                self.pin_s = (x, fy - BH * k)
                self.rot_base = self.rot = 0.0
                self.swing = self.swing_v = 0.0
                self._update_frame(0.0)
                self._land(now, min(1.0, max(0.3, self.fvy / (1100 * k))), ftr)
                return
            else:
                self.pin_s = (x, y)
                t_hit = rem / self.fvy if self.fvy > 0 else 1.0
                dg = 1 - _smooth(1 - t_hit / 0.16)     # reach for the ground just in time
                self.kick_ph += 9 * dt
        if self.mode == "catch":
            t = now - self.silk_t0
            self.rot_goal, self.rot_rate = math.pi / 2 * self.dir, 6.0
            self.silk_top = _lerp(self.silk_y, self.top, _smooth(t / 0.14)) if t < 0.14 else float(self.top)
            if t < 0.14:
                want = self.fvy
            else:
                want = 150 * k
            self.fvy += (want - self.fvy) * min(1.0, dt * 7)
            self.fvx = 0.0
            fy = self._floor_y(self.silk_land)
            near = fy - self.silk_y
            if near < 80 * k:
                self.rot_goal, dg = 0.0, 0.0
                self.fvy = max(45 * k, min(self.fvy, (fy - self.oy) * 4))
            self.silk_y = min(self.silk_y + self.fvy * dt, self._silk_floor())
            bounce = 10 * k * math.exp(-3.2 * t) * math.sin(11 * t) if t > 0.14 else 0.0
            self.rot_goal += 0.12 * math.exp(-1.2 * t) * math.sin(5 * t) + 0.04 * math.sin(now * 1.7)
            self.pin_s = (self.silk_x, self.silk_y + bounce)
            if abs(self.rot_base) < 0.25 and self.oy >= fy - 1:
                self._land(now, 0.25, self.silk_land)
                return
        self._dg_goal = dg
        if self.mode in ("fall", "catch"):     # feet reach for what it will land on
            self.track = (self.silk_land if self.mode == "catch"
                          else self._floor_below(self.x, self.y + BH * k * 0.5)[1])
            self.s = self._s_at(self.track, self.x, "floor")

        # how fast it is being moved, and the pendulum swing that drives
        dt = max(dt, 1e-3)
        vx, vy = (self.pin_s[0] - self._wprev[0]) / dt, (self.pin_s[1] - self._wprev[1]) / dt
        self._wprev = self.pin_s
        a = min(1.0, dt * 12)
        nvx = self.wvx + (vx - self.wvx) * a
        drive = (nvx - self.wvx) / dt if self.mode == "held" else 0.0
        self.wvx = nvx
        self.wvy += (vy - self.wvy) * a
        damp = {"held": 4.0, "fall": 5.0}.get(self.mode, 14.0)
        self.swing_v += (-30 * self.swing - damp * self.swing_v - drive * 0.0033 / k) * dt
        self.swing = max(-0.5, min(0.5, self.swing + self.swing_v * dt))
        self.lag_v += (-90 * self.lag - (damp + 3) * self.lag_v - drive * 0.1 / k) * dt
        self.lag = max(-12.0, min(12.0, self.lag + self.lag_v * dt))

    def _land_step(self, now):
        """Just landed after being dropped: absorb it, shake off, recalibrate, glare."""
        t, s = now - self.land_t0, self.land_s
        if t < 0.09:
            dip = -9 * s * math.sin(math.pi / 2 * t / 0.09)
        elif t < 0.36:
            dip = _lerp(-9 * s, 2.0 * s, _smooth((t - 0.09) / 0.27))
        elif t < 0.56:
            dip = 2.0 * s * (1 - _smooth((t - 0.36) / 0.2))
        else:
            dip = 0.0
        self.lift = dip
        self.squash = 0.14 * dip / 9 if dip < 0 else 0.03 * dip / 2
        if t >= 1.75 and not self._glaring:
            self._glaring = True
            pm = self._pointer_model()
            if pm is not None and pm[0] < -12:
                self._face(-self.dir, now)
            if random.random() < 0.6:
                self._quip(LAND_QUIPS, 1.6)
        if t >= 3.3 or (t > 0.6 and self.alarm_until > now):
            self.lift = self.squash = 0.0
            self._stand(now, random.uniform(1.2, 2.5))

    # ---------- frame ----------
    def _update_frame(self, dt):
        """Work out where the model's frame (surface point + angle) is on the screen."""
        k = self.k
        if self.mode in FREE_MODES:
            if self.mode != "jet":
                self.rot_base += _angdiff(self.rot_goal, self.rot_base) * min(1.0, dt * self.rot_rate)
            self.rot = self.rot_base - self.swing
            tx, ty = math.cos(self.rot), math.sin(self.rot)
            mx, my = self.pin_m[0] * self.dir, self.pin_m[1]
            self.ox = self.pin_s[0] - k * (mx * tx + my * ty)
            self.oy = self.pin_s[1] - k * (mx * ty - my * tx)
        else:
            ox, oy, ang = self._surface(self.s)
            self.rot_base += _angdiff(ang, self.rot_base) * min(1.0, dt * 16 if dt else 1.0)
            self.rot = self.rot_base
            f = math.exp(-12 * dt)
            self.snap_x *= f
            self.snap_y *= f
            self.ox, self.oy = ox + self.snap_x, oy + self.snap_y
        self.rot_base = _angdiff(self.rot_base, 0.0)      # keep within +-pi
        self.rot = _angdiff(self.rot, 0.0)
        self.x = self.ox + math.sin(self.rot) * BH * k
        self.y = self.oy - math.cos(self.rot) * BH * k

    def _frame(self):
        if not self.alive:
            return
        now = time.monotonic()
        dt = min(now - self._last, 0.1)
        self._last = now
        k = self.k
        self.hover = not self.hidden and self._hover_check(self.c, now)

        if now >= self._next_fs_check:
            self._next_fs_check = now + 2.0
            busy = fullscreen_app_running(((self.left + self.right) / 2,
                                           (self.top + self.bottom) / 2))
            if busy and not self.hidden:
                if self.mode == "held":
                    self._press, self.dragging = None, False
                    self._drop(now)
                for w in (self.win, self.thread, self.web):
                    if w is not None:
                        w.withdraw()
                self._thread_geom = None
                self.hidden = True
            elif not busy and self.hidden:
                self.win.deiconify()
                if self.web is not None:
                    self.web.deiconify()
                self.hidden = False

        self._poll_windows(now)
        self._dg_goal = 0.0
        moving = False
        if self.mode in ("held", "fall", "catch"):
            self._drag_step(now, dt)
        elif self.mode == "silk":
            self._silk_step(now, dt)
        elif self.mode == "jet":
            self._jet_step(now, dt)
        elif self.mode == "land":
            self._land_step(now)
        if self.mode not in FREE_MODES and self.mode != "land":
            self.lift = self.squash = 0.0
            self.wvx = self.wvy = self.swing = self.swing_v = self.lag = self.lag_v = 0.0
            self._think(now)
            turned = now - self.turn_t0 > 0.42
            held_up = self.hover and self.mode in ("walk", "patrol")
            if (self.mode in ("walk", "patrol", "run") and self.todo > 0 and self.speed > 0
                    and turned and not held_up):
                # ease in from a standstill, ease out when arriving
                want = min(self.speed, max(12.0, self.todo / k * 4.0)) * self._corner_pace()
                self.vel += (want - self.vel) * min(1.0, dt * 7)
                step = min(self.vel * k * dt, self.todo)
                if self.track is not None and not self._open(self.s + self.dir * (step + 40 * k)):
                    step, self.todo = 0.0, 0.0      # the rest of this edge is covered
                if self.amp < 0.05:
                    self.phase = WALK_DUTY / 2
                self.s = (self.s + self.dir * step) % self._per()
                self.todo -= step
                stride = _lerp(WALK_STRIDE, RUN_STRIDE, self.runb) * k
                self.phase += step / stride
                moving = True
            else:
                self.vel = 0.0
        self.runb += ((1.0 if self.mode == "run" else 0.0) - self.runb) * min(1.0, dt * 6)
        goal = 1.0 if moving else 0.0
        self.amp += (goal - self.amp) * min(1.0, dt * 8)
        if abs(goal - self.amp) < 0.01:
            self.amp = goal
        rate = 22 if self._dg_goal < self.dg else 10
        self.dg += (self._dg_goal - self.dg) * min(1.0, dt * rate)
        self.tuck += ((1.0 if self.mode == "jet" and self._dg_goal else 0.0) - self.tuck) * min(1.0, dt * 7)
        self._update_frame(dt)
        self._animate(now, dt)
        free = self.mode in FREE_MODES
        self.bias += ((0.0 if free else 63.0) - self.bias) * min(1.0, dt * 6)
        self._web_step(now)
        if not self.hidden:
            self._place()
            self._thread_place(now)
            self._draw(now)
        self.win.after(FPS_MS, self._frame)

    def _place(self):
        k = self.k
        fx = self.x + math.sin(self.rot) * self.bias * k
        fy = self.y - math.cos(self.rot) * self.bias * k
        self.wx = int(min(max(fx - self.W / 2, self.left), max(self.right - self.W, self.left)))
        self.wy = int(min(max(fy - self.H / 2, self.top), max(self.bottom - self.H, self.top)))
        geom = f"{self.W}x{self.H}+{self.wx}+{self.wy}"
        if geom != self._last_geom:
            self.win.geometry(geom)
            self._last_geom = geom

    # ---------- the silk thread (its own sliver of a window) and the corner web ----------
    def _thread_place(self, now):
        seg = None
        if self.silk_on:
            seg = (self.silk_x, self.silk_top, self.pin_s[1])
        elif self._retract is not None:
            x, yb, t0, top = self._retract
            u = (now - t0) / 0.4
            if u >= 1:
                self._retract = None
            else:
                seg = (x, top, _lerp(yb, top, _smooth(u)))
        self._silk_seg = seg
        if seg is None or seg[2] - seg[1] < 2:
            if self._thread_geom is not None and self.thread is not None:
                self.thread.withdraw()
            self._thread_geom = None
            return
        w = max(1, int(round(1.4 * self.k)))
        geom = f"{w}x{int(seg[2] - seg[1])}+{int(seg[0] - w / 2)}+{int(seg[1])}"
        try:
            if self.thread is None:
                self.thread = tk.Toplevel(self.app.root)
                self.thread.title("Custodia spider silk")
                self.thread.overrideredirect(True)
                self.thread.attributes("-topmost", self.topmost)
                self.thread.configure(bg=SILK)
                self.thread.withdraw()
            if geom != self._thread_geom:
                self.thread.geometry(geom)
                if self._thread_geom is None:
                    self.thread.deiconify()
                    if macos.IS_MAC:   # Tk's -topmost doesn't hold on the Mac: set the level
                        self.thread.after(60, lambda t=self.thread: macos.float_everywhere(
                            t, topmost=self.topmost, below=self.win))
                    self.thread.lower(self.win)
                self._thread_geom = geom
            if macos.IS_MAC and not self.topmost and now - getattr(self, "_thread_order_t", 0) > 0.5:
                # the spider can come forward (a click); keep its thread right behind it
                self._thread_order_t = now
                macos.order_below(self.thread, self.win)
        except tk.TclError:
            pass

    def _web_step(self, now):
        k = self.k
        if self.web is None:
            if self.mode == "stand" and self.idle == "web" and now - self.stand_t0 > 1.2:
                self._web_open(now)
            return
        age = now - self.web_t0
        if age >= self.web_life:
            try:
                self.web.destroy()
            except tk.TclError:
                pass
            self.web = None
            return
        build = min(1.0, age / 3.6)
        fade = min(1.0, (self.web_life - age) / 7.0)
        stage = (int(build * 24), int(fade * 8))
        if stage == self._web_stage:
            return
        self._web_stage = stage
        c = self._web_c
        c.delete("all")
        size = self._web_size
        right = self.web_corner == 1
        col = _hex(_mix((70, 88, 100), (213, 236, 247), fade))

        def P(r, a):
            x, y = r * math.cos(a) * k, r * math.sin(a) * k
            return (size - 1 - x if right else x), y

        n = 6
        radial = [math.radians(2 + 86 * i / (n - 1)) for i in range(n)]
        reach = (74, 84, 70, 80, 66, 76)
        shown = build * (n + 5 * (n - 1)) + 0.001
        for i, a in enumerate(radial):
            if i < shown:
                c.create_line(*P(0, a), *P(reach[i] * min(1.0, shown - i), a), fill=col)
        j = n
        for ring in range(5):
            r = 16 + ring * 13
            for i in range(n - 1):
                if j < shown and r < min(reach[i], reach[i + 1]) - 3:
                    a0, a1 = radial[i], radial[i + 1]
                    c.create_line(*P(r, a0), *P(r * 0.9, (a0 + a1) / 2), *P(r, a1), fill=col,
                                  smooth=True)
                j += 1
        try:
            self.web.attributes("-alpha", 0.25 + 0.75 * fade)
        except tk.TclError:
            pass

    def _web_open(self, now):
        k = self.k
        size = self._web_size = int(90 * k)
        try:
            self.web = tk.Toplevel(self.app.root)
            self.web.title("Custodia spider web")
            self.web.overrideredirect(True)
            self.web.attributes("-topmost", self.topmost)
            self.web.configure(bg=KEY)
            if sys.platform == "win32":
                self.web.attributes("-transparentcolor", KEY)
            elif sys.platform == "darwin":
                self.web.attributes("-transparent", True)
            x = self.right - size if self.web_corner == 1 else self.left
            self.web.geometry(f"{size}x{size}+{x}+{self.top}")
            self._web_c = tk.Canvas(self.web, width=size, height=size, bg=KEY,
                                    highlightthickness=0, bd=0)
            self._web_c.pack()
            self.web.after(300, lambda w=self.web: macos.float_everywhere(
                w, topmost=self.topmost, below=self.win))
            self.web.lower(self.win)
            if self.hidden:
                self.web.withdraw()
        except tk.TclError:
            self.web = None
            return
        self.web_t0 = now
        self.web_life = random.uniform(45.0, 80.0)
        self._web_stage = None

    # ---------- pose ----------
    def _animate(self, now, dt):
        """Work out what the body, sensor pod and neon want to be doing; ease towards it."""
        mode = self.mode
        pitch = lift = look = 0.0
        front = rear = clean = cal = shiver = vent = pulse = sweep = ping = web = crouch = 0.0
        hop = 0.0
        aim = False
        neon, eye = CYAN, PINK
        if mode == "stand":
            tt = now - self.stand_t0
            it = tt - 0.9
            idle = self.idle
            if self.hover:
                aim = True
            elif self.peek and tt > 0.7 and now < self.until - 0.5:
                front, lift = 1.0, 1.0
            elif idle == "clean" and 0 < it < 3.2:
                clean = _bell(it, 3.2, 0.5)
                pitch, look = -5 * clean, -22 * clean
            elif idle == "sweep" and 0 < it < 3.0:
                sweep = _bell(it, 3.0, 0.4)
                look = 34 * math.sin(it * 2.3) * sweep
            elif idle == "pulse" and 0 < it < 2.6:
                pulse = _bell(it, 2.6, 0.4)
                lift = 1.5 * pulse
            elif idle == "rear" and 0 < it < 3.6:
                rear = _bell(it, 3.6, 0.55)
                s = math.sin(it * 2.0)
                look = 26 * math.copysign(_smooth(abs(s) * 1.5), s) * rear
            elif idle == "hop" and 0 < it < 1.3:
                if it < 0.3:
                    hop = -4.5 * _smooth(it / 0.3)
                elif it < 0.78:
                    u = (it - 0.3) / 0.48
                    hop = 44 * u * (1 - u) - 4.5 * max(0.0, 1 - u * 5)
                else:
                    hop = -3.5 * math.sin(math.pi * (it - 0.78) / 0.52) * (1 - (it - 0.78) / 0.52)
            elif idle == "antenna" and 0 < it < 2.2:
                ping = _bell(it, 2.2, 0.3)
                look = 8.0
            elif idle == "vent" and 0 < it < 2.8:
                vent = _bell(it, 2.8, 0.4)
                lift, pitch = -2.5 * vent, 3 * vent
            elif idle == "calibrate" and 0 < it < 2.6:
                cal = _bell(it, 2.6, 0.3)
            elif idle == "web" and 0 < it < 4.4:
                web = _bell(it, 4.4, 0.5)
                pitch, look = -4 * web, -12 * web
            else:
                s = math.sin(now * 0.9)
                look = 13 * math.copysign(_smooth(abs(s) * 1.5), s)
        elif mode == "stare":
            rear, front = 0.8, 1.0
            neon, eye = AMBER, (RED if int(now * 2) % 2 == 0 else AMBER)
        elif mode == "patrol":
            pitch, lift = -4.0, -1.0
            neon = eye = GREEN
        elif mode == "run":
            pitch, lift = -6.0, -2.0
            flash = int(now * 7) % 2 == 0
            neon = RED if flash else _mix(RED, DARK, 0.65)
            eye = RED
        elif mode == "crouch":
            crouch, vent = 1.0, 1.0
        elif mode == "walk":
            look = -5 + 4 * math.sin(now * 1.3)
            aim = self.hover
        elif mode == "held":
            ht = now - self.drag_t0
            pitch = 6 * self.kick_amp * math.sin(2 * math.pi * self.kick_ph)
            s = math.sin(ht * 1.15 - 0.4)
            look = -20 + 30 * math.copysign(_smooth(abs(s) * 1.6), s)
            front = 1.0 if 3.4 < ht % 5.6 < 4.4 else 0.0
            neon = AMBER if int(now * 4) % 2 == 0 else RED
            eye = AMBER
        elif mode == "fall":
            look, pitch = -30.0, -6.0
            neon = eye = RED
        elif mode == "catch":
            look = -15.0
            neon, eye = AMBER, AMBER
        elif mode == "silk":
            look = 14 * math.sin(now * 0.8)
            if self.silk_state == "up":
                clean = 0.0
        elif mode == "jet":
            vent, pitch = 1.0, 4.0
        elif mode == "land":
            t = now - self.land_t0
            if t < 0.6:
                look, pitch = -25.0, -4.0
                neon, eye = AMBER, AMBER
            elif t < 1.75:
                shiver = math.sin(math.pi * min(1.0, (t - 0.6) / 0.5))
                cal = _bell(t - 0.7, 1.05, 0.2)
                neon, eye = AMBER, AMBER
            else:
                aim = True
                eye = RED
                neon = _mix(RED, CYAN, _smooth((t - 2.6) / 0.7))
                pitch = 3.0
        if self.scanning and mode in ("stand", "walk", "silk"):
            neon = eye = GREEN
        if aim:
            pm = self._pointer_model()
            if pm is not None:
                hx, hy = HEAD[0], BH + HEAD[1]
                if (pm[0] < -14 and mode in ("stand", "walk") and now >= self._face_ok
                        and now - self.turn_t0 > 0.5):
                    self._face(-self.dir, now)
                    self._face_ok = now + 1.2
                look = math.degrees(math.atan2(pm[1] - hy, max(abs(pm[0] - hx), 6.0)))
                look = max(-55.0, min(60.0, look))
                if math.hypot(pm[0] - hx, pm[1] - hy) < 16:
                    front = 1.0
        if rear:
            pitch += 22 * rear
            lift += 8 * rear
        if crouch:
            lift -= 5.0
        a = min(1.0, dt * 9)
        self.pitch += (pitch - self.pitch) * a
        self.lift_a += (lift - self.lift_a) * a
        self.look += (look - self.look) * min(1.0, dt * 11)
        self.front += (front - self.front) * min(1.0, dt * 11)
        self.rearw += (rear - self.rearw) * a
        self.cleanw, self.calw, self.sweepw, self.pingw, self.webw = clean, cal, sweep, ping, web
        self.pulsew = pulse
        self.hop = hop
        self.shiver += (shiver - self.shiver) * min(1.0, dt * 14)
        self.ventw += (vent - self.ventw) * min(1.0, dt * 6)
        self.crouchw += (crouch - self.crouchw) * a
        c = min(1.0, dt * 7)
        self.neon = _mix(self.neon, neon, 1.0 if mode in ("run", "held") else c)
        self.eye = _mix(self.eye, eye, c)

        # antenna: a springy whip kicked by the body's bounce, speed changes and pings
        dt = max(dt, 1e-3)
        bob = self._bob() + self.hop + self.lift
        kick = -1.6 * (bob - self._bob_prev) / dt
        self._bob_prev = bob
        goal = max(-30.0, min(30.0, kick - 0.12 * self.vel - 14 * self.runb))
        if ping:
            goal += 16 * ping * math.sin(now * 31)
        if mode in ("held", "fall"):
            goal += 12 * math.sin(now * 9) - self.dir * self.lag * 2
        self.ant_v += (110 * (goal - self.ant) - 8 * self.ant_v) * dt
        self.ant = max(-45.0, min(45.0, self.ant + self.ant_v * dt))

    def _bob(self):
        """Body bounce through the step cycle (two beats per cycle)."""
        return self.amp * (0.7 * math.cos(4 * math.pi * self.phase) * (1 + 0.6 * self.runb) - 0.5)

    def _step(self, u):
        """Foot position relative to its neutral spot at step-cycle position u (0..1)."""
        rb = self.runb
        duty = _lerp(WALK_DUTY, RUN_DUTY, rb)
        reach = duty * _lerp(WALK_STRIDE, RUN_STRIDE, rb)
        u %= 1.0
        if u < duty:
            return reach * (0.5 - u / duty), 0.0     # planted: slides back as the body advances
        s = (u - duty) / (1 - duty)
        return reach * (_smooth(s) - 0.5), _lerp(6.5, 10.0, rb) * math.sin(math.pi * s ** 0.85)

    def _free_foot(self, i, pair, side, rest, now):
        """Where a foot is (model units, relative to the waist) when off the surface."""
        mode = self.mode
        if mode == "fall":      # thrown wide, flailing
            f = now * 13 + i * 2.1
            return rest * 1.05 + 4 * math.sin(f), -5 + 7 * math.cos(f) + (5 if side < 0 else 0)
        if mode == "held":      # paddling in the air, curling up between bursts
            f = 2 * math.pi * self.kick_ph + i * 2.4
            a = self.kick_amp
            # servo-like: each leg snaps between poses instead of gliding
            sx = math.copysign(abs(math.sin(f)) ** 0.6, math.sin(f))
            curl = 0.52 + 0.3 * a
            return (rest * curl + a * 9 * sx + self.dir * self.lag,
                    -17 + 6 * (1 - a) + a * 7 * max(0.0, math.cos(f)) ** 1.5 + (2 if side < 0 else 0))
        tight = self.tuck
        w = 0.5 * math.sin(now * 2.3 + i * 1.7)
        if mode == "silk" and self.silk_state == "up" and pair < 2:
            # front legs haul the thread in, hand over hand
            f = now * 7 + (0 if side > 0 else math.pi) + pair
            return rest * 0.5 + 5 * math.sin(f), -13 + 4 * math.cos(f)
        x = rest * _lerp(0.62, 0.4, tight) + _lerp(2.0, 0.6, tight) * w
        y = _lerp(-15.0, -10.0, tight) + (1.5 if side < 0 else 0) + (1 - tight) * 1.5 * math.cos(now * 1.9 + i)
        return x, y

    # ---------- drawing ----------
    def _draw(self, now):
        c = self.c
        k = self.k
        c.delete("all")
        d = self.dir
        mode = self.mode
        ox, oy = self.ox - self.wx, self.oy - self.wy
        tx, ty = math.cos(self.rot), math.sin(self.rot)
        spin = math.cos(self.spin) if self.spin else 1.0
        if abs(spin) < 0.12:
            spin = math.copysign(0.12, spin)
        flat = spin != 1.0

        def T(pts):
            out = []
            for x, y in pts:
                if flat:                    # turning on the thread
                    y = BH + (y - BH) * spin
                x *= d
                out += [ox + k * (x * tx + y * ty), oy + k * (x * ty - y * tx)]
            return out

        def poly(pts, fill, outline=OUT, width=1.0, **kw):
            c.create_polygon(T(pts), fill=fill, outline=outline, width=max(1, width * k), **kw)

        def line(pts, fill, width, **kw):
            c.create_line(T(pts), fill=fill, width=max(1, width * k), capstyle="round",
                          joinstyle="round", **kw)

        def soft(pts, fill, stipple="gray50", **kw):
            try:
                c.create_polygon(T(pts), fill=fill, outline="", stipple=stipple, **kw)
            except tk.TclError:
                c.create_polygon(T(pts), fill=fill, outline="", **kw)

        amp, ph = self.amp, self.phase
        dg = self.dg
        tc, ts = self._turn(now)                     # about-turn in progress
        bodyx = math.copysign(max(abs(tc), 0.3), tc)
        shake = self.shiver * math.sin(now * 40)
        rest_w = (1 - amp) * (1 - dg)
        sway = rest_w * 1.2 * math.sin(now * 0.6)
        breath = (1 - amp) * 0.5 * math.sin(now * 1.8)
        hop_air = max(0.0, self.hop - 1.0)
        bx = sway + shake * 0.8
        by = BH + self._bob() + breath + self.lift + self.lift_a + self.hop
        pitch = self.pitch + shake * 1.5 + amp * 1.2 * math.sin(4 * math.pi * ph + 0.8)
        ar = math.radians(pitch)
        cb, sb = math.cos(ar), math.sin(ar)
        sqy = 1 + self.squash
        sqx = (1 - 0.6 * self.squash) * bodyx

        def B(pts):
            """Body-local points -> model space."""
            return [(bx + x * sqx * cb - y * sqy * sb, by + x * sqx * sb + y * sqy * cb)
                    for x, y in pts]

        # colours for this frame
        glow = 0.75 + 0.25 * math.sin(now * 2.4)
        if self.pulsew:
            glow = _lerp(glow, 0.55 + 0.75 * abs(math.sin(now * 5.5)), self.pulsew)
        neon = _mix(self.neon, WHITE, max(0.0, glow - 1) * 0.8)
        neon = _mix(DARK, neon, min(1.0, 0.45 + 0.55 * glow))
        NEON = _hex(neon)
        NEON_DIM = _hex(_mix(neon, DARK, 0.62))
        EYE = _hex(self.eye)
        EYE_DIM = _hex(_mix(self.eye, DARK, 0.55))
        EYE_HOT = _hex(_mix(self.eye, WHITE, 0.6))
        hot = self.ventw
        VENT = _hex(_mix(_mix(PINK, DARK, 0.45), _mix(AMBER, WHITE, 0.25), hot))

        # ---- legs: work them all out first ----
        cal_t = now - (self.land_t0 + 0.7 if mode == "land" else self.stand_t0 + 0.9)
        rear, clean, web = self.rearw, self.cleanw, self.webw
        legs = []
        feet_x = []
        e_inv = 1.0 / k
        for i, (pair, side, off) in enumerate(LEGS):
            (hx0, hy0), l1, l2, rest, wind = LEG[pair]
            se = side * tc                           # which side of the body it is on now
            far = se < 0
            # surface target: the planted spot on the real screen edge
            gx, gy = self._step(ph + off)
            rel = (rest + 3 * (1 - se)) * tc + side * 13 * ts + amp * gx
            wxp, wyp = self._pt(self.s + d * rel * k)
            vx, vy = (wxp + self.snap_x - self.ox) * e_inv, (wyp + self.snap_y - self.oy) * e_inv
            fx, fy = d * (vx * tx + vy * ty), vx * ty - vy * tx
            fy += amp * gy + hop_air * 0.9
            if ts > 0.01:                            # shuffle round during an about-turn
                fy += 3.5 * ts * (0.5 + 0.5 * math.sin(now * 30 + i * 2.6))
            if self.calw:                            # legs tap one after another
                u = cal_t * 3.4 - i * 0.55
                if 0 < u % 4.6 < 1:
                    fy += 7 * self.calw * math.sin(math.pi * (u % 4.6))
                    fx += 2.5 * self.calw * math.sin(2 * math.pi * (u % 4.6))
            if pair == 0:
                sg = 1 if side > 0 else -1
                if rear:                             # front legs up and feeling the air
                    fx = _lerp(fx, 50 + 3 * math.sin(now * 3.1 + sg), rear)
                    fy = _lerp(fy, 30 + 7 * math.sin(now * 2.4 + sg * 1.3) + sg * 5, rear)
                if clean:                            # rubbing the two front feet together
                    f = now * 13
                    fx = _lerp(fx, 41.0 + 1.8 * math.sin(f) * sg, clean)
                    fy = _lerp(fy, 10.5 + 2.6 * math.cos(f) * sg, clean)
                if web:                              # weaving
                    f = now * 8 + (0 if side > 0 else math.pi)
                    fx = _lerp(fx, 42 + 5 * math.sin(f), web)
                    fy = _lerp(fy, 9 + 7 * max(0.0, math.cos(f)), web)
            elif pair == 1 and rear:
                fx = _lerp(fx, 36 + 2 * math.sin(now * 2.7 + side), rear * 0.8)
                fy = _lerp(fy, 7 + 4 * math.sin(now * 2.2 + side * 2), rear * 0.8)
            hx, hy = B([(hx0 + (2.5 if far else 0.0), hy0 + (1.0 if far else 0.0))])[0]
            hx += side * 4 * ts
            if dg > 0.001:
                rx, ry = self._free_foot(i, pair, side, rest + (6 if far else 0), now)
                fx, fy = _lerp(fx, bx + rx, dg), _lerp(fy, by + ry, dg)
            k1, k2, foot = _ik(hx, hy, fx, fy, l1, l2)
            if wind < 0:
                k1, k2 = k2, k1
            w = 0.5 + 0.5 * tc                       # knee swings through as it turns round
            knee = (_lerp(k2[0], k1[0], w), _lerp(k2[1], k1[1], w))
            legs.append((far, (hx, hy), knee, foot, pair))
            if fy < 0.6 and dg < 0.3:
                feet_x.append(fx)

        def draw_leg(far, hip, knee, foot, pair):
            fl = 4.8 if pair in (0, 3) else 4.4
            if far:
                poly(_taper(hip, knee, fl - 1.0, 3.6), FAR_2)
                poly(_taper(knee, foot, 3.6, 0.7), FAR_1)
                poly(_circle(knee[0], knee[1], 2.2, 8), FAR_1)
                return
            ux, uy = knee[0] - hip[0], knee[1] - hip[1]
            # hydraulic ram from the body to the middle of the upper leg
            root = (hip[0] - 2.2 * (1 if ux >= 0 else -1), hip[1] + 5.0)
            mid = (hip[0] + ux * 0.56, hip[1] + uy * 0.56)
            rm = (_lerp(root[0], mid[0], 0.55), _lerp(root[1], mid[1], 0.55))
            line([root, mid], CHROME, 0.9)
            line([root, rm], JOINT, 2.4)
            poly(_taper(hip, knee, fl, 3.6), ARM)                      # upper leg plate
            ln = math.hypot(ux, uy) or 1.0
            nx, ny = -uy / ln, ux / ln
            if ny < 0:
                nx, ny = -nx, -ny
            line([(hip[0] + ux * 0.14 + nx * 1.5, hip[1] + uy * 0.14 + ny * 1.5),
                  (hip[0] + ux * 0.84 + nx * 1.1, hip[1] + uy * 0.84 + ny * 1.1)], ARM_HI, 0.9)
            vx, vy = foot[0] - knee[0], foot[1] - knee[1]
            m1 = (knee[0] + vx * 0.62, knee[1] + vy * 0.62)
            poly(_taper(knee, m1, 3.8, 2.3), ARM_D)                        # lower leg
            poly(_taper(m1, foot, 2.3, 0.5), CHROME)                     # steel spike foot
            line([(knee[0] + vx * 0.14, knee[1] + vy * 0.14),
                  (knee[0] + vx * 0.5, knee[1] + vy * 0.5)], NEON, 1.0)  # neon strip
            poly(_circle(knee[0], knee[1], 2.9, 10), JOINT)              # knee servo
            poly(_circle(knee[0], knee[1], 1.2, 6), JOINT_HI, outline="")

        # ---- back to front ----
        seg = self._silk_seg
        if seg is not None and self.silk_on:
            sp = T(B([(-45.0, 0.7)]))
            c.create_line(sp[0], sp[1], seg[0] - self.wx, min(seg[1] - self.wy, sp[1]),
                          fill=SILK, width=max(1, 1.2 * k))
        for lg in legs:
            if lg[0]:
                draw_leg(*lg)

        # jump-jet flames
        if mode == "jet" or self.crouchw > 0.5:
            pw = 1.0 if mode == "jet" else 0.35
            for jx, jy in JETS:
                fl = pw * (11 + 5 * math.sin(now * 47 + jx))
                poly(B([(jx - 2.6, jy), (jx + 2.6, jy), (jx + 0.6 * math.sin(now * 31), jy - fl)]),
                     _hex(PINK), outline="")
                poly(B([(jx - 1.3, jy), (jx + 1.3, jy), (jx, jy - fl * 0.55)]),
                     _hex(_mix(CYAN, WHITE, 0.55)), outline="")

        poly(B(SPIN_NOZZLE), ARM)
        if web or self.silk_on:
            poly(B(_circle(-45.0, 0.7, 1.3, 6)), SILK, outline="")
        for jx, jy in JETS:
            poly(B(_rect(jx - 2.8, jy - 1.4, jx + 2.8, jy + 2.0)), JOINT)
        poly(B(ABDOMEN), ARM_D, width=1.4)
        for plate, tone in zip(AB_PLATES, (ARM_M, ARM_L, ARM_M)):
            poly(B(plate), tone)
        line(B(AB_HI), ARM_HI, 1.0)
        line(B(AB_STRIPE), NEON_DIM, 2.4)
        line(B(AB_STRIPE), NEON, 1.0)
        poly(B(AB_MARK), EYE, outline="")
        for v in VENTS:
            line(B(v), OUT, 2.2)
            line(B(v), VENT, 1.0)
        poly(B(_circle(-3.5, 1.0, 4.6, 10)), JOINT)                      # waist joint
        poly(B(THORAX), ARM_D, width=1.4)
        poly(B(TH_SHELL), ARM_L)
        line(B(TH_HI), ARM_HI, 1.0)
        # status LEDs along the flank
        for j, (lx, ly) in enumerate(LEDS):
            if mode in ("run", "held", "fall"):
                on = int(now * 8) % 3 == j
                col = _hex(RED) if on else "#4a1616"
            elif self.scanning:
                on = int(now * 5) % 3 == j
                col = _hex(GREEN) if on else "#2c4a16"
            elif mode == "land" and not self._glaring:
                col = _hex(AMBER) if int(now * 6) % 2 == 0 else "#4a3410"
            else:
                on = j == 0 and (now % 2.0) < 0.25
                col = "#34c759" if on else ("#1f5f33" if j == 0 else NEON_DIM)
            poly(B(_circle(lx, ly, 1.0, 6)), col, outline="")
        for hx0, hy0 in (LEG[0][0], LEG[1][0], LEG[2][0], LEG[3][0]):
            poly(B(_circle(hx0, hy0, 2.7, 8)), JOINT)

        # antenna
        ab = B([ANT_BASE])[0]
        aa = math.radians(118 + self.ant * (-1 if bodyx < 0 else 1) + pitch)
        a1 = (ab[0] + 9 * math.cos(aa - 0.25), ab[1] + 9 * math.sin(aa - 0.25))
        a2 = (ab[0] + 19 * math.cos(aa), ab[1] + 19 * math.sin(aa))
        line([ab, a1, a2], JOINT_HI, 0.9, smooth=True)
        poly(_circle(ab[0], ab[1], 1.4, 6), JOINT, outline="")
        tip_on = self.pingw or (now % 1.6) < 0.2 or mode in ("run", "held")
        poly(_circle(a2[0], a2[1], 1.3, 6), EYE if tip_on else EYE_DIM, outline="")
        if self.pingw:
            for j in range(2):
                u = (now * 1.8 + j * 0.5) % 1.0
                pts = T(_circle(a2[0], a2[1], 2 + 9 * u, 12))
                c.create_polygon(pts, fill="", outline=NEON if u < 0.6 else NEON_DIM,
                                 width=max(1, k))

        # near legs: the back pair now (the third over the fourth), the front pair after the
        # sensor pod and its light so they arch over them (the second over the first)
        near = {lg[4]: lg for lg in legs if not lg[0]}
        for pair in (3, 2):
            if pair in near:
                draw_leg(*near[pair])

        # sensor pod with the eye cluster
        blink = False
        if now >= self._blink_at:
            blink = True
            if now >= self._blink_at + 0.13:
                self._blink_at = now + random.uniform(2.5, 6.0)
        front = self.front

        def Hd(pts):
            return B(_rotate(pts, self.look, *HEAD))

        for fang in FANGS:
            poly(Hd(fang), CHROME)
        poly(Hd(_circle(-1.5, 0.5, 4.6, 10)), JOINT)
        poly(Hd(POD), POD_C, width=1.3)
        line(Hd(POD_HI), CHROME, 0.9)
        line(Hd(POD_SEAM), ARM, 0.9)
        for ex, ey, er in EYES:
            poly(Hd(_circle(ex, ey, er + 0.7, 8)), LENS_DARK, outline="")
            poly(Hd(_circle(ex, ey, er, 8)), ARM_D if blink else EYE, outline="")
        lx, ly = LENS
        lr = 3.3 + 0.7 * front
        poly(Hd(_circle(lx, ly, lr + 1.1, 14)), LENS_DARK)
        if blink:
            poly(Hd(_circle(lx, ly, lr, 12)), ARM, outline="")
            line(Hd([(lx - lr, ly), (lx + lr, ly)]), LENS_DARK, 0.8)
        else:
            poly(Hd(_circle(lx, ly, lr, 12)), EYE_DIM, outline="")
            px = lx + 1.3 * (1 - front)
            poly(Hd(_circle(px, ly, lr * (0.62 + 0.1 * front), 10)), EYE, outline="")
            poly(Hd(_circle(px + 0.3 * (1 - front), ly, lr * 0.3, 8)), LENS_DARK, outline="")
            poly(Hd(_circle(px + 0.9, ly + 1.2, 0.75, 6)), EYE_HOT, outline="")
        lens = Hd([(lx + 2.5, ly)])[0]

        # soft shadow under the feet, on the floor only
        on_floor = mode not in FREE_MODES and abs(self.rot) < 0.2
        if on_floor and feet_x:
            sx = sum(feet_x) / len(feet_x)
            sr = 30 + 3.2 * len(feet_x) - 1.2 * hop_air
            try:
                c.tag_lower(c.create_oval(
                    ox + (d * sx - sr) * k, oy - 1.5 * k, ox + (d * sx + sr) * k, oy + 3 * k,
                    fill=SHADOW, outline="", stipple="gray50"))
            except tk.TclError:
                pass

        # steam from the heat vents
        if hot > 0.05 and mode != "jet":
            vx0, vy0 = B([VENT_AT])[0]
            for j in range(4):
                u = (now * 0.9 + j * 0.25) % 1.0
                r = (1.6 + 3.6 * u) * min(1.0, hot * 1.5)
                pts = _circle(vx0 - 5 * u + 1.5 * math.sin(now * 3 + j * 2), vy0 + 2 + 17 * u, r, 9)
                soft(pts, STEAM[j % 2], "gray50" if u < 0.55 else "gray25")

        # eye-cluster sweep (idle) / scanning laser on the surface ahead
        if self.sweepw > 0.05 and front < 0.5:
            la = math.radians(self.look + pitch)
            far_pt = lambda da, r: (lens[0] + r * math.cos(la + da), lens[1] + r * math.sin(la + da))
            soft([lens, far_pt(-0.13, 44), far_pt(0.13, 44)], NEON, "gray25")
            line([lens, far_pt(0, 46)], NEON, 0.8)
        if self.scanning and mode in ("patrol", "stand", "walk") and tc > 0.9 and dg < 0.1:
            lim = self.W / 2 / k - 10
            x0, x1 = lens[0] + 10, min(lens[0] + 52, lim)
            xh = _lerp(x0, x1, 0.5 + 0.5 * math.sin(now * 2.6))
            GR = _hex(GREEN)
            soft([lens, (x0, 0.4), (x1, 0.4)], GR, "gray25")
            line([(x0, 0.6), (x1, 0.6)], _hex(_mix(GREEN, DARK, 0.5)), 1.0)
            line([lens, (xh, 0.6)], GR, 1.1)
            poly(_circle(xh, 0.9, 2.0, 8), _hex(_mix(GREEN, WHITE, 0.6)), outline="")

        # the front pair goes over the head and the scanner light
        for pair in (0, 1):
            if pair in near:
                draw_leg(*near[pair])

        # dust and sparks kicked up by a landing
        de = (now - self.dust_t0) / 0.7
        if 0 <= de < 1 and mode not in FREE_MODES:
            g = 1 - (1 - de) ** 2.5
            fade = 1 - _smooth((de - 0.5) / 0.5)
            s = self.dust_s
            for i, (sd, sp, sz, yy) in enumerate(((-1, 30, 5.0, 2.0), (1, 32, 5.5, 2.5),
                                                  (-1, 16, 4.2, 5.0), (1, 17, 4.6, 5.5),
                                                  (-1, 44, 3.4, 1.5), (1, 46, 3.6, 1.5))):
                r = sz * (0.55 + 0.75 * g) * fade * (0.6 + 0.4 * s)
                if r < 0.6:
                    continue
                pts = _circle(sd * (8 + sp * g * (0.5 + 0.5 * s)), yy + 5 * g, r, 9)
                soft(pts, DUST[i % 2], "gray50") if de > 0.5 else poly(pts, DUST[i % 2], outline="")
            if de < 0.5 and s > 0.4:
                u = de / 0.5
                for i in range(8):
                    a = math.radians((18 + 20 * (i // 2)) * (1 if i % 2 else -1) + 90)
                    fx = (45 if i % 2 else -43) * (0.5 + 0.5 * (i // 2 % 2))
                    sp = (16 + 5 * (i % 3)) * s
                    x0 = fx - math.cos(a) * sp * u
                    y0 = math.sin(a) * sp * u * (1.6 - 1.4 * u)
                    line([(x0, y0 + 0.5), (x0 - math.cos(a) * 3 * (1 - u), y0 + 0.5 + 2.5 * (1 - u))],
                         SPARK[i % 3], 1.0)
        se = (now - self.settle_t0) / 0.3
        if 0 <= se < 1 and self.settle_s > 0.5 and mode not in FREE_MODES:
            for i in range(4):
                fx = (-43, 45, -15, 23)[i]
                line([(fx, 0.8), (fx + (4 + 5 * se) * (1 if i % 2 else -1), 1 + 7 * se * (1 - se) * 3)],
                     SPARK[i % 3], 0.9)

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
            hp = T(Hd([(4.0, 2.0)]))
            self._bubble(text, hp[0], hp[1])

    def _bubble(self, text, hx, hy):
        """An upright speech bubble on the open side of the spider, tail towards its head."""
        c, k = self.c, self.k
        nx, ny = math.sin(self.rot), -math.cos(self.rot)      # away from the surface
        if self.mode in FREE_MODES:
            if abs(nx) > 0.7:                                  # hanging head down: beside it
                nx, ny = (1.0 if hx < self.W / 2 else -1.0), -0.35
            else:
                nx, ny = 0.0, (-1.0 if hy > 78 * k else 1.0)
        tid = c.create_text(0, 0, text=text, fill=TEXT, font=(FONT, 8, "bold"),
                            width=self.W - (12 if abs(nx) < 0.5 else 84) * k,
                            justify="center", anchor="center")
        x0, y0, x1, y1 = c.bbox(tid)
        pad = 5 * k
        w, h = (x1 - x0) / 2 + pad, (y1 - y0) / 2 + pad
        ln = math.hypot(nx, ny) or 1.0
        nx, ny = nx / ln, ny / ln
        gap = (30 if abs(nx) < 0.5 else 46) * k
        bx = hx + nx * (gap + w * abs(nx))
        by = hy + ny * (gap + h) if abs(ny) > 0.3 else hy
        bx = min(max(bx, w + 2), self.W - w - 2)
        by = min(max(by, h + 2), self.H - h - 2)
        c.coords(tid, bx, by)
        r = c.create_rectangle(bx - w, by - h, bx + w, by + h, fill=BUBBLE, outline=BUBBLE_EDGE)
        # tail: from the nearest point of the box towards the head
        qx, qy = min(max(hx, bx - w + 5 * k), bx + w - 5 * k), min(max(hy, by - h + 5 * k), by + h - 5 * k)
        dx, dy = hx - qx, hy - qy
        dist = math.hypot(dx, dy)
        if dist > 6 * k:
            ux, uy = dx / dist, dy / dist
            tl = min(dist - 4 * k, 12 * k)
            # start just inside the box edge so the tail joins it
            ex = (w - abs(qx - bx)) / abs(ux) if abs(ux) > 1e-6 else 1e9
            ey = (h - abs(qy - by)) / abs(uy) if abs(uy) > 1e-6 else 1e9
            e = max(0.0, min(ex, ey) - 1)
            sx, sy = qx + ux * e, qy + uy * e
            t = c.create_polygon(sx - uy * 4 * k, sy + ux * 4 * k, sx + uy * 4 * k, sy - ux * 4 * k,
                                 sx + ux * tl, sy + uy * tl, fill=BUBBLE, outline=BUBBLE_EDGE)
            c.tag_lower(t, r)
        c.tag_raise(r)
        c.tag_raise(tid)
