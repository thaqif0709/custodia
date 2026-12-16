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
    take_menu_bar_from_tk()
    guard_menu_notifications()
    stop_focus_stealing()


_MENU_GUARD = []
_MENU_BAR = []


def _libtk():
    """The Tk library already loaded into this process, found through dyld."""
    import ctypes
    libc = ctypes.CDLL("/usr/lib/libSystem.B.dylib")
    libc._dyld_image_count.restype = ctypes.c_uint32
    libc._dyld_get_image_name.restype = ctypes.c_char_p
    libc._dyld_get_image_name.argtypes = [ctypes.c_uint32]
    for i in range(libc._dyld_image_count()):
        name = libc._dyld_get_image_name(i)
        if name and os.path.basename(name).decode(errors="ignore").startswith("libtk8"):
            return ctypes.CDLL(name.decode())
    return None


def take_menu_bar_from_tk() -> None:
    """Tk keeps a Tk menu installed as the app's menu bar after the interpreter that made it
    has gone (the splash screen's), and reads its freed memory when the menu bar is clicked:
    a crash in TkActivateMenuEntry. Custodia uses no Tk menus on the Mac, so tell Tk to leave
    the menu bar alone for good and put a plain Cocoa one in its place."""
    if not IS_MAC or AppKit is None or _MENU_BAR:
        return
    try:
        lib = _libtk()
        if lib is not None:
            lib.Tk_MacOSXTurnOffMenus()
    except Exception:
        pass
    try:
        bar = AppKit.NSMenu.alloc().initWithTitle_("")
        app_item = AppKit.NSMenuItem.alloc().initWithTitle_action_keyEquivalent_("Custodia", None, "")
        app_item.setSubmenu_(AppKit.NSMenu.alloc().initWithTitle_("Custodia"))
        bar.addItem_(app_item)
        AppKit.NSApp().setMainMenu_(bar)
        _MENU_BAR.append(bar)
    except Exception:
        pass


_ACTIVATION = {"allow": 0, "installed": False}


def stop_focus_stealing() -> None:
    """Tk makes the whole app active (takes the keyboard from whatever you are typing in)
    every time it shows a window. Custodia shows windows by itself: the spider's silk thread,
    a character coming back after a full-screen app. Only let Tk activate the app while it is
    active already (you clicked it) or inside ``allow_activation()`` (a dialog to answer)."""
    if not IS_MAC or AppKit is None or _ACTIVATION["installed"]:
        return
    try:
        import objc
        tk_app = objc.lookUpClass("TKApplication")

        def activateIgnoringOtherApps_(self, flag):
            if _ACTIVATION["allow"] > 0 or self.isActive():
                objc.super(tk_app, self).activateIgnoringOtherApps_(flag)

        objc.classAddMethods(tk_app, [objc.selector(
            activateIgnoringOtherApps_, selector=b"activateIgnoringOtherApps:", signature=b"v@:Z")])
        _ACTIVATION["installed"] = True
    except Exception:
        pass


class allow_activation:
    """``with allow_activation():`` lets Custodia come to the front, e.g. for a dialog."""

    def __enter__(self):
        _ACTIVATION["allow"] += 1
        if IS_MAC and AppKit is not None:
            try:
                AppKit.NSApp().activateIgnoringOtherApps_(True)
            except Exception:
                pass
        return self

    def __exit__(self, *exc):
        _ACTIVATION["allow"] -= 1
        return False


def _main_menu_is_tk(tk_menu) -> bool:
    try:
        menu = AppKit.NSApp().mainMenu()
        return menu is not None and menu.isKindOfClass_(tk_menu)
    except Exception:
        return True


def guard_menu_notifications() -> None:
    """Tk listens for every menu in the app opening and closing and treats each one as a Tk
    menu. The ⋯ menu and the menu-bar icon's menu are plain Cocoa menus, so when one closed Tk
    read garbage and the app crashed. Take Tk's listeners off and pass on only Tk's own menus,
    and never while a Tk menu is the menu bar (Tk would read it when tracking ends)."""
    if not IS_MAC or AppKit is None:
        return
    try:
        import objc
        from Foundation import NSObject
        tk_menu = objc.lookUpClass("TKMenu")
        app = AppKit.NSApp()
        nc = AppKit.NSNotificationCenter.defaultCenter()
        begin = AppKit.NSMenuDidBeginTrackingNotification
        end = AppKit.NSMenuDidEndTrackingNotification
        # each new Tk interpreter may sign Tk up again, so take it off every time
        nc.removeObserver_name_object_(app, begin, None)
        nc.removeObserver_name_object_(app, end, None)
        if _MENU_GUARD:
            return

        class CustodiaMenuGuard(NSObject):
            def began_(self, note):
                try:
                    if (note.object().isKindOfClass_(tk_menu) and not _main_menu_is_tk(tk_menu)
                            and app.respondsToSelector_("menuBeginTracking:")):
                        self.forwarded = True
                        app.menuBeginTracking_(note)
                except Exception:
                    pass

            def ended_(self, note):
                try:
                    # end only what was begun (Tk starts a background loop on begin)
                    if getattr(self, "forwarded", False) and not _main_menu_is_tk(tk_menu):
                        self.forwarded = False
                        app.menuEndTracking_(note)
                except Exception:
                    pass

        guard = CustodiaMenuGuard.alloc().init()
        nc.addObserver_selector_name_object_(guard, "began:", begin, None)
        nc.addObserver_selector_name_object_(guard, "ended:", end, None)
        _MENU_GUARD.append(guard)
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


def order_below(win, ref) -> None:
    """Put win directly behind ref (same level), e.g. the spider's thread behind the spider."""
    if AppKit is None:
        return
    try:
        nsw, other = _ns_window(win.title()), _ns_window(ref.title())
        if nsw is not None and other is not None:
            nsw.setLevel_(other.level())
            nsw.orderWindow_relativeTo_(-1, other.windowNumber())    # NSWindowBelow
    except Exception:
        pass


def float_everywhere(win, shadow=False, topmost=None, below=None) -> None:
    """Keep a character on every desktop (Space), but not over full-screen apps, without the
    drop shadow macOS gives borderless windows. Call once the window is on screen.
    topmost True/False sets the window's level directly: Tk's -topmost doesn't reliably
    keep a borderless window above (or let it go behind) other apps' windows."""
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
        if topmost is not None:
            nsw.setHidesOnDeactivate_(False)
            nsw.setLevel_(3 if topmost else 0)      # NSFloatingWindowLevel / NSNormalWindowLevel
            if below is not None:
                order_below(win, below)
            elif not topmost:
                nsw.orderBack_(None)
    except Exception:
        pass


def set_level(win, topmost: bool) -> None:
    """Above other apps' windows (floating level) or among them (normal level). Tk's -topmost
    alone doesn't hold for Custodia's borderless windows on macOS."""
    if AppKit is None:
        return
    try:
        nsw = _ns_window(win.title())
        if nsw is not None:
            nsw.setHidesOnDeactivate_(False)
            nsw.setLevel_(3 if topmost else 0)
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


def open_files_privacy() -> None:
    """System Settings at Privacy & Security, where apps get access to Downloads etc."""
    for url in ("x-apple.systempreferences:com.apple.preference.security?Privacy_FilesAndFolders",
                "x-apple.systempreferences:com.apple.preference.security?Privacy_AllFiles"):
        try:
            if subprocess.run(["open", url], timeout=10).returncode == 0:
                return
        except Exception:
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


_TINT = {}


def blur_tint(win, rgb, alpha) -> None:
    """Colour the system blur behind a window (Tk can't: it drops half-transparent image
    pixels in see-through windows, so a tint drawn by the app never shows)."""
    ev = _BLUR.get(win.title()) if AppKit is not None else None
    if ev is None:
        return
    try:
        view = _TINT.get(win.title())
        if view is None or view.superview() is None:
            view = AppKit.NSView.alloc().initWithFrame_(ev.bounds())
            view.setAutoresizingMask_(2 | 16)
            view.setWantsLayer_(True)
            ev.addSubview_(view)
            _TINT[win.title()] = view
        r, g, b = (c / 255.0 for c in rgb)
        col = AppKit.NSColor.colorWithSRGBRed_green_blue_alpha_(r, g, b, float(alpha))
        view.layer().setBackgroundColor_(col.CGColor())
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
# stippled polygon or oval as rows of dashed lines that give the same dot pattern Tk uses
# on Windows. (Images can't do it: in see-through windows Tk on macOS drops any image pixel
# that has nothing solid under it.)
_PATTERNS = {           # dash offsets (of a 1-on 3-off dash) for each of 4 pixel rows
    "gray12": ((0,), (), (2,), ()),
    "gray25": ((0,), (2,), (0,), (2,)),
    "gray50": ((0, 2), (1, 3), (0, 2), (1, 3)),
    "gray75": ((0, 1, 2), (0, 2, 3), (0, 1, 2), (0, 2, 3)),
}
_seq = [0]


def _flat(args):
    out = []
    for a in args:
        if isinstance(a, (list, tuple)):
            out.extend(_flat(a))
        else:
            out.append(float(a))
    return out


def _spans(xs, ys, y):
    """Where the scanline at height y is inside the polygon (even-odd rule)."""
    cuts = []
    n = len(xs)
    for i in range(n):
        x1, y1, x2, y2 = xs[i], ys[i], xs[(i + 1) % n], ys[(i + 1) % n]
        if (y1 <= y < y2) or (y2 <= y < y1):
            cuts.append(x1 + (y - y1) * (x2 - x1) / (y2 - y1))
    cuts.sort()
    return list(zip(cuts[0::2], cuts[1::2]))


def _see_through_item(canvas, kind, coords, kw):
    import math
    fill = kw.get("fill")
    if not fill or len(coords) < 4:
        return None
    if kind == "oval":
        ax, ay, bx, by = coords[:4]
        cx, cy, rx, ry = (ax + bx) / 2, (ay + by) / 2, abs(bx - ax) / 2, abs(by - ay) / 2
        xs = [cx + rx * math.cos(2 * math.pi * i / 32) for i in range(32)]
        ys = [cy + ry * math.sin(2 * math.pi * i / 32) for i in range(32)]
    else:
        xs, ys = coords[0::2], coords[1::2]
    rows = _PATTERNS.get(str(kw.get("stipple")), _PATTERNS["gray50"])
    _seq[0] += 1
    tag = f"_st{_seq[0]}"
    tags = kw.get("tags", ())
    tags = (tags,) if isinstance(tags, str) else tuple(tags or ())
    opts = {"fill": fill, "width": 1, "dash": (1, 3), "capstyle": "butt",
            "tags": tags + (tag,)}
    if kw.get("state"):
        opts["state"] = kw["state"]
    for yi in range(int(math.floor(min(ys))), int(math.ceil(max(ys))) + 1):
        offs = rows[yi % 4]
        if not offs:
            continue
        for xa, xb in _spans(xs, ys, yi + 0.5):
            xa, xb = math.ceil(xa - 0.5), math.floor(xb - 0.5) + 1
            if xb <= xa:
                continue
            for off in offs:
                # keep the dots on a fixed grid, wherever the span starts
                canvas.create_line(xa, yi + 0.5, xb, yi + 0.5, dashoffset=(xa - off) % 4, **opts)
    return tag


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
