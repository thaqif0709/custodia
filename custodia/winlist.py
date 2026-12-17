"""Where other apps' windows are, so the spider can climb on them.

``windows()`` gives the visible windows of other apps, front to back, each as
``(id, (left, top, right, bottom))`` in Tk's screen coordinates. Only sizes and
positions are read: no titles, no contents, so no permission is needed. On systems
without support it returns an empty list.
"""
import os
import sys

MIN_W, MIN_H = 160, 90          # smaller than this is no place for a spider


def windows():
    try:
        if sys.platform == "darwin":
            return _mac()
        if sys.platform == "win32":
            return _win()
    except Exception:
        pass
    return []


def window(wid):
    """(rect, [rects of the windows in front of it]) for one window, or None once it has
    closed, been minimised or hidden. Cheaper than windows(): asked many times a second."""
    try:
        if sys.platform == "darwin":
            return _mac_one(wid)
        if sys.platform == "win32":
            return _win_one(wid)
    except Exception:
        pass
    return None


def _mac_rect(w, me):
    if w.get("kCGWindowLayer", 1) != 0 or w.get("kCGWindowOwnerPID") == me:
        return None
    if float(w.get("kCGWindowAlpha", 1.0)) < 0.2:
        return None
    b = w.get("kCGWindowBounds") or {}
    x, y = float(b.get("X", 0)), float(b.get("Y", 0))
    ww, hh = float(b.get("Width", 0)), float(b.get("Height", 0))
    if ww < MIN_W or hh < MIN_H:
        return None
    return x, y, x + ww, y + hh


def _mac():
    import Quartz
    me = os.getpid()
    out = []
    info = Quartz.CGWindowListCopyWindowInfo(
        Quartz.kCGWindowListOptionOnScreenOnly | Quartz.kCGWindowListExcludeDesktopElements,
        Quartz.kCGNullWindowID) or []
    for w in info:
        r = _mac_rect(w, me)
        if r is not None:
            out.append((int(w.get("kCGWindowNumber", 0)), r))
    return out


def _mac_one(wid):
    import Quartz
    me = os.getpid()
    info = Quartz.CGWindowListCopyWindowInfo(Quartz.kCGWindowListOptionIncludingWindow, wid) or []
    if not info or not info[0].get("kCGWindowIsOnscreen", False):
        return None
    rect = _mac_rect(info[0], me)
    if rect is None:
        return None
    above = Quartz.CGWindowListCopyWindowInfo(
        Quartz.kCGWindowListOptionOnScreenAboveWindow | Quartz.kCGWindowListExcludeDesktopElements,
        wid) or []
    front = [r for r in (_mac_rect(w, me) for w in above) if r is not None]
    return rect, front


_SKIP_CLASSES = {"Progman", "WorkerW", "Shell_TrayWnd", "Shell_SecondaryTrayWnd",
                 "NotifyIconOverflowWindow", "Windows.UI.Core.CoreWindow"}


def _win_rect(hwnd):
    """The visible frame of an ordinary app window, or None for anything else."""
    import ctypes
    from ctypes import wintypes
    user32, dwm = ctypes.windll.user32, ctypes.windll.dwmapi
    if not user32.IsWindowVisible(hwnd) or user32.IsIconic(hwnd):
        return None
    pid = wintypes.DWORD()
    user32.GetWindowThreadProcessId(hwnd, ctypes.byref(pid))
    if pid.value == os.getpid():
        return None
    ex = user32.GetWindowLongW(hwnd, -20)                  # GWL_EXSTYLE
    if ex & 0x80 and not ex & 0x40000:                     # tool window, not app window
        return None
    if ex & 0x20:                                          # click-through overlay
        return None
    if user32.GetWindowTextLengthW(hwnd) == 0:
        return None
    buf = ctypes.create_unicode_buffer(64)
    user32.GetClassNameW(hwnd, buf, 64)
    if buf.value in _SKIP_CLASSES:
        return None
    cloaked = ctypes.c_int(0)                              # on another virtual desktop
    dwm.DwmGetWindowAttribute(hwnd, 14, ctypes.byref(cloaked), ctypes.sizeof(cloaked))
    if cloaked.value:
        return None
    r = wintypes.RECT()                                    # the frame you see
    if dwm.DwmGetWindowAttribute(hwnd, 9, ctypes.byref(r), ctypes.sizeof(r)) != 0:
        user32.GetWindowRect(hwnd, ctypes.byref(r))
    if r.right - r.left < MIN_W or r.bottom - r.top < MIN_H:
        return None
    return float(r.left), float(r.top), float(r.right), float(r.bottom)


def _win():
    import ctypes
    from ctypes import wintypes
    out = []

    def visit(hwnd, _):
        try:
            r = _win_rect(hwnd)
            if r is not None:
                out.append((int(hwnd), r))
        except Exception:
            pass
        return True

    proc = ctypes.WINFUNCTYPE(wintypes.BOOL, wintypes.HWND, wintypes.LPARAM)(visit)
    ctypes.windll.user32.EnumWindows(proc, 0)        # top of the z-order first
    return out


def _win_one(hwnd):
    import ctypes
    user32 = ctypes.windll.user32
    user32.GetWindow.restype = ctypes.c_void_p
    user32.GetWindow.argtypes = [ctypes.c_void_p, ctypes.c_uint]
    if not user32.IsWindow(ctypes.c_void_p(hwnd)):
        return None
    rect = _win_rect(hwnd)
    if rect is None:
        return None
    front = []
    h = user32.GetWindow(hwnd, 3)                   # GW_HWNDPREV: the next one up the z-order
    n = 0
    while h and n < 400:
        n += 1
        try:
            r = _win_rect(h)
        except Exception:
            r = None
        if r is not None:
            front.append(r)
        h = user32.GetWindow(h, 3)
    return rect, front
