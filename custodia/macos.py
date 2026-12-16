"""macOS helpers. Everything here is safe to import anywhere: on other systems, or when
PyObjC is missing, each helper quietly does nothing (or returns None)."""
import os
import subprocess
import sys

IS_MAC = sys.platform == "darwin"
TRANSPARENT = "systemTransparent"   # Tk's see-through colour on macOS

try:
    if IS_MAC:
        import AppKit  # from PyObjC (pyobjc-framework-Cocoa, a dependency of pystray on macOS)
    else:
        AppKit = None
except Exception:
    AppKit = None


def setup_tk(root) -> None:
    """Make Tk on macOS size fonts like Windows does (96 px per inch), so the widget keeps
    its proportions; Tk on the Mac otherwise works at 72."""
    if not IS_MAC:
        return
    try:
        root.tk.call("tk", "scaling", 96.0 / 72.0)
    except Exception:
        pass


def make_transparent(win, *widgets) -> None:
    """Let the desktop show through a borderless window wherever nothing is drawn."""
    if not IS_MAC:
        return
    try:
        win.attributes("-transparent", True)
        win.configure(bg=TRANSPARENT)
        for w in widgets:
            w.configure(bg=TRANSPARENT)
    except Exception:
        pass


def _ns_window(title):
    if AppKit is None:
        return None
    try:
        for w in AppKit.NSApp().windows():
            if str(w.title()) == title:
                return w
    except Exception:
        pass
    return None


def float_everywhere(win, shadow=False) -> None:
    """Keep a character on every desktop (Space), but not over full-screen apps, without the
    drop shadow macOS gives borderless windows. Call once the window is on screen."""
    if AppKit is None:
        return
    try:
        nsw = _ns_window(win.title())
        if nsw is None:
            return
        # canJoinAllSpaces | stationary | ignoresCycle (not fullScreenAuxiliary: a full-screen
        # app's own Space stays clear of characters)
        nsw.setCollectionBehavior_(1 | 16 | 64)
        nsw.setHasShadow_(bool(shadow))
    except Exception:
        pass


def screen_areas():
    """The work area (without the menu bar and the Dock) of every display, as
    (left, top, right, bottom) in Tk's coordinates, the menu-bar display first; or None."""
    if AppKit is None:
        return None
    try:
        screens = AppKit.NSScreen.screens()
        # Cocoa counts y upwards from the bottom of the menu-bar display; Tk counts down
        # from its top
        h0 = screens[0].frame().size.height
        out = []
        for screen in screens:
            vis = screen.visibleFrame()
            top = h0 - (vis.origin.y + vis.size.height)
            out.append((int(vis.origin.x), int(top), int(vis.origin.x + vis.size.width),
                        int(top + vis.size.height)))
        return out or None
    except Exception:
        return None


def work_area():
    """(left, top, right, bottom) of the menu-bar display without the menu bar and the Dock,
    in Tk's top-left coordinates, or None."""
    areas = screen_areas()
    return areas[0] if areas else None


def mouse_button_down():
    """True/False for the physical left button, or None if unknown."""
    if AppKit is None:
        return None
    try:
        return bool(AppKit.NSEvent.pressedMouseButtons() & 1)
    except Exception:
        return None


def open_path(path) -> None:
    """Open a file, folder or URL the way Finder would."""
    try:
        subprocess.Popen(["open", str(path)], stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
    except OSError:
        pass


def notify(title: str, body: str) -> None:
    def q(s):
        return '"' + str(s).replace("\\", "\\\\").replace('"', '\\"') + '"'
    try:
        subprocess.Popen(["osascript", "-e", f"display notification {q(body)} with title {q(title)}"],
                         stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
    except OSError:
        pass


def app_support_dir():
    return os.path.join(os.path.expanduser("~"), "Library", "Application Support", "Custodia")


def data_volume() -> str:
    """Where the Mac keeps user data (its free space is the disk's free space)."""
    p = "/System/Volumes/Data"
    return p if os.path.isdir(p) else "/"


# ---------------------------------------------------------------- native glass
_BLUR = {}      # window title -> NSVisualEffectView


def add_blur(win, radius, dark=True) -> bool:
    """Put the system's live blur behind a see-through Tk window. True if it worked."""
    if AppKit is None:
        return False
    try:
        title = win.title()
        old = _BLUR.get(title)
        if old is not None and old.window() is not None:
            return True
        nsw = _ns_window(title)
        if nsw is None:
            return False
        content = nsw.contentView()
        frame_view = content.superview()
        if frame_view is None:
            return False
        nsw.setOpaque_(False)
        nsw.setBackgroundColor_(AppKit.NSColor.clearColor())
        ev = AppKit.NSVisualEffectView.alloc().initWithFrame_(content.frame())
        ev.setAutoresizingMask_(2 | 16)          # follow the window's width and height
        ev.setBlendingMode_(0)                   # blur what is behind the window
        ev.setState_(1)                          # always active, even when not focused
        ev.setWantsLayer_(True)
        ev.layer().setCornerRadius_(float(radius))
        ev.layer().setMasksToBounds_(True)
        frame_view.addSubview_positioned_relativeTo_(ev, -1, content)   # below Tk's view
        _BLUR[title] = ev
        blur_style(win, dark)
        return True
    except Exception:
        return False


def blur_style(win, dark=True) -> None:
    ev = _BLUR.get(win.title()) if AppKit is not None else None
    if ev is None:
        return
    try:
        ev.setMaterial_(13 if dark else 6)       # HUD window / popover
        name = "NSAppearanceNameDarkAqua" if dark else "NSAppearanceNameAqua"
        ev.setAppearance_(AppKit.NSAppearance.appearanceNamed_(name))
    except Exception:
        pass


def blur_radius(win, radius) -> None:
    ev = _BLUR.get(win.title()) if AppKit is not None else None
    if ev is not None:
        try:
            ev.layer().setCornerRadius_(float(radius))
        except Exception:
            pass


def show_blur(win, on=True) -> None:
    ev = _BLUR.get(win.title()) if AppKit is not None else None
    if ev is not None:
        try:
            ev.setHidden_(not on)
        except Exception:
            pass


# ---------------------------------------------------------------- full-screen apps
def fullscreen_app_running(point=None) -> bool:
    """True while another app covers a whole screen, menu bar included: a game, a video
    or a presentation. With point (x, y in Tk screen coordinates), only the display that
    holds the point counts. Window sizes need no screen-recording permission."""
    if AppKit is None:
        return False
    try:
        import Quartz
        screens = AppKit.NSScreen.screens()
        h0 = screens[0].frame().size.height
        rects = []                                   # (x, y, w, h), top-left origin
        for sc in screens:
            f = sc.frame()
            r = (int(round(f.origin.x)), int(round(h0 - f.origin.y - f.size.height)),
                 int(round(f.size.width)), int(round(f.size.height)))
            if point is None or (r[0] <= point[0] < r[0] + r[2] and
                                 r[1] <= point[1] < r[1] + r[3]):
                rects.append(r)
        if not rects:
            return False
        me = os.getpid()
        wins = Quartz.CGWindowListCopyWindowInfo(
            Quartz.kCGWindowListOptionOnScreenOnly | Quartz.kCGWindowListExcludeDesktopElements,
            Quartz.kCGNullWindowID) or []
        for w in wins:
            if w.get("kCGWindowLayer", 1) != 0 or w.get("kCGWindowOwnerPID") == me:
                continue
            if float(w.get("kCGWindowAlpha", 1.0)) < 0.05:
                continue
            b = w.get("kCGWindowBounds") or {}
            wr = (int(round(b.get("X", 0))), int(round(b.get("Y", 0))),
                  int(round(b.get("Width", 0))), int(round(b.get("Height", 0))))
            if any(all(abs(wr[i] - r[i]) <= 1 for i in range(4)) for r in rects):
                return True
    except Exception:
        pass
    return False


def round_window(win, radius) -> bool:
    """Round an opaque window's corners in its native layer (Tk's see-through mode would
    hide the app's first window)."""
    if AppKit is None:
        return False
    try:
        nsw = _ns_window(win.title())
        if nsw is None:
            return False
        view = nsw.contentView()
        view.setWantsLayer_(True)
        view.layer().setCornerRadius_(float(radius))
        view.layer().setMasksToBounds_(True)
        nsw.setOpaque_(False)
        nsw.setBackgroundColor_(AppKit.NSColor.clearColor())
        nsw.setHasShadow_(True)
        return True
    except Exception:
        return False


# Tk on macOS ignores the "stipple" option, so shapes meant to be see-through (scanner
# beams, shadows, dust, graph fills) come out solid. see_through() makes a canvas draw any
# stippled polygon or oval as an image with the same dot pattern Tk uses on Windows. The
# dots are fully opaque: Tk on macOS drops half-transparent pixels in see-through windows.
_PATTERNS = {                       # rows of the X11 gray bitmaps, 4 x 4
    "gray12": ("1000", "0000", "0010", "0000"),
    "gray25": ("1000", "0010", "1000", "0010"),
    "gray50": ("1010", "0101", "1010", "0101"),
    "gray75": ("0111", "1101", "0111", "1101"),
}
_TILES = {}


def _flat(args):
    out = []
    for a in args:
        if isinstance(a, (list, tuple)):
            out.extend(_flat(a))
        else:
            out.append(float(a))
    return out


def _rgb(canvas, fill):
    r, g, b = canvas.winfo_rgb(fill)
    return r >> 8, g >> 8, b >> 8


def _pattern(name, w, h, ox, oy):
    from PIL import Image
    rows = _PATTERNS.get(name, _PATTERNS["gray50"])
    tile = _TILES.get(name)
    if tile is None or tile.width < w + 4 or tile.height < h + 4:
        tw, th = max(w + 4, 512), max(h + 4, 512)
        tile = Image.new("L", (tw, th), 0)
        px = tile.load()
        for y in range(th):
            row = rows[y % 4]
            for x in range(tw):
                if row[x % 4] == "1":
                    px[x, y] = 255
        _TILES[name] = tile
    return tile.crop((ox % 4, oy % 4, ox % 4 + w, oy % 4 + h))


def _see_through_item(canvas, kind, coords, kw):
    from PIL import Image, ImageChops, ImageDraw, ImageTk
    fill = kw.get("fill")
    if not fill or len(coords) < 4:
        return None
    xs, ys = coords[0::2], coords[1::2]
    x0, y0 = int(min(xs)) - 1, int(min(ys)) - 1
    w, h = int(max(xs)) - x0 + 2, int(max(ys)) - y0 + 2
    if w <= 0 or h <= 0 or w * h > 4_000_000:
        return None
    mask = Image.new("L", (w, h), 0)
    d = ImageDraw.Draw(mask)
    pts = [(x - x0, y - y0) for x, y in zip(xs, ys)]
    if kind == "oval":
        d.ellipse([pts[0], pts[1]], fill=255)
    else:
        d.polygon(pts, fill=255)
    mask = ImageChops.multiply(mask, _pattern(str(kw.get("stipple")), w, h, x0, y0))
    img = Image.new("RGBA", (w, h), _rgb(canvas, fill) + (0,))
    img.putalpha(mask)
    photo = ImageTk.PhotoImage(img, master=canvas)
    extra = {k: v for k, v in kw.items() if k in ("tags", "state")}
    item = canvas.create_image(x0, y0, image=photo, anchor="nw", **extra)
    keep = canvas.__dict__.setdefault("_see_through", {})
    for old in [i for i in keep if not canvas.type(i)]:
        del keep[old]
    keep[item] = photo
    return item


def see_through(canvas) -> None:
    """On macOS, draw this canvas's stippled polygons and ovals see-through."""
    if not IS_MAC:
        return
    poly, oval = canvas.create_polygon, canvas.create_oval

    def create_polygon(*args, **kw):
        if kw.get("stipple"):
            try:
                item = _see_through_item(canvas, "polygon", _flat(args), kw)
                if item is not None:
                    return item
            except Exception:
                pass
            kw.pop("stipple", None)
        return poly(*args, **kw)

    def create_oval(*args, **kw):
        if kw.get("stipple"):
            try:
                item = _see_through_item(canvas, "oval", _flat(args), kw)
                if item is not None:
                    return item
            except Exception:
                pass
            kw.pop("stipple", None)
        return oval(*args, **kw)

    canvas.create_polygon = create_polygon
    canvas.create_oval = create_oval
