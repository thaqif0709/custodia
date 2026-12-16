"""System tray (notification area) icon, via pystray.

The icon is a little camera head drawn with Pillow (see icons.py) whose lens shows the
protection status (green = fine, red = problem, blue = scanning, orange = warning).
Left-click shows/hides the widget; right-click gives a short menu. pystray runs its own
thread, so every action is handed back to the Tk thread through app.ui().
"""
import sys
from typing import Optional


def _make_image(status: str):
    from custodia.icons import tray_image
    return tray_image(status, 64)


class TrayIcon:
    def __init__(self, app):
        import pystray  # imported here so a missing tray backend never stops the widget
        self.app = app
        self._status = "good"
        item = pystray.MenuItem
        menu = pystray.Menu(
            item(lambda i: f"Install update: Custodia {app.update_info.version}…"
                 if app.update_info is not None else "Install update",
                 lambda: app.ui(app.install_update),
                 visible=lambda i: app.update_info is not None),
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

    def refresh_menu(self):
        try:
            self.icon.update_menu()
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
