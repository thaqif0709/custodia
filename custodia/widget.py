"""The desktop widget: a small, borderless, draggable always-on-top window."""
import datetime as dt
import os
import queue
import sys
import threading
import time
import tkinter as tk
import tkinter.font as tkfont
import itertools
from collections import deque
from tkinter import filedialog, messagebox

import psutil

from custodia import __version__, config, history, notify, scanner, security, startup, tray, updater
from custodia.downloads import DownloadsWatcher, default_downloads_dir
from custodia import archives, autoruns, iocs
from custodia.glassui import GlassPanel, linespace, measure, round_rect
from custodia.gpu import GpuMonitor
from custodia import characters, glassui, macmenu, macos, themes
from custodia.processes import ProcessSampler, end_app

BG = "#15171c"
PANEL = "#1d2027"
LINE = "#2a2e37"
TEXT = "#eef0f3"
DIM = "#a7afbb"
HINT = "#7f8796"
GRID = "#3d434e"
BTN_BG = "#343a48"
BTN_EDGE = "#4a5264"
BTN_HOVER = "#424a5b"
BANNER_BG = "#5b2a30"
BANNER_EDGE = "#8a3b43"
GOOD = "#3ecf8e"
WARN = "#f5a524"
BAD = "#f25f5c"
ACCENTS = {"CPU": "#4ea1ff", "RAM": "#b48cff", "GPU": "#3ecf8e", "NET": "#5ad1e6",
           "DISK": "#e6c15a"}
HISTORY = 60
# Widest text each compact-mode value can show (digits are equal width in UI fonts).
COMPACT_WIDEST = {"CPU": "100% 100\u00B0", "RAM": "100%", "GPU": "100% 100\u00B0",
                  "NET": "\u2193888.8 MB/s"}
WIDTH = 248
ALERT_COOLDOWN = 15 * 60

FONT = ("Segoe UI" if sys.platform == "win32" else "Helvetica Neue" if sys.platform == "darwin"
        else "DejaVu Sans")
F_TITLE = (FONT, 9, "bold")
F_HINT = (FONT, 7)
F_VALUE = (FONT, 11, "bold")
F_EXTRA = (FONT, 8, "bold")
F_DETAIL = (FONT, 8)
F_SMALL = (FONT, 8)
F_SMALL_B = (FONT, 8, "bold")
F_ROW = (FONT, 9)
F_ROW_B = (FONT, 9, "bold")
F_COMPACT = (FONT, 9, "bold")
# point size and weight of each font above; _scale_fonts turns them into named fonts that
# follow the widget's size setting
_FONT_PT = {"F_TITLE": (9, "bold"), "F_HINT": (7, "normal"), "F_VALUE": (11, "bold"),
            "F_EXTRA": (8, "bold"), "F_DETAIL": (8, "normal"), "F_SMALL": (8, "normal"),
            "F_SMALL_B": (8, "bold"), "F_ROW": (9, "normal"), "F_ROW_B": (9, "bold"),
            "F_COMPACT": (9, "bold")}
ZOOM_MIN, ZOOM_MAX = 0.75, 2.0
TEXT_SIZES = (("Small", 1.0), ("Standard", 1.2), ("Large", 1.4), ("Extra large", 1.65),
              ("Huge", 2.0))
WIDTH_MIN, WIDTH_MAX = 210, 560          # widget width at 100% size
GRAPH_MIN, GRAPH_MAX = 16, 150           # graph height at 100% size


def _scale_fonts(root, zoom):
    """Create (first call) or resize the widget's fonts. Every text using them follows."""
    g = globals()
    px_per_pt = root.winfo_fpixels("1p")
    for name, (pt, weight) in _FONT_PT.items():
        size = -max(6, round(pt * px_per_pt * zoom))     # negative: pixels, finer than points
        f = g.get(name)
        if isinstance(f, tkfont.Font):
            f.configure(size=size)
        else:
            g[name] = tkfont.Font(root=root, family=FONT, size=size, weight=weight)


_POPUP_IDS = itertools.count(1)


def _enable_dpi_awareness():
    if sys.platform != "win32":
        return
    try:
        import ctypes
        ctypes.windll.shcore.SetProcessDpiAwareness(2)
    except Exception:
        try:
            import ctypes
            ctypes.windll.user32.SetProcessDPIAware()
        except Exception:
            pass


def _level_color(pct: float) -> str:
    return GOOD if pct < 60 else WARN if pct < 85 else BAD


def _fmt_gb(n: float) -> str:
    return f"{n / 1024 ** 3:.1f}"


def _fmt_size(n: float) -> str:
    if n >= 1024 ** 4:
        return f"{n / 1024 ** 4:.1f} TB"
    if n >= 1024 ** 3:
        return f"{n / 1024 ** 3:.0f} GB" if n >= 100 * 1024 ** 3 else f"{n / 1024 ** 3:.1f} GB"
    return f"{n / 1024 ** 2:.0f} MB"


def _fmt_rate(bps: float) -> str:
    if bps >= 1024 ** 2:
        return f"{bps / 1024 ** 2:.1f} MB/s"
    if bps >= 1024:
        return f"{bps / 1024:.0f} KB/s"
    return f"{bps:.0f} B/s"


def _temp_color(t: float) -> str:
    return DIM if t < 70 else WARN if t < 85 else BAD


def _fmt_temp(t, source="") -> str:
    if t is None:
        return ""
    return f"{'~' if source == 'acpi' else ''}{t:.0f}\u00B0C"


def _ago(iso: str) -> str:
    try:
        then = dt.datetime.fromisoformat(iso)
    except (TypeError, ValueError):
        return ""
    secs = (dt.datetime.now() - then).total_seconds()
    if secs < 90:
        return "just now"
    if secs < 3600:
        return f"{int(secs // 60)} min ago"
    if secs < 86400 * 2:
        return f"{int(secs // 3600)} h ago"
    return f"{int(secs // 86400)} days ago"


def _blend(hex_color: str, amount: float = 0.25, base: str = None) -> str:
    # Tk has no alpha fills: mix the colour over the panel background instead.
    base = base or PANEL
    r, g, b = (int(hex_color[i:i + 2], 16) for i in (1, 3, 5))
    pr, pg, pb = (int(base[i:i + 2], 16) for i in (1, 3, 5))
    mix = lambda a, p: int(p + (a - p) * amount)  # noqa: E731
    return f"#{mix(r, pr):02x}{mix(g, pg):02x}{mix(b, pb):02x}"


class MetricRow:
    """Title + big value (+ optional temperature), a detail line, and optionally a
    60-second graph, all drawn on the glass canvas.

    max_value=None makes the graph scale to its own peak (used for network speed)."""

    def __init__(self, panel, name: str, s: float, graph=True, max_value=100.0, floor=1.0,
                 hint=""):
        self.panel = panel
        self.cv = panel.cv
        self.name = name
        self.s = s
        self.max_value = max_value
        self.floor = floor
        self.history = deque([0.0] * HISTORY, maxlen=HISTORY)
        tags = ("full",)
        self.title = panel.text(F_TITLE, ACCENTS[name], anchor="sw", tags=tags)
        self.title.config(text=name)
        self.hint = None
        if hint:
            self.hint = panel.text(F_HINT, HINT, anchor="sw", tags=tags)
            self.hint.config(text=hint)
        self.value = panel.text(F_VALUE, TEXT, anchor="se", tags=tags)
        self.value.config(text="--")
        self.extra = panel.text(F_EXTRA, DIM, anchor="se", tags=tags)
        self.detail = panel.text(F_DETAIL, DIM, anchor="nw", tags=tags)
        self.graph = graph
        self.gh = int(24 * s) if graph else 0
        self.l1 = linespace(F_VALUE)
        self.l2 = linespace(F_DETAIL)
        self.x0 = self.y0 = 0
        self.w = 10
        self._max_px = int((WIDTH - 24) * s)
        self._detail = ""
        self.shown = True
        self.show_graph = True

    def rescale(self, s, graph_h=24):
        """After the widget's size changed (fonts already resized)."""
        self.s = s
        self.gh = int(graph_h * s) if self.graph else 0
        self.l1 = linespace(F_VALUE)
        self.l2 = linespace(F_DETAIL)

    def set_visible(self, on):
        """Hide or show the whole row (the widget is too short for it)."""
        self.shown = bool(on)
        state = "normal" if on else "hidden"
        for t in (self.title, self.hint, self.value, self.extra, self.detail):
            if t is not None:
                self.cv.itemconfigure(t.id, state=state)
        self._draw()

    def height_with(self, show_graph, gh):
        return self.l1 + self.l2 + ((int(2 * self.s) + gh) if (self.graph and show_graph) else 0)

    def height(self):
        return self.height_with(self.show_graph, self.gh)

    def place(self, x0, y0, w):
        self.x0, self.y0, self.w = x0, y0, w
        if self._max_px != w:
            self._max_px = w
            self.detail.config(text=self._fit(self._detail))
        yb = y0 + self.l1
        self.title.place(x0, yb - int(1 * self.s))
        if self.hint:
            self.hint.place(self.title.bbox()[2] + int(4 * self.s), yb - int(2 * self.s))
        self.value.place(x0 + w, yb)
        self._place_extra()
        self.detail.place(x0, yb)
        self._draw()

    def bbox(self):
        return (self.x0, self.y0, self.x0 + self.w, self.y0 + self.height())

    def _place_extra(self):
        left = self.value.bbox()[0] if self.value.cget("text") else self.x0 + self.w
        self.extra.place(left - int(6 * self.s), self.y0 + self.l1 - int(2 * self.s))

    def set(self, value_text: str, color: str, detail: str, graph_value=None):
        self.value.config(text=value_text, fg=color)
        self._place_extra()
        self._detail = detail
        self.detail.config(text=self._fit(detail))
        if self.graph:
            self.history.append(float(graph_value or 0.0))
            self._draw()

    def set_extra(self, text: str, color: str = DIM):
        self.extra.config(text=text, fg=color)
        self._place_extra()

    def _fit(self, text: str) -> str:
        """Trim text with an ellipsis so it never runs past the panel edge."""
        if measure(F_DETAIL, text) <= self._max_px:
            return text
        while text and measure(F_DETAIL, text + "…") > self._max_px:
            text = text[:-1]
        return text.rstrip(" ·") + "…"

    def _draw(self):
        if not self.graph:
            return
        c = self.cv
        tag = f"graph_{self.name}"
        c.delete(tag)
        if self.panel.compact or not self.shown or not self.show_graph:
            return
        x0, w, h = self.x0, self.w, self.gh
        y0 = self.y0 + self.l1 + self.l2 + int(2 * self.s)
        top = self.max_value or max(max(self.history), self.floor)
        tags = (tag, "full")
        c.create_line(x0, y0 + h / 2, x0 + w, y0 + h / 2, fill=GRID, tags=tags)
        step = w / (HISTORY - 1)
        pts = [(x0 + i * step, y0 + h - 1 - min(v / top, 1.0) * (h - 2))
               for i, v in enumerate(self.history)]
        flat = [coord for p in pts for coord in p]
        color = ACCENTS[self.name]
        poly = [x0, y0 + h] + flat + [x0 + w, y0 + h]
        try:  # see-through fill on the glass
            c.create_polygon(poly, fill=color, outline="", stipple="gray25", tags=tags)
        except tk.TclError:
            c.create_polygon(poly, fill=_blend(color), outline="", tags=tags)
        c.create_line(flat, fill=color, width=max(1, int(self.s)), tags=tags)


class TopAppsPopup:
    """Glass panel listing the 5 apps using the most CPU or memory, with an End button."""

    ROWS = 5

    def __init__(self, app: "CustodiaWidget", by: str):
        self.app = app
        self.by = by
        self.alive = True
        self.items = []
        self.apps = None
        s = self.s = app.s
        self.win = tk.Toplevel(app.root)
        self.win.title(f"Custodia panel {next(_POPUP_IDS)}")
        self.win.overrideredirect(True)
        self.win.attributes("-topmost", True)
        self.win.configure(bg=BG)
        p = self.panel = GlassPanel(self.win, s, glass_on=bool(app.cfg.get("glass", True)),
                                    draggable=False)
        p.compact = False
        self.tabs = {}
        for key, label in (("cpu", "Top CPU"), ("mem", "Top memory")):
            t = p.text(F_TITLE, DIM)
            t.config(text=label)
            self.tabs[key] = t
        self.x = p.text(F_TITLE, DIM)
        self.x.config(text="✕")
        self.rows = []
        for i in range(self.ROWS):
            name = p.text(F_ROW, TEXT)
            val = p.text(F_ROW_B, DIM, anchor="ne")
            end = p.text(F_SMALL, DIM, anchor="ne")
            self.rows.append((name, val, end))
        self.footer = p.text(F_HINT, DIM)
        self.footer.config(text="Measuring…")
        self.win.bind("<Escape>", lambda e: self.close())
        self._layout()
        self._style_tabs()
        self._position()
        threading.Thread(target=self._sampler, daemon=True).start()

    def _layout(self):
        p, s = self.panel, self.s
        pad = int(10 * s)
        W = int(250 * s * self.app.text)
        y = int(9 * s)
        x = pad
        for key, t in self.tabs.items():
            t.place(x, y)
            b = t.bbox()
            p.zone(f"tab_{key}", (b[0] - 2, b[1] - 2, b[2] + 2, b[3] + 2),
                   lambda e, k=key: self.switch(k))
            x = b[2] + int(12 * s)
        self.x.place(W - pad - measure(F_TITLE, "✕"), y)
        b = self.x.bbox()
        p.zone("close", (b[0] - 4, b[1] - 4, b[2] + 4, b[3] + 4), lambda e: self.close(),
               [(self.x, DIM, TEXT)])
        y += linespace(F_TITLE) + int(8 * s)
        lh = linespace(F_ROW) + int(3 * s)
        end_w = measure(F_SMALL, "End")
        for i, (name, val, end) in enumerate(self.rows):
            name.place(pad, y)
            end.place(W - pad, y + int(1 * s))
            val.place(W - pad - end_w - int(10 * s), y)
            p.zone(f"end_{i}", (W - pad - end_w - 4, y - 2, W - pad + 4, y + lh - 2),
                   lambda e, i=i: self.end(i), [(end, DIM, BAD)])
            y += lh
        y += int(4 * s)
        self.footer.place(pad, y)
        y += linespace(F_HINT) + int(9 * s)
        p.resize(W, y)

    def _position(self):
        root = self.app.root
        self.win.update_idletasks()
        w = self.win.winfo_reqwidth()
        x = root.winfo_x() - w - 6
        if x < 0:
            x = root.winfo_x() + root.winfo_width() + 6
        self.win.geometry(f"+{x}+{root.winfo_y()}")
        self.panel.glass.moved()

    def _style_tabs(self):
        for key, t in self.tabs.items():
            t.config(fg=TEXT if key == self.by else DIM)

    def switch(self, by):
        self.by = by
        self._style_tabs()
        self._render()

    def _sampler(self):
        sampler = ProcessSampler()
        sampler.sample()  # baseline for CPU figures
        time.sleep(1.0)
        while self.alive:
            apps = sampler.sample()
            self.app.ui(lambda a=apps: self._got(a))
            time.sleep(2.0)

    def _got(self, apps):
        if not self.alive:
            return
        self.apps = apps
        self._render()

    def _render(self):
        if self.apps is None:
            return
        self.items = ProcessSampler.top(self.apps, self.by, self.ROWS)
        for i, (name, val, end) in enumerate(self.rows):
            if i < len(self.items):
                a = self.items[i]
                label = a.name if len(a.name) <= 22 else a.name[:21] + "…"
                if len(a.pids) > 1:
                    label += f" ({len(a.pids)})"
                name.config(text=label)
                val.config(text=f"{a.cpu:.0f}%" if self.by == "cpu" else _fmt_size(a.mem))
                end.config(text="End")
            else:
                name.config(text="")
                val.config(text="")
                end.config(text="")
        self.footer.config(text="Grouped by app · updates every 2 s")

    def end(self, i):
        if i >= len(self.items):
            return
        a = self.items[i]
        extra = f" ({len(a.pids)} processes)" if len(a.pids) > 1 else ""
        if not messagebox.askyesno(
                "End app", f"End {a.name}{extra}?\n\nUnsaved work in it will be lost.",
                parent=self.win):
            return

        def work():
            err = end_app(a)
            if err:
                self.app.ui(lambda: messagebox.showwarning("End app", err, parent=self.win)
                            if self.alive else None)
        threading.Thread(target=work, daemon=True).start()

    def set_glass(self, on):
        self.panel.glass.set_enabled(on)

    def close(self):
        self.alive = False
        self.panel.close()
        try:
            self.win.destroy()
        except tk.TclError:
            pass
        if self.app.popup is self:
            self.app.popup = None


class HistoryPopup:
    """Glass panel with the most recent scans (manual, downloads and updates)."""

    ROWS = 10

    def __init__(self, app: "CustodiaWidget"):
        self.app = app
        self.by = "history"
        self.alive = True
        s = self.s = app.s
        self.win = tk.Toplevel(app.root)
        self.win.title(f"Custodia panel {next(_POPUP_IDS)}")
        self.win.overrideredirect(True)
        self.win.attributes("-topmost", True)
        self.win.configure(bg=BG)
        p = self.panel = GlassPanel(self.win, s, glass_on=bool(app.cfg.get("glass", True)),
                                    draggable=False)
        p.compact = False
        self.title = p.text(F_TITLE, TEXT)
        self.title.config(text="Scan history")
        self.x = p.text(F_TITLE, DIM)
        self.x.config(text="\u2715")
        self.rows = []
        for _ in range(self.ROWS):
            dot = p.text(F_SMALL, DIM)
            what = p.text(F_ROW, TEXT)
            when = p.text(F_SMALL, DIM, anchor="ne")
            self.rows.append((dot, what, when))
        self.empty = p.text(F_SMALL, DIM, width=int(250 * s * app.text))
        self.footer = p.text(F_HINT, DIM)
        self.open_btn = p.text(F_SMALL_B, DIM)
        self.open_btn.config(text="Open log")
        self.clear_btn = p.text(F_SMALL_B, DIM)
        self.clear_btn.config(text="Clear")
        self.win.bind("<Escape>", lambda e: self.close())
        self.entries = []
        self.reload()
        self._position()

    W = 290

    def reload(self):
        if not self.alive:
            return
        self.entries = history.load()
        self._layout()

    def _layout(self):
        p, s = self.panel, self.s
        pad = int(10 * s)
        W = int(self.W * s * self.app.text)
        y = int(9 * s)
        self.title.place(pad, y)
        self.x.place(W - pad - measure(F_TITLE, "\u2715"), y)
        b = self.x.bbox()
        p.zone("close", (b[0] - 4, b[1] - 4, b[2] + 4, b[3] + 4), lambda e: self.close(),
               [(self.x, DIM, TEXT)])
        y += linespace(F_TITLE) + int(8 * s)

        shown = self.entries[:self.ROWS]
        lh = linespace(F_ROW) + int(4 * s)
        dot_w = measure(F_SMALL, "\u25CF") + int(6 * s)
        when_w = measure(F_SMALL, "Yesterday 23:59") + int(8 * s)
        colours = {history.CLEAN: GOOD, history.UPDATED: GOOD, history.THREATS: BAD,
                   history.REMOVED: BAD, history.FAILED: WARN, history.CANCELLED: DIM}
        for i, (dot, what, when) in enumerate(self.rows):
            if i < len(shown):
                e = shown[i]
                dot.config(text="\u25CF", fg=colours.get(e.get("result"), DIM))
                name, outcome = history.describe_parts(e)
                tail = f" \u00B7 {outcome}"
                # shorten the file name, never the outcome
                avail = W - 2 * pad - dot_w - when_w - measure(F_ROW, tail)
                if measure(F_ROW, name) > avail:
                    while len(name) > 4 and measure(F_ROW, name + "\u2026") > avail:
                        name = name[:-1]
                    name = name.rstrip() + "\u2026"
                what.config(text=name + tail)
                when.config(text=history.fmt_when(e.get("time")))
                dot.place(pad, y + int(1 * s))
                what.place(pad + dot_w, y)
                when.place(W - pad, y + int(1 * s))
                y += lh
            else:
                for item in (dot, what, when):
                    item.config(text="")
        if not shown:
            self.empty.config(text="No scans yet. Run a quick scan, or download a file "
                                   "with auto-scan on, and it will show up here.")
            self.empty.place(pad, y)
            eb = self.empty.bbox()
            y = eb[3] + int(6 * s)
        else:
            self.empty.config(text="")

        y += int(4 * s)
        n = len(self.entries)
        last_threat = next((e for e in self.entries
                            if e.get("result") in (history.THREATS, history.REMOVED)), None)
        foot = f"{n} scan{'s' if n != 1 else ''} logged"
        if n:
            when = history.fmt_when(last_threat["time"]) if last_threat else ""
            if when.startswith(("Today", "Yesterday")):
                when = when[0].lower() + when[1:]
            foot += (f" \u00B7 last threat {when}"
                     if last_threat else " \u00B7 no threats")
        self.footer.config(text=foot)
        self.footer.place(pad, y)
        y += linespace(F_HINT) + int(6 * s)

        self.clear_btn.place(W - pad - measure(F_SMALL_B, "Clear"), y)
        cb = self.clear_btn.bbox()
        self.open_btn.place(cb[0] - int(14 * s) - measure(F_SMALL_B, "Open log"), y)
        ob = self.open_btn.bbox()
        if n:
            p.zone("clear", (cb[0] - 4, cb[1] - 3, cb[2] + 4, cb[3] + 3), lambda e: self.clear(),
                   [(self.clear_btn, DIM, BAD)])
            p.zone("open", (ob[0] - 4, ob[1] - 3, ob[2] + 4, ob[3] + 3),
                   lambda e: history.open_file(), [(self.open_btn, DIM, TEXT)])
            self.clear_btn.set_visible(True)
            self.open_btn.set_visible(True)
        else:
            p.remove_zone("clear")
            p.remove_zone("open")
            self.clear_btn.set_visible(False)
            self.open_btn.set_visible(False)
        y = cb[3] + int(9 * s)
        p.resize(W, y)
        self._position()

    def clear(self):
        if messagebox.askyesno("Scan history", "Clear the scan history?\n\n"
                               "This only clears Custodia's log; "
                               + ("quarantined files stay in the Quarantine folder."
                                  if sys.platform == "darwin" else
                                  "Windows Security keeps its own protection history."),
                               parent=self.win):
            history.clear()
            self.reload()

    def _position(self):
        TopAppsPopup._position(self)

    def set_glass(self, on):
        self.panel.glass.set_enabled(on)

    def close(self):
        TopAppsPopup.close(self)


class Dots:
    """The "more" button: three drawn dots, so it lines up the same in every font."""

    def __init__(self, cv, fill, tags=()):
        self.cv, self.fill, self.tags = cv, fill, tags
        self.ids, self.kind = [], None
        self.box = (0, 0, 0, 0)

    @staticmethod
    def _size(s):
        return max(2, round(2.6 * s)), max(4, round(4.4 * s))      # dot, spacing

    def place(self, x, cy, s):
        """Left edge x, centred on the line cy."""
        d, gap = self._size(s)
        # tiny canvas ovals come out lumpy: whole-pixel squares look round at that size
        kind = "rectangle" if d <= 3 else "oval"
        if kind != self.kind:
            state = self.cv.itemcget(self.ids[0], "state") if self.ids else "normal"
            for item in self.ids:
                self.cv.delete(item)
            make = self.cv.create_rectangle if kind == "rectangle" else self.cv.create_oval
            self.ids = [make(0, 0, 1, 1, fill=self.fill, outline="", tags=self.tags, state=state)
                        for _ in range(3)]
            self.kind = kind
        x, y0 = int(round(x)), int(round(cy - d / 2))
        for i, item in enumerate(self.ids):
            self.cv.coords(item, x + i * gap, y0, x + i * gap + d, y0 + d)
        self.box = (x, y0, x + 2 * gap + d, y0 + d)

    def width(self, s):
        d, gap = self._size(s)
        return 2 * gap + d

    def config(self, fg=None, **_ignored):
        if fg is not None:
            self.fill = fg
            for item in self.ids:
                self.cv.itemconfigure(item, fill=fg)

    def bbox(self):
        return self.box


# On a Mac the header gets the red / yellow / green buttons on the left, like every window there
MAC_BUTTONS = macos.IS_MAC
LIGHTS = {  # fill, edge, symbol
    "close": ("#ff5f57", "#e14640", "#4d0000"),
    "min": ("#febc2e", "#dfa123", "#985600"),
    "zoom": ("#28c840", "#1fa934", "#006500"),
}
LIGHT_OFF = ("#5b5d63", "#4d4f55")


class Lights:
    """macOS-style window buttons: close (red), minimize to the compact bar (yellow),
    expand back to the full widget (green). Buttons that do nothing here are grey."""

    def __init__(self, cv, tags=()):
        self.cv = cv
        self.dot, self.sym, self.box = {}, {}, {}
        for key in LIGHTS:
            self.dot[key] = cv.create_oval(0, 0, 1, 1, tags=tags)
            n = 1 if key == "min" else 2
            self.sym[key] = [cv.create_line(0, 0, 1, 1, fill="", capstyle="round", tags=tags)
                             for _ in range(n)]

    def place(self, x, cy, s, enabled):
        """Left edge x, centred on cy. Returns the right edge."""
        d = max(9, round(11 * s))
        gap = max(6, round(7 * s))
        r = d / 2
        lw = max(1, round(1.1 * s))
        x, cy = int(round(x)), int(round(cy))
        for i, key in enumerate(LIGHTS):
            cx = x + r + i * (d + gap)
            on = key in enabled
            fill, edge = LIGHTS[key][:2] if on else LIGHT_OFF
            self.cv.coords(self.dot[key], cx - r, cy - r, cx + r, cy + r)
            self.cv.itemconfigure(self.dot[key], fill=fill, outline=edge, width=1)
            a = d * 0.24
            if key == "close":
                segs = [(cx - a, cy - a, cx + a, cy + a), (cx - a, cy + a, cx + a, cy - a)]
            elif key == "min":
                segs = [(cx - a * 1.2, cy, cx + a * 1.2, cy)]
            else:
                segs = [(cx - a * 1.2, cy, cx + a * 1.2, cy), (cx, cy - a * 1.2, cx, cy + a * 1.2)]
            for item, seg in zip(self.sym[key], segs):
                self.cv.coords(item, *seg)
                self.cv.itemconfigure(item, width=lw, fill="")
            self.box[key] = (int(cx - r), int(cy - r), int(cx + r), int(cy + r))
        return x + 3 * d + 2 * gap

    def hover(self, enabled):
        """Hover list for GlassPanel.zone: every enabled button shows its symbol."""
        return [(item, "", LIGHTS[key][2]) for key in enabled for item in self.sym[key]]

    def zone_box(self, key, pad):
        b = self.box[key]
        return (b[0] - pad, b[1] - pad, b[2] + pad, b[3] + pad)


class CustodiaWidget:
    def __init__(self, cfg=None, warm=None):
        _enable_dpi_awareness()
        self.cfg = cfg or config.load()
        warm = warm or {}
        self.theme = None
        self.update_info = None         # an updater.Update once one is found
        self._updating = False
        self._banner_action = None
        self._apply_theme(recolor=False)
        self.root = tk.Tk()
        macos.setup_tk(self.root)
        self.root.title("Custodia")
        if sys.platform != "darwin":    # dialogs and the taskbar use it; the Mac uses the app's
            try:
                from PIL import ImageTk
                from custodia.icons import app_icon
                self._icons = [ImageTk.PhotoImage(app_icon(n), master=self.root) for n in (64, 32, 16)]
                self.root.iconphoto(True, *self._icons)
            except Exception:
                pass
        # base_s: the screen's scale (characters use it); s: base_s times the widget's size
        self.base_s = max(1.0, self.root.winfo_fpixels("1i") / 96.0)
        self.zoom = min(max(float(self.cfg.get("zoom") or 1.0), ZOOM_MIN), ZOOM_MAX)
        self.s = s = self.base_s * self.zoom
        try:
            self.text = min(max(float(self.cfg.get("text_size") or 1.2), 0.8), 2.0)
        except (TypeError, ValueError):
            self.text = 1.2
        _scale_fonts(self.root, self.zoom * self.text)
        self._resize_start = None
        self._zoom_save = None
        self.root.configure(bg=BG)
        self.root.overrideredirect(True)
        self._set_topmost(bool(self.cfg["topmost"]))
        try:
            self.root.attributes("-alpha", float(self.cfg["alpha"]))
        except tk.TclError:
            pass

        self._ui_queue: "queue.Queue" = queue.Queue()
        self.popup = None
        self.sec_status = None
        self._alert_last = {}
        self._high = {"cpu": 0.0, "ram": 0.0}
        self._ticks = 0
        self._net_prev = None
        self._scan_detail = ""
        self._cpu_hot = 0.0
        self._stats = {}
        self._temps = None
        self._hot = {"cpu_temp": 0.0, "gpu_temp": 0.0}
        self.mascot = None

        # Usually created on the splash screen's worker thread (see main()).
        self.gpu = warm.get("gpu") or GpuMonitor()
        self.scanner = warm.get("scanner") or scanner.DefenderScanner()
        self.dl_scanner = warm.get("dl_scanner") or scanner.DefenderScanner()  # separate, so downloads never wait on a full scan
        self.dl_queue = deque()
        self.dl_watcher = None
        psutil.cpu_percent(None)  # prime the counter
        self.cores = psutil.cpu_count(logical=False) or "?"
        self.threads = psutil.cpu_count(logical=True) or "?"
        self._proc_count = 0
        self.sys_drive = (os.environ.get("SystemDrive", "C:") + "\\") if sys.platform == "win32" \
            else macos.data_volume() if sys.platform == "darwin" else "/"

        # The whole UI is one canvas on a frosted-glass backdrop (see glassui.py).
        p = self.panel = GlassPanel(self.root, s, glass_on=bool(self.cfg.get("glass", True)),
                                    on_moved=self._on_moved, on_drag_end=self._on_drag_end,
                                    on_menu=self._show_menu)
        p.compact = bool(self.cfg.get("compact"))
        full = ("full",)

        # Header
        self.brand = p.text(F_TITLE, TEXT, tags=full)
        self.brand.config(text="CUSTODIA" if MAC_BUTTONS else "◆ CUSTODIA")
        self.more_btn = Dots(p.cv, DIM, tags=full)
        # Windows-style buttons on the right; on a Mac, Lights on the left instead
        win_tags = ("unused",) if MAC_BUTTONS else full
        self.close_btn = p.text(F_TITLE, DIM, tags=win_tags)
        self.close_btn.config(text="✕")
        lw = max(1, round(1.5 * self.s))
        # minimize: shrink to the one-line compact bar (drawn, so it looks the same in any font)
        self.min_btn = p.cv.create_line(0, 0, 1, 0, fill=DIM, width=lw, capstyle="round",
                                        tags=win_tags)
        self.lights = Lights(p.cv, tags=full) if MAC_BUTTONS else None

        # Alert banner (hidden until needed)
        self.banner_rect = round_rect(p.cv, 0, 0, 1, 1, int(6 * s), fill=BANNER_BG,
                                      outline=BANNER_EDGE, tags=full)
        self.banner = p.text(F_SMALL_B, TEXT, width=int((WIDTH - 36) * s), tags=full)
        self.banner_visible = False

        self.rows = {
            "CPU": MetricRow(p, "CPU", s, hint="click for top apps"),
            "RAM": MetricRow(p, "RAM", s, hint="click for top apps"),
            "GPU": MetricRow(p, "GPU", s),
            "NET": MetricRow(p, "NET", s, max_value=None, floor=64 * 1024),
            "DISK": MetricRow(p, "DISK", s, graph=False),
        }

        # Security section
        self.sep = p.cv.create_line(0, 0, 1, 0, fill=GRID, tags=full)
        self.shield = p.text(F_TITLE, DIM, tags=full)
        self.shield.config(text="●")
        self.sec_title = p.text(F_TITLE, TEXT, tags=full)
        self.sec_title.config(text="Protection")
        self.scan_rect = round_rect(p.cv, 0, 0, 1, 1, int(5 * s), fill=BTN_BG, outline=BTN_EDGE,
                                    tags=full)
        self.scan_btn = p.text(F_SMALL_B, TEXT, anchor="ne", relayout=True, tags=full)
        self.scan_btn.config(text="Quick scan")
        self.check_labels = {k: p.text(F_SMALL, DIM, relayout=True, tags=full)
                             for k in ("av", "fw", "defs")}
        self.status = p.text(F_SMALL, DIM, width=int((WIDTH - 20) * s), relayout=True, tags=full)
        # resize grip in the bottom-right corner: three short diagonal lines
        self.grip_lines = [p.cv.create_line(0, 0, 1, 1, fill=DIM, tags=full) for _ in range(3)]
        for row in self.rows.values():
            row.rescale(s)

        self._build_compact()
        self._build_menu()
        p.set_layout(self._layout)
        for seq in ("<Control-MouseWheel>", "<Command-MouseWheel>"):
            try:
                p.cv.bind(seq, self._on_zoom_wheel)
            except tk.TclError:
                pass
        p.cv.bind("<Control-Button-4>", lambda e: self._zoom_step(1))
        p.cv.bind("<Control-Button-5>", lambda e: self._zoom_step(-1))

        self._update_checks()
        self._apply_layout()
        self._place()
        self._refresh_security_idle()
        self.security = security.SecurityMonitor(lambda st: self.ui(lambda: self._apply_security(st)))
        updater.cleanup()
        self.tray = tray.start(self) if self.cfg.get("tray", True) else None
        if updater.supported():
            self.root.after(45_000, self._auto_update_check)
        if sys.platform == "darwin":
            self.root.after(90_000, self._auto_definitions)
        if sys.platform in ("win32", "darwin"):
            self.root.after(180_000, self._auto_malware_check)
        self._startup_busy = False
        if autoruns.supported():
            self.root.after(60_000, self._startup_tick)
        self._hint_shown = False
        if self.cfg.get("mascot", True):
            self._start_mascot()
        if self.cfg.get("auto_scan_downloads", True):
            self._start_download_watch()
        self._tick()
        self._poll()
        self.root.protocol("WM_DELETE_WINDOW", self.quit)
        if macos.IS_MAC:     # the native window exists once it is on screen
            self.root.after(600, lambda: self._set_topmost(bool(self.cfg["topmost"])))

    def ui(self, fn):
        """Run fn on the Tk thread (safe to call from worker threads)."""
        self._ui_queue.put(fn)

    # ---------- window placement / dragging ----------
    def _place(self):
        self.root.update_idletasks()
        w = self.root.winfo_reqwidth()
        vx, vy, vw, vh = self._virtual_screen()
        x, y = self.cfg.get("x"), self.cfg.get("y")
        if not isinstance(x, int) or not isinstance(y, int) or not (
                vx - w + 40 <= x <= vx + vw - 40 and vy <= y <= vy + vh - 40):
            x = self.root.winfo_screenwidth() - w - int(24 * self.s)
            y = int(48 * self.s)
        self.root.geometry(f"+{x}+{y}")

    def _virtual_screen(self):
        if sys.platform == "win32":
            try:
                import ctypes
                gsm = ctypes.windll.user32.GetSystemMetrics
                return gsm(76), gsm(77), gsm(78), gsm(79)
            except Exception:
                pass
        return 0, 0, self.root.winfo_screenwidth(), self.root.winfo_screenheight()

    def _on_moved(self):
        if self.popup:
            self.popup._position()

    def _on_drag_end(self):
        self.cfg["x"], self.cfg["y"] = self.root.winfo_x(), self.root.winfo_y()
        config.save(self.cfg)

    def _toggle_popup(self, by):
        if self.popup is not None:
            same = self.popup.by == by
            self.popup.close()
            if same:
                return
        self.popup = HistoryPopup(self) if by == "history" else TopAppsPopup(self, by)

    def _history_changed(self):
        if isinstance(self.popup, HistoryPopup):
            self.popup.reload()

    # ---------- menu ----------
    def _build_menu(self):
        Menu = macmenu.NativeMenu if macos.IS_MAC else tk.Menu
        macmenu.dispatch = self.ui
        m = Menu(self.root, tearoff=0)
        if self.update_info is not None:
            m.add_command(label=f"Install update: Custodia {self.update_info.version}\u2026",
                          command=self.install_update)
            m.add_separator()
        state = "normal" if self.scanner.available else "disabled"
        m.add_command(label="Quick scan", command=lambda: self._start_scan(scanner.QUICK),
                      state=state)
        m.add_command(label="Full scan…", command=self._full_scan, state=state)
        m.add_command(label="Scan a file…", command=self._scan_file, state=state)
        m.add_command(label="Scan a folder…", command=self._scan_folder, state=state)
        m.add_command(label="Check for known malware\u2026",
                      command=lambda: self._malware_check(manual=True),
                      state="normal" if sys.platform in ("win32", "darwin") else "disabled")
        self.startup_watch_var = tk.BooleanVar(value=bool(self.cfg.get("watch_startup", True)))
        m.add_checkbutton(label="Watch start-up items", variable=self.startup_watch_var,
                          command=self._toggle_startup_watch,
                          state="normal" if autoruns.supported() else "disabled")
        m.add_command(label="Update virus definitions",
                      command=lambda: self._start_scan(scanner.UPDATE), state=state)
        m.add_command(label="Cancel running scan", command=self.scanner.cancel, state=state)
        m.add_command(label="Scan history\u2026", command=lambda: self._toggle_popup("history"))
        win = "normal" if sys.platform in ("win32", "darwin") else "disabled"
        self.dl_var = tk.BooleanVar(value=bool(self.cfg.get("auto_scan_downloads", True)))
        m.add_checkbutton(label="Auto-scan downloads", variable=self.dl_var,
                          command=self._toggle_download_watch, state=state)
        m.add_command(label="Downloads folder to watch\u2026", command=self._choose_downloads_dir,
                      state=state)
        m.add_command(label="Check protection now", command=lambda: self.security.refresh_now(),
                      state=win)
        m.add_command(label="Open Quarantine folder" if sys.platform == "darwin" else
                      "Open Windows Security", command=scanner.open_windows_security, state=win)
        m.add_separator()
        m.add_command(label="Top apps by CPU", command=lambda: self._toggle_popup("cpu"))
        m.add_command(label="Top apps by memory", command=lambda: self._toggle_popup("mem"))
        m.add_separator()
        self.compact_var = tk.BooleanVar(value=bool(self.cfg.get("compact")))
        m.add_checkbutton(label="Compact mode", variable=self.compact_var,
                          command=lambda: self.toggle_compact(self.compact_var.get()))
        self.glass_var = tk.BooleanVar(value=bool(self.cfg.get("glass", True)))
        m.add_checkbutton(label="Glass effect", variable=self.glass_var, command=self._toggle_glass)
        self.splash_var = tk.BooleanVar(value=bool(self.cfg.get("splash", True)))
        m.add_checkbutton(label="Startup animation", variable=self.splash_var,
                          command=self._toggle_splash)
        ch = Menu(m, tearoff=0)
        self.character_var = tk.StringVar(value=self.cfg.get("character", characters.DEFAULT))
        for key, label in characters.available():
            ch.add_radiobutton(label=label, value=key, variable=self.character_var,
                               command=self._set_character)
        m.add_cascade(label="Character", menu=ch)
        self.mascot_var = tk.BooleanVar(value=bool(self.cfg.get("mascot", True)))
        m.add_checkbutton(label="Show character", variable=self.mascot_var,
                          command=self._toggle_mascot)
        sz = Menu(m, tearoff=0)
        self.mascot_size_var = tk.DoubleVar(value=float(self.cfg.get("mascot_size", 1.0)))
        for label, v in (("Small", 0.75), ("Medium", 1.0), ("Large", 1.35)):
            sz.add_radiobutton(label=label, value=v, variable=self.mascot_size_var,
                               command=self._set_mascot_size)
        m.add_cascade(label="Character size", menu=sz)
        self.mascot_top_var = tk.BooleanVar(value=bool(self.cfg.get("mascot_topmost", True)))
        m.add_checkbutton(label="Character always on top", variable=self.mascot_top_var,
                          command=self._toggle_mascot_topmost)
        if self.cfg.get("character", characters.DEFAULT) == "spider":
            self.spider_windows_var = tk.BooleanVar(value=bool(self.cfg.get("spider_windows", True)))
            m.add_checkbutton(label="Spider climbs on windows", variable=self.spider_windows_var,
                              command=self._toggle_spider_windows)
        m.add_command(label="Show/hide widget", command=self.toggle_widget)
        self.alerts_var = tk.BooleanVar(value=bool(self.cfg["alerts"]))
        m.add_checkbutton(label="Alerts", variable=self.alerts_var, command=self._toggle_alerts)
        self.topmost_var = tk.BooleanVar(value=bool(self.cfg["topmost"]))
        m.add_checkbutton(label="Always on top", variable=self.topmost_var,
                          command=self._toggle_topmost)
        op = Menu(m, tearoff=0)
        self.alpha_var = tk.DoubleVar(value=float(self.cfg["alpha"]))
        for a in (1.0, 0.92, 0.8, 0.65):
            op.add_radiobutton(label=f"{int(a * 100)}%", value=a, variable=self.alpha_var,
                               command=self._set_alpha)
        m.add_cascade(label="Opacity", menu=op)
        zm = Menu(m, tearoff=0)
        self.size_var = tk.DoubleVar(value=self.zoom)
        for label, z in (("Small", 0.85), ("Normal", 1.0), ("Large", 1.25), ("Extra large", 1.5),
                         ("Huge", 2.0)):
            zm.add_radiobutton(label=f"{label} ({int(z * 100)}%)", value=z,
                               variable=self.size_var, command=lambda: self.set_zoom(self.size_var.get()))
        zm.add_separator()
        zm.add_command(label="Reset size and shape", command=self._reset_size)
        m.add_cascade(label="Widget size", menu=zm)
        tm = Menu(m, tearoff=0)
        self.text_var = tk.DoubleVar(value=self.text)
        for label, t in TEXT_SIZES:
            tm.add_radiobutton(label=label, value=t, variable=self.text_var,
                               command=lambda: self.set_text_size(self.text_var.get()))
        m.add_cascade(label="Text size", menu=tm)
        self.startup_var = tk.BooleanVar(value=startup.is_enabled())
        m.add_checkbutton(label=startup.LABEL, variable=self.startup_var,
                          command=self._toggle_startup,
                          state="normal" if startup.supported() else "disabled")
        m.add_separator()
        m.add_command(label="About temperatures\u2026", command=self.temperature_help)
        up = "normal" if updater.supported() else "disabled"
        m.add_command(label="Check for updates\u2026", command=lambda: self.check_updates(True),
                      state=up)
        self.testing_var = tk.BooleanVar(value=self._update_channel() == updater.TESTING)
        m.add_checkbutton(label="Get test builds", variable=self.testing_var,
                          command=self._toggle_test_builds, state=up)
        m.add_command(label=f"About Custodia {updater.VERSION}", command=self._about)
        m.add_command(label="Exit", command=self.quit)
        self.menu = m

    def _show_menu(self, e):
        try:
            self.menu.tk_popup(e.x_root, e.y_root)
        finally:
            self.menu.grab_release()

    # ---------- layout (glass canvas) ----------
    def _layout(self):
        if self.cfg.get("compact"):
            self._layout_compact()
        else:
            self._layout_full()

    def _width(self):
        try:
            w = float(self.cfg.get("width") or WIDTH)
        except (TypeError, ValueError):
            w = WIDTH
        return min(max(w, WIDTH_MIN), WIDTH_MAX)

    def _height(self):
        """The height the user dragged the widget to (at 100% size), or None: fit everything."""
        h = self.cfg.get("height")
        try:
            return float(h) if h else None
        except (TypeError, ValueError):
            return None

    def _layout_full(self, live=False):
        p, s = self.panel, self.s
        pad = int(10 * s)
        W = int(self._width() * s * self.text)      # wider for bigger text
        inner = W - 2 * pad
        p.cv.itemconfigure(self.banner.id, width=W - int(36 * s))
        p.cv.itemconfigure(self.status.id, width=W - int(20 * s))
        p.cv.itemconfigure(self.min_btn, width=max(1, round(1.5 * s)))
        y = int(9 * s)
        if MAC_BUTTONS:
            self._header_mac(pad, y, W)
        else:
            self._header_windows(pad, y, W)
        y += linespace(F_TITLE) + int(7 * s)
        self._layout_body(pad, y, W, inner, live)

    def _header_mac(self, pad, y, W):
        p, s = self.panel, self.s
        self.brand.place(pad, y)
        bb = self.brand.bbox()
        cy = (bb[1] + bb[3]) // 2
        on = ("close", "min")
        right = self.lights.place(pad, cy, s, on)
        self.brand.place(right + int(9 * s), y)
        hov = self.lights.hover(on)
        p.zone("close", self.lights.zone_box("close", 3), lambda e: self.close_clicked(), hov)
        p.zone("minimize", self.lights.zone_box("min", 3), lambda e: self.toggle_compact(True), hov)
        self.more_btn.place(W - pad - self.more_btn.width(s), cy, s)
        mb = self.more_btn.bbox()
        p.zone("more", (mb[0] - 4, bb[1] - 2, mb[2] + 4, bb[3] + 2), self._show_menu,
               [(self.more_btn, DIM, TEXT)])

    def _header_windows(self, pad, y, W):
        p, s = self.panel, self.s
        self.brand.place(pad, y)
        self.close_btn.place(W - pad - measure(F_TITLE, "✕"), y)
        cb = self.close_btn.bbox()
        icon = int(8 * s)
        cy = (cb[1] + cb[3]) // 2 + int(1 * s)
        mx1 = cb[0] - int(11 * s)
        p.cv.coords(self.min_btn, mx1 - icon, cy, mx1, cy)
        p.zone("minimize", (mx1 - icon - 4, cb[1] - 4, mx1 + 4, cb[3] + 4),
               lambda e: self.toggle_compact(True), [(self.min_btn, DIM, TEXT)])
        self.more_btn.place(mx1 - icon - int(10 * s) - self.more_btn.width(s), cy, s)
        mb = self.more_btn.bbox()
        mb = (mb[0], cb[1], mb[2], cb[3])       # click area as tall as the other buttons
        p.zone("close", (cb[0] - 4, cb[1] - 4, cb[2] + 4, cb[3] + 4),
               lambda e: self.close_clicked(), [(self.close_btn, DIM, TEXT)])
        p.zone("more", (mb[0] - 4, mb[1] - 2, mb[2] + 4, mb[3] + 2), self._show_menu,
               [(self.more_btn, DIM, TEXT)])

    # When the widget is dragged shorter than its content, parts are hidden in this order
    # (first = least important). Graphs shrink to their smallest before any of this.
    # Below the height of the CPU row alone, the widget turns into the compact bar.
    HIDE_ORDER = (("graph", "NET"), ("graph", "GPU"), ("graph", "RAM"), ("graph", "CPU"),
                  ("status",), ("checks",), ("row", "DISK"), ("row", "NET"), ("row", "GPU"),
                  ("protection",), ("row", "RAM"))

    def _plan_height(self, y, hidden, gh):
        """Content height from y down with these parts hidden and graphs gh px tall."""
        s = self.s
        gap = int(7 * s)
        if self.banner_visible:
            bb = self.banner.bbox()
            y += (bb[3] - bb[1]) + int(8 * s) + gap
        for name, row in self.rows.items():
            if ("row", name) not in hidden:
                y += row.height_with(("graph", name) not in hidden, gh) + gap
        if ("protection",) not in hidden:
            y += int(9 * s) + max(linespace(F_TITLE), linespace(F_SMALL_B) + int(4 * s)) + int(5 * s)
            if ("checks",) not in hidden:
                y += linespace(F_SMALL) + int(3 * s)
            if ("status",) not in hidden:
                y += max(linespace(F_SMALL), self._status_h)
        return y + int(10 * s)

    def _plan(self, y, target):
        """(hidden parts, graph height px, panel height) for a target panel height (None:
        everything at the normal size), or None when even the CPU row alone doesn't fit."""
        s = self.s
        if target is None:
            gh = int(24 * s)
            return set(), gh, self._plan_height(y, set(), gh)
        gmin, gmax = int(GRAPH_MIN * s), int(GRAPH_MAX * s)
        hidden = set()
        steps = list(self.HIDE_ORDER)
        while self._plan_height(y, hidden, gmin) > target:
            if not steps:
                return None
            hidden.add(steps.pop(0))
        n = sum(1 for name, r in self.rows.items()
                if r.graph and ("row", name) not in hidden and ("graph", name) not in hidden)
        h = self._plan_height(y, hidden, gmin)
        # the room left over makes the graphs taller
        gh = min(gmax, gmin + int((target - h) / n)) if n else gmin
        content = self._plan_height(y, hidden, gh)
        return hidden, gh, max(content, min(target, content + int(30 * s)))

    def _layout_body(self, pad, y, W, inner, live):
        p, s = self.panel, self.s
        # the status text can wrap: measure it where it is
        self.status.set_visible(True)
        sb = self.status.bbox()
        self._status_h = (sb[3] - sb[1]) if sb[3] > sb[1] else linespace(F_SMALL)
        target = self._height()
        plan = self._plan(y, None if target is None else int(target * s))
        if plan is None:
            # too short for anything: become the compact bar (expanding it again brings
            # back the whole widget)
            self.cfg["height"] = None
            self.root.after_idle(lambda: self.toggle_compact(True))
            plan = self._plan(y, None)
        hidden, gh, total = plan

        if self.banner_visible:
            self.banner.place(pad + int(6 * s), y + int(4 * s))
            bh = (self.banner.bbox()[3] - self.banner.bbox()[1]) + int(8 * s)
            p.cv.delete(self.banner_rect)
            self.banner_rect = round_rect(p.cv, pad, y, W - pad, y + bh, int(6 * s),
                                          fill=BANNER_BG, outline=BANNER_EDGE, tags=("full",))
            p.cv.tag_raise(self.banner.id)
            p.zone("banner", (pad, y, W - pad, y + bh), lambda e: self._banner_click())
            y += bh + int(7 * s)
        else:
            p.cv.itemconfigure(self.banner_rect, state="hidden")
            self.banner.set_visible(False)
            p.remove_zone("banner")

        for name, row in self.rows.items():
            shown = ("row", name) not in hidden
            row.show_graph = ("graph", name) not in hidden
            row.gh = gh if row.graph else 0
            row.set_visible(shown)      # always: compact <-> full shows every item again
            zone = f"row_{name}"
            if not shown:
                p.remove_zone(zone)
                continue
            row.place(pad, y, inner)
            if name in ("CPU", "RAM"):
                p.zone(zone, row.bbox(),
                       lambda e, n=name: self._toggle_popup("cpu" if n == "CPU" else "mem"))
            y += row.height() + int(7 * s)

        protection = ("protection",) not in hidden
        for item in (self.sep, self.shield.id, self.sec_title.id, self.scan_btn.id):
            p.cv.itemconfigure(item, state="normal" if protection else "hidden")
        p.cv.delete(self.scan_rect)
        if protection:
            y += int(1 * s)
            p.cv.coords(self.sep, pad, y, W - pad, y)
            y += int(8 * s)
            self.shield.place(pad, y)
            self.sec_title.place(self.shield.bbox()[2] + int(4 * s), y)
            bx1 = W - pad
            self.scan_btn.place(bx1 - int(9 * s), y + int(2 * s))
            tb = self.scan_btn.bbox()
            rect = (tb[0] - int(9 * s), y, bx1, tb[3] + int(2 * s))
            self.scan_rect = round_rect(p.cv, *rect, int(5 * s), fill=BTN_BG, outline=BTN_EDGE,
                                        tags=("full",))
            p.cv.tag_raise(self.scan_btn.id)
            p.zone("scan", rect, self._scan_button, [(self.scan_rect, BTN_BG, BTN_HOVER)])
            y = max(self.sec_title.bbox()[3], rect[3]) + int(5 * s)
        else:
            self.scan_rect = round_rect(p.cv, 0, 0, 2, 2, 1, fill=BTN_BG, outline=BTN_EDGE,
                                        tags=("full",))
            p.cv.itemconfigure(self.scan_rect, state="hidden")
            p.remove_zone("scan")

        checks = protection and ("checks",) not in hidden
        x = pad
        for key in ("av", "fw", "defs"):
            lbl = self.check_labels[key]
            lbl.set_visible(checks)
            if checks:
                lbl.place(x, y)
                if lbl.cget("text"):
                    x = lbl.bbox()[2] + int(9 * s)
        if checks:
            p.zone("checks", (pad, y, max(x, pad + 1), y + linespace(F_SMALL)),
                   lambda e: scanner.open_windows_security())
            y += linespace(F_SMALL) + int(3 * s)
        else:
            p.remove_zone("checks")

        status = protection and ("status",) not in hidden
        self.status.set_visible(status)
        if status:
            self.status.place(pad, y)
            sb = self.status.bbox()
            p.zone("status", sb, lambda e: self._toggle_popup("history"))
            y = max(y + linespace(F_SMALL), sb[3])
        else:
            p.remove_zone("status")
        y = max(y + int(10 * s), total)
        # grip: lines across the bottom-right corner
        g = int(3 * s)
        for i, line in enumerate(self.grip_lines):
            d = int((3 + 3.5 * i) * s)
            p.cv.coords(line, W - g - d, y - g, W - g, y - g - d)
            p.cv.itemconfigure(line, width=max(1, round(1.1 * s)))
        p.set_grip((W - int(16 * s), y - int(16 * s), W, y), self._grip_start, self._grip_drag,
                   self._grip_end)
        p.resize(W, y, live=live)

    # ---------- resizing (corner grip) and size (Ctrl/Cmd + scroll) ----------
    def _grip_start(self):
        if self.popup:
            self.popup.close()
        self._resize_start = (self._width(), self.panel.cv.winfo_height() / self.s)

    def _grip_drag(self, dx, dy):
        if not self._resize_start or self.cfg.get("compact"):
            return
        w0, h0 = self._resize_start
        s = self.s
        width = round(min(max(w0 + dx / (s * self.text), WIDTH_MIN), WIDTH_MAX))
        height = round(max(h0 + dy / s, 20))
        if (width, height) == (self._width(), self._height()):
            return
        self.cfg["width"], self.cfg["height"] = width, height
        self._layout_full(live=True)

    def _grip_end(self):
        self._resize_start = None
        config.save(self.cfg)
        self.panel.glass.refresh(force=True)

    def _on_zoom_wheel(self, e):
        if e.delta:
            self._zoom_step(1 if e.delta > 0 else -1)

    def _zoom_step(self, direction):
        self.set_zoom(round(self.zoom * (1.06 if direction > 0 else 1 / 1.06), 3), save_later=True)

    def set_zoom(self, zoom, save_later=False):
        zoom = min(max(float(zoom), ZOOM_MIN), ZOOM_MAX)
        if abs(zoom - self.zoom) < 1e-3:
            return
        if self.popup:
            self.popup.close()
        # keep the right edge where it is, as compact mode does
        right = self.root.winfo_x() + self.root.winfo_width()
        self.zoom = self.cfg["zoom"] = zoom
        self.s = s = self.base_s * zoom
        _scale_fonts(self.root, zoom * self.text)
        self.panel.set_scale(s)
        for row in self.rows.values():
            row.rescale(s)
        self._apply_layout()
        self.root.update_idletasks()
        self.root.geometry(f"+{max(0, right - self.root.winfo_reqwidth())}+{self.root.winfo_y()}")
        self.panel.glass.refresh(force=True)
        try:
            self.size_var.set(zoom)
        except (AttributeError, tk.TclError):
            pass
        if save_later:       # scrolling: save once it settles
            if self._zoom_save is not None:
                self.root.after_cancel(self._zoom_save)
            self._zoom_save = self.root.after(600, self._save_drag_pos)
        else:
            self._save_drag_pos()

    def set_text_size(self, text):
        text = min(max(float(text), 0.8), 2.0)
        if abs(text - self.text) < 1e-3:
            return
        if self.popup:
            self.popup.close()
        right = self.root.winfo_x() + self.root.winfo_width()
        self.text = self.cfg["text_size"] = text
        _scale_fonts(self.root, self.zoom * text)
        for row in self.rows.values():
            row.rescale(self.s)
        self._apply_layout()
        self.root.update_idletasks()
        self.root.geometry(f"+{max(0, right - self.root.winfo_reqwidth())}+{self.root.winfo_y()}")
        self.panel.glass.refresh(force=True)
        self._save_drag_pos()

    def _save_drag_pos(self):
        self._zoom_save = None
        self._on_drag_end()

    def _reset_size(self):
        self.cfg["width"], self.cfg["height"] = WIDTH, None
        if self.zoom != 1.0:
            self.set_zoom(1.0)
        else:
            self._apply_layout()
            self._save_drag_pos()

    def _build_compact(self):
        p, s = self.panel, self.s
        tags = ("compact",)
        win_tags = ("unused",) if MAC_BUTTONS else tags
        self.c_lights = Lights(p.cv, tags=tags) if MAC_BUTTONS else None
        self.c_brand = p.text(F_TITLE, TEXT, anchor="sw", tags=win_tags)
        self.c_brand.config(text="◆")
        self.c_names, self.c_values = {}, {}
        for key in ("CPU", "RAM", "GPU", "NET"):
            n = p.text(F_SMALL_B, ACCENTS[key], anchor="sw", tags=tags)
            n.config(text=key)
            v = p.text(F_COMPACT, TEXT, anchor="sw", tags=tags)
            v.config(text="--")
            self.c_names[key], self.c_values[key] = n, v
        self.c_shield = p.text(F_TITLE, DIM, anchor="sw", tags=tags)
        self.c_shield.config(text="●")
        self.c_more = Dots(p.cv, DIM, tags=tags)
        self.c_close = p.text(F_TITLE, DIM, anchor="sw", tags=win_tags)
        self.c_close.config(text="✕")
        # expand: back to the full widget (a small square, like a "restore" button)
        self.c_expand = p.cv.create_line(0, 0, 1, 0, fill=DIM, width=max(1, round(1.3 * s)),
                                         joinstyle="miter", tags=win_tags)
        if MAC_BUTTONS:
            p.cv.itemconfigure("unused", state="hidden")

    def _layout_compact(self):
        p, s = self.panel, self.s
        p.set_grip(None)
        p.cv.itemconfigure(self.c_expand, width=max(1, round(1.3 * s)))
        pad = int(11 * s)
        lh = linespace(F_COMPACT)
        yb = int(8 * s) + lh
        x = pad
        if MAC_BUTTONS:
            on = ("close", "zoom")
            x = self.c_lights.place(pad, yb - lh // 2, s, on) + int(11 * s)
            hov = self.c_lights.hover(on)
            p.zone("c_close", self.c_lights.zone_box("close", 3), lambda e: self.close_clicked(), hov)
            p.zone("c_expand", self.c_lights.zone_box("zoom", 3),
                   lambda e: self.toggle_compact(False), hov)
        else:
            self.c_brand.place(x, yb)
            x = self.c_brand.bbox()[2] + int(9 * s)
        for key in ("CPU", "RAM", "GPU", "NET"):
            x_start = x
            self.c_names[key].place(x, yb - int(1 * s))
            x = self.c_names[key].bbox()[2] + int(4 * s)
            self.c_values[key].place(x, yb)
            # fixed-width slot: the bar never changes width as the numbers change
            x += measure(F_COMPACT, COMPACT_WIDEST[key]) + int(10 * s)
            if key in ("CPU", "RAM"):
                p.zone(f"c_{key}", (x_start - 2, yb - lh, x - int(6 * s), yb + 2),
                       lambda e, k=key: self._toggle_popup("cpu" if k == "CPU" else "mem"))
        self.c_shield.place(x, yb)
        sb = self.c_shield.bbox()
        p.zone("c_shield", (sb[0] - 3, sb[1] - 3, sb[2] + 3, sb[3] + 3),
               lambda e: scanner.open_windows_security())
        x = sb[2] + int(8 * s)
        self.c_more.place(x, yb - lh // 2, s)
        mb = self.c_more.bbox()
        p.zone("c_more", (mb[0] - 3, yb - lh, mb[2] + 3, yb), self._show_menu,
               [(self.c_more, DIM, TEXT)])
        if MAC_BUTTONS:
            p.resize(mb[2] + pad, yb + int(9 * s))
            return
        x = mb[2] + int(9 * s)
        icon = int(8 * s)
        cy = yb - lh // 2
        p.cv.coords(self.c_expand, x, cy - icon // 2, x + icon, cy - icon // 2,
                    x + icon, cy + icon // 2, x, cy + icon // 2, x, cy - icon // 2)
        p.zone("c_expand", (x - 4, cy - icon // 2 - 4, x + icon + 4, cy + icon // 2 + 4),
               lambda e: self.toggle_compact(False), [(self.c_expand, DIM, TEXT)])
        x += icon + int(10 * s)
        self.c_close.place(x, yb)
        cb = self.c_close.bbox()
        p.zone("c_close", (cb[0] - 4, cb[1] - 4, cb[2] + 4, cb[3] + 4),
               lambda e: self.close_clicked(), [(self.c_close, DIM, TEXT)])
        p.resize(cb[2] + pad, yb + int(9 * s))

    def _apply_layout(self):
        p = self.panel
        compact = bool(self.cfg.get("compact"))
        p.compact = compact
        p.cv.itemconfigure("full", state="hidden" if compact else "normal")
        p.cv.itemconfigure("compact", state="normal" if compact else "hidden")
        for name in list(p.zones):
            if name.startswith("c_") != compact:
                p.remove_zone(name)
        if not compact and not self.banner_visible:
            self.banner.set_visible(False)
        self._layout()

    def toggle_compact(self, on=None):
        self.cfg["compact"] = (not self.cfg.get("compact")) if on is None else bool(on)
        self.compact_var.set(self.cfg["compact"])
        config.save(self.cfg)
        if self.popup:
            self.popup.close()
        # keep the widget's right edge where it was, so it doesn't jump away from the corner
        right = self.root.winfo_x() + self.root.winfo_width()
        self._update_compact()
        self._apply_layout()
        self.root.update_idletasks()
        self.root.geometry(f"+{max(0, right - self.root.winfo_reqwidth())}+{self.root.winfo_y()}")
        self._show_widget()
        self.panel.glass.refresh(force=True)

    def _update_compact(self):
        st = self._stats
        for key in ("CPU", "RAM", "GPU"):
            v = st.get(key.lower())
            if v is None:
                self.c_values[key].config(text="n/a", fg=DIM)
            else:
                temp = st.get(key.lower() + "_temp")
                text = f"{v:.0f}%" + (f" {temp:.0f}°" if temp is not None else "")
                self.c_values[key].config(text=text, fg=_level_color(v))
        self.c_values["NET"].config(text=f"↓{_fmt_rate(st.get('down', 0))}", fg=TEXT)
        self.c_shield.config(fg=self.shield.cget("fg"))

    def _toggle_glass(self):
        self.cfg["glass"] = bool(self.glass_var.get())
        config.save(self.cfg)
        self.panel.glass.set_enabled(self.cfg["glass"])
        if self.popup:
            self.popup.set_glass(self.cfg["glass"])

    # ---------- tray ----------
    def close_clicked(self):
        """The \u2715 button: hide to the tray if there is one, otherwise quit."""
        if self.tray is None:
            self.quit()
            return
        if self.popup:
            self.popup.close()
        self.root.withdraw()
        if not self._hint_shown:
            self._hint_shown = True
            notify.toast("Custodia is still running",
                         "Click the shield icon in the menu bar to bring it back or quit."
                         if sys.platform == "darwin" else
                         "Click the shield icon in the system tray to bring it back, "
                         "or right-click it to exit.")

    def toggle_mascot_from_tray(self):
        self.mascot_var.set(not self.cfg.get("mascot", True))
        self._toggle_mascot()

    def quick_scan_from_tray(self):
        self._scan_button(None)

    def open_security(self):
        scanner.open_windows_security()

    def _update_tray(self):
        if self.tray is None:
            return
        if self.scanner.busy or self.dl_scanner.busy:
            status = "busy"
        else:
            color = self.shield.cget("fg")
            status = "bad" if color == BAD else "warn" if color == WARN else "good"
        self.tray.set_status(status)
        st = self._stats
        gpu = st.get("gpu")
        ct = _fmt_temp(st.get("cpu_temp"), st.get("cpu_temp_src", ""))
        gt = _fmt_temp(st.get("gpu_temp"))
        tip = f"Custodia \u2013 CPU {st.get('cpu', 0):.0f}%{' ' + ct if ct else ''}  " \
              f"RAM {st.get('ram', 0):.0f}%"
        if gpu is not None:
            tip += f"  GPU {gpu:.0f}%{' ' + gt if gt else ''}"
        problems = self.sec_status.problems if self.sec_status else []
        if problems:
            tip += "\n" + problems[0]
        self.tray.set_tooltip(tip)

    # ---------- auto-scan downloads ----------
    def _downloads_dir(self):
        custom = self.cfg.get("downloads_dir")
        return custom if custom and os.path.isdir(custom) else str(default_downloads_dir())

    def _start_download_watch(self):
        if self.dl_watcher is not None or not self.cfg.get("auto_scan_downloads", True):
            return
        if not self.dl_scanner.available:
            # e.g. ClamAV installed after Custodia started: look again in a minute
            if not getattr(self, "_dl_retry", None):
                def retry():
                    self._dl_retry = None
                    if self.dl_watcher is None and not self.dl_scanner.available:
                        self.dl_scanner = scanner.DefenderScanner()
                    self._start_download_watch()
                self._dl_retry = self.root.after(60_000, retry)
            return
        folder = self._downloads_dir()
        if not os.path.isdir(folder):
            return
        self.dl_watcher = DownloadsWatcher(folder, lambda p: self.ui(lambda: self._queue_download(p)),
                                           on_denied=lambda: self.ui(self._downloads_denied))

    def _downloads_denied(self):
        folder = os.path.basename(self._downloads_dir().rstrip("/\\")) or "Downloads"
        msg = f"Can't see new files in {folder}: Custodia needs permission to read it"
        self.status.config(text=msg, fg=WARN)
        if macos.IS_MAC:
            self._show_banner(f"Auto-scan can't read your {folder} folder\n"
                              "Click to allow Custodia in Privacy & Security",
                              action=macos.open_files_privacy, keep=True)
        else:
            self._show_banner(f"Auto-scan can't read your {folder} folder", keep=True)

    def _stop_download_watch(self):
        if self.dl_watcher is not None:
            self.dl_watcher.stop()
            self.dl_watcher = None
        self.dl_queue.clear()

    def _toggle_download_watch(self):
        self.cfg["auto_scan_downloads"] = bool(self.dl_var.get())
        config.save(self.cfg)
        if self.cfg["auto_scan_downloads"]:
            self._start_download_watch()
        else:
            self._stop_download_watch()

    def _choose_downloads_dir(self):
        path = self._dialog(filedialog.askdirectory, title="Folder to watch for new downloads",
                            initialdir=self._downloads_dir())
        if not path:
            return
        self.cfg["downloads_dir"] = path
        config.save(self.cfg)
        self._stop_download_watch()
        if self.cfg.get("auto_scan_downloads", True):
            self._start_download_watch()

    def _queue_download(self, path):
        if self.dl_watcher is None:
            return
        self.dl_queue.append(path)
        self._next_download()

    def _next_download(self):
        while self.dl_queue and not self.dl_scanner.busy:
            path = self.dl_queue.popleft()
            if not os.path.exists(path):
                continue  # deleted (or already quarantined) before we got to it
            if self.dl_scanner.start(scanner.CUSTOM, path):
                name = os.path.basename(path)
                if self.mascot is not None:
                    self.mascot.say(f"Checking {self._short(name)}\u2026", 3)
                self.status.config(text=f"Checking download: {name}\u2026", fg=TEXT)
            return

    @staticmethod
    def _short(name, n=24):
        return name if len(name) <= n else name[:n - 1] + "\u2026"

    def _download_scanned(self, ev):
        name = os.path.basename(ev.target) or "download"
        gone = ev.target and not os.path.exists(ev.target)
        result = (history.THREATS if ev.threats else history.REMOVED if (not ev.ok and gone)
                  else history.CLEAN if ev.ok else history.FAILED)
        history.add("download", result, target=ev.target, threats=ev.threats,
                    duration=ev.duration, text=ev.text)
        self._history_changed()
        if ev.threats or (not ev.ok and gone):
            text = (f"Threat in download {name}" if ev.threats else
                    f"Download {name} was removed, probably quarantined by {scanner.ENGINE}")
            self.status.config(text=text, fg=BAD)
            self.shield.config(fg=BAD)
            if self.mascot is not None:
                self.mascot.alarm("Dangerous download!", 10)
            notify.toast("Dangerous download blocked",
                         f"{name}\n{scanner.ENGINE} has handled it. "
                         + ("It is in Custodia's Quarantine folder." if sys.platform == "darwin"
                            else "Open Windows Security \u2192 Protection history for details."))
            self.cfg["last_scan"] = {"time": dt.datetime.now().isoformat(timespec="seconds"),
                                     "result": text, "ok": False, "threats": max(ev.threats, 1)}
            config.save(self.cfg)
            scanner.open_windows_security()
        elif ev.ok:
            self._check_archive(ev.target, name)
        else:
            self.status.config(text=f"Couldn't check {name} (code {ev.code})", fg=WARN)
        self._next_download()

    def _check_archive(self, path, name):
        """After the virus scan: a zip or tar (also zip-based files such as .jar, .apk and
        PyTorch/Keras models) must not unpack anything outside its folder (Zip Slip)."""
        def work():
            known = iocs.check_download(path)
            if known is not None:
                self.ui(lambda: self._known_malware_download(path, name, known))
                return
            try:
                bad = archives.unsafe_entries(path)
            except OSError:
                bad = []                      # damaged: the unpacker will refuse it anyway
            self.ui(lambda: self._archive_checked(path, name, bad))
        threading.Thread(target=work, daemon=True, name="zip-slip-check").start()

    def _known_malware_download(self, path, name, f):
        text = f"Known malware in downloads: {name} ({f.family})"
        history.add("download", history.THREATS, target=path, threats=1, text=text)
        self._history_changed()
        self.status.config(text=text, fg=BAD)
        self.shield.config(fg=BAD)
        if self.mascot is not None:
            self.mascot.alarm("Dangerous download!", 10)
        notify.toast("Known malware downloaded", f"{name}\n{f.family}. Don't open it.")
        self.cfg["last_scan"] = {"time": dt.datetime.now().isoformat(timespec="seconds"),
                                 "result": text, "ok": False, "threats": 1}
        config.save(self.cfg)
        how = ("its fingerprint matches the known malware file" if f.confirmed else
               "its name matches a file this malware uses")
        self._dialog(messagebox.showwarning, "Custodia - known malware",
                     f"{name}\n\nThis looks like {f.family}: {how}. "
                     "Don't open or run it; delete it.")

    def _archive_checked(self, path, name, bad):
        if not bad:
            self.status.config(text=f"\u2713 Download checked: {name} is clean", fg=GOOD)
            if self.mascot is not None:
                self.mascot.say(f"\u2713 {self._short(name)} is clean", 4)
            return
        text = f"Unsafe archive in downloads: {name}"
        detail = ("Unpacking it would put files outside its folder (Zip Slip), which can "
                  "overwrite files elsewhere on this computer. Don't unzip or load it.\n\n"
                  + archives.describe(bad))
        history.add("download", history.THREATS, target=path, threats=1,
                    text=f"{text}: {archives.describe(bad, 1)}")
        self._history_changed()
        self.status.config(text=text, fg=BAD)
        self.shield.config(fg=BAD)
        if self.mascot is not None:
            self.mascot.alarm("Booby-trapped archive!", 10)
        notify.toast("Unsafe archive", f"{name}\nIt would unpack files outside its folder. "
                     "Don't unzip or load it.")
        self.cfg["last_scan"] = {"time": dt.datetime.now().isoformat(timespec="seconds"),
                                 "result": text, "ok": False, "threats": 1}
        config.save(self.cfg)
        self._dialog(messagebox.showwarning, "Custodia - unsafe archive", f"{name}\n\n{detail}")

    # ---------- desktop character ----------
    def _start_mascot(self, x=None, direction=None):
        if self.mascot is None:
            self.mascot = characters.create(
                self.cfg.get("character", characters.DEFAULT), self,
                float(self.cfg.get("mascot_size", 1.0)),
                bool(self.cfg.get("mascot_topmost", True)), x, direction)
            if not self.cfg.get("mascot_topmost", True):
                self.mascot.win.lower()  # start behind the windows you're using

    def _stop_mascot(self):
        if self.mascot is not None:
            self.mascot.close()
            self.mascot = None

    def _toggle_mascot(self):
        self.cfg["mascot"] = bool(self.mascot_var.get())
        config.save(self.cfg)
        if self.cfg["mascot"]:
            self._start_mascot()
        else:
            self._stop_mascot()
            self._show_widget()  # never leave the user with nothing on screen

    def _set_character(self):
        key = self.character_var.get()
        if key == self.cfg.get("character", characters.DEFAULT) and self.mascot is not None:
            return
        self.cfg["character"] = key
        self.cfg["mascot"] = True          # picking a character shows it
        self.mascot_var.set(True)
        config.save(self.cfg)
        self._stop_mascot()
        self._start_mascot()
        self._apply_theme()
        self.root.after(50, self._rebuild_menu)   # the spider has a setting of its own (not from inside the menu)

    # ---------- themes ----------
    def _toggle_splash(self):
        self.cfg["splash"] = bool(self.splash_var.get())
        config.save(self.cfg)

    def _apply_theme(self, name=None, recolor=True):
        """Switch the windows' colours (and glass) to a theme; by default the one that
        matches the chosen character. Colours already on screen are recoloured in place."""
        name = name or themes.for_character(self.cfg.get("character", characters.DEFAULT))
        if name == self.theme:
            return
        th = themes.THEMES.get(name) or themes.THEMES[themes.DEFAULT]
        g = globals()
        mapping = {}
        for key, new in themes.colour_keys(th):
            old = ACCENTS.get(key[8:]) if key.startswith("ACCENTS.") else g.get(key)
            if old:
                mapping[old.lower()] = new
        for key, value in th.items():
            if key == "ACCENTS":
                ACCENTS.clear()
                ACCENTS.update(value)
            elif key != "glass":
                g[key] = value
        glassui.set_theme(**th["glass"])
        self.theme = name
        if recolor:
            self._recolor(mapping)

    def _recolor(self, mapping):
        if self.popup is not None:
            self.popup.close()
        if not macos.IS_MAC:     # on the Mac the window stays see-through
            self.root.configure(bg=BG)
        cv = self.panel.cv
        cv.configure(bg=glassui.canvas_bg())
        for item in cv.find_all():
            for opt in ("fill", "outline"):
                try:
                    val = cv.itemcget(item, opt)
                except tk.TclError:
                    continue
                new = mapping.get(val.lower()) if val else None
                if new:
                    cv.itemconfigure(item, **{opt: new})
        for row in self.rows.values():
            row._draw()
        self.panel.request_layout()
        self.panel.glass.refresh(force=True)

    def _toggle_spider_windows(self):
        self.cfg["spider_windows"] = bool(self.spider_windows_var.get())
        config.save(self.cfg)      # the spider reads it as it goes: on a window, it hops off

    def _toggle_mascot_topmost(self):
        self.cfg["mascot_topmost"] = bool(self.mascot_top_var.get())
        config.save(self.cfg)
        self._restart_mascot()

    def _restart_mascot(self):
        """Recreate the character where it stands (window settings apply most reliably at creation)."""
        if self.mascot is not None:
            x, d = self.mascot.x, self.mascot.dir
            self._stop_mascot()
            self._start_mascot(x, d)

    def _set_mascot_size(self):
        self.cfg["mascot_size"] = float(self.mascot_size_var.get())
        config.save(self.cfg)
        self._restart_mascot()

    def toggle_widget(self):
        if self.root.state() == "withdrawn":
            self._show_widget()
        else:
            if self.popup:
                self.popup.close()
            self.root.withdraw()

    def _show_widget(self):
        if self.root.state() == "withdrawn":
            self.root.deiconify()
            self.root.overrideredirect(True)
            self._set_topmost(bool(self.cfg["topmost"]))
            self.root.after(80, self.panel.glass.reapply)
            self.root.after(120, lambda: self.panel.glass.refresh(force=True))

    def mascot_stats(self) -> str:
        st = self._stats
        if self.scanner.busy:
            elapsed = int(time.time() - (self.scanner.started_at or time.time()))
            text = (f"{scanner.LABELS[self.scanner.current]} running\u2026 "
                    f"{elapsed // 60:02d}:{elapsed % 60:02d}")
            progress = getattr(self.scanner, "progress", "")
            return f"{text}\n{progress}" if progress else text
        ct = _fmt_temp(st.get("cpu_temp"), st.get("cpu_temp_src", ""))
        gt = _fmt_temp(st.get("gpu_temp"))
        lines = [f"CPU {st.get('cpu', 0):.0f}%{' ' + ct if ct else ''}  \u00B7  "
                 f"RAM {st.get('ram', 0):.0f}%"]
        if st.get("gpu") is not None:
            lines.append(f"GPU {st['gpu']:.0f}%{' ' + gt if gt else ''}  \u00B7  "
                         f"\u2193 {_fmt_rate(st.get('down', 0))}")
        else:
            lines.append(f"\u2193 {_fmt_rate(st.get('down', 0))}")
        problems = self.sec_status.problems if self.sec_status else []
        lines.append(problems[0] if problems else "All quiet. Click me!")
        return "\n".join(lines)

    def _toggle_alerts(self):
        self.cfg["alerts"] = bool(self.alerts_var.get())
        config.save(self.cfg)
        if not self.cfg["alerts"]:
            self._hide_banner()

    def _set_topmost(self, on):
        self.root.attributes("-topmost", on)
        if macos.IS_MAC:
            macos.set_level(self.root, on)

    def _toggle_topmost(self):
        self.cfg["topmost"] = bool(self.topmost_var.get())
        self._set_topmost(bool(self.cfg["topmost"]))
        config.save(self.cfg)

    def _set_alpha(self):
        self.cfg["alpha"] = float(self.alpha_var.get())
        try:
            self.root.attributes("-alpha", self.cfg["alpha"])
        except tk.TclError:
            pass
        config.save(self.cfg)

    def _toggle_startup(self):
        try:
            startup.set_enabled(bool(self.startup_var.get()))
        except OSError as ex:
            messagebox.showerror("Custodia", f"Could not change startup setting:\n{ex}")
        self.startup_var.set(startup.is_enabled())

    def _about(self):
        self._dialog(messagebox.showinfo, "About Custodia",
                     f"{updater.describe()}\n\n"
                     f"GPU source: {self.gpu.source}\n"
                     f"Scanner: {self.scanner.exe or scanner.ENGINE + ' not found'}\n"
                     f"Settings: {config.config_dir()}")

    # ---------- updates ----------
    def _update_channel(self):
        ch = self.cfg.get("update_channel")
        if ch in (updater.STABLE, updater.TESTING):
            return ch
        return updater.TESTING if updater.CHANNEL == updater.TESTING else updater.STABLE

    def _toggle_test_builds(self):
        self.cfg["update_channel"] = updater.TESTING if self.testing_var.get() else updater.STABLE
        config.save(self.cfg)
        self.update_info = None
        self._rebuild_menu()
        self.check_updates(manual=False)

    def _rebuild_menu(self):
        old = self.menu
        self._build_menu()
        try:
            if isinstance(old, tk.Menu):
                old.destroy()
        except tk.TclError:
            pass

    # ---------- start-up watcher ----------
    STARTUP_EVERY = 120_000 if sys.platform == "darwin" else 300_000   # Windows asks Task Scheduler

    def _toggle_startup_watch(self):
        self.cfg["watch_startup"] = bool(self.startup_watch_var.get())
        config.save(self.cfg)

    def _startup_tick(self):
        self.root.after(self.STARTUP_EVERY, self._startup_tick)
        if not self.cfg.get("watch_startup", True) or self._startup_busy:
            return
        self._startup_busy = True

        def work():
            try:
                new, items, first = autoruns.check()
            except Exception:              # never let the watcher take the widget down
                new, items, first = [], [], False
            self.ui(lambda: self._startup_checked(new, items, first))
        threading.Thread(target=work, daemon=True, name="startup-watch").start()

    def _startup_checked(self, new, items, first):
        if first:
            self._startup_busy = False
            history.add("startup", history.CLEAN,
                        text=f"Watching {len(items)} start-up items from now on")
            self._history_changed()
            return
        if not new:
            self._startup_busy = False
            return
        try:
            for item in new:
                self._startup_alert(item)
        finally:
            self._startup_busy = False

    def _startup_alert(self, item):
        """One new start-up item: ask, then keep it, turn it off or show where it is."""
        if self.mascot is not None:
            self.mascot.alarm("New start-up item!", 8)
        notify.toast("New start-up item", f"{item.name}\nSomething set itself to start "
                     "automatically.")
        self.status.config(text=f"New start-up item: {item.name}", fg=WARN)
        expected = self._dialog(
            messagebox.askyesno, "Custodia - new start-up item",
            "Something new will now start automatically:\n\n"
            f"{item.describe()}\n\n"
            "Did you just install or set up something that would do this?\n\n"
            "Yes: keep it (it won't be asked about again).\n"
            "No: Custodia helps you turn it off.")
        if expected:
            autoruns.keep([item])
            history.add("startup", history.CLEAN, target=item.where,
                        text=f"New start-up item kept: {item.name}")
            self._history_changed()
            self.status.config(text=f"\u2713 Kept start-up item: {item.name}", fg=GOOD)
            return
        done = None
        if item.can_turn_off:
            if self._dialog(messagebox.askyesno, "Custodia - turn it off?",
                            f"Turn off {item.name}?\n\nIt will no longer start on its own. "
                            "Custodia keeps a copy in its Quarantine folder, so it can be "
                            "put back if it turns out to be needed."):
                try:
                    done = autoruns.turn_off(item)
                except OSError as ex:
                    self._dialog(messagebox.showwarning, "Custodia",
                                 f"Couldn't turn off {item.name}: {ex}")
        else:
            self._dialog(messagebox.showwarning, "Custodia - system-wide item",
                         f"{item.name} is set up for the whole computer, so changing it "
                         "needs an administrator. Custodia will show you where it is.\n\n"
                         "If you don't know what it is: run a full scan, and ask someone "
                         "you trust before removing it.")
        if done is None:
            autoruns.reveal(item)
        autoruns.keep([item])             # decided: don't ask again about this one
        if done:
            history.add("startup", history.REMOVED, target=item.where,
                        text=f"Turned off start-up item {item.name}: {done}")
            self.status.config(text=f"Turned off start-up item: {item.name}", fg=GOOD)
        else:
            history.add("startup", history.THREATS, threats=1, target=item.where,
                        text=f"Unexpected start-up item left in place: {item.name} "
                        f"(runs {item.runs[:120]})")
            self.status.config(text=f"Unexpected start-up item: {item.name}", fg=BAD)
        self._history_changed()

    # ---------- known-malware check ----------
    def _auto_malware_check(self):
        """Once a day, quietly: only a finding is shown."""
        self.root.after(24 * 3600 * 1000, self._auto_malware_check)
        self._malware_check(manual=False)

    def _malware_check(self, manual=True):
        if getattr(self, "_malware_running", False):
            return
        self._malware_running = True
        started = time.time()
        if manual:
            self.status.config(text="Checking for known malware\u2026", fg=TEXT)

        def work():
            try:
                found, err = iocs.scan(), None
            except Exception as ex:       # never let the check take the widget down
                found, err = [], ex
            self.ui(lambda: self._malware_checked(found, err, manual, time.time() - started))
        threading.Thread(target=work, daemon=True, name="malware-check").start()

    def _malware_checked(self, found, err, manual, duration):
        self._malware_running = False
        known = ", ".join(iocs.families())
        if err is not None:
            history.add("malware", history.FAILED, duration=duration, text=f"Check failed: {err}")
            self._history_changed()
            if manual:
                self.status.config(text=f"Malware check failed: {err}", fg=WARN)
            return
        if not found:
            if manual:
                history.add("malware", history.CLEAN, duration=duration,
                            text="No sign of known malware")
                self._history_changed()
                self.status.config(text="\u2713 No sign of known malware", fg=GOOD)
                self._dialog(messagebox.showinfo, "Custodia - malware check",
                             "No sign of known malware.\n\n"
                             f"Checked for: {known} (list of {iocs.LIST_DATE}).\n\n"
                             "This looks for traces these families leave behind. It doesn't "
                             "prove the computer is clean and doesn't replace the virus scan.")
            return
        lines = "\n".join(f.describe() for f in found[:8])
        if len(found) > 8:
            lines += f"\n... and {len(found) - 8} more"
        fams = sorted({f.family for f in found})
        text = "Known malware traces found: " + ", ".join(fams)
        history.add("malware", history.THREATS, threats=len(found), duration=duration,
                    text=f"Known malware traces found: {found[0].describe()}"
                    + (f" (+{len(found) - 1} more)" if len(found) > 1 else ""))
        self._history_changed()
        self.status.config(text=text, fg=BAD)
        self.shield.config(fg=BAD)
        if self.mascot is not None:
            self.mascot.alarm("Malware traces found!", 10)
        notify.toast("Known malware traces found", ", ".join(fams))
        self.cfg["last_scan"] = {"time": dt.datetime.now().isoformat(timespec="seconds"),
                                 "result": text, "ok": False, "threats": len(found)}
        config.save(self.cfg)
        self._dialog(messagebox.showwarning, "Custodia - known malware found",
                     f"{text}\n\n{lines}\n\n"
                     "What to do: disconnect from the internet, don't sign in to anything on "
                     "this computer, and from another device change your important passwords "
                     "(email, banking, Apple/Microsoft account). Then remove the malware, "
                     "ideally by reinstalling the system, or get help from someone you trust. "
                     "Run a full virus scan too.")

    def _auto_definitions(self):
        """Mac: keep ClamAV's virus definitions current, as Defender does by itself on
        Windows. Checks every few hours and updates once they are a day old."""
        self.root.after(3 * 3600 * 1000, self._auto_definitions)
        try:
            from custodia import clamav
        except Exception:
            return
        age = clamav.definitions_age_days()
        if age is None or age < 1 or self.scanner.busy:
            return
        clamav.update_quietly(lambda code: self.ui(self.security.refresh_now))

    def _auto_update_check(self):
        if self.cfg.get("auto_update_check", True):
            self.check_updates(manual=False)
        self.root.after(6 * 3600 * 1000, self._auto_update_check)

    def check_updates(self, manual=True):
        if not updater.supported() or self._updating:
            return
        channel = self._update_channel()

        def work():
            try:
                found, err = updater.check(channel), None
            except Exception as ex:          # offline, GitHub busy, ...
                found, err = None, ex
            self.ui(lambda: self._update_checked(found, err, manual))
        threading.Thread(target=work, daemon=True, name="custodia-update-check").start()

    def _update_checked(self, found, err, manual):
        if err is not None:
            if manual:
                self._dialog(messagebox.showwarning, "Custodia",
                             f"Could not check for updates:\n{err}")
            return
        if found is None:
            if manual:
                self._dialog(messagebox.showinfo, "Custodia",
                             f"You have the latest version.\n\n{updater.describe()}")
            return
        new = self.update_info is None or self.update_info.version != found.version
        self.update_info = found
        self._rebuild_menu()
        if self.tray is not None:
            self.tray.refresh_menu()
        if manual:
            self.install_update()
        elif new:
            notify.toast("Custodia update available",
                         f"Version {found.version} is ready. Click the widget's banner to install.")
            self._show_banner(f"Update available: Custodia {found.version}\nClick here to install",
                              action=self.install_update, keep=True)

    def install_update(self):
        u = self.update_info
        if u is None or self._updating or not updater.supported():
            return
        if not self._dialog(messagebox.askyesno, "Update Custodia",
                            f"Install Custodia {u.version}?\n\n"
                            "Custodia closes, updates and opens again (about half a minute)."):
            return
        if self.scanner.busy:
            if not self._dialog(messagebox.askyesno, "Update Custodia",
                                "A scan is running. Stop it and update?"):
                return
            self.scanner.cancel()
        self._updating = True
        last = [0.0]

        def progress(got, total):
            now = time.time()
            if total and now - last[0] > 0.3:
                last[0] = now
                pct = int(got * 100 / total)
                self.ui(lambda: self._show_banner(f"Downloading Custodia {u.version}\u2026 {pct}%",
                                                  keep=True))

        def work():
            try:
                path = updater.download(u, progress)
                self.ui(lambda: self._finish_update(path))
            except Exception as ex:
                self.ui(lambda: self._update_failed(ex))
        self._show_banner(f"Downloading Custodia {u.version}\u2026", keep=True)
        threading.Thread(target=work, daemon=True, name="custodia-update").start()

    def _finish_update(self, path):
        try:
            updater.install(path)
        except Exception as ex:
            self._update_failed(ex)
            return
        self._show_banner("Restarting with the new version\u2026", keep=True)
        self.root.after(300, self.quit)

    def _update_failed(self, ex):
        self._updating = False
        self._hide_banner()
        self._dialog(messagebox.showwarning, "Custodia",
                     f"The update did not install:\n{ex}\n\nCustodia keeps running as before.")

    def _dialog(self, fn, *args, **kw):
        # Dialogs can hide behind a topmost borderless window; drop topmost while open.
        self._set_topmost(False)
        try:
            with macos.allow_activation():    # a dialog needs an answer: come to the front
                return fn(*args, parent=self.root, **kw)
        finally:
            self._set_topmost(bool(self.cfg["topmost"]))

    # ---------- alerts ----------
    def _alert(self, key, title, body, cooldown=ALERT_COOLDOWN):
        if not self.cfg.get("alerts", True):
            return
        now = time.time()
        if now - self._alert_last.get(key, 0) < cooldown:
            return
        self._alert_last[key] = now
        notify.toast(title, body)
        if self.mascot is not None:
            self.mascot.alarm(title)
        self._show_banner(f"{title}\n{body}")

    def _banner_click(self):
        action, self._banner_action = self._banner_action, None
        self._hide_banner()
        if action:
            action()

    def _show_banner(self, text, action=None, keep=False):
        self._banner_action = action
        self.banner.config(text=text)
        self.banner_visible = True
        if not self.cfg.get("compact"):
            self.banner.set_visible(True)
            self.panel.cv.itemconfigure(self.banner_rect, state="normal")
        self.panel.request_layout()
        if getattr(self, "_banner_job", None):
            self.root.after_cancel(self._banner_job)
        self._banner_job = None if keep else self.root.after(120_000, self._hide_banner)

    def _hide_banner(self):
        self._banner_job = None
        self.banner_visible = False
        self.panel.request_layout()

    def _check_sustained(self, key, pct, threshold, interval_s):
        if pct >= threshold:
            before = self._high[key]
            self._high[key] += interval_s
            if before < 60 <= self._high[key]:
                self._alert_with_top_app(key, pct)
        elif pct < threshold - 5:
            self._high[key] = 0.0

    def _alert_with_top_app(self, key, pct):
        def work():
            sampler = ProcessSampler()
            sampler.sample()
            time.sleep(1.0)
            apps = sampler.sample()
            top = ProcessSampler.top(apps, "cpu" if key == "cpu" else "mem", 1)
            if key == "cpu":
                title = f"CPU at {pct:.0f}% for over a minute"
                body = f"Busiest app: {top[0].name} ({top[0].cpu:.0f}%)" if top else ""
            else:
                title = f"Memory at {pct:.0f}% for over a minute"
                body = f"Biggest app: {top[0].name} ({_fmt_size(top[0].mem)})" if top else ""
            self.ui(lambda: self._alert(key, title, body + "\nClick the widget's row to see more."))
        threading.Thread(target=work, daemon=True).start()

    # ---------- protection status ----------
    def _apply_security(self, st):
        self.sec_status = st
        self._update_checks()
        if not self.scanner.busy:
            self._refresh_security_idle()
        if st.problems:
            self._alert("protection", "Protection problem", "\n".join(st.problems),
                        cooldown=3600)

    def _update_checks(self):
        st = self.sec_status
        lbl = self.check_labels
        if st is None:
            text = "Checking protection…" if sys.platform in ("win32", "darwin") else \
                "Protection status needs Windows or macOS"
            lbl["av"].config(text=text, fg=DIM)
            lbl["fw"].config(text="")
            lbl["defs"].config(text="")
            return

        def mark(ok, label):
            if ok is None:
                return f"? {label}", DIM
            return (f"✓ {label}", GOOD) if ok else (f"✗ {label}", BAD)

        other = st.third_party_active
        t, c = mark(st.av_ok, other if other else st.av_label)
        lbl["av"].config(text=t[:28], fg=c)
        t, c = mark(st.firewall_ok, "Firewall")
        if st.firewall_ok is False and not st.firewall_alerts:
            t, c = "\u2013 Firewall off", DIM     # the Mac's default: not a problem
        lbl["fw"].config(text=t, fg=c)
        if other or st.sig_age_days is None:
            lbl["defs"].config(text="")
        else:
            age = "today" if st.sig_age_days == 0 else f"{st.sig_age_days}d old"
            t, c = mark(st.defs_ok, f"{st.defs_label} {age}")
            lbl["defs"].config(text=t, fg=c)

    # ---------- scanning ----------
    def _scan_button(self, _e):
        if self.scanner.busy:
            if self._dialog(messagebox.askyesno, "Custodia", "Cancel the running scan?"):
                self.scanner.cancel()
        elif not self.scanner.available:
            other = self.sec_status.third_party_active if self.sec_status else None
            msg = (f"{other} is protecting this PC, so Windows has switched Microsoft "
                   f"Defender's scanner off. Run scans from {other} instead." if other else
                   scanner.NOT_FOUND)
            self._dialog(messagebox.showwarning, "Custodia", msg)
        else:
            self._start_scan(scanner.QUICK)

    def _full_scan(self):
        if self._dialog(messagebox.askyesno, "Full scan",
                        "A full scan checks every file and can take an hour or more.\n"
                        f"You can keep using your {'Mac' if macos.IS_MAC else 'PC'} meanwhile. "
                        "Start it now?"):
            self._start_scan(scanner.FULL)

    def _scan_file(self):
        path = self._dialog(filedialog.askopenfilename, title="Choose a file to scan")
        if path:
            self._start_scan(scanner.CUSTOM, path)

    def _scan_folder(self):
        path = self._dialog(filedialog.askdirectory, title="Choose a folder to scan")
        if path:
            self._start_scan(scanner.CUSTOM, path)

    def _start_scan(self, kind, path=None):
        if self.scanner.busy:
            self._dialog(messagebox.showinfo, "Custodia", "A scan is already running.")
            return
        if self.scanner.start(kind, path):
            self._scan_detail = ""
            self.scan_btn.config(text="Cancel")
            self.shield.config(fg=ACCENTS["CPU"])

    def _poll(self):
        try:
            while True:
                self._ui_queue.get_nowait()()
        except queue.Empty:
            pass
        try:
            while True:
                ev = self.scanner.events.get_nowait()
                if ev.kind == "line":
                    self._scan_detail = ev.text
                else:
                    self._scan_finished(ev)
        except queue.Empty:
            pass
        try:
            while True:
                ev = self.dl_scanner.events.get_nowait()
                if ev.kind == "done":
                    self._download_scanned(ev)
        except queue.Empty:
            pass
        if self.scanner.busy:
            elapsed = int(time.time() - (self.scanner.started_at or time.time()))
            label = scanner.LABELS[self.scanner.current]
            text = f"{label} running… {elapsed // 60:02d}:{elapsed % 60:02d}"
            progress = getattr(self.scanner, "progress", "")
            if progress:
                text += f"\n{progress}"
            self.status.config(text=text, fg=TEXT)
        self.root.after(250, self._poll)

    def _scan_finished(self, ev):
        self.scan_btn.config(text="Quick scan")
        if ev.cancelled:
            result = history.CANCELLED
        elif ev.scan == scanner.UPDATE:
            result = history.UPDATED if ev.ok else history.FAILED
        else:
            result = (history.THREATS if ev.threats else
                      history.CLEAN if ev.ok else history.FAILED)
        history.add(ev.scan, result, target=ev.target, threats=ev.threats,
                    duration=ev.duration, text=ev.text)
        self._history_changed()
        if ev.cancelled:
            self.status.config(text=ev.text, fg=DIM)
            self.security.refresh_now()
            return
        if ev.scan != scanner.UPDATE:
            self.cfg["last_scan"] = {"time": dt.datetime.now().isoformat(timespec="seconds"),
                                     "result": ev.text, "ok": ev.ok, "threats": ev.threats}
            config.save(self.cfg)
        self._refresh_security_idle(override=ev.text, ok=ev.ok)
        self.security.refresh_now()
        if ev.threats:
            if self.mascot is not None:
                self.mascot.alarm("Threat found!", 10)
            notify.toast("Threats found", ev.text)
            self._dialog(messagebox.showwarning, "Custodia - threats found",
                         f"{ev.text}\n\n{scanner.HANDLED}")
            scanner.open_windows_security()

    def _refresh_security_idle(self, override=None, ok=None):
        st = self.sec_status
        problems = bool(st and st.problems)
        if not self.scanner.available:
            other = st.third_party_active if st else None
            self.shield.config(fg=BAD if problems else GOOD if other else WARN)
            self.status.config(text=f"Scans run in {other}" if other else
                               scanner.NOT_FOUND_SHORT, fg=DIM)
            return
        last = self.cfg.get("last_scan")
        if override is not None:
            self.shield.config(fg=GOOD if ok and not problems else BAD)
            self.status.config(text=override, fg=TEXT if ok else BAD)
        elif last:
            good = last.get("ok", True)
            self.shield.config(fg=GOOD if good and not problems else BAD)
            self.status.config(text=f"{last.get('result', '')} · {_ago(last.get('time'))}",
                               fg=DIM if good else BAD)
        else:
            self.shield.config(fg=BAD if problems else GOOD)
            self.status.config(text="No scan run yet", fg=DIM)

    # ---------- stats loop ----------
    def _tick(self):
        interval_s = int(self.cfg.get("interval_ms", 1000)) / 1000.0
        self._ticks += 1

        cpu = psutil.cpu_percent(None)
        if self._ticks % 5 == 1:
            self._proc_count = len(psutil.pids())
        self.rows["CPU"].set(f"{cpu:.0f}%", _level_color(cpu),
                             f"{self.cores}C / {self.threads}T · {self._proc_count} processes",
                             cpu)
        self._check_sustained("cpu", cpu, float(self.cfg.get("alert_cpu", 95)), interval_s)
        self._cpu_hot = self._cpu_hot + interval_s if cpu >= 85 else 0.0
        self._stats["cpu"] = cpu

        vm = psutil.virtual_memory()
        used = vm.total - vm.available
        self.rows["RAM"].set(f"{vm.percent:.0f}%", _level_color(vm.percent),
                             f"{_fmt_gb(used)} / {_fmt_gb(vm.total)} GB in use", vm.percent)
        self._stats["ram"] = vm.percent
        self._check_sustained("ram", vm.percent, float(self.cfg.get("alert_ram", 90)), interval_s)

        self._tick_gpu()
        if self._ticks % 3 == 1:
            self._tick_temps(3 * interval_s)
        self._tick_net()
        if self._ticks % 30 == 1:
            self._tick_disk()

        if self.cfg.get("compact"):
            self._update_compact()
        if self._ticks % 2 == 0:
            self._update_tray()
        if self.mascot is not None:
            self.mascot.scanning = self.scanner.busy or self.dl_scanner.busy
            self.mascot.cpu_high = self._cpu_hot >= 5
        if not self.scanner.busy and self._ticks % 60 == 0:
            self._refresh_security_idle()  # keeps "x min ago" fresh
        self.root.after(int(interval_s * 1000), self._tick)

    def _tick_gpu(self):
        g = self.gpu.read()
        name = self.gpu.name if len(self.gpu.name) <= 26 else self.gpu.name[:25] + "…"
        if g is None:
            detail = name + " · starting…" if self.gpu.available else \
                "No supported GPU counters"
            self.rows["GPU"].set("n/a", DIM, detail, 0)
            self._stats["gpu"] = None
            return
        self._stats["gpu"] = g.util
        mem = ""
        if g.mem_used is not None and g.mem_total:
            mem = f" · {_fmt_gb(g.mem_used)}/{_fmt_gb(g.mem_total)} GB"
        elif g.mem_used is not None:
            mem = f" · {_fmt_gb(g.mem_used)} GB VRAM"
        self.rows["GPU"].set(f"{g.util:.0f}%", _level_color(g.util), name + mem, g.util)

    def _tick_temps(self, elapsed_s):
        t = self._temps = self.gpu.temps()
        self._stats["cpu_temp"] = t.cpu
        self._stats["gpu_temp"] = t.gpu
        self._stats["cpu_temp_src"] = t.cpu_source
        if t.cpu is not None:
            self.rows["CPU"].set_extra(_fmt_temp(t.cpu, t.cpu_source), _temp_color(t.cpu))
        else:
            self.rows["CPU"].set_extra("")
        if t.gpu is not None:
            self.rows["GPU"].set_extra(_fmt_temp(t.gpu), _temp_color(t.gpu))
        else:
            self.rows["GPU"].set_extra("")
        # "running hot" alerts, only from real sensors (the ACPI zone is too rough to trust)
        checks = [("gpu_temp", t.gpu, float(self.cfg.get("alert_gpu_temp", 87)), "GPU")]
        if t.cpu_source == "lhm":
            checks.append(("cpu_temp", t.cpu, float(self.cfg.get("alert_cpu_temp", 90)), "CPU"))
        for key, temp, limit, label in checks:
            if temp is not None and temp >= limit:
                before = self._hot[key]
                self._hot[key] += elapsed_s
                if before < 30 <= self._hot[key]:
                    self._alert(key, f"{label} running hot: {temp:.0f}\u00B0C",
                                "Check that the fans and vents aren't blocked, and close "
                                "heavy apps you don't need.", cooldown=ALERT_COOLDOWN)
            elif temp is None or temp < limit - 5:
                self._hot[key] = 0.0

    def temperature_help(self):
        t = self._temps
        src = {"lhm": "LibreHardwareMonitor / OpenHardwareMonitor (accurate)",
               "acpi": "Windows thermal zone (approximate, shown with ~)",
               "nvml": "NVIDIA driver (accurate)"}
        cpu = src.get(t.cpu_source, "not available") if t else "checking\u2026"
        gpu = src.get(t.gpu_source, "not available") if t else "checking\u2026"
        if macos.IS_MAC:
            self._dialog(messagebox.showinfo, "Temperatures",
                         "macOS only lets apps with administrator rights read the temperature "
                         "sensors, so Custodia doesn't show temperatures on a Mac. Everything "
                         "else (CPU, memory, GPU, network and disk) works as usual.")
            return
        self._dialog(messagebox.showinfo, "Temperatures",
                     f"CPU temperature: {cpu}\nGPU temperature: {gpu}\n\n"
                     "Windows doesn't let ordinary apps read the CPU's temperature sensor. "
                     "For accurate CPU (and AMD/Intel GPU) temperatures, install the free, "
                     "open-source LibreHardwareMonitor, run it as administrator and leave it "
                     "running (minimised is fine). Custodia picks its readings up "
                     "automatically within a few seconds.\n\n"
                     "Without it, Custodia shows the Windows thermal zone if your PC has one. "
                     "That's often a motherboard zone rather than the CPU itself, so it's "
                     "marked with ~ and never used for alerts.")

    def _tick_net(self):
        try:
            io = psutil.net_io_counters()
        except Exception:
            io = None
        now = time.monotonic()
        if io is None:
            self.rows["NET"].set("n/a", DIM, "", 0)
            return
        if self._net_prev is None:
            self._net_prev = (now, io.bytes_recv, io.bytes_sent)
            self.rows["NET"].set("↓ 0 B/s", TEXT, "↑ 0 B/s", 0)
            return
        t0, r0, s0 = self._net_prev
        dt_s = max(now - t0, 1e-3)
        down = max(io.bytes_recv - r0, 0) / dt_s
        up = max(io.bytes_sent - s0, 0) / dt_s
        self._net_prev = (now, io.bytes_recv, io.bytes_sent)
        self._stats["down"] = down
        self.rows["NET"].set(f"↓ {_fmt_rate(down)}", TEXT, f"↑ {_fmt_rate(up)} upload",
                             down)

    def _tick_disk(self):
        drives = []
        sys_pct = None
        sys_free_pct = None
        for part in psutil.disk_partitions(all=False):
            if "cdrom" in part.opts or not part.fstype:
                continue
            if macos.IS_MAC and part.mountpoint != self.sys_drive and \
                    not part.mountpoint.startswith("/Volumes/"):
                continue        # system, recovery and asset volumes share the Mac's disk
            try:
                u = psutil.disk_usage(part.mountpoint)
            except (OSError, PermissionError):
                continue
            label = part.mountpoint.rstrip("\\") if sys.platform == "win32" else part.mountpoint
            if macos.IS_MAC:
                label = "Mac" if part.mountpoint == self.sys_drive else os.path.basename(
                    part.mountpoint) or part.mountpoint
            if os.path.normcase(part.mountpoint) == os.path.normcase(self.sys_drive):
                sys_pct = u.percent
                sys_free_pct = 100.0 - u.percent
                drives.insert(0, (label, u.free))
            else:
                drives.append((label, u.free))
        if sys_pct is None:
            self.rows["DISK"].set("n/a", DIM, "", None)
            return
        detail = " · ".join(f"{d}: {_fmt_size(free)} free" for d, free in drives[:3])
        self.rows["DISK"].set(f"{sys_pct:.0f}%", _level_color(sys_pct), detail)
        limit = float(self.cfg.get("alert_disk_free", 10))
        if sys_free_pct is not None and sys_free_pct < limit:
            self._alert("disk", f"Drive {drives[0][0]} is almost full",
                        f"Only {sys_free_pct:.0f}% ({_fmt_size(drives[0][1])}) free. "
                        f"{'macOS' if macos.IS_MAC else 'Windows'} slows down and updates fail "
                        "when it fills up.",
                        cooldown=6 * 3600)

    def quit(self):
        try:
            self.cfg["x"], self.cfg["y"] = self.root.winfo_x(), self.root.winfo_y()
            config.save(self.cfg)
        except tk.TclError:
            pass
        if self.popup:
            self.popup.close()
        self.panel.close()
        self._stop_mascot()
        self._stop_download_watch()
        if self.tray is not None:
            self.tray.stop()
        self.gpu.close()
        self.root.destroy()

    def run(self):
        self.root.mainloop()


def main():
    if "--check-updates" in sys.argv:     # used by the builds' tests: one check, then exit
        try:
            from custodia import signing
            sig = signing.self_test()
            found = updater.check(updater.STABLE)
            out = f"update check ok ({updater.describe()}, {sig}): {found}"
        except Exception as ex:
            out = f"update check failed: {ex!r}"
        try:
            (config.config_dir() / "update-check.txt").parent.mkdir(parents=True, exist_ok=True)
            (config.config_dir() / "update-check.txt").write_text(out)
        except OSError:
            pass
        os._exit(0 if out.startswith("update check ok") else 1)
    _enable_dpi_awareness()
    cfg = config.load()
    tasks = {
        "cpu": lambda: psutil.cpu_percent(None),
        "gpu": GpuMonitor,
        "scanner": scanner.DefenderScanner,
        "dl_scanner": scanner.DefenderScanner,
        "history": lambda: history.load(1),
    }
    if os.environ.get("CUSTODIA_DEBUG"):
        import faulthandler
        faulthandler.enable()
        print("[main] config", config.config_dir(), "splash", cfg.get("splash", True), flush=True)
    if cfg.get("splash", True):
        from custodia import splash
        warm = splash.run(cfg, tasks)
    else:
        warm = {}
    CustodiaWidget(cfg, warm).run()
    # Settings are saved and helpers stopped in quit(); end the process outright so a
    # stuck background thread (e.g. the tray library's) can never keep it alive.
    for stream in (sys.stdout, sys.stderr):
        try:  # both are None in the windowed exe (no console)
            if stream is not None:
                stream.flush()
        except Exception:
            pass
    os._exit(0)


if __name__ == "__main__":
    main()
