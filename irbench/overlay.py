"""Always-on-top overlay shown during a run: what to do next, test progress, and live PC stats."""
import ctypes
import time

import customtkinter as ctk
from PIL import Image

from .hotkey import LABEL as STOP_KEY
from .livestats import Stats

BG = "#0c0e13"
CARD = "#181c25"
LINE = "#2a303d"
TEXT = "#eef0f5"
MUTED = "#8a93a8"
DIM = "#5d6578"
ACCENT = "#ff5a1f"
WARN = "#ffb02e"
HOT = "#ff4d4d"


def _f(size, weight="normal"):
    return ctk.CTkFont(family="Segoe UI", size=size, weight=weight)


class Overlay(ctk.CTkToplevel):
    W, H = 400, 285

    def __init__(self, master, logo_path, warmup=30, seconds=45, passes=3):
        super().__init__(master, fg_color=BG)
        self.overrideredirect(True)
        self.attributes("-topmost", True)
        self.attributes("-alpha", 0.8)
        x = (self.winfo_screenwidth() - self.W) // 2
        self.geometry(f"{self.W}x{self.H}+{x}+40")
        self.durations = {"warmup": warmup, **{f"pass{i}": seconds for i in range(1, passes + 1)}}
        self.passes = passes
        self.stage, self.stage_t = None, 0
        self.fps_live = False
        self.fps_samples = []
        self.stats = Stats()
        self.build(logo_path)
        self.after(100, self._no_focus)
        self.after(500, self.tick)
        self.after(600, self.fast_tick)

    def _no_focus(self):
        """Never take keyboard focus from iRacing, and stay out of the taskbar and Alt+Tab."""
        u = ctypes.windll.user32
        self.hwnd = u.GetParent(self.winfo_id()) or self.winfo_id()
        ex = u.GetWindowLongW(self.hwnd, -20)
        u.SetWindowLongW(self.hwnd, -20, ex | 0x08000000 | 0x00000080 | 0x00000008)  # NOACTIVATE|TOOLWINDOW|TOPMOST
        self._top()

    def _top(self):
        if getattr(self, "hwnd", None):
            # HWND_TOPMOST, SWP_NOSIZE | SWP_NOMOVE | SWP_NOACTIVATE
            ctypes.windll.user32.SetWindowPos(self.hwnd, -1, 0, 0, 0, 0, 0x0001 | 0x0002 | 0x0010)

    # ---------- layout ----------
    def build(self, logo_path):
        box = ctk.CTkFrame(self, fg_color=BG, border_color=LINE, border_width=1, corner_radius=0)
        box.pack(fill="both", expand=True)
        head = ctk.CTkFrame(box, fg_color="transparent")
        head.pack(fill="x", padx=14, pady=(10, 4))
        img = ctk.CTkImage(Image.open(logo_path), size=(30, 23))
        ctk.CTkLabel(head, text="", image=img).pack(side="left")
        ctk.CTkLabel(head, text="  iRacing Benchmark", font=_f(13, "bold"), text_color=TEXT).pack(side="left")
        ctk.CTkButton(head, text="✕", width=24, height=24, fg_color="transparent", hover_color=CARD,
                      text_color=MUTED, font=_f(12), command=self.withdraw).pack(side="right")
        self.stop_btn = ctk.CTkButton(head, text="Stop test", width=74, height=24, fg_color=CARD, hover_color=HOT,
                                      text_color=TEXT, font=_f(11, "bold"), command=self._stop)
        self.stop_btn.pack(side="right", padx=(0, 6))
        for w in (box, head):                       # drag the overlay anywhere
            w.bind("<ButtonPress-1>", self._grab)
            w.bind("<B1-Motion>", self._drag)

        self.step = ctk.CTkLabel(box, text="Getting ready...", font=_f(15, "bold"), text_color=TEXT,
                                 wraplength=self.W - 30, justify="left", anchor="w")
        self.step.pack(fill="x", padx=14, pady=(4, 2))
        self.sub = ctk.CTkLabel(box, text="", font=_f(11), text_color=MUTED, anchor="w", justify="left",
                                wraplength=self.W - 30)
        self.sub.pack(fill="x", padx=14)
        self.bar = ctk.CTkProgressBar(box, height=8, progress_color=ACCENT, fg_color=CARD)
        self.bar.set(0)
        self.bar.pack(fill="x", padx=14, pady=(6, 10))

        grid = ctk.CTkFrame(box, fg_color=CARD, corner_radius=10)
        grid.pack(fill="x", padx=14, pady=(0, 12))
        self.vals = {}
        cells = [("fps", "FPS"), ("avg", "PASS AVG"), ("cpu", "CPU"), ("gpu", "GPU"),
                 ("ram", "RAM"), ("vram", "VRAM"), ("ctemp", "CPU TEMP"), ("gtemp", "GPU TEMP")]
        for i, (k, label) in enumerate(cells):
            r, c = divmod(i, 4)
            cell = ctk.CTkFrame(grid, fg_color="transparent")
            cell.grid(row=r, column=c, sticky="nsew", padx=6, pady=6)
            grid.grid_columnconfigure(c, weight=1)
            v = ctk.CTkLabel(cell, text="–", font=_f(20 if k in ("fps", "avg") else 17, "bold"), text_color=TEXT)
            v.pack()
            ctk.CTkLabel(cell, text=label, font=_f(9, "bold"), text_color=DIM).pack()
            self.vals[k] = v

    def _grab(self, e):
        self._dx, self._dy = e.x_root - self.winfo_x(), e.y_root - self.winfo_y()

    def _drag(self, e):
        self.geometry(f"+{e.x_root - self._dx}+{e.y_root - self._dy}")

    def _stop(self):
        stop = getattr(self.master, "stop", None)
        if stop:
            stop()

    # ---------- updates from the run ----------
    def status(self, s):
        """Feed every status message from the run here."""
        msg = s.get("msg", "")
        step = s.get("step")
        if step:
            self.stage, self.stage_t = step, time.monotonic()
            self.fps_samples = []
            self.fps_live = True
        if s.get("stopping"):
            self.stopping, self.fps_live, self.stage = True, False, None
            self.stop_btn.configure(state="disabled", text="Stopping")
            self.show("Stopping the test...", "Closing iRacing and putting your own settings back.", None)
            return
        if getattr(self, "stopping", False) and not msg.startswith(("Stopped", "Problem", "Your own")):
            return
        if msg.startswith(("Launching", "Starting the iRacing app")):
            starting = msg.startswith("Starting")
            self.show("Starting the iRacing app for you..." if starting else
                      "Launching the benchmark replay in iRacing for you...",
                      ("Put your headset on. " if s.get("vr") else "") + f"Hands off: the test takes over once it "
                      f"loads. {STOP_KEY} stops it.", 0.06 if starting else 0.08)
        elif "Open iRacing" in msg:
            title = s.get("scene") or "the benchmark replay"
            self.show(f"Open iRacing ▸ Replays ▸ click Launch on\n'{title}'",
                      ("Put your headset on. " if s.get("vr") else "iRacing's display mode (top right of the iRacing app) "
                       "must be Monitor, not VR. ") + f"The test takes over once it loads. {STOP_KEY} stops it.", 0.08)
        elif s.get("loading"):
            self.show("Replay is loading in iRacing...", "Hands off: the test takes over once it has loaded.", 0.12)
        elif "replay loaded" in msg:
            self.show("Replay loaded. Hands off: the test is driving.", f"Don't touch iRacing until it's finished. {STOP_KEY} stops the test.", 0.2)
            self.fps_live = True
        elif "Warm-up" in msg:
            self.show("Warm-up lap", "Letting everything load in. Not measured.", None)
        elif msg.startswith("Measured pass"):
            n = msg.split()[2]
            self.show(f"Measuring: pass {n} of {self.passes}", "", None)
        elif "Closing the iRacing sim" in msg:
            self.fps_live, self.stage = False, None
            self.show("Finished measuring. Closing iRacing...", "Putting your own settings back.", 0.95)
        elif msg.startswith("Done:"):
            self.stop_btn.pack_forget()
            self.show("Done! " + msg[6:], "Back in the benchmark window you can submit your result.", 1.0)
            self.after(15000, self.destroy)
        elif msg.startswith("Problem"):
            self.fps_live, self.stage = False, None
            self.stop_btn.pack_forget()
            self.bar.configure(progress_color=HOT)
            self.show("Test stopped: " + msg[len("Problem: "):],
                      "Your own iRacing settings are back. Fix that, then press Run benchmark to try again.", None)
        elif msg.startswith("Stopped"):
            self.fps_live, self.stage = False, None
            self.stop_btn.pack_forget()
            self.show("Test stopped.", "Your own iRacing settings are back.", None)
            self.after(8000, self.destroy)
        elif "close the iRacing sim" in msg:
            self.show("Please close the iRacing sim first", "The iRacing app can stay open.", 0.02)
        elif "Copying" in msg:
            self.show("Copying the benchmark replay into iRacing...", "Only the first time.", 0.03)
        elif msg.startswith("Downloading"):
            self.show("Downloading the benchmark replay...", "Only the first time for each scene.",
                      0.02 + 0.05 * (s.get("progress") or 0) if isinstance(s.get("progress"), float) else None)
        elif "settings applied" in msg:
            self.bar.set(0.06)

    def show(self, step, sub, progress):
        self.step.configure(text=step)
        self.sub.configure(text=sub)
        if progress is not None:
            self.bar.set(progress)
        if self.state() == "withdrawn":
            self.deiconify()
            self.after(50, self._top)

    # ---------- live stats ----------
    def tick(self):
        if not self.winfo_exists():
            return
        if self.stage in self.durations:
            order = list(self.durations)
            total = sum(self.durations.values())
            done = sum(self.durations[k] for k in order[:order.index(self.stage)])
            el = min(time.monotonic() - self.stage_t, self.durations[self.stage])
            self.bar.set(0.2 + 0.75 * (done + el) / total)
            left = int(self.durations[self.stage] - el)
            name = ("Warm-up" if self.stage == "warmup" else
                    f"Pass {self.stage[4:]} of {max(int(self.stage[4:]), self.passes)}")
            self.sub.configure(text=f"{name}: {left} s left")
        s = self.stats.read()
        fps = s["fps"] if self.fps_live else None
        if fps and self.stage and self.stage.startswith("pass"):
            self.fps_samples.append(fps)
        avg = sum(self.fps_samples) / len(self.fps_samples) if self.fps_samples else None
        self.set("avg", f"{avg:.1f}" if avg else "–")
        self.set("cpu", _pct(s["cpu"]))
        self.set("gpu", _pct(s.get("gpu_load")))
        self.set("ram", f"{s['ram_used']:.1f} GB")
        vu, vt = s.get("gpu_vram_used"), s.get("gpu_vram_total")
        self.set("vram", f"{vu:.1f} GB" if vu else "–", HOT if vu and vt and vu > 0.92 * vt else TEXT)
        self.set("ctemp", _deg(s["cpu_temp"]), _hot(s["cpu_temp"], 80, 90))
        self.set("gtemp", _deg(s.get("gpu_temp")), _hot(s.get("gpu_temp"), 80, 87))
        self._top()
        self.after(1000, self.tick)

    def fast_tick(self):
        """The fps figure updates 4 times a second; the other stats stay at once a second."""
        if not self.winfo_exists():
            return
        fps = self.stats.fps() if self.fps_live else None
        self.set("fps", f"{fps:.0f}" if fps else "–", ACCENT if fps else TEXT)
        self.after(250, self.fast_tick)

    def set(self, k, text, color=TEXT):
        if self.vals[k].cget("text") != text or self.vals[k].cget("text_color") != color:
            self.vals[k].configure(text=text, text_color=color)


def _pct(v):
    return f"{v:.0f}%" if v is not None else "–"


def _deg(v):
    return f"{v:.0f}°" if v is not None else "–"


def _hot(v, warn, hot):
    return TEXT if v is None else (HOT if v >= hot else WARN if v >= warn else TEXT)


class SweepOverlay(Overlay):
    """The run overlay for a settings sweep: which test of how many, time left, the test now and the next one,
    above the same per-test progress and live PC stats. It stays up from test to test until the sweep ends."""
    W, H = 420, 390

    def __init__(self, master, logo_path, stop):
        self._stop_sweep = stop
        self.deadline = None
        super().__init__(master, logo_path, warmup=15, seconds=40, passes=1)

    def build(self, logo_path):
        super().build(logo_path)
        self.stop_btn.configure(text="Stop sweep", width=84)
        panel = ctk.CTkFrame(self.step.master, fg_color=CARD, corner_radius=10)
        panel.pack(fill="x", padx=14, pady=(2, 6), before=self.step)
        self.head = ctk.CTkLabel(panel, text="Settings sweep", font=_f(12, "bold"), text_color=ACCENT, anchor="w")
        self.head.pack(fill="x", padx=10, pady=(6, 0))
        self.now = ctk.CTkLabel(panel, text="", font=_f(13, "bold"), text_color=TEXT, anchor="w", justify="left",
                                wraplength=self.W - 50)
        self.now.pack(fill="x", padx=10)
        self.next = ctk.CTkLabel(panel, text="", font=_f(11), text_color=MUTED, anchor="w", justify="left",
                                 wraplength=self.W - 50)
        self.next.pack(fill="x", padx=10, pady=(0, 6))

    def _stop(self):
        self._stop_sweep()

    def sweep_progress(self, number, total, seconds_left, now, nxt):
        """A new test started: test `number` of about `total`, about `seconds_left` to go for the sweep."""
        self.number, self.total = number, total
        self.deadline = time.monotonic() + seconds_left
        self.now.configure(text="Now: " + now)
        self.next.configure(text="Next: " + nxt)
        self._head()
        self.bar.configure(progress_color=ACCENT)
        self.show(f"Test {number}: starting iRacing...", "", 0.02)

    def _head(self):
        if self.deadline is None:
            return
        left = max(0, int(self.deadline - time.monotonic()))
        h, m = divmod((left + 59) // 60, 60)
        when = f"about {h} h {m:02d} min left" if h else f"about {m} min left"
        self.head.configure(text=f"Settings sweep · test {self.number} of about {self.total} · {when}")

    def tick(self):
        if self.winfo_exists():
            self._head()
        super().tick()

    def status(self, s):
        msg = s.get("msg", "")
        if s.get("asleep"):
            self.fps_live, self.stage = False, None
            self.bar.configure(progress_color=WARN)
            self.show("Is the headset asleep?", "The frame rate collapsed in that test. Answer the question in the "
                      "benchmark window: the sweep waits for you.", None)
            return
        if msg.startswith("Done:"):                 # one test of many: keep the overlay up
            self.fps_live, self.stage = False, None
            self.show("Test finished: " + msg[6:], "Next test starting...", 1.0)
            return
        if msg.startswith("Extra pass"):
            self.show("Measuring again (the result was close to the noise)", "", None)
            return
        if msg.startswith("That test failed"):
            self.bar.configure(progress_color=WARN)
            self.show("That test failed; it'll be tried once more later.", msg[len("That test failed: "):], None)
            return
        super().status(s)

    def finish(self, text, ok=True):
        """The sweep ended: say how, and close after a while."""
        self.fps_live, self.stage, self.deadline = False, None, None
        self.stop_btn.pack_forget()
        self.head.configure(text="Settings sweep")
        self.next.configure(text="")
        self.now.configure(text="")
        if not ok:
            self.bar.configure(progress_color=HOT)
        self.show(text, "Your own iRacing settings are back.", 1.0 if ok else None)
        self.after(20000, self.destroy)
