"""The desktop widget: a small, borderless, draggable always-on-top window."""
import datetime as dt
import sys
import time
import tkinter as tk
from collections import deque
from tkinter import filedialog, messagebox

import psutil

from custodia import __version__, config, scanner, startup
from custodia.gpu import GpuMonitor

BG = "#15171c"
PANEL = "#1d2027"
TEXT = "#e6e8eb"
DIM = "#8b93a1"
GOOD = "#3ecf8e"
WARN = "#f5a524"
BAD = "#f25f5c"
ACCENTS = {"CPU": "#4ea1ff", "RAM": "#b48cff", "GPU": "#3ecf8e"}
HISTORY = 60
WIDTH = 248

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


class MetricRow:
    def __init__(self, parent, name: str, s: float):
        self.name = name
        self.s = s
        self.history = deque([0.0] * HISTORY, maxlen=HISTORY)
        self.frame = tk.Frame(parent, bg=PANEL)
        top = tk.Frame(self.frame, bg=PANEL)
        top.pack(fill="x")
        self.title = tk.Label(top, text=name, bg=PANEL, fg=ACCENTS[name],
                              font=(FONT, 9, "bold"))
        self.title.pack(side="left")
        self.value = tk.Label(top, text="--", bg=PANEL, fg=TEXT, font=(FONT, 11, "bold"))
        self.value.pack(side="right")
        self.detail = tk.Label(self.frame, text="", bg=PANEL, fg=DIM, font=(FONT, 8),
                               anchor="w")
        self.detail.pack(fill="x")
        self.h = int(26 * s)
        self.canvas = tk.Canvas(self.frame, width=int((WIDTH - 22) * s), height=self.h, bg=PANEL, highlightthickness=0, bd=0)
        self.canvas.pack(fill="x", pady=(int(2 * s), 0))
        self.drag_targets = [self.frame, top, self.title, self.value, self.detail, self.canvas]

    def update(self, pct, detail: str):
        if pct is None:
            self.value.config(text="n/a", fg=DIM)
            self.detail.config(text=detail)
            self.history.append(0.0)
        else:
            pct = max(0.0, min(100.0, float(pct)))
            self.value.config(text=f"{pct:.0f}%", fg=_level_color(pct))
            self.detail.config(text=detail)
            self.history.append(pct)
        self._draw()

    def _draw(self):
        c = self.canvas
        c.delete("all")
        w = max(c.winfo_width(), 10)
        h = self.h
        for frac in (0.5,):
            y = h - frac * (h - 2)
            c.create_line(0, y, w, y, fill="#2a2e37")
        step = w / (HISTORY - 1)
        pts = [(i * step, h - 1 - v / 100.0 * (h - 2)) for i, v in enumerate(self.history)]
        color = ACCENTS[self.name]
        poly = [0, h] + [coord for p in pts for coord in p] + [w, h]
        c.create_polygon(poly, fill=self._dim(color), outline="")
        c.create_line([coord for p in pts for coord in p], fill=color, width=max(1, int(self.s)))

    @staticmethod
    def _dim(hex_color: str) -> str:
        # Blend the accent 25% over the panel colour (Tk has no alpha fills).
        r, g, b = (int(hex_color[i:i + 2], 16) for i in (1, 3, 5))
        pr, pg, pb = (int(PANEL[i:i + 2], 16) for i in (1, 3, 5))
        mix = lambda a, p: int(p + (a - p) * 0.25)  # noqa: E731
        return f"#{mix(r, pr):02x}{mix(g, pg):02x}{mix(b, pb):02x}"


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

        self.gpu = GpuMonitor()
        self.scanner = scanner.DefenderScanner()
        psutil.cpu_percent(None)  # prime the counter
        self.cores = psutil.cpu_count(logical=False) or "?"
        self.threads = psutil.cpu_count(logical=True) or "?"
        self._last_proc_count = 0
        self._proc_tick = 0

        pad = int(10 * s)
        outer = tk.Frame(self.root, bg=BG, padx=1, pady=1, highlightthickness=1,
                         highlightbackground="#2a2e37")
        outer.pack(fill="both", expand=True)
        body = tk.Frame(outer, bg=PANEL, padx=pad, pady=int(8 * s), width=int(WIDTH * s))
        body.pack(fill="both", expand=True)
        self.body = body
        tk.Frame(body, bg=PANEL, width=int((WIDTH - 22) * s), height=0).pack()  # min width

        # Header
        header = tk.Frame(body, bg=PANEL)
        header.pack(fill="x", pady=(0, int(6 * s)))
        self.brand = tk.Label(header, text="◆ CUSTODIA", bg=PANEL, fg=TEXT,
                              font=(FONT, 9, "bold"))
        self.brand.pack(side="left")
        close = tk.Label(header, text="✕", bg=PANEL, fg=DIM, font=(FONT, 9), cursor="hand2")
        close.pack(side="right", padx=(int(6 * s), 0))
        close.bind("<Button-1>", lambda e: self.quit())
        more = tk.Label(header, text="⋯", bg=PANEL, fg=DIM, font=(FONT, 11), cursor="hand2")
        more.pack(side="right")
        more.bind("<Button-1>", self._show_menu)
        for lbl in (close, more):
            lbl.bind("<Enter>", lambda e, w=lbl: w.config(fg=TEXT))
            lbl.bind("<Leave>", lambda e, w=lbl: w.config(fg=DIM))

        self.rows = {}
        for name in ("CPU", "RAM", "GPU"):
            row = MetricRow(body, name, s)
            row.frame.pack(fill="x", pady=(0, int(6 * s)))
            self.rows[name] = row

        # Security section
        tk.Frame(body, bg="#2a2e37", height=1).pack(fill="x", pady=(int(2 * s), int(6 * s)))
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
        self.status = tk.Label(body, text="", bg=PANEL, fg=DIM, font=(FONT, 8), anchor="w",
                               justify="left", wraplength=int((WIDTH - 20) * s))
        self.status.pack(fill="x", pady=(int(4 * s), 0))

        self._build_menu()

        drag = [body, header, self.brand, sec, self.sec_title, self.shield, self.status]
        for row in self.rows.values():
            drag += row.drag_targets
        for w in drag:
            w.bind("<ButtonPress-1>", self._drag_start)
            w.bind("<B1-Motion>", self._drag_move)
            w.bind("<ButtonRelease-1>", self._drag_end)
        for w in drag + [self.scan_btn, more]:
            w.bind("<Button-3>", self._show_menu)

        self._place()
        self._refresh_security_idle()
        self._tick()
        self._poll_scanner()
        self.root.protocol("WM_DELETE_WINDOW", self.quit)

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
        self._dx = e.x_root - self.root.winfo_x()
        self._dy = e.y_root - self.root.winfo_y()

    def _drag_move(self, e):
        self.root.geometry(f"+{e.x_root - self._dx}+{e.y_root - self._dy}")

    def _drag_end(self, _e):
        self.cfg["x"], self.cfg["y"] = self.root.winfo_x(), self.root.winfo_y()
        config.save(self.cfg)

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
        m.add_command(label="Open Windows Security",
                      command=scanner.open_windows_security,
                      state="normal" if sys.platform == "win32" else "disabled")
        m.add_separator()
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
        m.add_command(label=f"About Custodia {__version__}", command=self._about)
        m.add_command(label="Exit", command=self.quit)
        self.menu = m

    def _show_menu(self, e):
        try:
            self.menu.tk_popup(e.x_root, e.y_root)
        finally:
            self.menu.grab_release()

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
                     f"Scanner: {self.scanner.exe or 'Microsoft Defender not found'}")

    def _dialog(self, fn, *args, **kw):
        # Dialogs can hide behind a topmost borderless window; drop topmost while open.
        self.root.attributes("-topmost", False)
        try:
            return fn(*args, parent=self.root, **kw)
        finally:
            self.root.attributes("-topmost", bool(self.cfg["topmost"]))

    # ---------- scanning ----------
    def _scan_button(self, _e):
        if self.scanner.busy:
            if self._dialog(messagebox.askyesno, "Custodia", "Cancel the running scan?"):
                self.scanner.cancel()
        elif not self.scanner.available:
            self._dialog(messagebox.showwarning, "Custodia",
                         "Microsoft Defender (MpCmdRun.exe) was not found.\n\n"
                         "If you use another antivirus, Defender's scanner is switched off "
                         "and you should scan with that product instead.")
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

    def _poll_scanner(self):
        try:
            while True:
                ev = self.scanner.events.get_nowait()
                if ev.kind == "line":
                    self._scan_detail = ev.text
                else:
                    self._scan_finished(ev)
        except Exception:
            pass
        if self.scanner.busy:
            elapsed = int(time.time() - (self.scanner.started_at or time.time()))
            label = scanner.LABELS[self.scanner.current]
            self.status.config(text=f"{label} running… {elapsed // 60:02d}:{elapsed % 60:02d}",
                               fg=TEXT)
        self.root.after(500, self._poll_scanner)

    def _scan_finished(self, ev):
        self.scan_btn.config(text="Quick scan")
        if ev.scan != scanner.UPDATE:
            self.cfg["last_scan"] = {"time": dt.datetime.now().isoformat(timespec="seconds"),
                                     "result": ev.text, "ok": ev.ok, "threats": ev.threats}
            config.save(self.cfg)
        self._refresh_security_idle(override=ev.text, ok=ev.ok)
        if ev.threats:
            self._dialog(messagebox.showwarning, "Custodia - threats found",
                         f"{ev.text}\n\nMicrosoft Defender has handled the detected items "
                         "according to your settings. Open Windows Security → "
                         "Protection history to review them.")
            scanner.open_windows_security()

    def _refresh_security_idle(self, override=None, ok=None):
        if not self.scanner.available:
            self.shield.config(fg=WARN)
            self.status.config(text="Microsoft Defender not found - scanning unavailable",
                               fg=DIM)
            return
        last = self.cfg.get("last_scan")
        if override is not None:
            self.shield.config(fg=GOOD if ok else BAD)
            self.status.config(text=override, fg=TEXT if ok else BAD)
        elif last:
            good = last.get("ok", True)
            self.shield.config(fg=GOOD if good else BAD)
            self.status.config(text=f"{last.get('result', '')} · {_ago(last.get('time'))}",
                               fg=DIM if good else BAD)
        else:
            self.shield.config(fg=GOOD)
            self.status.config(text="Defender ready · no scan run yet", fg=DIM)

    # ---------- stats loop ----------
    def _tick(self):
        cpu = psutil.cpu_percent(None)
        self._proc_tick -= 1
        if self._proc_tick <= 0:
            self._last_proc_count = len(psutil.pids())
            self._proc_tick = 5
        self.rows["CPU"].update(cpu, f"{self.cores}C / {self.threads}T \u00B7 "
                                     f"{self._last_proc_count} processes")

        vm = psutil.virtual_memory()
        used = vm.total - vm.available
        self.rows["RAM"].update(vm.percent, f"{_fmt_gb(used)} / {_fmt_gb(vm.total)} GB in use")

        g = self.gpu.read()
        name = self.gpu.name if len(self.gpu.name) <= 26 else self.gpu.name[:25] + "…"
        if g is None:
            detail = name if self.gpu.available else "No supported GPU counters"
            if self.gpu.available:
                detail += " · starting…"
            self.rows["GPU"].update(None, detail)
        else:
            mem = ""
            if g.mem_used is not None and g.mem_total:
                mem = f" · {_fmt_gb(g.mem_used)}/{_fmt_gb(g.mem_total)} GB"
            elif g.mem_used is not None:
                mem = f" · {_fmt_gb(g.mem_used)} GB VRAM"
            self.rows["GPU"].update(g.util, name + mem)

        self._idle_tick = getattr(self, "_idle_tick", 0) + 1
        if not self.scanner.busy and self.cfg.get("last_scan") and self._idle_tick % 60 == 0:
            self._refresh_security_idle()  # keeps "x min ago" fresh
        self.root.after(int(self.cfg.get("interval_ms", 1000)), self._tick)

    def quit(self):
        try:
            self.cfg["x"], self.cfg["y"] = self.root.winfo_x(), self.root.winfo_y()
            config.save(self.cfg)
        except tk.TclError:
            pass
        self.gpu.close()
        self.root.destroy()

    def run(self):
        self.root.mainloop()


def main():
    CustodiaWidget().run()


if __name__ == "__main__":
    main()
