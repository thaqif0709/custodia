"""Frosted-glass panels for Tk on Windows.

Tk paints every widget opaque and Windows' own Acrylic/Mica blur breaks Tk's text, so the
glass is done by hand:

  1. The window is excluded from screen capture (SetWindowDisplayAffinity with
     WDA_EXCLUDEFROMCAPTURE, Windows 10 2004+), so grabbing the screen under it returns
     whatever is *behind* it rather than the window itself.
  2. That region is grabbed with GDI (BitBlt), shrunk, blurred, given a little extra colour,
     tinted dark, and topped with a soft sheen and a hairline border.
  3. The result is the background image of a single Canvas; all text and controls are drawn
     on that canvas, so they sit directly on the glass.

The backdrop refreshes about once a second, and ~20 times a second while the window is being
dragged. Side effect: while glass is on, Custodia's windows don't appear in screenshots,
recordings or screen sharing (that's what the capture exclusion does). Turn glass off and
they appear normally and get a plain frosted-dark background.

On macOS the window itself is see-through instead: the system's own blur (an
NSVisualEffectView) sits behind Tk's content, the tint is drawn half-transparent on top of it,
and the corners are cut by the image's alpha.
"""
import math
import sys
import time
import tkinter as tk
import tkinter.font as tkfont
from typing import Callable, Optional

from custodia import macos

try:
    from PIL import Image, ImageDraw, ImageEnhance, ImageFilter, ImageTk
except ImportError:  # Pillow is a dependency; without it we fall back to a flat colour
    Image = ImageTk = None

TINT = (17, 19, 25)
TINT_ALPHA = 0.56          # how dark the glass is over the blurred backdrop
FALLBACK_BASE = (44, 48, 58)
FALLBACK_BG = "#1b1e25"    # canvas colour before the first backdrop is ready
BORDER = (255, 255, 255)   # hairline border colour
BORDER_GAIN = 1.0          # >1 makes the border brighter (e.g. a neon edge)
SHEEN = 22                 # strength of the soft highlight at the top


def set_theme(**kw):
    """Change the glass look (TINT, TINT_ALPHA, FALLBACK_BASE, FALLBACK_BG, BORDER,
    BORDER_GAIN, SHEEN). Panels pick it up on their next refresh."""
    g = globals()
    for k, v in kw.items():
        if k in ("TINT", "TINT_ALPHA", "FALLBACK_BASE", "FALLBACK_BG", "BORDER",
                 "BORDER_GAIN", "SHEEN"):
            g[k] = v
REFRESH_MS = 1000
MOVE_THROTTLE_S = 0.05
CORNER_PX = 8              # Windows 11 rounds top-level corners at 8 px

# Optional hook for tests on non-Windows systems: fn(x, y, w, h) -> PIL.Image
TEST_CAPTURE: Optional[Callable] = None


# ---------------------------------------------------------------- Windows plumbing
def _hwnd(win) -> int:
    import ctypes
    return ctypes.windll.user32.GetAncestor(win.winfo_id(), 2) or win.winfo_id()  # GA_ROOT


def set_capture_excluded(win, excluded: bool) -> bool:
    """Hide (or show again) a window from screen capture. True if Windows accepted it."""
    if sys.platform != "win32":
        return False
    try:
        import ctypes
        WDA_NONE, WDA_EXCLUDEFROMCAPTURE = 0x0, 0x11
        return bool(ctypes.windll.user32.SetWindowDisplayAffinity(
            _hwnd(win), WDA_EXCLUDEFROMCAPTURE if excluded else WDA_NONE))
    except Exception:
        return False


def _is_win11() -> bool:
    try:
        return sys.getwindowsversion().build >= 22000
    except Exception:
        return False


def round_corners(win, radius: int = CORNER_PX) -> None:
    """Round the window's corners to match the drawn glass border.

    Windows 11: DWM rounds (anti-aliased, with its own soft edge).
    Windows 10 ignores that request, so clip the window with a rounded region
    instead; it must be re-applied whenever the window changes size.
    """
    if sys.platform == "darwin":
        macos.make_transparent(win, *[c for c in win.winfo_children()
                                      if isinstance(c, tk.Canvas)])
        return
    if sys.platform != "win32":
        return
    try:
        import ctypes
        hwnd = _hwnd(win)
        if _is_win11():
            pref = ctypes.c_int(2)  # DWMWCP_ROUND
            hr = ctypes.windll.dwmapi.DwmSetWindowAttribute(hwnd, 33, ctypes.byref(pref),
                                                            ctypes.sizeof(pref))
            if hr == 0:
                return
        win.update_idletasks()
        w, h = win.winfo_width(), win.winfo_height()
        if w < 2 or h < 2:
            return
        d = 2 * max(1, int(radius))
        rgn = ctypes.windll.gdi32.CreateRoundRectRgn(0, 0, w + 1, h + 1, d, d)
        if rgn:
            # the system owns the region after this call
            ctypes.windll.user32.SetWindowRgn(hwnd, rgn, True)
    except Exception:
        pass


def _grab_gdi(x, y, w, h):
    """Grab a screen rectangle with GDI BitBlt (fast for small regions)."""
    import ctypes
    from ctypes import wintypes
    user32, gdi32 = ctypes.windll.user32, ctypes.windll.gdi32
    SRCCOPY, CAPTUREBLT = 0x00CC0020, 0x40000000

    class BITMAPINFOHEADER(ctypes.Structure):
        _fields_ = [("biSize", wintypes.DWORD), ("biWidth", wintypes.LONG),
                    ("biHeight", wintypes.LONG), ("biPlanes", wintypes.WORD),
                    ("biBitCount", wintypes.WORD), ("biCompression", wintypes.DWORD),
                    ("biSizeImage", wintypes.DWORD), ("biXPelsPerMeter", wintypes.LONG),
                    ("biYPelsPerMeter", wintypes.LONG), ("biClrUsed", wintypes.DWORD),
                    ("biClrImportant", wintypes.DWORD)]

    screen = user32.GetDC(0)
    mem = gdi32.CreateCompatibleDC(screen)
    bmp = gdi32.CreateCompatibleBitmap(screen, w, h)
    old = gdi32.SelectObject(mem, bmp)
    try:
        gdi32.BitBlt(mem, 0, 0, w, h, screen, x, y, SRCCOPY | CAPTUREBLT)
        bih = BITMAPINFOHEADER()
        bih.biSize = ctypes.sizeof(BITMAPINFOHEADER)
        bih.biWidth, bih.biHeight = w, -h  # negative = top-down rows
        bih.biPlanes, bih.biBitCount, bih.biCompression = 1, 32, 0
        buf = ctypes.create_string_buffer(w * h * 4)
        if not gdi32.GetDIBits(mem, bmp, 0, h, buf, ctypes.byref(bih), 0):
            return None
        return Image.frombuffer("RGB", (w, h), buf.raw, "raw", "BGRX", 0, 1)
    finally:
        gdi32.SelectObject(mem, old)
        gdi32.DeleteObject(bmp)
        gdi32.DeleteDC(mem)
        user32.ReleaseDC(0, screen)


def grab(x, y, w, h):
    if TEST_CAPTURE is not None:
        return TEST_CAPTURE(x, y, w, h)
    if sys.platform != "win32" or Image is None:
        return None
    try:
        return _grab_gdi(x, y, w, h)
    except Exception:
        return None


# ---------------------------------------------------------------- the frosted image
def frost(backdrop, w, h, s=1.0):
    """Blur + tint + sheen + hairline border. Returns a PIL RGB image of size (w, h)."""
    if backdrop is None:
        base = Image.new("RGB", (w, h), FALLBACK_BASE)
    else:
        base = backdrop.convert("RGB")
        if base.size != (w, h):
            base = base.resize((w, h))
        small = base.reduce(4) if w >= 32 and h >= 32 else base
        small = small.filter(ImageFilter.GaussianBlur(max(2.0, 5.0 * s)))
        small = ImageEnhance.Color(small).enhance(1.35)      # a touch of "vibrancy"
        base = small.resize((w, h), Image.BILINEAR)
    img = Image.blend(base, Image.new("RGB", (w, h), TINT), TINT_ALPHA).convert("RGBA")

    over = Image.new("RGBA", (w, h), (0, 0, 0, 0))
    d = ImageDraw.Draw(over)
    sheen_h = max(1, int(h * 0.45))
    for i in range(sheen_h):                                  # soft top sheen
        a = int(SHEEN * (1 - i / sheen_h) ** 2)
        if a:
            d.line([(0, i), (w, i)], fill=(255, 255, 255, a))
    img.alpha_composite(over)
    border, top = _border_masks(w, h, int(CORNER_PX * s))
    if BORDER_GAIN != 1.0:
        border = border.point(lambda v: min(255, int(v * BORDER_GAIN)))
        top = top.point(lambda v: min(255, int(v * BORDER_GAIN)))
    edge = Image.new("RGB", (w, h), tuple(BORDER))
    img = img.convert("RGB")
    img.paste(edge, (0, 0), border)
    img.paste(Image.new("RGB", (w, h), (255, 255, 255)), (0, 0), top)
    return img


def _dark_tint() -> bool:
    return sum(TINT) < 384


def canvas_bg() -> str:
    """Colour behind the glass image (see-through on macOS)."""
    return macos.TRANSPARENT if macos.IS_MAC else FALLBACK_BG


_ROUND_CACHE = {}


def rounded(img, r, k=4):
    """img with its corners cut away (anti-aliased) through the alpha channel."""
    w, h = img.size
    key = (w, h, r)
    m = _ROUND_CACHE.get(key)
    if m is None:
        m = Image.new("L", (w * k, h * k), 0)
        ImageDraw.Draw(m).rounded_rectangle([0, 0, w * k - 1, h * k - 1], radius=max(1, r) * k,
                                            fill=255)
        m = m.resize((w, h), Image.LANCZOS)
        if len(_ROUND_CACHE) > 8:
            _ROUND_CACHE.clear()
        _ROUND_CACHE[key] = m
    img = img.convert("RGBA")
    from PIL import ImageChops
    img.putalpha(ImageChops.multiply(img.getchannel("A"), m))
    return img


def frost_over_blur(w, h, s=1.0):
    """macOS: the tint, sheen and border drawn half-transparent over the system blur."""
    img = Image.new("RGBA", (w, h), tuple(TINT) + (int(255 * min(0.92, TINT_ALPHA * 0.8)),))
    over = Image.new("RGBA", (w, h), (0, 0, 0, 0))
    d = ImageDraw.Draw(over)
    sheen_h = max(1, int(h * 0.45))
    for i in range(sheen_h):
        a = int(SHEEN * (1 - i / sheen_h) ** 2)
        if a:
            d.line([(0, i), (w, i)], fill=(255, 255, 255, a))
    img.alpha_composite(over)
    border, top = _border_masks(w, h, int(CORNER_PX * s))
    if BORDER_GAIN != 1.0:
        border = border.point(lambda v: min(255, int(v * BORDER_GAIN)))
        top = top.point(lambda v: min(255, int(v * BORDER_GAIN)))
    img.paste(Image.new("RGBA", (w, h), tuple(BORDER) + (255,)), (0, 0), border)
    img.paste(Image.new("RGBA", (w, h), (255, 255, 255, 255)), (0, 0), top)
    return img


_BORDER_CACHE = {}


def _border_masks(w, h, r, k=4):
    """Anti-aliased hairline masks (border, brighter top edge) for a w x h panel.

    Drawn at k x size and scaled down so the rounded corners are smooth and line
    up with the window's own rounded outline.
    """
    key = (w, h, r)
    m = _BORDER_CACHE.get(key)
    if m is None:
        W, H, R = w * k, h * k, max(1, r) * k
        border = Image.new("L", (W, H), 0)
        d = ImageDraw.Draw(border)
        d.rounded_rectangle([0, 0, W - 1, H - 1], radius=R, outline=52, width=k)
        top = Image.new("L", (W, H), 0)
        ImageDraw.Draw(top).line([(R, k + k // 2), (W - R, k + k // 2)], fill=34, width=k)
        m = (border.resize((w, h), Image.LANCZOS), top.resize((w, h), Image.LANCZOS))
        if len(_BORDER_CACHE) > 8:
            _BORDER_CACHE.clear()
        _BORDER_CACHE[key] = m
    return m


class Glass:
    """Keeps a canvas' background image showing a frosted copy of what's behind its window."""

    def __init__(self, win, canvas, s, enabled: bool = True):
        self.win, self.cv, self.s = win, canvas, s
        self.enabled = enabled
        self.can_capture = TEST_CAPTURE is not None
        self._photo = None
        self._item = canvas.create_image(0, 0, anchor="nw", tags=("glass_bg",))
        canvas.tag_lower(self._item)
        self._last_key = None
        self._last_move = 0.0
        self._pending = None
        self._alive = True
        self.mac_blur = False
        self._mac_tries = 0
        # The real top-level HWND exists once Tk has mapped the window.
        canvas.after(60, self.reapply)
        canvas.after(120, self._loop)

    def reapply(self):
        """(Re)apply corner rounding and capture exclusion, e.g. after the window is re-shown."""
        round_corners(self.win, int(CORNER_PX * self.s))
        self._apply_exclusion()
        if macos.IS_MAC:
            self.cv.configure(bg=macos.TRANSPARENT)
            if self.enabled and not self.mac_blur:
                self.mac_blur = macos.add_blur(self.win, int(CORNER_PX * self.s), _dark_tint())
            macos.show_blur(self.win, self.enabled)
            self.refresh(force=True)

    def _apply_exclusion(self):
        self.can_capture = (TEST_CAPTURE is not None) or (
            self.enabled and set_capture_excluded(self.win, True))
        if not self.enabled:
            set_capture_excluded(self.win, False)

    def set_enabled(self, on: bool):
        self.enabled = bool(on)
        self._apply_exclusion()
        if macos.IS_MAC:
            if self.enabled and not self.mac_blur:
                self.mac_blur = macos.add_blur(self.win, int(CORNER_PX * self.s), _dark_tint())
            macos.show_blur(self.win, self.enabled)
        self.refresh(force=True)

    def refresh(self, force=False):
        if not self._alive or Image is None:
            return
        try:
            if self.win.state() == "withdrawn":
                return
            w, h = int(self.cv.cget("width")), int(self.cv.cget("height"))
            x, y = self.win.winfo_rootx(), self.win.winfo_rooty()
        except tk.TclError:
            return
        if w < 2 or h < 2:
            return
        if macos.IS_MAC:
            see_through = self.enabled and self.mac_blur
            key = (w, h, see_through, TINT, TINT_ALPHA, BORDER)
            if not force and key == self._last_key:
                return
            self._last_key = key
            if see_through:
                macos.blur_style(self.win, _dark_tint())
                macos.blur_tint(self.win, TINT, min(0.92, TINT_ALPHA * 0.8))
            img = frost_over_blur(w, h, self.s) if see_through else frost(None, w, h, self.s)
            img = rounded(img, int(CORNER_PX * self.s))
            self._photo = ImageTk.PhotoImage(img, master=self.cv)
            self.cv.itemconfigure(self._item, image=self._photo)
            self.cv.tag_lower(self._item)
            return
        shot = grab(x, y, w, h) if (self.enabled and self.can_capture) else None
        if shot is not None:
            sig = shot.reduce(8).tobytes()
        else:
            sig = b""
        key = (w, h, sig)
        if not force and key == self._last_key:
            return
        self._last_key = key
        self._photo = ImageTk.PhotoImage(frost(shot, w, h, self.s), master=self.cv)
        self.cv.itemconfigure(self._item, image=self._photo)
        self.cv.tag_lower(self._item)

    def moved(self):
        """Call while the window moves; refreshes at most every MOVE_THROTTLE_S."""
        now = time.monotonic()
        if now - self._last_move >= MOVE_THROTTLE_S:
            self._last_move = now
            self.refresh()
        elif self._pending is None:
            self._pending = self.cv.after(int(MOVE_THROTTLE_S * 1000), self._flush)

    def _flush(self):
        self._pending = None
        self.refresh()

    def _loop(self):
        if not self._alive:
            return
        if not macos.IS_MAC:     # on the Mac the system blur is live; nothing to re-grab
            self.refresh()
        elif self.enabled and not self.mac_blur and self._mac_tries < 10:
            self._mac_tries += 1     # the native window may not have existed yet
            self.reapply()
        self.cv.after(REFRESH_MS, self._loop)

    def close(self):
        self._alive = False


# ---------------------------------------------------------------- canvas toolkit
def round_rect_points(x0, y0, x1, y1, r):
    """Outline of a rectangle with true circular corners of radius r."""
    r = max(0.0, min(float(r), (x1 - x0) / 2, (y1 - y0) / 2))
    if r < 1:
        return [x0, y0, x1, y0, x1, y1, x0, y1]
    n = max(3, int(r))                        # arc segments per corner
    pts = []
    for cx, cy, a0 in ((x1 - r, y0 + r, -90), (x1 - r, y1 - r, 0),
                       (x0 + r, y1 - r, 90), (x0 + r, y0 + r, 180)):
        for i in range(n + 1):
            a = math.radians(a0 + 90 * i / n)
            pts += [cx + r * math.cos(a), cy + r * math.sin(a)]
    return pts


_AA_RECTS = {}   # (canvas path, item id) -> [x0, y0, x1, y1, r, fill, outline, photo]


def _rgb(cv, color):
    r, g, b = cv.winfo_rgb(color)
    return r >> 8, g >> 8, b >> 8


def _aa_rect_photo(cv, w, h, r, fill, outline, k=4):
    big = Image.new("RGBA", (w * k, h * k), (0, 0, 0, 0))
    d = ImageDraw.Draw(big)
    d.rounded_rectangle([0, 0, w * k - 1, h * k - 1], radius=max(1, int(r * k)),
                        fill=_rgb(cv, fill) + (255,),
                        outline=(_rgb(cv, outline) + (255,)) if outline else None,
                        width=k if outline else 0)
    return ImageTk.PhotoImage(big.resize((w, h), Image.LANCZOS), master=cv)


def round_rect(cv, x0, y0, x1, y1, r, fill="", outline="", tags=(), **kw):
    """Rounded rectangle with smooth (anti-aliased) corners.

    Drawn as an image when Pillow is available, otherwise as a polygon with arc
    corners. Use set_fill() to recolour it (e.g. on hover).
    """
    x0, y0, x1, y1 = int(x0), int(y0), int(x1), int(y1)
    w, h = x1 - x0, y1 - y0
    # forget items that were deleted from this canvas
    for key in [k for k in _AA_RECTS if k[0] == str(cv) and not cv.type(k[1])]:
        del _AA_RECTS[key]
    if ImageTk is None or w < 2 or h < 2:
        return cv.create_polygon(round_rect_points(x0, y0, x1, y1, r), fill=fill,
                                 outline=outline, tags=tags, **kw)
    photo = _aa_rect_photo(cv, w, h, r, fill, outline)
    item = cv.create_image(x0, y0, anchor="nw", image=photo, tags=tags)
    _AA_RECTS[(str(cv), item)] = [x0, y0, x1, y1, r, fill, outline, photo]
    return item


def set_fill(cv, item, color):
    """Recolour a canvas item, including a round_rect() image."""
    rec = _AA_RECTS.get((str(cv), item))
    if rec is None:
        cv.itemconfigure(item, fill=color)
        return
    if rec[5] == color:
        return
    x0, y0, x1, y1, r, _f, outline, _p = rec
    rec[5] = color
    rec[7] = _aa_rect_photo(cv, x1 - x0, y1 - y0, r, color, outline)
    cv.itemconfigure(item, image=rec[7])


class CText:
    """A canvas text item with a Label-like config()/cget() so app code stays simple."""

    def __init__(self, panel, font, fill, anchor="nw", width=None, justify="left",
                 relayout=False, tags=()):
        self.panel = panel
        self.cv = panel.cv
        self.font = font
        self.relayout = relayout
        kw = {"width": width} if width else {}
        self.id = self.cv.create_text(0, 0, text="", font=font, fill=fill, anchor=anchor,
                                      justify=justify, tags=tags, **kw)

    def config(self, text=None, fg=None, **_ignored):
        changed = False
        if text is not None and text != self.cget("text"):
            self.cv.itemconfigure(self.id, text=text)
            changed = True
        if fg is not None:
            self.cv.itemconfigure(self.id, fill=fg)
        if changed and self.relayout:
            self.panel.request_layout()

    configure = config

    def cget(self, key):
        if key in ("fg", "fill"):
            return self.cv.itemcget(self.id, "fill")
        return self.cv.itemcget(self.id, key)

    def place(self, x, y):
        self.cv.coords(self.id, x, y)

    def bbox(self):
        return self.cv.bbox(self.id) or (0, 0, 0, 0)

    def width(self):
        b = self.bbox()
        return b[2] - b[0]

    def set_visible(self, on):
        self.cv.itemconfigure(self.id, state="normal" if on else "hidden")


class GlassPanel:
    """A borderless window whose whole UI is one canvas on a frosted-glass backdrop.

    Click areas ("zones") are rectangles in canvas coordinates; a press+release that
    doesn't move counts as a click. Dragging anywhere else moves the window (if draggable).
    """

    def __init__(self, win, s, glass_on=True, draggable=True, on_moved=None,
                 on_drag_end=None, on_menu=None):
        self.win, self.s = win, s
        self.draggable = draggable
        self.on_moved, self.on_drag_end, self.on_menu = on_moved, on_drag_end, on_menu
        self.cv = tk.Canvas(win, width=10, height=10, bg=canvas_bg(), highlightthickness=0, bd=0)
        self.cv.pack()
        macos.see_through(self.cv)
        self.zones = {}          # name -> [bbox, on_click, hover list [(CText, normal, hover)]]
        self._hover = None
        self._press = None
        self._layout_cb = None
        self._layout_pending = False
        self.grip = None
        self._resizing = False
        self.glass = Glass(win, self.cv, s, glass_on)
        cv = self.cv
        cv.bind("<ButtonPress-1>", self._on_press)
        cv.bind("<B1-Motion>", self._on_motion_drag)
        cv.bind("<ButtonRelease-1>", self._on_release)
        cv.bind("<Motion>", self._on_hover)
        cv.bind("<Leave>", lambda e: self._set_hover(None))
        cv.bind("<Button-3>", lambda e: on_menu(e) if on_menu else None)
        if macos.IS_MAC:     # Tk 8.6 on macOS reports the right button as button 2
            cv.bind("<Button-2>", lambda e: on_menu(e) if on_menu else None)
            # A menu-bar app's windows are rarely the active ones, and macOS doesn't send
            # mouse-moved events to them, so hover effects follow the pointer by polling.
            cv.after(300, self._poll_hover)

    # layout
    def set_layout(self, fn):
        self._layout_cb = fn

    def request_layout(self):
        if not self._layout_pending and self._layout_cb is not None:
            self._layout_pending = True
            self.cv.after_idle(self._do_layout)

    def _do_layout(self):
        self._layout_pending = False
        if self._layout_cb is not None:
            self._layout_cb()

    def resize(self, w, h, live=False):
        """live: the user is dragging the size, so the glass catches up a few times a second."""
        w, h = int(w), int(h)
        if (int(self.cv.cget("width")), int(self.cv.cget("height"))) != (w, h):
            self.cv.config(width=w, height=h)
            self.win.update_idletasks()
            if live:
                self.glass.moved()
            else:
                self.glass.refresh(force=True)
            round_corners(self.win, int(CORNER_PX * self.s))

    def set_scale(self, s):
        self.s = self.glass.s = s
        macos.blur_radius(self.win, int(CORNER_PX * s))

    # resize grip: (bbox, on_start(), on_drag(dx, dy), on_end())
    def set_grip(self, bbox, on_start=None, on_drag=None, on_end=None):
        self.grip = (bbox, on_start, on_drag, on_end) if bbox else None

    def _in_grip(self, x, y):
        g = self.grip
        return bool(g) and g[0][0] <= x <= g[0][2] and g[0][1] <= y <= g[0][3]

    # widgets
    def text(self, font, fill, **kw) -> CText:
        return CText(self, font, fill, **kw)

    def zone(self, name, bbox, on_click, hover=()):
        z = self.zones.get(name)
        if z is None:
            self.zones[name] = [bbox, on_click, list(hover)]
        else:
            z[0], z[1] = bbox, on_click
            if hover:
                z[2] = list(hover)

    def remove_zone(self, name):
        self.zones.pop(name, None)

    def _zone_at(self, x, y):
        for name, (bbox, cb, _h) in reversed(list(self.zones.items())):
            if bbox and bbox[0] <= x <= bbox[2] and bbox[1] <= y <= bbox[3]:
                return name
        return None

    # events
    def _set_hover(self, name):
        if name == self._hover:
            return
        if self._hover in self.zones:
            for item, normal, _hov in self.zones[self._hover][2]:
                self._paint(item, normal() if callable(normal) else normal)
        self._hover = name
        if name in self.zones:
            for item, _normal, hov in self.zones[name][2]:
                self._paint(item, hov)
        self.cv.config(cursor="hand2" if name else "")

    def _grip_cursor(self, on):
        if on:
            for cur in ("bottom_right_corner", "size_nw_se", "sizing", "fleur"):
                try:
                    self.cv.config(cursor=cur)
                    return
                except tk.TclError:
                    continue
        else:
            self.cv.config(cursor="hand2" if self._hover else "")

    def _paint(self, item, color):
        if isinstance(item, int):
            set_fill(self.cv, item, color)
        else:
            item.config(fg=color)

    def _poll_hover(self):
        try:
            if not self.cv.winfo_exists():
                return
            if self.win.state() == "normal" and self._press is None and not self._resizing:
                px, py = self.cv.winfo_pointerxy()
                x, y = px - self.cv.winfo_rootx(), py - self.cv.winfo_rooty()
                w, h = self.cv.winfo_width(), self.cv.winfo_height()
                inside = 0 <= x < w and 0 <= y < h
                name = self._zone_at(x, y) if inside else None
                if name != self._hover:
                    self._set_hover(name)
                grip = inside and self._in_grip(x, y)
                if grip != getattr(self, "_grip_hover", False):
                    self._grip_hover = grip
                    self._grip_cursor(grip)
            self.cv.after(60, self._poll_hover)
        except tk.TclError:
            pass

    def _on_hover(self, e):
        if self._resizing:
            return
        self._set_hover(self._zone_at(e.x, e.y))
        if self._in_grip(e.x, e.y):
            self._grip_cursor(True)

    def _on_press(self, e):
        self._press = (e.x_root, e.y_root, self.win.winfo_x(), self.win.winfo_y(), e.x, e.y)
        self._dragging = False
        if self._in_grip(e.x, e.y):
            self._resizing = True
            if self.grip[1]:
                self.grip[1]()

    def _on_motion_drag(self, e):
        if self._resizing and self._press:
            if self.grip and self.grip[2]:
                self.grip[2](e.x_root - self._press[0], e.y_root - self._press[1])
            return
        if not self._press or not self.draggable:
            return
        px, py, wx, wy, _x, _y = self._press
        if not self._dragging and abs(e.x_root - px) < 4 and abs(e.y_root - py) < 4:
            return
        self._dragging = True
        self.win.geometry(f"+{wx + e.x_root - px}+{wy + e.y_root - py}")
        self.glass.moved()
        if self.on_moved:
            self.on_moved()

    def _on_release(self, e):
        press, self._press = self._press, None
        if press is None:
            return
        if self._resizing:
            self._resizing = False
            if self.grip and self.grip[3]:
                self.grip[3]()
            self._grip_cursor(self._in_grip(e.x, e.y))
            return
        if getattr(self, "_dragging", False):
            self._dragging = False
            self.glass.refresh()
            if self.on_drag_end:
                self.on_drag_end()
            return
        name = self._zone_at(press[4], press[5])
        if name is not None and self._zone_at(e.x, e.y) == name:
            cb = self.zones[name][1]
            if cb:
                cb(e)

    def close(self):
        self.glass.close()


_FONTS = {}


def _font(font):
    if isinstance(font, tkfont.Font):
        return font
    f = _FONTS.get(font)
    if f is None:
        f = _FONTS[font] = tkfont.Font(font=font)
    return f


def measure(font, text) -> int:
    return _font(font).measure(text)


def linespace(font) -> int:
    return _font(font).metrics("linespace")
