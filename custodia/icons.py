"""Custodia's icons, drawn with Pillow (original artwork).

app_icon(size)       the app icon: a retro pixel-art camera face in front of a sunset
tray_image(status)   the tray / menu-bar icon: a camera head whose lens shows the protection
                     status (green fine, red problem, blue scanning, orange warning)

`python -m custodia.icons OUTDIR` writes Custodia.ico, Custodia.icns and Custodia.png for the
builds.
"""
import math
import sys
from functools import lru_cache
from pathlib import Path

from PIL import Image, ImageChops, ImageDraw

STATUS_COLORS = {
    "good": (62, 207, 142),
    "bad": (242, 95, 92),
    "busy": (78, 161, 255),
    "warn": (245, 165, 36),
}
RED = (255, 62, 70)
INK = (20, 23, 34)          # dark body of the tray icon
LANCZOS = Image.LANCZOS
M = 1024                    # master size of the app icon


def _lerp(a, b, t):
    return tuple(int(round(a[i] + (b[i] - a[i]) * t)) for i in range(len(a)))


def _ramp(stops, t):
    for (p0, c0), (p1, c1) in zip(stops, stops[1:]):
        if t <= p1:
            return _lerp(c0, c1, 0 if p1 == p0 else max(0.0, (t - p0) / (p1 - p0)))
    return stops[-1][1]


def _vgrad(w, h, stops):
    """Vertical gradient; stops = [(0..1, rgb), ...]."""
    col = Image.new("RGB", (1, 256))
    col.putdata([_ramp(stops, y / 255) for y in range(256)])
    return col.resize((w, h), Image.BILINEAR).convert("RGBA")


def _squircle_mask(S, margin=0.10, n=5.0):
    """Superellipse tile mask with a transparent margin (mac-style)."""
    c, r = S / 2, S * (0.5 - margin)
    pts = []
    for i in range(720):
        t = 2 * math.pi * i / 720
        ct, st = math.cos(t), math.sin(t)
        pts.append((c + r * math.copysign(abs(ct) ** (2 / n), ct),
                    c + r * math.copysign(abs(st) ** (2 / n), st)))
    m = Image.new("L", (S, S), 0)
    ImageDraw.Draw(m).polygon(pts, fill=255)
    return m


def _circle(d, cx, cy, r, **kw):
    d.ellipse((cx - r, cy - r, cx + r, cy + r), **kw)


def _finish(img, size, margin=0.10, rim=True):
    """Clip to the squircle tile, add a soft glass rim, downscale."""
    S = img.size[0]
    mask = _squircle_mask(S, margin)
    if rim:
        inner = _squircle_mask(S, margin + 0.012)
        edge = ImageChops.subtract(mask, inner)
        hl = Image.new("RGBA", (S, S), (255, 255, 255, 0))
        hl.putalpha(ImageChops.multiply(edge, _vgrad(S, S, [(0.1, (110,) * 3), (0.6, (14,) * 3)]).convert("L")))
        img.alpha_composite(hl)
    out = Image.new("RGBA", (S, S), (0, 0, 0, 0))
    out.paste(img, (0, 0), mask)
    return out if size == S else out.resize((size, size), LANCZOS)


def _tray_canvas(size, ss=8):
    S = size * ss
    img = Image.new("RGBA", (S, S), (0, 0, 0, 0))
    return img, ImageDraw.Draw(img), S / 64.0


def _color(status):
    return STATUS_COLORS.get(status, STATUS_COLORS["good"])


def tray_sentinel(status, size=64):
    """Camera head silhouette; the big lens carries the status colour."""
    c = _color(status)
    img, d, u = _tray_canvas(size)
    R = lambda *v: [x * u for x in v]
    edge = (236, 238, 244)
    metal = (150, 156, 174)
    d.rounded_rectangle(R(16, 44, 28, 63), 3 * u, fill=metal)                # neck
    d.rounded_rectangle(R(2, 13, 48, 49), 8 * u, fill=edge)                  # body (light rim)
    d.rounded_rectangle(R(6, 17, 44, 45), 5 * u, fill=INK)
    d.rounded_rectangle(R(0, 4, 56, 17), 5 * u, fill=metal)                  # hood
    _circle(d, 12 * u, 37 * u, 4 * u, fill=c)                                # LED
    _circle(d, 42 * u, 33 * u, 22 * u, fill=edge)                            # lens
    _circle(d, 42 * u, 33 * u, 18 * u, fill=INK)
    _circle(d, 42 * u, 33 * u, 13.5 * u, fill=c)
    _circle(d, 42 * u, 33 * u, 5.5 * u, fill=INK)
    _circle(d, 46.5 * u, 28 * u, 3 * u, fill=(255, 255, 255))
    return img.resize((size, size), LANCZOS)


@lru_cache(maxsize=None)
def _pixel_master():
    G, cell = 32, 26                      # 32x32 art, 26 px cells -> 832 px tile
    sky = [(8, 8, 30)] * 4 + [(16, 12, 46)] * 4 + [(34, 16, 70)] * 4 + [(66, 22, 96)] * 3 + \
          [(112, 30, 116)] * 3 + [(170, 44, 120)] * 3 + [(226, 80, 104)] * 2 + [(255, 128, 84)] * 2
    art = Image.new("RGBA", (G, G))
    d = ImageDraw.Draw(art)
    for y in range(G):
        d.line((0, y, G, y), fill=sky[y] if y < len(sky) else (10, 8, 26))
    for x, y in ((4, 3), (10, 2), (16, 4), (23, 2), (28, 5), (25, 8), (30, 12), (19, 6)):
        d.point((x, y), fill=(255, 255, 255))
    hor = 25
    # pixel sun with stripe cuts
    scx, scy, sr = 23.0, 18.0, 7.6
    for y in range(G):
        for x in range(G):
            if y < hor and (x + 0.5 - scx) ** 2 + (y + 0.5 - scy) ** 2 <= sr * sr and y not in (19, 22):
                d.point((x, y), fill=_ramp([(0, (255, 236, 110)), (0.5, (255, 160, 60)), (1, (255, 70, 130))],
                                           (y - (scy - sr)) / (2 * sr)))
    d.line((0, hor, G, hor), fill=(255, 120, 230))
    for y, col in ((27, (120, 40, 140)), (30, (120, 40, 140))):
        d.line((0, y, G, y), fill=col)
    for x0, x1 in ((2, -4), (9, 6), (16, 16), (23, 26), (30, 36)):
        d.line((x0, hor + 1, x1, G), fill=(120, 40, 140))
    K, W, SH, GR = (14, 14, 32), (240, 242, 247), (190, 196, 214), (120, 126, 146)
    # neck + feather ruff
    d.rectangle((8, 23, 13, 31), fill=K)
    d.rectangle((9, 23, 12, 31), fill=(238, 172, 152))
    d.rectangle((12, 23, 12, 31), fill=(198, 124, 114))
    for x0, y0, x1, y1 in ((4, 29, 17, 31), (6, 28, 15, 28)):
        d.rectangle((x0, y0, x1, y1), fill=W)
    d.line((5, 31, 16, 31), fill=SH)
    # head: outline, body, hood
    d.rectangle((2, 10, 19, 23), fill=K)
    d.rectangle((3, 11, 18, 22), fill=W)
    d.rectangle((3, 21, 18, 22), fill=SH)
    d.rectangle((0, 6, 21, 10), fill=K)
    d.rectangle((1, 7, 20, 9), fill=(255, 255, 255))
    d.rectangle((1, 9, 20, 9), fill=SH)
    # big round lens
    lx, ly = 9.0, 16.0
    for y in range(11, 22):
        for x in range(3, 16):
            r = math.hypot(x + 0.5 - lx, y + 0.5 - ly)
            if r <= 5.2:
                col = K if r > 4.4 else GR if r > 3.5 else (40, 110, 255) if r > 1.5 else (6, 8, 20)
                d.point((x, y), fill=col)
    d.point((10, 14), fill=(255, 255, 255))
    d.rectangle((16, 12, 17, 13), fill=RED)
    d.point((16, 12), fill=(255, 170, 170))
    for y in (17, 19):
        d.line((16, y, 17, y), fill=GR)
    S = M
    img = Image.new("RGBA", (S, S), (0, 0, 0, 0))
    off = (S - G * cell) // 2
    img.paste(art.resize((G * cell, G * cell), Image.NEAREST), (off, off))
    return _finish(img, S, margin=off / S, rim=False)


def app_icon_pixel(size=1024):
    """Retro 32x32 pixel-art camera face in front of a striped sunset, like the splash."""
    m = _pixel_master()
    return m.copy() if size == M else m.resize((size, size), LANCZOS)


def app_icon(size=1024):
    return app_icon_pixel(size)


def tray_image(status, size=64):
    return tray_sentinel(status, size)


def write_files(outdir):
    out = Path(outdir)
    out.mkdir(parents=True, exist_ok=True)
    big = app_icon(1024)
    big.save(out / "Custodia.png")
    big.save(out / "Custodia.ico", sizes=[(n, n) for n in (16, 24, 32, 48, 64, 128, 256)])
    big.save(out / "Custodia.icns")
    return out


if __name__ == "__main__":
    print(write_files(sys.argv[1] if len(sys.argv) > 1 else "build/icons"))
