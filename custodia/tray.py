"""System tray (notification area) icon, via pystray.

The icon is a little shield-and-lens drawn with Pillow, tinted by protection status
(green = fine, red = problem, blue = scanning). Left-click shows/hides the widget;
right-click gives a short menu. pystray runs its own thread, so every action is handed
back to the Tk thread through app.ui().
"""
import sys
from typing import Optional

STATUS_COLORS = {"good": (62, 207, 142), "bad": (242, 95, 92), "busy": (78, 161, 255),
                 "warn": (245, 165, 36)}


def _make_image(status: str):
    from PIL import Image, ImageDraw
    size = 64
    img = Image.new("RGBA", (size, size), (0, 0, 0, 0))
    d = ImageDraw.Draw(img)
    color = STATUS_COLORS.get(status, STATUS_COLORS["good"])
    shield = [(32, 3), (58, 12), (55, 38), (32, 61), (9, 38), (6, 12)]
    d.polygon(shield, fill=(29, 32, 39, 255), outline=color + (255,))
    d.line(shield + [shield[0]], fill=color + (255,), width=4)
    d.ellipse((18, 18, 46, 46), fill=(233, 235, 238, 255))      # camera lens housing
    d.ellipse((24, 24, 40, 40), fill=(27, 31, 39, 255))         # lens
    d.ellipse((33, 26, 38, 31), fill=(111, 168, 255, 255))      # glint
    d.ellipse((45, 14, 53, 22), fill=color + (255,))            # status light
    return img


class TrayIcon:
    def __init__(self, app):
        import pystray  # imported here so a missing tray backend never stops the widget
        self.app = app
        self._status = "good"
        item = pystray.MenuItem
        menu = pystray.Menu(
            item("Show/hide widget", lambda: app.ui(app.toggle_widget), default=True),
            item("Compact mode", lambda: app.ui(app.toggle_compact),
                 checked=lambda i: bool(app.cfg.get("compact"))),
            item("Show character", lambda: app.ui(app.toggle_mascot_from_tray),
                 checked=lambda i: bool(app.cfg.get("mascot", True))),
            pystray.Menu.SEPARATOR,
            item("Quick scan", lambda: app.ui(app.quick_scan_from_tray)),
            item("Open Quarantine folder" if sys.platform == "darwin" else "Open Windows Security",
                 lambda: app.ui(app.open_security)),
            pystray.Menu.SEPARATOR,
            item("Quit Custodia" if sys.platform == "darwin" else "Exit Custodia",
                 lambda: app.ui(app.quit)),
        )
        self.icon = pystray.Icon("Custodia", _make_image(self._status), "Custodia", menu)
        self.icon.run_detached()

    def set_status(self, status: str):
        if status != self._status:
            self._status = status
            try:
                self.icon.icon = _make_image(status)
            except Exception:
                pass

    def set_tooltip(self, text: str):
        try:
            self.icon.title = text[:120]
        except Exception:
            pass

    def stop(self):
        import threading
        if sys.platform == "darwin":
            # pystray's stop() would stop the shared app loop; the process ends anyway.
            try:
                self.icon.visible = False
            except Exception:
                pass
            return

        def _stop():
            try:
                self.icon.stop()
            except Exception:
                pass
        # Never let a slow tray shutdown hold up quitting.
        threading.Thread(target=_stop, daemon=True).start()


def start(app) -> Optional[TrayIcon]:
    try:
        return TrayIcon(app)
    except Exception:
        return None
