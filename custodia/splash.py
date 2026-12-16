"""Start-up splash: a retro pixel-art card in the middle of the screen.

One splash for every character and theme: a close-up of the Custodia ostrich (the one with a
surveillance camera for a head, see mascot.py) in three-quarter view against a dusk sky, with
a chunky CUSTODIA wordmark and a loading bar underneath. Everything is drawn pixel by pixel on
a small grid (120 x 112 "art pixels", a fixed palette) and scaled up with whole-number
factors, so the pixels stay crisp. The animation steps like a sprite sheet: the bird pops up,
the lens irises open and focuses, the status light blinks, a glint sweeps the glass.
`render()` draws one frame, so the same code makes the app's splash and the preview GIF.
"""

import math
import sys

try:
    from PIL import Image, ImageChops
except ImportError:          # no Pillow: the app simply starts without a splash
    Image = None

from custodia import glassui, macos, themes

GW, GH = 120, 112            # the art grid
W, H = GW * 3, GH * 3        # card size at scale 1 (one art pixel = 3 screen pixels)
INTRO = 2.4                  # seconds until the intro has fully played
OUTRO = 0.3                  # fade when loading is done
PANEL_Y = 82                 # the grid row where the title panel starts
FPS = 12.0                   # sprite frame rate of the stepped animation

# ---- palette: one letter per colour ('.' is transparent) ----
PAL = {
    "o": "#12131b",   # outline
    # dusk sky, top to horizon
    "a": "#0c0e1e", "b": "#141736", "c": "#201c4c", "d": "#35225c", "e": "#552a66",
    "f": "#80346a",
    # sun
    "y": "#ffd27a", "u": "#ff9d5c", "v": "#ee6379",
    # body feathers, dark to rim light
    "1": "#1b1b22", "2": "#2b2b33", "3": "#3d3d4a", "4": "#5e5e70",
    # plumes (white ruff, wing tips)
    "P": "#f4f1e8", "Q": "#d8d2c6", "R": "#a39c94",
    # neck skin
    "K": "#f3cbb8", "S": "#dba591", "T": "#b27a6d", "X": "#7b4a50",
    # camera housing
    "W": "#ffffff", "C": "#e6e9ee", "D": "#b4bcc9", "E": "#8690a2", "F": "#586176",
    "N": "#1b1f29", "L": "#2b3550", "B": "#3f66b8", "G": "#7db4ff",
    # status lights
    "r": "#ff3b30", "m": "#7c1f2a", "g": "#3ecf8e", "h": "#1d7a5d",
}


def _rgb(h):
    h = h.lstrip("#")
    return tuple(int(h[i:i + 2], 16) for i in (0, 2, 4))


RGB = {k: _rgb(v) for k, v in PAL.items()}


def _clamp(v, a=0.0, b=1.0):
    return a if v < a else b if v > b else v


# ---------------------------------------------------------------- tiny pixel rasteriser
class Grid:
    """A small sheet of palette letters. Shapes are filled by testing pixel centres, so they
    come out the same at every scale and never anti-aliased."""

    def __init__(self, w=GW, h=GH):
        self.w, self.h = w, h
        self.g = [[None] * w for _ in range(h)]

    def get(self, x, y):
        return self.g[y][x] if 0 <= x < self.w and 0 <= y < self.h else None

    def px(self, x, y, c, only=None):
        if 0 <= x < self.w and 0 <= y < self.h:
            if only is None or self.g[y][x] in only:
                self.g[y][x] = c

    def pts(self, c, points, only=None):
        for x, y in points:
            self.px(x, y, c, only)

    def rect(self, x0, y0, x1, y1, c, only=None):
        for y in range(y0, y1 + 1):
            for x in range(x0, x1 + 1):
                self.px(x, y, c, only)

    def ell(self, cx, cy, rx, ry, c, only=None):
        for y in range(int(cy - ry) - 1, int(cy + ry) + 2):
            for x in range(int(cx - rx) - 1, int(cx + rx) + 2):
                dx, dy = (x + 0.5 - cx) / rx, (y + 0.5 - cy) / ry
                if dx * dx + dy * dy <= 1.0:
                    self.px(x, y, c, only)

    def poly(self, pts, c, only=None):
        xs, ys = [p[0] for p in pts], [p[1] for p in pts]
        n = len(pts)
        for y in range(int(min(ys)) - 1, int(max(ys)) + 2):
            py = y + 0.5
            for x in range(int(min(xs)) - 1, int(max(xs)) + 2):
                pxc, inside = x + 0.5, False
                for i in range(n):
                    x0, y0 = pts[i]
                    x1, y1 = pts[(i + 1) % n]
                    if (y0 > py) != (y1 > py) and pxc < x0 + (py - y0) * (x1 - x0) / (y1 - y0):
                        inside = not inside
                if inside:
                    self.px(x, y, c, only)

    def line(self, x0, y0, x1, y1, c, only=None):
        dx, dy = abs(x1 - x0), -abs(y1 - y0)
        sx, sy = (1 if x0 < x1 else -1), (1 if y0 < y1 else -1)
        err = dx + dy
        while True:
            self.px(x0, y0, c, only)
            if x0 == x1 and y0 == y1:
                return
            e2 = 2 * err
            if e2 >= dy:
                err += dy
                x0 += sx
            if e2 <= dx:
                err += dx
                y0 += sy

    def outline(self, c="o"):
        """A one-pixel outline around everything drawn so far."""
        edge = []
        for y in range(self.h):
            for x in range(self.w):
                if self.g[y][x] is None and (self.get(x - 1, y) or self.get(x + 1, y)
                                             or self.get(x, y - 1) or self.get(x, y + 1)):
                    edge.append((x, y))
        self.pts(c, edge)
        return self

    def put(self, other, dx=0, dy=0):
        for y in range(other.h):
            row = other.g[y]
            for x in range(other.w):
                if row[x] is not None:
                    self.px(x + dx, y + dy, row[x])
        return self

    def image(self):
        im = Image.new("RGBA", (self.w, self.h), (0, 0, 0, 0))
        data = []
        for row in self.g:
            for c in row:
                data.append(RGB[c] + (255,) if c else (0, 0, 0, 0))
        im.putdata(data)
        return im


# ---------------------------------------------------------------- the ostrich, part by part
# Light comes from the upper left. The camera looks out of the picture to the right and a
# little towards us: we see its long side (lit) and its front face with the lens (in shade).
NEAR_X = 68                      # the housing's near vertical edge
LENS = (83.5, 22.5)              # centre of the front glass
LED = (49, 23)                   # status light on the side of the housing


def _bez(p0, p1, p2, p3, n=60):
    out = []
    for i in range(n + 1):
        t = i / n
        u = 1 - t
        out.append((u * u * u * p0[0] + 3 * u * u * t * p1[0] + 3 * u * t * t * p2[0] + t ** 3 * p3[0],
                    u * u * u * p0[1] + 3 * u * u * t * p1[1] + 3 * u * t * t * p2[1] + t ** 3 * p3[1],
                    t))
    return out


NECK = _bez((60.5, 40), (64, 53), (46, 56), (51.5, 84))


def _neck():
    g = Grid()
    def rad(t):
        return 3.3 + 2.6 * t
    for x, y, t in NECK:                       # shadow side first, then the lit side over it
        g.ell(x, y, rad(t), rad(t), "T")
    for x, y, t in NECK:
        g.ell(x - 1.4, y, rad(t) - 1.1, rad(t), "S", only=("T",))
    for x, y, t in NECK:
        g.ell(x - rad(t) * 0.5, y, rad(t) * 0.26, rad(t) * 0.6, "K", only=("S",))
    for y in range(40, 46):                    # the head's shadow falls on the top of the neck
        for x in range(GW):
            if g.get(x, y) in ("S", "K") and (y < 44 or (x + y) % 2 == 0):
                g.px(x, y, "T")
            elif g.get(x, y) == "T" and y < 43:
                g.px(x, y, "X")
    for x, y in ((63, 49), (62, 53), (59, 57), (57, 61)):    # a few skin creases
        g.px(x, y, "X", only=("T",))
        g.px(x - 1, y, "T", only=("S",))
    return g.outline()


def _cable():
    g = Grid()
    path = _bez((44, 30), (33, 33), (36, 47), (56, 46), 80)
    for x, y, _ in path:
        g.rect(int(x), int(y), int(x) + 1, int(y) + 1, "N")
    for x, y, t in path:
        if 0.2 < t < 0.75:
            g.px(int(x), int(y), "F")
    return g.outline()


def _mount():
    g = Grid()
    g.rect(56, 34, 65, 37, "N")                # yoke under the housing
    g.rect(57, 35, 59, 35, "F")
    g.ell(60.5, 40, 3.6, 3.2, "E")             # ball joint
    g.ell(59.7, 39.3, 2.0, 1.6, "D", only=("E",))
    g.px(58, 38, "C")
    g.rect(60, 40, 61, 40, "F")
    return g.outline()


def _housing():
    g = Grid()
    side = [(42, 12), (NEAR_X, 10), (NEAR_X, 35), (42, 33)]
    front = [(NEAR_X, 10), (88, 12), (88, 33), (NEAR_X, 35)]
    g.poly(side, "C")
    g.poly(front, "D")
    for x in range(42, 88):                    # shade the undersides and under the sun shield
        ys = [y for y in range(GH) if g.get(x, y)]
        top, bot = ys[0], ys[-1]
        lit = x < NEAR_X
        g.px(x, top, "D" if lit else "E")
        g.px(x, top + 1, "D" if lit else "E")
        g.px(x, bot, "E" if lit else "F")
        g.px(x, bot - 1, "D" if lit else "E")
        if lit:
            g.px(x, top + 2, "W")
    for y in range(13, 33):                    # the near corner catches the light
        g.px(NEAR_X - 1, y, "W", only=("C",))
        g.px(NEAR_X, y, "C", only=("D",))
    # rear cap and body seam
    for y in range(12, 34):
        g.px(42, y, "E", only=("C", "D", "W"))
        g.px(43, y, "D", only=("C", "W"))
        g.px(44, y, "D", only=("C", "W"))
        g.px(45, y, "E", only=("C", "D", "W"))
        g.px(61, y, "D", only=("C", "W"))
    for y in (26, 28, 30):                     # cooling slits
        g.rect(52, y, 57, y, "D", only=("C",))
    # status light bezel (the light itself is drawn per frame)
    g.ell(LED[0] + 0.5, LED[1] + 0.5, 3.3, 3.3, "N")
    g.ell(LED[0] + 0.5, LED[1] + 0.5, 2.3, 2.3, "F")
    for x, y in ((73, 31), (77, 33), (81, 33)):   # IR lamps under the lens
        g.px(x, y, "N")
    return g.outline()


def _barrel():
    """Lens barrel: a short tube sticking out of the front face, towards the right."""
    g = Grid()
    g.ell(77.3, 22.5, 7.4, 10.3, "F")          # bezel plate on the face
    g.ell(77.0, 22.2, 6.6, 9.6, "E", only=("F",))
    steps = 11
    for i in range(steps + 1):
        k = i / steps
        cx = 78.0 + 5.5 * k
        rx, ry = 6.4 - 0.8 * k, 9.2 - 1.0 * k
        ring = 3 <= i <= 5                     # the focus ring, a darker band
        for y in range(8, 36):
            for x in range(68, 96):
                dx, dy = (x + 0.5 - cx) / rx, (y + 0.5 - 22.5) / ry
                if dx * dx + dy * dy <= 1.0:
                    v = dy
                    if ring:
                        c = "E" if v < -0.55 else "F" if v < 0.35 else "N"
                    else:
                        c = "W" if v < -0.82 else "C" if v < -0.5 else "D" if v < 0.1 \
                            else "E" if v < 0.6 else "F"
                    g.px(x, y, c)
    g.ell(LENS[0], LENS[1], 5.6, 8.2, "N")     # front rim
    g.ell(LENS[0] + 0.5, LENS[1] + 0.5, 5.1, 7.7, "F", only=("N",))
    g.ell(LENS[0] + 0.6, LENS[1] + 0.8, 5.0, 7.5, "N", only=("F",))
    return g.outline()


def _shield():
    """The sun shield: a slab on top that sticks out over the lens."""
    g = Grid()
    side = [(39, 8), (72, 5.4), (72, 9.4), (39, 12)]
    front = [(72, 5.4), (93, 8), (93, 12), (72, 9.4)]
    g.poly(side, "C")
    g.poly(front, "D")
    for x in range(39, 93):
        ys = [y for y in range(GH) if g.get(x, y)]
        if not ys:
            continue
        g.px(x, ys[0], "W" if x < 72 else "C")
        g.px(x, ys[-1], "D" if x < 72 else "E")
    return g.outline()


def _in(x, y, cx, cy, rx, ry):
    dx, dy = (x + 0.5 - cx) / rx, (y + 0.5 - cy) / ry
    return dx * dx + dy * dy <= 1.0


def _lens(stage, glint):
    """The front glass. stage 0 = shutter closed ... 3 = open and in focus;
    glint 0 = none, 1..4 = a streak of light crossing the glass."""
    g = Grid()
    cx, cy = LENS
    rx, ry = 4.4, 7.0
    glass = [(x, y) for y in range(12, 33) for x in range(76, 92) if _in(x, y, cx, cy, rx, ry)]
    if stage == 0:
        for x, y in glass:                     # shutter blades
            d = (x - cx) * 0.9 + (y - cy) * 0.45
            g.px(x, y, "N" if int(d + 40) % 3 == 0 else "F" if y > cy else "E")
    else:
        iris = ((0, 0), (1.0, 1.6), (3.0, 4.9), (2.1, 3.4))[stage]   # overshoots, then settles
        for x, y in glass:
            c = "L"
            if not _in(x, y, cx + 1.0, cy + 1.4, rx - 0.4, ry - 0.5):
                c = "B"                        # coating catching the sky, upper left
            if _in(x, y, cx + 0.3, cy + 0.2, iris[0], iris[1]):
                c = "N"
            g.px(x, y, c)
        if stage >= 2:                         # reflections in the glass
            g.pts("G", ((80, 19), (80, 20), (81, 18), (81, 17), (82, 16)), only=("B", "L"))
            g.pts("W", ((81, 19), (81, 20)))
            g.pts("B", ((86, 26), (86, 27), (85, 28)), only=("L",))
        if stage == 3:
            g.px(84, 22, "B")                  # the pupil's own little highlight
    if glint:
        off = (-7, -3, 1, 5)[glint - 1]
        for x, y in glass:
            d = int(x - cx - off + (y - cy) * 0.5 + 100) - 100
            if d == 0:
                g.px(x, y, "W")
            elif d == 1:
                g.px(x, y, "G")
    return g


def _hash(a, b):
    n = (a * 73856093) ^ (b * 19349663)
    return ((n ^ (n >> 13)) * 1274126177) & 0x7FFFFFFF


def _back(x):
    """Height of the body's top edge at column x: the back is highest behind the neck."""
    if x < 32:
        return 56 + 26 * ((32 - x) / 27.0) ** 2
    return 56 + 26 * ((x - 32) / 54.0) ** 2


def _body(flutter=0):
    """The top of the fluffy body: loose dark feathers hanging over one another. The neck
    comes out of its front (right) end; the back runs off to the left."""
    g = Grid(GW, GH + 8)
    sil = Grid(GW, GH + 8)
    for x in range(5, 87):
        for y in range(int(_back(x)) + 2, sil.h):
            sil.px(x, y, "1")
    for i, x in enumerate(range(7, 86, 5)):     # a tufty edge instead of a smooth line
        r = 3.0 + _hash(i, 7) % 3 * 0.6
        sil.ell(x + _hash(i, 3) % 3 - 1, _back(x) + 2.5, r, r, "1")
    mask = {(x, y) for y in range(sil.h) for x in range(sil.w) if sil.g[y][x]}
    for x, y in mask:
        g.px(x, y, "1")
    row = 0
    for cy in range(GH + 6, 56, -4):           # bottom row first; upper rows hang over it
        feathers = []
        for i, cx in enumerate(range((row % 2) * 3 + 2, 92, 6)):
            h = _hash(i, row)
            fx, fy = cx + h % 3 - 1, cy + (h >> 4) % 3 - 1
            if (i + row) % 3 == 0:
                fy += flutter
            lit = (fx - 20) * 0.35 + (fy - _back(fx)) * 0.9     # distance from the light
            if lit < 5:
                fill, rim = "3", "4"
            elif lit < 26:
                fill, rim = "2", "4" if lit < 15 else "3"
            else:
                fill, rim = "1", "3" if lit < 36 else "2"
            feathers.append((fx, fy, fill, rim))
        for fx, fy, fill, rim in feathers:     # each feather shades the row beneath
            for y in range(fy - 5, fy + 7):
                for x in range(fx - 4, fx + 5):
                    if (x, y) in mask and _in(x, y, fx + 0.5, fy + 1.6, 3.4, 4.4):
                        g.px(x, y, "1")
        for fx, fy, fill, rim in feathers:
            for x in range(fx - 4, fx + 5):
                col = [y for y in range(fy - 5, fy + 6)
                       if (x, y) in mask and _in(x, y, fx + 0.5, fy + 0.5, 3.4, 4.4)]
                for y in col:
                    g.px(x, y, fill)
                if col and abs(x - fx) <= 2:   # only the tip catches the light: loose, not scaly
                    g.px(x, col[-1], rim)
        row += 1
    for x, y in mask:                          # rim light along the top-left silhouette
        if (x, y - 1) not in mask and x < 44 and g.get(x, y) in ("2", "3"):
            g.px(x, y, "4")
    return g.outline()


def _ruff(flutter=0):
    """White down where the neck comes out of the body: a collar of little tufts."""
    g = Grid()
    tufts = [(47, 59, 3.2, 2.8), (59.5, 59.5, 3.2, 2.8), (53, 60.5, 3.6, 3.0),
             (43, 62, 3.2, 2.8), (62.5, 62.5, 3.0, 2.6), (48.5, 64, 3.6, 3.2), (57, 64.5, 3.6, 3.2),
             (52.5, 67 + flutter, 3.8, 3.2), (41, 66, 2.6, 2.2), (63.5, 66.5, 2.4, 2.0),
             (46, 68.5, 3.0, 2.6), (58.5, 69, 3.0, 2.6), (52, 71.5, 2.6, 2.0)]
    for cx, cy, rx, ry in reversed(tufts):     # lowest first: each tuft hangs over the next
        t = Grid()
        t.ell(cx, cy, rx, ry, "Q")
        t.ell(cx - 0.6, cy - 1.3, rx - 0.5, ry - 1.0, "P", only=("Q",))
        for y in range(GH):                    # a darker lip so the tufts read one by one
            for x in range(GW):
                if t.g[y][x] == "Q" and t.get(x, y + 1) is None:
                    t.g[y][x] = "R"
        g.put(t)
    return g.outline()


def _tail(flutter=0):
    """Tail plumes fanning up behind the back, on the left."""
    g = Grid()
    fans = (((29, 66), (33, 50), (28, 37), (20, 38)),     # back row: tallest, most upright
            ((26, 67), (25, 52), (17, 41), (9, 44)),
            ((22, 70), (15, 58), (6, 50), (1, 55)),
            ((24, 68), (26, 54), (20, 45), (12, 50)),
            ((13, 80), (10, 70), (7, 63), (3, 68)),
            ((17, 77), (11, 68), (3, 66), (1, 72)),
            ((19, 74), (18, 60), (12, 52), (6, 58)))
    for i, (p0, p1, p2, p3) in enumerate(fans):
        dy = flutter if i % 2 == 0 else 0
        f = Grid()
        path = _bez(p0, p1, (p2[0], p2[1] + dy), (p3[0], p3[1] + dy), 40)

        def rad(t):
            return 1.0 + 2.3 * math.sin(math.pi * min(1.0, 0.12 + t * 0.8)) ** 0.6
        for x, y, t in path:
            f.ell(x, y, rad(t), rad(t), "Q")
        for x, y, t in path:
            f.ell(x - 0.8, y - 0.9, rad(t) - 1.0, rad(t) - 1.0, "P", only=("Q",))
        for x, y, t in path:                   # the quill
            if 0.15 < t < 0.85:
                f.px(int(x), int(y), "Q", only=("P",))
        for y in range(GH):
            for x in range(GW):
                if f.g[y][x] == "Q" and (f.get(x, y + 1) is None or f.get(x + 1, y) is None):
                    f.g[y][x] = "R" if (x + y) % 3 else "Q"   # a ragged, feathery edge
        g.put(f.outline())
    return g


# ---------------------------------------------------------------- lettering
FONT = {  # 3 x 5
    "A": "010101111101101", "C": "011100100100011", "D": "110101101101110",
    "E": "111100110100111", "G": "011100101101011", "I": "111010010010111",
    "L": "100100100100111", "N": "110101101101101", "O": "010101101101010",
    "R": "110101110101101", "S": "111100111001111", "Y": "101101010010010", "V": "101101101010010",
    "0": "111101101101111", "1": "010110010010111", "2": "110001010100111",
    "3": "110001010001110", "4": "101101111001001", "5": "111100110001110",
    "6": "011100110101010", "7": "111001010010010", "8": "010101010101010",
    "9": "010101011001110", ".": "000000000000010", " ": "000000000000000",
    "%": "101001010100101",
}

BIG = {  # the wordmark's own chunky letters, 9 rows tall
    "C": (".#####.", "#######", "##...##", "##.....", "##.....", "##.....", "##...##",
          "#######", ".#####."),
    "U": ("##...##", "##...##", "##...##", "##...##", "##...##", "##...##", "##...##",
          "#######", ".#####."),
    "S": (".######", "#######", "##.....", "######.", ".######", ".....##", ".....##",
          "#######", "######."),
    "T": ("########", "########", "...##...", "...##...", "...##...", "...##...", "...##...",
          "...##...", "...##..."),
    "O": (".#####.", "#######", "##...##", "##...##", "##...##", "##...##", "##...##",
          "#######", ".#####."),
    "D": ("######.", "#######", "##...##", "##...##", "##...##", "##...##", "##...##",
          "#######", "######."),
    "I": ("####", "####", ".##.", ".##.", ".##.", ".##.", ".##.", "####", "####"),
    "A": (".#####.", "#######", "##...##", "##...##", "#######", "#######", "##...##",
          "##...##", "##...##"),
}
WORD = "CUSTODIA"
WORD_ROWS = "WPPPgggghh"[:9]          # white on top running down into the brand green


def _text_width(s):
    return len(s) * 4 - 1


def _text(put, x, y, s, c):
    for ch in s:
        bits = FONT.get(ch, FONT[" "])
        for i, b in enumerate(bits):
            if b == "1":
                put((x + i % 3, y + i // 3), c)
        x += 4


def _big_letter(ch, flash=False):
    rows = BIG[ch]
    g = Grid(len(rows[0]) + 2, len(rows) + 3)
    for y, row in enumerate(rows):
        for x, b in enumerate(row):
            if b == "#":
                g.px(x + 1, y + 1, "W" if flash else WORD_ROWS[y])
    if not flash:
        for y, row in enumerate(rows):         # a bright left edge on the green half
            for x, b in enumerate(row):
                if b == "#" and y >= 4 and (x == 0 or row[x - 1] == "."):
                    g.px(x + 1, y + 1, "P" if y == 4 else "g")
        for x in range(g.w):                   # dither where the white turns green
            if g.get(x, 4) and (x % 2 == 0):
                g.px(x, 4, "P")
    g.outline("o")
    for y in range(g.h - 1, 0, -1):            # drop shadow, one pixel down
        for x in range(g.w):
            if g.g[y][x] is None and g.g[y - 1][x] == "o":
                g.g[y][x] = "a"
    return g


# ---------------------------------------------------------------- backdrop
BAYER = ((0, 8, 2, 10), (12, 4, 14, 6), (3, 11, 1, 9), (15, 7, 13, 5))
SKY = "abcdef"
SUN = (98, 66, 18)                    # centre x, y and radius, in art coordinates


def _stars(gw, horizon, sun):
    """Scattered the same way every time: (x, y, rhythm)."""
    out, seed = [], 12345
    for cell_y in range(0, int(horizon * 0.8), 11):
        for cell_x in range(0, gw, 13):
            seed = (seed * 1103515245 + 12345) & 0x7FFFFFFF
            if seed % 5 == 0:
                continue
            x, y = cell_x + 1 + (seed >> 8) % 11, cell_y + 2 + (seed >> 16) % 9
            near_sun = (x - sun[0]) ** 2 + (y - sun[1]) ** 2 < (sun[2] + 3) ** 2
            if 0 < x < gw - 1 and not near_sun:
                out.append((x, y, (seed >> 4) % 4))
    return out


def _backdrop(gw, gh, ox, oy):
    """Sky, sun, dunes and the title panel for a grid of gw x gh, the art sitting at ox, oy."""
    g = Grid(gw, gh)
    horizon = oy + PANEL_Y
    for y in range(horizon):
        f = (y / (horizon - 1)) ** 1.25 * (len(SKY) - 1)
        i = min(len(SKY) - 2, int(f))
        frac = _clamp((f - i - 0.3) / 0.4)     # flat bands with a dithered seam between them
        for x in range(gw):
            g.px(x, y, SKY[i + 1] if frac * 16 > BAYER[y % 4][x % 4] + 0.5 else SKY[i])
    cx, cy, r = SUN[0] + ox, SUN[1] + oy, SUN[2]
    for y in range(cy - r, horizon):
        d = y - cy
        if d > -5 and (d + 5) % 4 < (1 if d < 6 else 2):
            continue                           # the slits, wider towards the horizon
        for x in range(cx - r, cx + r + 1):
            if (x + 0.5 - cx) ** 2 + (y + 0.5 - cy) ** 2 <= r * r:
                v = (y - (cy - r)) / (2.0 * r)
                c = "y" if v < 0.3 else "u" if v < 0.62 else "v"
                if 0.22 < v < 0.3 and (x + y) % 2:
                    c = "u"
                if 0.54 < v < 0.62 and (x + y) % 2:
                    c = "v"
                g.px(x, y, c)
    for x in range(gw):                        # far dunes on the horizon
        u = x - ox
        top = horizon - 4 - int(2.5 * math.sin(u * 0.07 + 1.0) + 1.5 * math.sin(u * 0.19))
        for y in range(top, horizon):
            g.px(x, y, "c" if y == top else "b")
    # title panel
    g.rect(0, horizon, gw - 1, gh - 1, "a")
    g.rect(0, horizon, gw - 1, horizon, "o")
    g.rect(0, horizon + 1, gw - 1, horizon + 1, "d")
    for y in range(horizon + 2, min(gh, horizon + 8)):
        for x in range(gw):
            if BAYER[y % 4][x % 4] < 7 - (y - horizon):
                g.px(x, y, "b")
    return g


BAR = (30, 97, 60, 5)                 # x, y, width, height of the loading bar
BLOCKS = 14
POP = (40, 24, 11, 3, -2, -1, 0)      # how far below its place the bird is, frame by frame
DOT = ((0, 0), (1, 0), (2, 0), (0, 1), (1, 1), (2, 1), (0, 2), (1, 2), (2, 2))


# ---------------------------------------------------------------- the painter
class Painter:
    """Draws splash frames. The art is the same for every theme and character; `theme`,
    `backdrop` and `character_line` are accepted for compatibility and ignored."""

    def __init__(self, theme="dark", s=1.0, backdrop=None, character_line=None):
        self.s = s
        self.size = (int(W * s), int(H * s))
        # Whole screen pixels per art pixel. When the scale is not a whole multiple the grid
        # simply grows a little (more sky, more panel) and the art stays centred in it.
        self.px = px = max(1, int(3 * s + 1e-6))
        self.gw, self.gh = -(-self.size[0] // px), -(-self.size[1] // px)
        self.ox = (self.gw - GW) // 2
        self.oy = (self.gh - GH) * 2 // 3
        self.crop = ((self.gw * px - self.size[0]) // 2, (self.gh * px - self.size[1]) // 2)
        self.horizon = self.oy + PANEL_Y
        self.bg = _backdrop(self.gw, self.gh, self.ox, self.oy).image().convert("RGB")
        self.panel = self.bg.crop((0, self.horizon, self.gw, self.gh))
        self.stars = _stars(self.gw, self.horizon, (SUN[0] + self.ox, SUN[1] + self.oy, SUN[2]))
        head = Grid()
        for part in (_cable(), _neck(), _mount(), _housing(), _barrel(), _shield()):
            head.put(part)
        self.head = head.image()
        self.bodies = []
        for fl in (0, 1):
            b = Grid(GW, GH + 8)
            b.put(_tail(fl)).put(_body(fl)).put(_ruff(fl))
            self.bodies.append(b.image())
        self.lenses = {}
        self.letters = {(ch, fl): _big_letter(ch, fl).image() for ch in set(WORD) for fl in (0, 1)}
        widths = [len(BIG[ch][0]) for ch in WORD]
        x = (GW - (sum(widths) + len(WORD) - 1)) // 2 - 1
        self.letter_x = []
        for wd in widths:
            self.letter_x.append(x)
            x += wd + 1
        self.scan = None
        if px >= 3:                            # light CRT scanlines: one dim row per art row
            ah = self.gh * px
            col = Image.new("L", (1, ah), 255)
            for y in range(px - 1, ah, px):
                col.putpixel((0, y), 224)
            self.scan = Image.merge("RGB", [col.resize((self.gw * px, ah), Image.NEAREST)] * 3)

    def _lens(self, stage, glint):
        key = (stage, glint)
        if key not in self.lenses:
            self.lenses[key] = _lens(stage, glint).image()
        return self.lenses[key]

    def progress(self, t, ready=True):
        """Blocks of the loading bar that are filled (it waits at ~90% until `ready`)."""
        p = _clamp(t / INTRO)
        if not ready:
            p = min(p, 0.9)
        return int(p * BLOCKS + 1e-6)

    def render(self, t, ready=True, outro=0.0):
        f = int(t * FPS)                       # the sprite frame we are on
        ox, oy = self.ox, self.oy
        im = self.bg.copy()
        gw, gh = self.gw, self.gh

        def put(xy, c):                        # art coordinates -> the frame
            x, y = xy[0] + ox, xy[1] + oy
            if 0 <= x < gw and 0 <= y < gh:
                im.putpixel((x, y), c)

        blocks = self.progress(t, ready)
        full = blocks >= BLOCKS

        for i, (x, y, ph) in enumerate(self.stars):   # stars twinkle, each in its own rhythm
            k = (f // 3 + ph * 2 + i) % 9
            if k == 0:
                continue
            im.putpixel((x, y), RGB["P"] if k < 6 else RGB["R"])
            if k == 3 and ph % 2 == 0 and 0 < x < gw - 1 and y > 0:
                for dx, dy in ((1, 0), (-1, 0), (0, 1), (0, -1)):
                    im.putpixel((x + dx, y + dy), RGB["e"])

        # ---- the bird: pops up from behind the panel, then idles ----
        pf = int(math.floor((t - 0.12) * FPS))
        rise = GH if pf < 0 else POP[pf] if pf < len(POP) else 0
        cyc = (f // 3) % 4                     # slow 4-frame idle: breathe and bob
        bob = 1 if (rise == 0 and cyc == 1) else 0
        flutter = 1 if (rise == 0 and cyc == 2) else 0
        hy = rise + bob
        if rise < GH:
            im.paste(self.head, (ox, oy + hy), self.head)
            # lens: shutter opens, iris hunts for focus, then an occasional blink and glint
            la = t - 0.85
            stage = 0 if la < 0 else 1 if la < 0.17 else 2 if la < 0.42 else 3
            lf = int(la * FPS)
            glint = 0
            if stage == 3:
                gl = (lf - 7) % 34             # a glint sweeps across every few seconds
                if lf >= 7 and gl < 4:
                    glint = gl + 1
                if (lf % 52) in (40, 41):      # blink
                    stage, glint = 0, 0
            lens = self._lens(stage, glint)
            im.paste(lens, (ox, oy + hy), lens)
            # status light: blinks red while loading, steady green when everything is up
            if full:
                led, hi, lo = "g", "P", "h"
            elif (f // 4) % 2 == 0 and t > 0.5:
                led, hi, lo = "r", "K", "m"
            else:
                led, hi, lo = "m", "m", "m"
            lx, ly = LED[0], LED[1] + hy
            for dx, dy in DOT:
                put((lx - 1 + dx, ly - 1 + dy), RGB[led])
            put((lx - 1, ly - 1), RGB[hi])
            put((lx + 1, ly + 1), RGB[lo])
            body = self.bodies[flutter]
            im.paste(body, (ox, oy + rise), body)
        im.paste(self.panel, (0, self.horizon))

        # ---- wordmark: the letters stamp in one after another ----
        for i, ch in enumerate(WORD):
            lt = t - (0.95 + i * 0.085)
            if lt < 0:
                break
            flash = lt < 0.09
            spr = self.letters[(ch, 1 if flash else 0)]
            im.paste(spr, (ox + self.letter_x[i], oy + PANEL_Y + 3 - (1 if flash else 0)), spr)

        # ---- loading bar and its caption ----
        bx, by, bw, bh = BAR
        frame_c = RGB["g"] if full else RGB["4"]
        for x in range(bx + 1, bx + bw - 1):
            put((x, by), frame_c)
            put((x, by + bh - 1), frame_c)
        for y in range(by + 1, by + bh - 1):
            put((bx, y), frame_c)
            put((bx + bw - 1, y), frame_c)
        for b in range(blocks):
            x0 = bx + 2 + b * 4
            for x in range(x0, x0 + 3):
                put((x, by + 1), RGB["P"] if x == x0 else RGB["g"])
                put((x, by + 2), RGB["g"])
                put((x, by + 3), RGB["h"])
        ty = by + bh + 3
        frac = _clamp(t / INTRO)
        if full:
            since = int((t - INTRO) * FPS)
            if since not in (1, 3):            # two quick flashes as it lands
                _text(put, bx, ty, "READY", RGB["g"])
            pct = "100%"
        else:
            _text(put, bx, ty, "LOADING" + "." * ((f // 4) % 4), RGB["Q"])
            pct = "%d%%" % min(99 if ready else 90, int(frac * 100))
        _text(put, bx + bw - _text_width(pct), ty, pct, RGB["g"] if full else RGB["R"])

        # ---- scale up with whole pixels, then trim to the card size ----
        px = self.px
        if px > 1:
            im = im.resize((gw * px, gh * px), Image.NEAREST)
        if self.scan is not None:
            im = ImageChops.multiply(im, self.scan)
        if im.size != self.size:
            cx, cy = self.crop
            im = im.crop((cx, cy, cx + self.size[0], cy + self.size[1]))
        return im

    def window_alpha(self, t, outro=0.0):
        """Window opacity: steps in over the first moments, steps out with `outro`."""
        fade_in = min(4, int(t / 0.045) + 1) / 4.0
        fade_out = 1.0 - min(4, int(_clamp(outro) * 4 + 1e-6)) / 4.0 if outro > 0 else 1.0
        return _clamp(fade_in * fade_out)


LINES = {"ostrich": "Calling the ostrich…", "cat": "Polishing the kitten's armour…",
         "spider": "Booting the mecha spider…"}
MAX_WAIT = 10.0              # never hold the app back longer than this


def run(cfg, tasks):
    """Show the splash centred on the screen while `tasks` (a dict of name -> callable) run on a
    worker thread. Returns {name: result}; a task that fails gives None. Without Pillow, or if
    anything goes wrong with the window, the tasks simply run without a splash."""
    import threading
    import time
    import tkinter as tk

    results = {}
    done = threading.Event()

    def work():
        for name, fn in tasks.items():
            try:
                results[name] = fn()
            except Exception:
                results[name] = None
        done.set()

    import os
    debug = os.environ.get("CUSTODIA_DEBUG")

    def log(*a):
        if debug:
            print("[splash]", round(time.time() % 1000, 2), *a, flush=True)

    threading.Thread(target=work, daemon=True, name="custodia-startup").start()
    log("start; pillow", Image is not None, "cfg splash", cfg.get("splash"))
    if Image is None:
        done.wait()
        return results

    root = None
    try:
        from PIL import ImageTk
        root = tk.Tk()
        root.title("Custodia splash")
        mac = sys.platform == "darwin"
        if not mac:          # macOS won't re-show a borderless window that was withdrawn
            root.withdraw()
        root.overrideredirect(True)
        root.attributes("-topmost", True)
        s = max(1.0, root.winfo_fpixels("1i") / 96.0)
        w, h = int(W * s), int(H * s)
        x = (root.winfo_screenwidth() - w) // 2
        y = (root.winfo_screenheight() - h) // 2
        root.geometry(f"{w}x{h}+{x}+{y}")
        backdrop = None                      # the pixel splash is an opaque card
        char = cfg.get("character", "ostrich")
        painter = Painter(themes.for_character(char), s, backdrop,
                          LINES.get(char, "Getting ready…"))
        cv = tk.Canvas(root, width=w, height=h, highlightthickness=0, bd=0, bg="#000000")
        cv.pack()
        photo = ImageTk.PhotoImage(painter.render(0.0, False))
        item = cv.create_image(0, 0, image=photo, anchor="nw")
        try:
            root.attributes("-alpha", 0.0)
        except tk.TclError:
            pass
        if not mac:
            root.deiconify()
        root.update_idletasks()
        if mac:
            root.lift()
        radius = int(glassui.CORNER_PX * s * 1.5)
        if not mac:
            glassui.round_corners(root, radius)

        # Tk's see-through mode hides the app's first window on macOS, so there the corners
        # are rounded in the native window layer once the card is on screen.
        state = {"photo": photo, "t0": time.perf_counter(), "end": None, "round": not mac}

        def frame():
            now = time.perf_counter()
            t = now - state["t0"]
            ready = done.is_set() or t > MAX_WAIT
            if state["end"] is None and ready and t >= INTRO + 0.25:
                state["end"] = now
            outro = 0.0 if state["end"] is None else min(1.0, (now - state["end"]) / OUTRO)
            img = painter.render(t, ready, outro)
            if not state["round"] and t > 0.2 and root.winfo_viewable():
                macos.round_window(root, radius)
                state["round"] = True
            state["photo"] = ImageTk.PhotoImage(img)
            cv.itemconfigure(item, image=state["photo"])
            try:
                root.attributes("-alpha", painter.window_alpha(t, outro))
            except tk.TclError:
                pass
            if outro >= 1.0:
                root.quit()
                return
            spent = (time.perf_counter() - now) * 1000
            root.after(max(1, int(33 - spent)), frame)

        root.after(1, frame)
        log("window", root.winfo_geometry(), "mapped", root.winfo_ismapped(),
            "viewable", root.winfo_viewable())
        root.mainloop()
        log("done")
    except Exception:
        import traceback
        try:                                # the packaged app has no console: keep a note
            from custodia import config
            (config.config_dir() / "splash-error.log").write_text(traceback.format_exc())
        except Exception:
            pass
    finally:
        if root is not None:
            try:
                root.destroy()
            except Exception:
                pass
        # The frame callback refers to itself and to the window, so the splash's Tk interpreter
        # sits in a reference cycle. Left alone, Python's garbage collector frees it whenever it
        # next runs, often on a worker thread, and Tcl aborts the app when an interpreter is
        # deleted from a thread other than the one that made it. Break the cycle and free it here.
        root = cv = painter = photo = state = frame = item = None
        import gc
        gc.collect()
    done.wait(MAX_WAIT)
    return results
