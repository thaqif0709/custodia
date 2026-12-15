"""Start-up splash: a short animated card in the middle of the screen.

The look is drawn with Pillow (supersampled, so every edge is smooth): a frosted glass card,
the Custodia shield tracing itself in light, the camera lens irising open, a radar sweep, and
the five sensors (CPU, RAM, GPU, network, disk) spiralling in and locking onto the ring as
they come online. `render()` draws one frame, so the same code makes the app's splash and
the preview GIF.
"""

import math

try:
    from PIL import Image, ImageDraw, ImageFilter, ImageFont
except ImportError:          # no Pillow: the app simply starts without a splash
    Image = None

from custodia import glassui, themes

W, H = 340, 300              # card size at scale 1
SS = 2                       # supersampling factor
INTRO = 2.1                  # seconds until everything has landed
OUTRO = 0.32                 # fade/shrink when loading is done
SENSORS = ("CPU", "RAM", "GPU", "NET", "DISK")
LOCK_AT = [0.95 + i * 0.16 for i in range(5)]   # when each sensor dot locks on
BRAND = {"dark": "#3ecf8e", "sakura": "#d63a7c", "neon": "#00e5ff"}

STEPS = [                    # (time it appears, text); the last line is set by the caller
    (0.00, "Waking up sensors…"),
    (0.55, "Reading CPU & memory…"),
    (1.05, "Finding your GPU…"),
    (1.45, "Checking Microsoft Defender…"),
]


def _rgb(hex_or_tuple):
    if isinstance(hex_or_tuple, (tuple, list)):
        return tuple(hex_or_tuple[:3])
    h = hex_or_tuple.lstrip("#")
    return tuple(int(h[i:i + 2], 16) for i in (0, 2, 4))


def _clamp(v, a=0.0, b=1.0):
    return a if v < a else b if v > b else v


def _seg(t, a, b):
    return _clamp((t - a) / (b - a)) if b > a else float(t >= a)


def _out_cubic(x):
    return 1 - (1 - x) ** 3


def _out_back(x, k=1.7):
    x -= 1
    return 1 + (k + 1) * x ** 3 + k * x ** 2


def _mix(c1, c2, a):
    return tuple(int(round(c1[i] + (c2[i] - c1[i]) * a)) for i in range(3))


_FONTS = {}


def _font(size, bold=True):
    key = (size, bold)
    if key not in _FONTS:
        names = (["seguisb.ttf", "segoeuib.ttf", "Inter-SemiBold.otf", "DejaVuSans-Bold.ttf"]
                 if bold else
                 ["segoeui.ttf", "Inter-Regular.otf", "DejaVuSans.ttf"])
        f = None
        for n in names:
            try:
                f = ImageFont.truetype(n, size)
                break
            except Exception:
                continue
        _FONTS[key] = f or ImageFont.load_default()
    return _FONTS[key]


# The tray icon's shield, centred on (0, 0) in 64-unit space.
_SHIELD = [(0, -29), (26, -20), (23, 6), (0, 29), (-23, 6), (-26, -20)]


def _shield_pts(cx, cy, k):
    return [(cx + x * k, cy + y * k) for x, y in _SHIELD]


def _partial(points, frac):
    """The first `frac` of a closed polyline, plus the point where it ends."""
    pts = points + [points[0]]
    lens = [math.dist(pts[i], pts[i + 1]) for i in range(len(pts) - 1)]
    want = sum(lens) * frac
    out = [pts[0]]
    for i, ln in enumerate(lens):
        if want >= ln:
            out.append(pts[i + 1])
            want -= ln
        else:
            a = want / ln if ln else 0
            out.append((pts[i][0] + (pts[i + 1][0] - pts[i][0]) * a,
                        pts[i][1] + (pts[i + 1][1] - pts[i][1]) * a))
            break
    return out, out[-1]


class Painter:
    """Holds the per-theme colours and the static card, and draws frames on top of it."""

    def __init__(self, theme="dark", s=1.0, backdrop=None, character_line="Calling the ostrich…"):
        th = themes.THEMES.get(theme, themes.THEMES["dark"])
        self.theme = theme
        self.s = s
        self.w, self.h = int(W * s), int(H * s)
        self.text = _rgb(th["TEXT"])
        self.dim = _rgb(th["DIM"])
        self.hint = _rgb(th["HINT"])
        self.panel = _rgb(th["PANEL"])
        self.brand = _rgb(BRAND.get(theme, th["GOOD"]))
        self.accents = [_rgb(th["ACCENTS"][k]) for k in SENSORS]
        self.dark_ui = sum(self.panel) < 300
        self.character_line = character_line
        glassui.set_theme(**th["glass"])
        self.card = glassui.frost(backdrop, self.w, self.h, s).convert("RGBA")
        self.backdrop = (backdrop.convert("RGB").resize((self.w, self.h))
                         if backdrop is not None else None)

    # -- helpers in supersampled card space ------------------------------------------
    def _p(self, v):
        return v * self.s * SS

    def status(self, t, ready=False):
        if ready and t >= INTRO:
            return "All systems go"
        txt = STEPS[0][1]
        for at, line in STEPS:
            if t >= at:
                txt = line
        if t >= 1.8:
            txt = self.character_line
        return txt

    def render(self, t, ready=True, outro=0.0):
        """One frame at time t (seconds). outro runs 0..1 once loading is done."""
        p = self._p
        S = SS
        w2, h2 = self.w * S, self.h * S
        fx = Image.new("RGBA", (w2, h2), (0, 0, 0, 0))      # sharp layer
        glow = Image.new("RGBA", (w2, h2), (0, 0, 0, 0))    # blurred layer (light bloom)
        d = ImageDraw.Draw(fx)
        g = ImageDraw.Draw(glow)
        cx, cy = p(W / 2), p(118)
        k = p(1.55)
        brand = self.brand

        # Soft brand halo behind the logo, breathing.
        halo = _out_cubic(_seg(t, 0.05, 0.7)) * (0.75 + 0.25 * math.sin(t * 3.2))
        if halo > 0:
            r = p(70)
            g.ellipse((cx - r, cy - r, cx + r, cy + r), fill=brand + (int(70 * halo),))

        # Orbit ring (dashed) and radar sweep.
        R = p(76)
        ring = _out_cubic(_seg(t, 0.35, 0.8))
        spin = t * 26.0
        if ring > 0:
            rr = R * (0.85 + 0.15 * ring)
            for i in range(48):
                a0 = math.radians(spin + i * 7.5)
                a1 = a0 + math.radians(3.6)
                col = _mix(self.hint, brand, 0.35) + (int(150 * ring),)
                d.line([(cx + rr * math.cos(a0), cy + rr * math.sin(a0)),
                        (cx + rr * math.cos(a1), cy + rr * math.sin(a1))],
                       fill=col, width=max(1, int(p(1.2))))
            sweep = _seg(t, 0.55, 0.9) * (1 - outro)
            if sweep > 0:
                head = t * 240.0 - 90
                for j in range(26):                       # fading wedge behind the beam
                    a = int(46 * sweep * (1 - j / 26) ** 1.6)
                    g.pieslice((cx - rr, cy - rr, cx + rr, cy + rr),
                               head - (j + 1) * 2.4, head - j * 2.4, fill=brand + (a,))
                hx = cx + rr * math.cos(math.radians(head))
                hy = cy + rr * math.sin(math.radians(head))
                d.line([(cx, cy), (hx, hy)], fill=brand + (int(120 * sweep),),
                       width=max(1, int(p(1))))

        # Shield: traced outline with a bright head, then the body fills in.
        pts = _shield_pts(cx, cy, k)
        trace = _out_cubic(_seg(t, 0.12, 0.78))
        fill = _seg(t, 0.55, 0.95)
        if fill > 0:
            body = _mix(self.panel, (0, 0, 0), 0.25) if self.dark_ui else _mix(self.panel, brand, 0.12)
            d.polygon(pts, fill=body + (int(235 * fill),))
            # inner bevel line
            inner = _shield_pts(cx, cy, k * 0.82)
            d.line(inner + [inner[0]], fill=brand + (int(60 * fill),), width=max(1, int(p(1))),
                   joint="curve")
        if trace > 0:
            line, headpt = _partial(pts, trace)
            wdt = max(2, int(p(3.2)))
            d.line(line, fill=brand + (255,), width=wdt, joint="curve")
            g.line(line, fill=brand + (200,), width=wdt * 3, joint="curve")
            if trace < 1:
                hr = p(5)
                g.ellipse((headpt[0] - hr * 2, headpt[1] - hr * 2, headpt[0] + hr * 2, headpt[1] + hr * 2),
                          fill=(255, 255, 255, 200))
                d.ellipse((headpt[0] - hr / 2, headpt[1] - hr / 2, headpt[0] + hr / 2, headpt[1] + hr / 2),
                          fill=(255, 255, 255, 255))

        # Camera lens: housing pops in, iris blades open, glint flashes.
        pop = _seg(t, 0.5, 0.82)
        if pop > 0:
            hr = p(22) * _out_back(pop)
            housing = (233, 235, 238) if self.dark_ui else (255, 255, 255)
            d.ellipse((cx - hr, cy - hr, cx + hr, cy + hr), fill=housing + (255,))
            lr = p(13) * _out_back(pop)
            d.ellipse((cx - lr, cy - lr, cx + lr, cy + lr), fill=(22, 26, 34, 255))
            iris = _out_cubic(_seg(t, 0.82, 1.2))
            # blink near the end of the intro
            blink = _seg(t, 1.95, 2.05) - _seg(t, 2.05, 2.18)
            iris *= 1 - 0.85 * _clamp(blink)
            ro = lr * (0.08 + 0.62 * iris)
            if ro > 1:
                pupil = Image.new("RGBA", (w2, h2), (0, 0, 0, 0))
                pd = ImageDraw.Draw(pupil)
                deep = _mix(brand, (20, 60, 140), 0.55)
                pd.ellipse((cx - ro, cy - ro, cx + ro, cy + ro), fill=deep + (255,))
                rin = ro * 0.55
                pd.ellipse((cx - rin, cy - rin, cx + rin, cy + rin), fill=brand + (255,))
                fx.alpha_composite(pupil)
                g.ellipse((cx - ro * 1.6, cy - ro * 1.6, cx + ro * 1.6, cy + ro * 1.6),
                          fill=brand + (int(140 * iris),))
            rot = 90 * (1 - iris) + t * 20
            for i in range(6):                           # iris blades
                a = math.radians(rot + i * 60)
                p1 = (cx + ro * math.cos(a), cy + ro * math.sin(a))
                b = a + math.radians(62)
                p2 = (p1[0] + lr * 1.1 * math.cos(b), p1[1] + lr * 1.1 * math.sin(b))
                d.line([p1, p2], fill=(70, 78, 92, 255), width=max(1, int(p(1.1))))
            # keep blade lines inside the lens: repaint the housing ring over them
            d.ellipse((cx - hr, cy - hr, cx + hr, cy + hr), outline=housing + (255,),
                      width=max(1, int(hr - lr)))
            gl = _out_back(_seg(t, 1.12, 1.35), 3)
            if gl > 0:
                gx, gy, grr = cx + lr * 0.35, cy - lr * 0.4, p(2.6) * gl
                d.ellipse((gx - grr, gy - grr, gx + grr, gy + grr), fill=(255, 255, 255, 235))
            # status light on the shield's shoulder
            led = _seg(t, 1.3, 1.45)
            if led > 0:
                lx, ly, lrr = cx + k * 15.5, cy - k * 17, p(4.2)
                c = self.accents[0] if self.theme == "neon" else brand
                c = (62, 207, 142) if self.theme == "dark" else c
                d.ellipse((lx - lrr, ly - lrr, lx + lrr, ly + lrr), fill=c + (int(255 * led),))
                g.ellipse((lx - lrr * 3, ly - lrr * 3, lx + lrr * 3, ly + lrr * 3),
                          fill=c + (int(160 * led * (0.7 + 0.3 * math.sin(t * 8))),))

        # Sheen sweeping across the shield once everything is in.
        sw = _seg(t, 1.6, 2.0)
        if 0 < sw < 1:
            mask = Image.new("L", (w2, h2), 0)
            ImageDraw.Draw(mask).polygon(pts, fill=255)
            band = Image.new("L", (w2, h2), 0)
            bx = cx - k * 40 + k * 80 * sw
            ImageDraw.Draw(band).polygon(
                [(bx - k * 6, cy - k * 40), (bx + k * 6, cy - k * 40),
                 (bx - k * 10, cy + k * 40), (bx - k * 22, cy + k * 40)], fill=110)
            from PIL import ImageChops
            band = ImageChops.multiply(band, mask).filter(ImageFilter.GaussianBlur(p(2)))
            white = Image.new("RGBA", (w2, h2), (255, 255, 255, 0))
            white.putalpha(band)
            fx.alpha_composite(white)

        # Sensor dots spiralling in and locking onto the ring.
        for i, col in enumerate(self.accents):
            lock = LOCK_AT[i]
            start = lock - 0.55
            u = _seg(t, start, lock)
            if u <= 0:
                continue
            final = -90 + i * 72 + spin
            def pos(uu):
                e = _out_cubic(uu)
                ang = math.radians(final + 140 * (1 - e))
                rad = R + p(190) * (1 - e)
                return cx + rad * math.cos(ang), cy + rad * math.sin(ang)
            if u < 1:
                for j in range(8):                       # comet trail
                    uu = max(0.0, u - j * 0.035)
                    x, y = pos(uu)
                    r = p(4.6) * (1 - j / 9)
                    d.ellipse((x - r, y - r, x + r, y + r), fill=col + (int(220 * (1 - j / 8) * u),))
            x, y = pos(u)
            r = p(5.4)
            g.ellipse((x - r * 3, y - r * 3, x + r * 3, y + r * 3), fill=col + (170,))
            d.ellipse((x - r, y - r, x + r, y + r), fill=col + (255,))
            d.ellipse((x - r * 0.4, y - r * 0.4, x + r * 0.4, y + r * 0.4), fill=(255, 255, 255, 230))
            pulse = _seg(t, lock, lock + 0.4)
            if 0 < pulse < 1:
                pr = r * (1 + 4 * _out_cubic(pulse))
                d.ellipse((x - pr, y - pr, x + pr, y + pr), outline=col + (int(230 * (1 - pulse)),),
                          width=max(1, int(p(1.4))))

        # Wordmark: letters rise in one after another.
        word = "CUSTODIA"
        f = _font(int(p(25)))
        track = p(6.5)
        widths = [f.getlength(ch) for ch in word]
        total = sum(widths) + track * (len(word) - 1)
        x = (w2 - total) / 2
        for i, ch in enumerate(word):
            u = _out_cubic(_seg(t, 0.85 + i * 0.06, 1.25 + i * 0.06))
            if u > 0:
                yy = p(208) + p(10) * (1 - u)
                c = _mix(brand, self.text, 0.15 + 0.85 * u)
                d.text((x, yy), ch, font=f, fill=c + (int(255 * u),))
            x += widths[i] + track

        # Status line.
        fa = _seg(t, 0.2, 0.5)
        if fa > 0:
            st = self.status(t, ready)
            fs = _font(int(p(11.5)), bold=False)
            tw = fs.getlength(st)
            d.text(((w2 - tw) / 2, p(243)), st, font=fs, fill=self.dim + (int(255 * fa),))

        # Sensor chips light up as each dot locks.
        fc = _font(int(p(9.5)))
        cw, ch_, gap = p(44), p(17), p(6)
        x0 = (w2 - (cw * 5 + gap * 4)) / 2
        y0 = p(262)
        show = _seg(t, 0.3, 0.6)
        for i, name in enumerate(SENSORS):
            if show <= 0:
                break
            on = _seg(t, LOCK_AT[i], LOCK_AT[i] + 0.18)
            col = self.accents[i]
            bx = x0 + i * (cw + gap)
            base_a = 0.22 if self.dark_ui else 0.35
            fillc = _mix(self.panel, col, 0.10 + 0.22 * on)
            edge = _mix(_mix(self.panel, self.hint, 0.6), col, on)
            d.rounded_rectangle((bx, y0, bx + cw, y0 + ch_), radius=ch_ / 2,
                                fill=fillc + (int(255 * show * (base_a + (1 - base_a) * max(on, 0.6))),),
                                outline=edge + (int(255 * show),), width=max(1, int(p(1))))
            if on > 0:
                g.rounded_rectangle((bx, y0, bx + cw, y0 + ch_), radius=ch_ / 2,
                                    fill=col + (int(90 * on * (1 - _seg(t, LOCK_AT[i] + 0.2, LOCK_AT[i] + 0.8) * 0.6)),))
            tc = _mix(self.hint, _mix(col, (255, 255, 255), 0.55) if self.dark_ui else col, on)
            tw = fc.getlength(name)
            d.text((bx + (cw - tw) / 2, y0 + ch_ / 2), name, font=fc, anchor="lm",
                   fill=tc + (int(255 * show),))

        # Progress bar along the bottom edge.
        prog = _out_cubic(_seg(t, 0.1, INTRO)) if ready or t < INTRO * 0.9 else 0.9
        by, bh = h2 - p(7), p(2.4)
        bx0, bx1 = p(22), w2 - p(22)
        d.rounded_rectangle((bx0, by, bx1, by + bh), radius=bh / 2,
                            fill=self.hint + (int(70 * _seg(t, 0.1, 0.3)),))
        if prog > 0:
            xe = bx0 + (bx1 - bx0) * prog
            d.rounded_rectangle((bx0, by, max(bx0 + bh, xe), by + bh), radius=bh / 2, fill=brand + (255,))
            g.ellipse((xe - p(8), by - p(5), xe + p(8), by + p(7)), fill=brand + (150,))

        # Compose: bloom under the sharp layer, then downsample onto the glass card.
        glow = glow.filter(ImageFilter.GaussianBlur(p(7)))
        layer = Image.alpha_composite(glow, fx)
        layer = layer.resize((self.w, self.h), Image.LANCZOS)

        if outro > 0:                                    # shrink the content slightly
            sc = 1 - 0.08 * _out_cubic(outro)
            lw, lh = int(self.w * sc), int(self.h * sc)
            small = layer.resize((lw, lh), Image.LANCZOS)
            layer = Image.new("RGBA", (self.w, self.h), (0, 0, 0, 0))
            layer.alpha_composite(small, ((self.w - lw) // 2, (self.h - lh) // 2))
        frame = self.card.copy()
        frame.alpha_composite(layer)
        return frame.convert("RGB")

    def window_alpha(self, t, outro=0.0):
        """Whole-window opacity: quick fade in, fade out during the outro."""
        return _out_cubic(_seg(t, 0.0, 0.22)) * (1 - _out_cubic(outro))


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

    threading.Thread(target=work, daemon=True, name="custodia-startup").start()
    if Image is None:
        done.wait()
        return results

    root = None
    try:
        from PIL import ImageTk
        root = tk.Tk()
        root.withdraw()
        root.overrideredirect(True)
        root.attributes("-topmost", True)
        s = max(1.0, root.winfo_fpixels("1i") / 96.0)
        w, h = int(W * s), int(H * s)
        x = (root.winfo_screenwidth() - w) // 2
        y = (root.winfo_screenheight() - h) // 2
        root.geometry(f"{w}x{h}+{x}+{y}")
        backdrop = glassui.grab(x, y, w, h) if cfg.get("glass", True) else None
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
        root.deiconify()
        root.update_idletasks()
        glassui.round_corners(root, int(glassui.CORNER_PX * s * 1.5))

        state = {"photo": photo, "t0": time.perf_counter(), "end": None}

        def frame():
            now = time.perf_counter()
            t = now - state["t0"]
            ready = done.is_set() or t > MAX_WAIT
            if state["end"] is None and ready and t >= INTRO + 0.25:
                state["end"] = now
            outro = 0.0 if state["end"] is None else min(1.0, (now - state["end"]) / OUTRO)
            img = painter.render(t, ready, outro)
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
        root.mainloop()
    except Exception:
        pass
    finally:
        if root is not None:
            try:
                root.destroy()
            except Exception:
                pass
    done.wait(MAX_WAIT)
    return results
