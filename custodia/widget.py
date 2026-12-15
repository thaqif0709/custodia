"""The desktop widget: a small, borderless, draggable always-on-top window."""
import datetime as dt
import os
import queue
import sys
import threading
import time
import tkinter as tk
import tkinter.font as tkfont
from collections import deque
from tkinter import filedialog, messagebox

import psutil

from custodia import __version__, config, notify, scanner, security, startup, tray
from custodia.downloads import DownloadsWatcher, default_downloads_dir
from custodia.gpu import GpuMonitor
from custodia.mascot import Mascot
from custodia.processes import ProcessSampler, end_app

BG = "#15171c"
PANEL = "#1d2027"
LINE = "#2a2e37"
TEXT = "#e6e8eb"
DIM = "#8b93a1"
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

FONT = "Segoe UI" if sys.platform == "win32" else "DejaVu Sans"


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


def _blend(hex_color: str, amount: float = 0.25, base: str = PANEL) -> str:
    # Tk has no alpha fills: mix the colour over the panel background instead.
    r, g, b = (int(hex_color[i:i + 2], 16) for i in (1, 3, 5))
    pr, pg, pb = (int(base[i:i + 2], 16) for i in (1, 3, 5))
    mix = lambda a, p: int(p + (a - p) * amount)  # noqa: E731
    return f"#{mix(r, pr):02x}{mix(g, pg):02x}{mix(b, pb):02x}"


class MetricRow:
    """Title + big value, a detail line, and optionally a 60-second graph.

    max_value=None makes the graph scale to its own peak (used for network speed)."""

    def __init__(self, parent, name: str, s: float, graph=True, max_value=100.0, floor=1.0,
                 hint=""):
        self.name = name
        self.s = s
        self.max_value = max_value
        self.floor = floor
        self.history = deque([0.0] * HISTORY, maxlen=HISTORY)
        self.frame = tk.Frame(parent, bg=PANEL)
        top = tk.Frame(self.frame, bg=PANEL)
        top.pack(fill="x")
        self.title = tk.Label(top, text=name, bg=PANEL, fg=ACCENTS[name], font=(FONT, 9, "bold"))
        self.title.pack(side="left")
        if hint:
            tk.Label(top, text=hint, bg=PANEL, fg=_blend(DIM, 0.6), font=(FONT, 7)).pack(
                side="left", padx=(int(4 * s), 0))
        self.value = tk.Label(top, text="--", bg=PANEL, fg=TEXT, font=(FONT, 11, "bold"))
        self.value.pack(side="right")
        self.extra = tk.Label(top, text="", bg=PANEL, fg=DIM, font=(FONT, 8, "bold"))
        self.extra.pack(side="right", padx=(0, int(6 * s)))
        self.detail = tk.Label(self.frame, text="", bg=PANEL, fg=DIM, font=(FONT, 8), anchor="w")
        self.detail.pack(fill="x")
        self.canvas = None
        self.targets = [self.frame, top, self.title, self.value, self.extra, self.detail]
        self.targets += [w for w in top.winfo_children() if w not in self.targets]
        if graph:
            self.h = int(24 * s)
            self.canvas = tk.Canvas(self.frame, width=int((WIDTH - 22) * s), height=self.h,
                                    bg=PANEL, highlightthickness=0, bd=0)
            self.canvas.pack(fill="x", pady=(int(2 * s), 0))
            self.targets.append(self.canvas)

    def set(self, value_text: str, color: str, detail: str, graph_value=None):
        self.value.config(text=value_text, fg=color)
        self.detail.config(text=self._fit(detail))
        if self.canvas is not None:
            self.history.append(float(graph_value or 0.0))
            self._draw()

    def set_extra(self, text: str, color: str = DIM):
        self.extra.config(text=text, fg=color)

    def _fit(self, text: str) -> str:
        """Trim text with an ellipsis so it never widens the widget."""
        if not hasattr(self, "_font"):
            self._font = tkfont.Font(font=self.detail.cget("font"))
            self._max_px = int((WIDTH - 24) * self.s)
        if self._font.measure(text) <= self._max_px:
            return text
        while text and self._font.measure(text + "\u2026") > self._max_px:
            text = text[:-1]
        return text.rstrip(" \u00B7") + "\u2026"

    def _draw(self):
        c = self.canvas
        c.delete("all")
        w = max(c.winfo_width(), 10)
        h = self.h
        top = self.max_value or max(max(self.history), self.floor)
        c.create_line(0, h / 2, w, h / 2, fill=LINE)
        step = w / (HISTORY - 1)
        pts = [(i * step, h - 1 - min(v / top, 1.0) * (h - 2)) for i, v in enumerate(self.history)]
        flat = [coord for p in pts for coord in p]
        color = ACCENTS[self.name]
        c.create_polygon([0, h] + flat + [w, h], fill=_blend(color), outline="")
        c.create_line(flat, fill=color, width=max(1, int(self.s)))


class TopAppsPopup:
    """Small panel listing the 5 apps using the most CPU or memory, with an End button."""

    ROWS = 5

    def __init__(self, app: "CustodiaWidget", by: str):
        self.app = app
        self.by = by
        self.alive = True
        self.items = []
        s = app.s
        self.win = tk.Toplevel(app.root)
        self.win.overrideredirect(True)
        self.win.attributes("-topmost", True)
        self.win.configure(bg=BG)
        outer = tk.Frame(self.win, bg=BG, highlightthickness=1, highlightbackground=LINE)
        outer.pack(fill="both", expand=True)
        body = tk.Frame(outer, bg=PANEL, padx=int(10 * s), pady=int(8 * s))
        body.pack(fill="both", expand=True)
        tk.Frame(body, bg=PANEL, width=int(230 * s), height=0).pack()

        head = tk.Frame(body, bg=PANEL)
        head.pack(fill="x", pady=(0, int(6 * s)))
        self.tabs = {}
        for key, label in (("cpu", "Top CPU"), ("mem", "Top memory")):
            t = tk.Label(head, text=label, bg=PANEL, font=(FONT, 9, "bold"), cursor="hand2")
            t.pack(side="left", padx=(0, int(10 * s)))
            t.bind("<Button-1>", lambda e, k=key: self.switch(k))
            self.tabs[key] = t
        x = tk.Label(head, text="✕", bg=PANEL, fg=DIM, font=(FONT, 9), cursor="hand2")
        x.pack(side="right")
        x.bind("<Button-1>", lambda e: self.close())

        self.rows = []
        for i in range(self.ROWS):
            r = tk.Frame(body, bg=PANEL)
            r.pack(fill="x", pady=int(1 * s))
            name = tk.Label(r, text="", bg=PANEL, fg=TEXT, font=(FONT, 9), anchor="w")
            name.pack(side="left")
            end = tk.Label(r, text="End", bg=PANEL, fg=DIM, font=(FONT, 8), cursor="hand2")
            end.pack(side="right", padx=(int(8 * s), 0))
            end.bind("<Button-1>", lambda e, i=i: self.end(i))
            end.bind("<Enter>", lambda e, w=end: w.config(fg=BAD))
            end.bind("<Leave>", lambda e, w=end: w.config(fg=DIM))
            val = tk.Label(r, text="", bg=PANEL, fg=DIM, font=(FONT, 9, "bold"))
            val.pack(side="right")
            self.rows.append((name, val, end))
        self.footer = tk.Label(body, text="Measuring…", bg=PANEL, fg=DIM, font=(FONT, 7),
                               anchor="w")
        self.footer.pack(fill="x", pady=(int(6 * s), 0))
        self.win.bind("<Escape>", lambda e: self.close())
        self._style_tabs()
        self._position()
        threading.Thread(target=self._sampler, daemon=True).start()

    def _position(self):
        root = self.app.root
        self.win.update_idletasks()
        w = self.win.winfo_reqwidth()
        x = root.winfo_x() - w - 6
        if x < 0:
            x = root.winfo_x() + root.winfo_width() + 6
        self.win.geometry(f"+{x}+{root.winfo_y()}")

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
        apps = getattr(self, "apps", None)
        if apps is None:
            return
        self.items = ProcessSampler.top(apps, self.by, self.ROWS)
        for i, (name, val, end) in enumerate(self.rows):
            if i < len(self.items):
                a = self.items[i]
                label = a.name if len(a.name) <= 24 else a.name[:23] + "…"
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

    def close(self):
        self.alive = False
        try:
            self.win.destroy()
        except tk.TclError:
            pass
        if self.app.popup is self:
            self.app.popup = None


class CustodiaWidget:
    def __init__(self):
        _enable_dpi_awareness()
        self.cfg = config.load()
        self.root = tk.Tk()
        self.root.title("Custodia")
        self.s = s = max(1.0, self.root.winfo_fpixels("1i") / 96.0)
        self.root.configure(bg=BG)
        self.root.overrideredirect(True)
        self.root.attributes("-topmost", bool(self.cfg["topmost"]))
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

        self.gpu = GpuMonitor()
        self.scanner = scanner.DefenderScanner()
        self.dl_scanner = scanner.DefenderScanner()  # separate, so downloads never wait on a full scan
        self.dl_queue = deque()
        self.dl_watcher = None
        psutil.cpu_percent(None)  # prime the counter
        self.cores = psutil.cpu_count(logical=False) or "?"
        self.threads = psutil.cpu_count(logical=True) or "?"
        self._proc_count = 0
        self.sys_drive = (os.environ.get("SystemDrive", "C:") + "\\") if sys.platform == "win32" \
            else "/"

        pad = int(10 * s)
        outer = tk.Frame(self.root, bg=BG, highlightthickness=1, highlightbackground=LINE)
        outer.pack(fill="both", expand=True)
        body = tk.Frame(outer, bg=PANEL, padx=pad, pady=int(8 * s))
        body.pack(fill="both", expand=True)
        self.body = body
        self._build_compact(body)
        # Everything below belongs to the full layout; compact mode swaps it for one line.
        body = self.full = tk.Frame(body, bg=PANEL)
        tk.Frame(body, bg=PANEL, width=int((WIDTH - 22) * s), height=0).pack()  # min width

        # Header
        header = tk.Frame(body, bg=PANEL)
        header.pack(fill="x", pady=(0, int(6 * s)))
        self.brand = tk.Label(header, text="◆ CUSTODIA", bg=PANEL, fg=TEXT,
                              font=(FONT, 9, "bold"))
        self.brand.pack(side="left")
        close = tk.Label(header, text="✕", bg=PANEL, fg=DIM, font=(FONT, 9), cursor="hand2")
        close.pack(side="right", padx=(int(6 * s), 0))
        close.bind("<Button-1>", lambda e: self.close_clicked())
        more = tk.Label(header, text="⋯", bg=PANEL, fg=DIM, font=(FONT, 11), cursor="hand2")
        more.pack(side="right")
        more.bind("<Button-1>", self._show_menu)
        for lbl in (close, more):
            lbl.bind("<Enter>", lambda e, w=lbl: w.config(fg=TEXT))
            lbl.bind("<Leave>", lambda e, w=lbl: w.config(fg=DIM))

        # Alert banner (hidden until needed)
        self.banner = tk.Label(body, text="", bg=_blend(BAD, 0.35), fg=TEXT, font=(FONT, 8, "bold"),
                               anchor="w", justify="left", padx=int(6 * s), pady=int(3 * s),
                               wraplength=int((WIDTH - 36) * s), cursor="hand2")
        self.banner.bind("<Button-1>", lambda e: self._hide_banner())
        self._banner_anchor = header

        self.rows = {
            "CPU": MetricRow(body, "CPU", s, hint="click for top apps"),
            "RAM": MetricRow(body, "RAM", s, hint="click for top apps"),
            "GPU": MetricRow(body, "GPU", s),
            "NET": MetricRow(body, "NET", s, max_value=None, floor=64 * 1024),
            "DISK": MetricRow(body, "DISK", s, graph=False),
        }
        for row in self.rows.values():
            row.frame.pack(fill="x", pady=(0, int(6 * s)))

        # Security section
        tk.Frame(body, bg=LINE, height=1).pack(fill="x", pady=(int(2 * s), int(6 * s)))
        sec = tk.Frame(body, bg=PANEL)
        sec.pack(fill="x")
        self.shield = tk.Label(sec, text="●", bg=PANEL, fg=DIM, font=(FONT, 9))
        self.shield.pack(side="left")
        self.sec_title = tk.Label(sec, text="Protection", bg=PANEL, fg=TEXT,
                                  font=(FONT, 9, "bold"))
        self.sec_title.pack(side="left", padx=(int(4 * s), 0))
        self.scan_btn = tk.Label(sec, text="Quick scan", bg="#2b3040", fg=TEXT,
                                 font=(FONT, 8, "bold"), padx=int(8 * s), pady=int(2 * s),
                                 cursor="hand2")
        self.scan_btn.pack(side="right")
        self.scan_btn.bind("<Button-1>", self._scan_button)
        self.scan_btn.bind("<Enter>", lambda e: self.scan_btn.config(bg="#363c4f"))
        self.scan_btn.bind("<Leave>", lambda e: self.scan_btn.config(bg="#2b3040"))

        checks = tk.Frame(body, bg=PANEL, cursor="hand2")
        checks.pack(fill="x", pady=(int(4 * s), 0))
        self.check_labels = {}
        for key in ("av", "fw", "defs"):
            lbl = tk.Label(checks, text="", bg=PANEL, fg=DIM, font=(FONT, 8), cursor="hand2")
            lbl.pack(side="left", padx=(0, int(8 * s)))
            self.check_labels[key] = lbl
        for w in [checks] + list(self.check_labels.values()):
            w.bind("<Button-1>", lambda e: scanner.open_windows_security())

        self.status = tk.Label(body, text="", bg=PANEL, fg=DIM, font=(FONT, 8), anchor="w",
                               justify="left", wraplength=int((WIDTH - 20) * s))
        self.status.pack(fill="x", pady=(int(2 * s), 0))

        self._build_menu()

        drag = [self.body, body, header, self.brand, sec, self.sec_title, self.shield, self.status]
        for name, row in self.rows.items():
            for w in row.targets:
                w.bind("<ButtonPress-1>", self._drag_start)
                w.bind("<B1-Motion>", self._drag_move)
                w.bind("<ButtonRelease-1>", lambda e, n=name: self._drag_end(e, n))
                w.bind("<Button-3>", self._show_menu)
                if name in ("CPU", "RAM"):
                    w.config(cursor="hand2")
        for w in drag:
            w.bind("<ButtonPress-1>", self._drag_start)
            w.bind("<B1-Motion>", self._drag_move)
            w.bind("<ButtonRelease-1>", self._drag_end)
        for w in drag + [self.scan_btn, more, checks, self.banner]:
            w.bind("<Button-3>", self._show_menu)

        self._update_checks()
        self._apply_layout()
        self._place()
        self._refresh_security_idle()
        self.security = security.SecurityMonitor(lambda st: self.ui(lambda: self._apply_security(st)))
        self.tray = tray.start(self) if self.cfg.get("tray", True) else None
        self._hint_shown = False
        if self.cfg.get("mascot", True):
            self._start_mascot()
        if self.cfg.get("auto_scan_downloads", True):
            self._start_download_watch()
        self._tick()
        self._poll()
        self.root.protocol("WM_DELETE_WINDOW", self.quit)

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

    def _drag_start(self, e):
        self._press = (e.x_root, e.y_root)
        self._dx = e.x_root - self.root.winfo_x()
        self._dy = e.y_root - self.root.winfo_y()

    def _drag_move(self, e):
        self.root.geometry(f"+{e.x_root - self._dx}+{e.y_root - self._dy}")
        if self.popup:
            self.popup._position()

    def _drag_end(self, e, row=None):
        px, py = getattr(self, "_press", (e.x_root, e.y_root))
        if abs(e.x_root - px) < 4 and abs(e.y_root - py) < 4:
            if row in ("CPU", "RAM"):
                self._toggle_popup("cpu" if row == "CPU" else "mem")
            return
        self.cfg["x"], self.cfg["y"] = self.root.winfo_x(), self.root.winfo_y()
        config.save(self.cfg)

    def _toggle_popup(self, by):
        if self.popup is not None:
            same = self.popup.by == by
            self.popup.close()
            if same:
                return
        self.popup = TopAppsPopup(self, by)

    # ---------- menu ----------
    def _build_menu(self):
        m = tk.Menu(self.root, tearoff=0)
        state = "normal" if self.scanner.available else "disabled"
        m.add_command(label="Quick scan", command=lambda: self._start_scan(scanner.QUICK),
                      state=state)
        m.add_command(label="Full scan…", command=self._full_scan, state=state)
        m.add_command(label="Scan a file…", command=self._scan_file, state=state)
        m.add_command(label="Scan a folder…", command=self._scan_folder, state=state)
        m.add_command(label="Update virus definitions",
                      command=lambda: self._start_scan(scanner.UPDATE), state=state)
        m.add_command(label="Cancel running scan", command=self.scanner.cancel, state=state)
        win = "normal" if sys.platform == "win32" else "disabled"
        self.dl_var = tk.BooleanVar(value=bool(self.cfg.get("auto_scan_downloads", True)))
        m.add_checkbutton(label="Auto-scan downloads", variable=self.dl_var,
                          command=self._toggle_download_watch, state=state)
        m.add_command(label="Downloads folder to watch\u2026", command=self._choose_downloads_dir,
                      state=state)
        m.add_command(label="Check protection now", command=lambda: self.security.refresh_now(),
                      state=win)
        m.add_command(label="Open Windows Security", command=scanner.open_windows_security,
                      state=win)
        m.add_separator()
        m.add_command(label="Top apps by CPU", command=lambda: self._toggle_popup("cpu"))
        m.add_command(label="Top apps by memory", command=lambda: self._toggle_popup("mem"))
        m.add_separator()
        self.compact_var = tk.BooleanVar(value=bool(self.cfg.get("compact")))
        m.add_checkbutton(label="Compact mode", variable=self.compact_var,
                          command=lambda: self.toggle_compact(self.compact_var.get()))
        self.mascot_var = tk.BooleanVar(value=bool(self.cfg.get("mascot", True)))
        m.add_checkbutton(label="Show ostrich", variable=self.mascot_var,
                          command=self._toggle_mascot)
        sz = tk.Menu(m, tearoff=0)
        self.mascot_size_var = tk.DoubleVar(value=float(self.cfg.get("mascot_size", 1.0)))
        for label, v in (("Small", 0.75), ("Medium", 1.0), ("Large", 1.35)):
            sz.add_radiobutton(label=label, value=v, variable=self.mascot_size_var,
                               command=self._set_mascot_size)
        m.add_cascade(label="Ostrich size", menu=sz)
        self.mascot_top_var = tk.BooleanVar(value=bool(self.cfg.get("mascot_topmost", True)))
        m.add_checkbutton(label="Ostrich always on top", variable=self.mascot_top_var,
                          command=self._toggle_mascot_topmost)
        m.add_command(label="Show/hide widget", command=self.toggle_widget)
        self.alerts_var = tk.BooleanVar(value=bool(self.cfg["alerts"]))
        m.add_checkbutton(label="Alerts", variable=self.alerts_var, command=self._toggle_alerts)
        self.topmost_var = tk.BooleanVar(value=bool(self.cfg["topmost"]))
        m.add_checkbutton(label="Always on top", variable=self.topmost_var,
                          command=self._toggle_topmost)
        op = tk.Menu(m, tearoff=0)
        self.alpha_var = tk.DoubleVar(value=float(self.cfg["alpha"]))
        for a in (1.0, 0.92, 0.8, 0.65):
            op.add_radiobutton(label=f"{int(a * 100)}%", value=a, variable=self.alpha_var,
                               command=self._set_alpha)
        m.add_cascade(label="Opacity", menu=op)
        self.startup_var = tk.BooleanVar(value=startup.is_enabled())
        m.add_checkbutton(label="Start with Windows", variable=self.startup_var,
                          command=self._toggle_startup,
                          state="normal" if startup.supported() else "disabled")
        m.add_separator()
        m.add_command(label="About temperatures\u2026", command=self.temperature_help)
        m.add_command(label=f"About Custodia {__version__}", command=self._about)
        m.add_command(label="Exit", command=self.quit)
        self.menu = m

    def _show_menu(self, e):
        try:
            self.menu.tk_popup(e.x_root, e.y_root)
        finally:
            self.menu.grab_release()

    # ---------- compact mode ----------
    def _build_compact(self, parent):
        s = self.s
        f = self.compact = tk.Frame(parent, bg=PANEL)
        brand = tk.Label(f, text="\u25C6", bg=PANEL, fg=TEXT, font=(FONT, 9, "bold"))
        brand.pack(side="left", padx=(0, int(8 * s)))
        self.c_values = {}
        drag = [f, brand]
        for key in ("CPU", "RAM", "GPU", "NET"):
            name = tk.Label(f, text=key, bg=PANEL, fg=ACCENTS[key], font=(FONT, 8, "bold"))
            name.pack(side="left")
            # Fixed-width slot sized for the widest text this value can show, so the
            # bar never changes width as the numbers change.
            vfont = tkfont.Font(font=(FONT, 9, "bold"))
            slot = tk.Frame(f, bg=PANEL, height=vfont.metrics("linespace") + 2,
                            width=vfont.measure(COMPACT_WIDEST[key]) + 2)
            slot.pack_propagate(False)
            slot.pack(side="left", padx=(int(3 * s), int(9 * s)))
            val = tk.Label(slot, text="--", bg=PANEL, fg=TEXT, font=vfont, anchor="w", padx=0)
            val.pack(fill="both", expand=True)
            self.c_values[key] = val
            for w in (name, val, slot):
                w.bind("<ButtonPress-1>", self._drag_start)
                w.bind("<B1-Motion>", self._drag_move)
                w.bind("<ButtonRelease-1>", lambda e, n=key: self._drag_end(e, n))
                if key in ("CPU", "RAM"):
                    w.config(cursor="hand2")
        close = tk.Label(f, text="\u2715", bg=PANEL, fg=DIM, font=(FONT, 9), cursor="hand2")
        close.pack(side="right", padx=(int(6 * s), 0))
        close.bind("<Button-1>", lambda e: self.close_clicked())
        more = tk.Label(f, text="\u22EF", bg=PANEL, fg=DIM, font=(FONT, 11), cursor="hand2")
        more.pack(side="right")
        more.bind("<Button-1>", self._show_menu)
        self.c_shield = tk.Label(f, text="\u25CF", bg=PANEL, fg=DIM, font=(FONT, 9),
                                 cursor="hand2")
        self.c_shield.pack(side="right", padx=(0, int(6 * s)))
        self.c_shield.bind("<Button-1>", lambda e: scanner.open_windows_security())
        for w in (close, more):
            w.bind("<Enter>", lambda e, x=w: x.config(fg=TEXT))
            w.bind("<Leave>", lambda e, x=w: x.config(fg=DIM))
        for w in drag:
            w.bind("<ButtonPress-1>", self._drag_start)
            w.bind("<B1-Motion>", self._drag_move)
            w.bind("<ButtonRelease-1>", self._drag_end)
        for w in f.winfo_children() + [f]:
            w.bind("<Button-3>", self._show_menu)

    def _apply_layout(self):
        if self.cfg.get("compact"):
            self.full.pack_forget()
            self.compact.pack(fill="x")
        else:
            self.compact.pack_forget()
            self.full.pack(fill="both", expand=True)

    def toggle_compact(self, on=None):
        self.cfg["compact"] = (not self.cfg.get("compact")) if on is None else bool(on)
        self.compact_var.set(self.cfg["compact"])
        config.save(self.cfg)
        if self.popup:
            self.popup.close()
        # keep the widget's right edge where it was, so it doesn't jump away from the corner
        right = self.root.winfo_x() + self.root.winfo_width()
        self._apply_layout()
        self._update_compact()
        self.root.update_idletasks()
        self.root.geometry(f"+{max(0, right - self.root.winfo_reqwidth())}+{self.root.winfo_y()}")
        self._show_widget()

    def _update_compact(self):
        st = self._stats
        for key in ("CPU", "RAM", "GPU"):
            v = st.get(key.lower())
            if v is None:
                self.c_values[key].config(text="n/a", fg=DIM)
            else:
                temp = st.get(key.lower() + "_temp")
                text = f"{v:.0f}%" + (f" {temp:.0f}\u00B0" if temp is not None else "")
                self.c_values[key].config(text=text, fg=_level_color(v))
        self.c_values["NET"].config(text=f"\u2193{_fmt_rate(st.get('down', 0))}", fg=TEXT)
        self.c_shield.config(fg=self.shield.cget("fg"))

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
        if self.dl_watcher is not None or not self.dl_scanner.available:
            return
        folder = self._downloads_dir()
        if not os.path.isdir(folder):
            return
        self.dl_watcher = DownloadsWatcher(folder, lambda p: self.ui(lambda: self._queue_download(p)))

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
        if ev.threats or (not ev.ok and gone):
            text = (f"Threat in download {name}" if ev.threats else
                    f"Download {name} was removed, probably quarantined by Defender")
            self.status.config(text=text, fg=BAD)
            self.shield.config(fg=BAD)
            if self.mascot is not None:
                self.mascot.alarm("Dangerous download!", 10)
            notify.toast("Dangerous download blocked", f"{name}\nMicrosoft Defender has handled it. "
                         "Open Windows Security \u2192 Protection history for details.")
            self.cfg["last_scan"] = {"time": dt.datetime.now().isoformat(timespec="seconds"),
                                     "result": text, "ok": False, "threats": max(ev.threats, 1)}
            config.save(self.cfg)
            scanner.open_windows_security()
        elif ev.ok:
            self.status.config(text=f"\u2713 Download checked: {name} is clean", fg=GOOD)
            if self.mascot is not None:
                self.mascot.say(f"\u2713 {self._short(name)} is clean", 4)
        else:
            self.status.config(text=f"Couldn't check {name} (code {ev.code})", fg=WARN)
        self._next_download()

    # ---------- ostrich ----------
    def _start_mascot(self, x=None, direction=None):
        if self.mascot is None:
            self.mascot = Mascot(self, float(self.cfg.get("mascot_size", 1.0)),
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

    def _toggle_mascot_topmost(self):
        self.cfg["mascot_topmost"] = bool(self.mascot_top_var.get())
        config.save(self.cfg)
        self._restart_mascot()

    def _restart_mascot(self):
        """Recreate the ostrich where it stands (window settings apply most reliably at creation)."""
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
            self.root.attributes("-topmost", bool(self.cfg["topmost"]))

    def mascot_stats(self) -> str:
        st = self._stats
        if self.scanner.busy:
            elapsed = int(time.time() - (self.scanner.started_at or time.time()))
            return (f"{scanner.LABELS[self.scanner.current]} running\u2026 "
                    f"{elapsed // 60:02d}:{elapsed % 60:02d}")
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

    def _toggle_topmost(self):
        self.cfg["topmost"] = bool(self.topmost_var.get())
        self.root.attributes("-topmost", self.cfg["topmost"])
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
                     f"Custodia {__version__}\n\n"
                     f"GPU source: {self.gpu.source}\n"
                     f"Scanner: {self.scanner.exe or 'Microsoft Defender not found'}\n"
                     f"Settings: {config.config_dir()}")

    def _dialog(self, fn, *args, **kw):
        # Dialogs can hide behind a topmost borderless window; drop topmost while open.
        self.root.attributes("-topmost", False)
        try:
            return fn(*args, parent=self.root, **kw)
        finally:
            self.root.attributes("-topmost", bool(self.cfg["topmost"]))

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

    def _show_banner(self, text):
        self.banner.config(text=text)
        if not self.banner.winfo_ismapped():
            self.banner.pack(fill="x", pady=(0, int(6 * self.s)), after=self._banner_anchor)
        if getattr(self, "_banner_job", None):
            self.root.after_cancel(self._banner_job)
        self._banner_job = self.root.after(120_000, self._hide_banner)

    def _hide_banner(self):
        self._banner_job = None
        self.banner.pack_forget()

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
            text = "Checking protection…" if sys.platform == "win32" else \
                "Protection status needs Windows"
            lbl["av"].config(text=text, fg=DIM)
            lbl["fw"].config(text="")
            lbl["defs"].config(text="")
            return

        def mark(ok, label):
            if ok is None:
                return f"? {label}", DIM
            return (f"✓ {label}", GOOD) if ok else (f"✗ {label}", BAD)

        other = st.third_party_active
        t, c = mark(st.av_ok, other if other else "Real-time")
        lbl["av"].config(text=t[:28], fg=c)
        t, c = mark(st.firewall_ok, "Firewall")
        lbl["fw"].config(text=t, fg=c)
        if other or st.sig_age_days is None:
            lbl["defs"].config(text="")
        else:
            age = "today" if st.sig_age_days == 0 else f"{st.sig_age_days}d old"
            t, c = mark(st.defs_ok, f"Defs {age}")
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
                   "Microsoft Defender (MpCmdRun.exe) was not found.\n\n"
                   "If you use another antivirus, Defender's scanner is switched off "
                   "and you should scan with that product instead.")
            self._dialog(messagebox.showwarning, "Custodia", msg)
        else:
            self._start_scan(scanner.QUICK)

    def _full_scan(self):
        if self._dialog(messagebox.askyesno, "Full scan",
                        "A full scan checks every file and can take an hour or more.\n"
                        "You can keep using your PC meanwhile. Start it now?"):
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
            self.status.config(text=f"{label} running… {elapsed // 60:02d}:{elapsed % 60:02d}",
                               fg=TEXT)
        self.root.after(250, self._poll)

    def _scan_finished(self, ev):
        self.scan_btn.config(text="Quick scan")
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
                         f"{ev.text}\n\nMicrosoft Defender has handled the detected items "
                         "according to your settings. Open Windows Security → "
                         "Protection history to review them.")
            scanner.open_windows_security()

    def _refresh_security_idle(self, override=None, ok=None):
        st = self.sec_status
        problems = bool(st and st.problems)
        if not self.scanner.available:
            other = st.third_party_active if st else None
            self.shield.config(fg=BAD if problems else GOOD if other else WARN)
            self.status.config(text=f"Scans run in {other}" if other else
                               "Microsoft Defender not found - scanning unavailable", fg=DIM)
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
            try:
                u = psutil.disk_usage(part.mountpoint)
            except (OSError, PermissionError):
                continue
            label = part.mountpoint.rstrip("\\") if sys.platform == "win32" else part.mountpoint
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
                        "Windows slows down and updates fail when it fills up.",
                        cooldown=6 * 3600)

    def quit(self):
        try:
            self.cfg["x"], self.cfg["y"] = self.root.winfo_x(), self.root.winfo_y()
            config.save(self.cfg)
        except tk.TclError:
            pass
        if self.popup:
            self.popup.close()
        self._stop_mascot()
        self._stop_download_watch()
        if self.tray is not None:
            self.tray.stop()
        self.gpu.close()
        self.root.destroy()

    def run(self):
        self.root.mainloop()


def main():
    CustodiaWidget().run()
    # Settings are saved and helpers stopped in quit(); end the process outright so a
    # stuck background thread (e.g. the tray library's) can never keep it alive.
    sys.stdout.flush()
    os._exit(0)


if __name__ == "__main__":
    main()
