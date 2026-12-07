"""The benchmark window: pick a preset, change any option with switches and sliders, run, submit."""
import json
import os
import queue
import threading
import tkinter as tk
import webbrowser
from pathlib import Path
from tkinter import filedialog, messagebox

import customtkinter as ctk
from PIL import Image

from . import engine, estimate, inifile, options, presets, scenes, upload
from . import cputemp
from .hotkey import LABEL as STOP_KEY, StopKey
from .overlay import Overlay

PROFILES = engine.APPDATA / "profiles"
ASSETS = Path(__file__).resolve().parent / "assets"

BG = "#0c0e13"
SIDE = "#12151c"
CARD = "#181c25"
CARD2 = "#1f2430"
LINE = "#2a303d"
TEXT = "#eef0f5"
MUTED = "#8a93a8"
DIM = "#5d6578"
ACCENT = "#ff5a1f"
ACCENT_HOVER = "#ff7a45"
BLUE = "#2f6fdb"
GOOD = "#3ccf7a"
BAD = "#ff6b6b"


def font(size=13, weight="normal"):
    return ctk.CTkFont(family="Segoe UI", size=size, weight=weight)


def _px(n):
    """Size in real pixels for plain Tk widgets (CustomTkinter scales its own by the display scaling)."""
    return round(n * ctk.ScalingTracker.get_widget_scaling(tk._default_root) if tk._default_root else n)


def tkfont(size=13, weight="normal"):
    return ("Segoe UI", -_px(size), weight)


class Row(tk.Frame):
    """One option: name and note on the left, its control on the right, a reset button when changed.
    Frames and labels are plain Tk widgets: a CustomTkinter one is several windows each, and with ~100
    rows that made every page switch and preset change slow to draw."""

    def __init__(self, master, app, key, page):
        super().__init__(master, bg=CARD)
        self.app, self.key, self.page = app, key, page
        self.kind = options.info(key)[2]
        self.widget = None
        self.value = None
        self.ui = False

    def ensure_ui(self):
        """Build the row's labels the first time its page is shown (rows on pages nobody opens cost nothing)."""
        if self.ui:
            return
        self.ui = True
        app, key = self.app, self.key
        label, _group, kind, note = options.info(key)
        self.grid_columnconfigure(0, weight=1)
        left = tk.Frame(self, bg=CARD)
        left.grid(row=0, column=0, sticky="w", padx=(_px(4), _px(12)), pady=_px(6))
        top = tk.Frame(left, bg=CARD)
        top.pack(anchor="w")
        tk.Label(top, text=label, font=tkfont(13, "bold"), fg=TEXT, bg=CARD).pack(side="left")
        self.dot = tk.Label(top, text="", font=tkfont(11, "bold"), fg=ACCENT, bg=CARD)
        self.dot.pack(side="left", padx=(_px(8), 0))
        self.est = tk.Label(top, text="", font=tkfont(11, "bold"), fg=MUTED, bg=CARD)
        self.est.pack(side="left", padx=(_px(8), 0))
        sub = note or ("" if kind[0] in ("switch", "choice") else app.descr.get(key, ""))
        tk.Label(left, text=(f"{sub}   [{key}]" if sub else key), font=tkfont(11), fg=DIM, bg=CARD,
                 wraplength=_px(300), justify="left", anchor="w").pack(anchor="w", fill="x")
        self.box = tk.Frame(self, bg=CARD)
        self.box.grid(row=0, column=1, sticky="e", padx=_px(4))
        self.reset = tk.Label(self, text="", width=2, font=tkfont(15), fg=MUTED, bg=CARD, cursor="hand2")
        self.reset.bind("<Button-1>", lambda e: self.revert() if self.reset.cget("text") else None)
        self.reset.bind("<Enter>", lambda e: self.reset.configure(fg=TEXT))
        self.reset.bind("<Leave>", lambda e: self.reset.configure(fg=MUTED))
        self.reset.grid(row=0, column=2, padx=(_px(4), _px(6)))

    # build the control for a value (a value the kind can't show falls back to a number box)
    def build(self, v):
        for w in self.box.winfo_children():
            w.destroy()
        k = self.kind
        if k[0] == "switch" and v in ("0", "1"):
            self.var = tk.StringVar(value=v)
            self.widget = ctk.CTkSwitch(self.box, text="", variable=self.var, onvalue="1", offvalue="0", width=52,
                                        switch_width=46, switch_height=24, progress_color=ACCENT,
                                        button_color="#ffffff", button_hover_color="#f0f0f0", fg_color=LINE,
                                        command=lambda: self.changed(self.var.get()))
            self.widget.pack()
            self.shown = "switch"
        elif k[0] == "choice" and v in k[2]:
            labels, values = k[1], k[2]
            self.widget = ctk.CTkSegmentedButton(
                self.box, values=labels, font=font(12), height=30, selected_color=ACCENT,
                selected_hover_color=ACCENT_HOVER, unselected_color=CARD2, unselected_hover_color=LINE,
                fg_color=CARD2, text_color=TEXT, command=lambda lbl: self.changed(values[labels.index(lbl)]))
            self.widget.set(labels[values.index(v)])
            self.widget.pack()
            self.shown = "choice"
        elif k[0] == "slider" and _is_int(v) and k[1] <= int(v) <= k[2]:
            lo, hi, step = k[1], k[2], k[3]
            self.vlabel = tk.Label(self.box, text=v, width=4, font=tkfont(14, "bold"), fg=TEXT, bg=CARD, anchor="e")
            self.widget = ctk.CTkSlider(self.box, from_=lo, to=hi, number_of_steps=max(1, (hi - lo) // step), width=230,
                                        progress_color=ACCENT, button_color="#ffffff", button_hover_color=ACCENT_HOVER,
                                        fg_color=LINE, command=self.slid)
            self.widget.set(int(v))
            self.widget.pack(side="left", padx=(0, _px(8)))
            self.vlabel.pack(side="left")
            self.shown = "slider"
        else:
            self.entry = ctk.CTkEntry(self.box, width=90, justify="center", font=font(13), fg_color=CARD2,
                                      border_color=LINE, text_color=TEXT)
            self.entry.insert(0, v)
            self.entry.bind("<Return>", self.typed)
            self.entry.bind("<FocusOut>", self.typed)
            self.entry.pack()
            self.widget = self.entry
            self.shown = "number"

    def set(self, v):
        v = str(v)
        if v != self.value or self.widget is None:
            self.value = v
            self.stale = True                # the control is behind its value
            if self.page == getattr(self.app, "page", None):
                self.catch_up()              # else it's built or moved when its page is shown
        self.mark()

    def catch_up(self):
        if not self.ui:
            self.ensure_ui()
            self.mark()
        if getattr(self, "stale", True):
            self.stale = False
            if not self.show(self.value):
                self.build(self.value)

    def show(self, v):
        """Move the existing control to a new value (much faster than building it again). False if it can't."""
        k, shown = self.kind, getattr(self, "shown", None)
        if self.widget is None:
            return False
        if shown == "switch" and v in ("0", "1"):
            self.var.set(v)
        elif shown == "choice" and v in k[2]:
            self.widget.set(k[1][k[2].index(v)])
        elif shown == "slider" and _is_int(v) and k[1] <= int(v) <= k[2]:
            self.widget.set(int(v))
            self.vlabel.configure(text=v)
        elif shown == "number" and not (k[0] == "switch" and v in ("0", "1")) and not (
                k[0] == "choice" and v in k[2]) and not (k[0] == "slider" and _is_int(v) and k[1] <= int(v) <= k[2]):
            self.entry.delete(0, "end")
            self.entry.insert(0, v)
        else:
            return False
        return True

    def slid(self, x):
        v = str(int(round(x)))
        self.vlabel.configure(text=v)
        if v != self.value:
            self.changed(v, rebuild=False)

    def typed(self, _=None):
        v = self.entry.get().strip()
        if v and v != self.value:
            self.changed(v, rebuild=False)

    def changed(self, v, rebuild=False):
        self.value = str(v)
        if rebuild:
            self.build(self.value)
        self.mark()
        self.app.changed()

    def revert(self):
        base = self.app.base["settings"].get(self.key)
        if base is not None:
            self.set(base)
            self.app.changed()

    def est_text(self, text, color=MUTED):
        if self.ui and (text, color) != getattr(self, "_est", None):
            self._est = (text, color)
            self.est.configure(text=text, fg=color)

    def show_estimate(self, est, settings):
        """fps this setting's change adds or costs, against the value it had in the last run."""
        if est is None or not estimate.known(self.key) or self.key not in est.base \
                or est.base[self.key] == self.value:
            self.est_text("")
            return
        d = est.delta(settings, self.key)
        rough = "" if self.key in estimate.MEASURED else " (rough)"
        if abs(d) < 0.1:
            self.est_text(f"≈ no fps change{rough}")
        else:
            self.est_text(f"≈ {d:+.1f} fps{rough}".replace("-", "−"), GOOD if d > 0 else BAD)

    def mark(self):
        base = self.app.base["settings"].get(self.key)
        diff = base is not None and str(base) != self.value
        state = (f"changed (preset {base})" if diff else "", diff)
        if self.ui and state != getattr(self, "_marked", None):   # configure only on a change: it redraws, and is slow
            self._marked = state
            self.dot.configure(text=state[0])
            self.reset.configure(text="↺" if diff else "")


def _is_int(v):
    try:
        int(v)
        return True
    except ValueError:
        return False


class App(ctk.CTk):
    def __init__(self):
        ctk.set_appearance_mode("dark")
        super().__init__(fg_color=BG)
        self.title(f"iRacing Benchmark {engine.__version__}")
        self.geometry("1360x860")
        self.minsize(1180, 700)
        try:
            self.iconbitmap(str(ASSETS / "app.ico"))
        except tk.TclError:
            pass
        self.q = queue.Queue()
        self.run_obj = None
        self.result = None
        try:
            from .inifile import Ini, default_path
            self.descr = {k: c for k, (v, c) in Ini(default_path()).options().items()}
        except OSError:
            self.descr = {}
        self.rows = {}
        self.est = None
        self.overlay = None
        self.base = presets.load("medium")
        self.scenes = scenes.load(refresh=False)
        self.scene = self.scenes[0]
        self.build()
        self.load_preset("medium")
        last = history()
        if last:
            self.show_run(last[0], startup=True)
        self.load_estimator()
        msg = engine.restore_pending()
        if msg:
            self.log(msg)
        self.after(200, self.poll)
        self.after(1500, self.warm_up)
        self.after(400, self.check_iracing_folder)
        threading.Thread(target=self.refresh_scenes, daemon=True).start()

    # ---------- scenes ----------
    def refresh_scenes(self):
        """Get the latest scene list from the leaderboard (and any new icons) without holding up the window."""
        try:
            new = scenes.load(refresh=True)
            for sc in new:
                scenes.icon_path(sc)              # downloads icons now, off the UI thread
        except Exception:
            return
        if [x["id"] for x in new] != [x["id"] for x in self.scenes]:
            self.q.put({"scenes": new})

    def draw_scenes(self):
        for w in self.scene_strip.winfo_children():
            w.destroy()
        self.tiles = {}
        for i, sc in enumerate(self.scenes):
            on = sc["id"] == self.scene["id"]
            tile = ctk.CTkFrame(self.scene_strip, fg_color=CARD2, corner_radius=14, border_width=3,
                                border_color=ACCENT if on else CARD2)
            tile.grid(row=0, column=i, padx=(0, 10), pady=2)
            img = ctk.CTkImage(Image.open(scenes.icon_path(sc)), size=(124, 124))
            pic = ctk.CTkLabel(tile, text="", image=img)
            pic.pack(padx=5, pady=(5, 0))
            cap = ctk.CTkLabel(tile, text=sc["short"], font=font(11, "bold"), text_color=TEXT if on else MUTED)
            cap.pack(pady=(1, 4))
            for w in (tile, pic, cap):
                w.bind("<Button-1>", lambda e, sc=sc: self.pick_scene(sc))
                w.configure(cursor="hand2")
            self.tiles[sc["id"]] = tile
        self.after(50, self.fit_strip)
        self.scene_note.configure(text=f"{self.scene['track']} · {self.scene['time']} · {self.scene['weather']}"
                                       + (f" · {self.scene['cars']} cars" if self.scene.get("cars") else ""))

    def fit_strip(self):
        """Show the scene strip's scroll bar only when the tiles don't all fit."""
        strip = self.scene_strip
        need = strip.winfo_reqwidth()
        have = strip._parent_canvas.winfo_width()
        bar = strip._scrollbar
        if need > have > 1:
            if not bar.winfo_ismapped():
                bar.grid()
        elif bar.winfo_ismapped():
            bar.grid_remove()
            strip._parent_canvas.xview_moveto(0)

    def pick_scene(self, sc):
        if self.run_obj:
            return                                 # not while a test is running
        self.scene = sc
        self.draw_scenes()
        self.load_estimator()

    # ---------- layout ----------
    def build(self):
        self.grid_columnconfigure(1, weight=1)
        self.grid_rowconfigure(0, weight=1)

        # sidebar
        side = ctk.CTkFrame(self, fg_color=SIDE, corner_radius=0, width=320)
        side.grid(row=0, column=0, sticky="ns")
        side.pack_propagate(False)      # fixed width: its contents must not resize it
        head = ctk.CTkFrame(side, fg_color="transparent")
        head.pack(fill="x", padx=22, pady=(26, 6))
        logo = Image.open(ASSETS / "logo_badge.png")
        ctk.CTkLabel(head, text="", image=ctk.CTkImage(logo, size=(86, 66))).pack(anchor="w")
        ctk.CTkLabel(head, text="iRacing", font=font(30, "bold"), text_color=TEXT).pack(anchor="w", pady=(12, 0))
        ctk.CTkLabel(head, text="BENCHMARK", font=font(16, "bold"), text_color=ACCENT).pack(anchor="w")
        ctk.CTkLabel(head, text=f"version {engine.__version__}", font=font(11), text_color=DIM).pack(anchor="w", pady=(2, 0))

        self.section(side, "PRESET")
        self.preset_seg = ctk.CTkSegmentedButton(
            side, values=[p["name"] for p in presets.all_presets()], font=font(13, "bold"), height=36,
            selected_color=ACCENT, selected_hover_color=ACCENT_HOVER, unselected_color=CARD2,
            unselected_hover_color=LINE, fg_color=CARD2, command=lambda n: self.load_preset(n.lower()))
        self.preset_seg.pack(fill="x", padx=22)
        self.kind = ctk.CTkLabel(side, text="", font=font(12, "bold"), text_color=GOOD, anchor="w")
        self.kind.pack(fill="x", padx=24, pady=(8, 0))
        prof = ctk.CTkFrame(side, fg_color="transparent")
        prof.pack(fill="x", padx=22, pady=(8, 0))
        for i, (t, c) in enumerate([("Load profile", self.load_profile), ("Save profile", self.save_profile)]):
            ctk.CTkButton(prof, text=t, height=30, font=font(12), fg_color=CARD2, hover_color=LINE, text_color=TEXT,
                          command=c).grid(row=0, column=i, sticky="ew", padx=(0 if i == 0 else 4, 0))
            prof.grid_columnconfigure(i, weight=1)

        self.section(side, "NICKNAME ON THE LEADERBOARD")
        self.nick = ctk.CTkEntry(side, height=36, font=font(13), fg_color=CARD2, border_color=LINE,
                                 text_color=TEXT, placeholder_text="Your name")
        self.nick.pack(fill="x", padx=22)

        foot = ctk.CTkFrame(side, fg_color="transparent")
        foot.pack(side="bottom", fill="x", padx=22, pady=18)
        ctk.CTkButton(foot, text="Open leaderboard", height=34, font=font(13), fg_color=BLUE, hover_color="#3d7fe8",
                      command=lambda: webbrowser.open(upload.PAGE_URL)).pack(fill="x")
        self.hist_btn = ctk.CTkButton(foot, text="History", height=34, font=font(13), fg_color=CARD2,
                                      hover_color=LINE, text_color=TEXT, command=lambda: HistoryWindow(self))
        self.hist_btn.pack(fill="x", pady=(8, 0))
        ctk.CTkButton(foot, text="Results and analysis files", height=34, font=font(13), fg_color=CARD2,
                      hover_color=LINE, text_color=TEXT, command=self.open_results).pack(fill="x", pady=(8, 0))
        ctk.CTkLabel(foot, text="Your own iRacing settings are backed up\nbefore a run and put back after it.",
                     font=font(11), text_color=DIM, justify="left").pack(anchor="w", pady=(12, 0))
        ctk.CTkLabel(foot, text="Community tool, not made or endorsed by iRacing.", font=font(10),
                     text_color=DIM, justify="left").pack(anchor="w", pady=(6, 0))

        # settings
        mid = ctk.CTkFrame(self, fg_color="transparent")
        mid.grid(row=0, column=1, sticky="nsew", padx=(18, 10), pady=16)
        sh = ctk.CTkFrame(mid, fg_color="transparent")
        sh.pack(fill="x")
        ctk.CTkLabel(sh, text="Scene", font=font(22, "bold"), text_color=TEXT).pack(side="left")
        self.scene_note = ctk.CTkLabel(sh, text="", font=font(12), text_color=MUTED)
        self.scene_note.pack(side="left", padx=(12, 0), pady=(6, 0))
        self.scene_strip = ctk.CTkScrollableFrame(mid, orientation="horizontal", height=172, fg_color="transparent",
                                                  scrollbar_button_color=LINE, scrollbar_button_hover_color=DIM)
        self.scene_strip.pack(fill="x", pady=(6, 10))
        self.scene_strip._parent_canvas.bind("<Configure>", lambda e: self.after_idle(self.fit_strip), add="+")
        self.draw_scenes()
        gh = ctk.CTkFrame(mid, fg_color="transparent")
        gh.pack(fill="x")
        ctk.CTkLabel(gh, text="Graphics settings", font=font(22, "bold"), text_color=TEXT).pack(side="left")
        self.view_seg = ctk.CTkSegmentedButton(gh, values=["Main", "Advanced"], font=font(13, "bold"), height=32,
                                               selected_color=ACCENT, selected_hover_color=ACCENT_HOVER,
                                               unselected_color=CARD2, unselected_hover_color=LINE, fg_color=CARD2,
                                               command=self.show_view)
        self.view_seg.pack(side="right")
        self.adv_note = ctk.CTkLabel(gh, text="", font=font(12, "bold"), text_color=ACCENT)
        self.adv_note.pack(side="right", padx=(0, 10))
        sub = ctk.CTkFrame(mid, fg_color="transparent")
        sub.pack(fill="x")
        ctk.CTkLabel(sub, text="Used only for the benchmark. Your own iRacing settings aren't touched.",
                     font=font(12), text_color=MUTED).pack(side="left")
        self.est_total = ctk.CTkLabel(mid, text="", font=font(12, "bold"), text_color=MUTED, anchor="w")
        self.est_total.pack(fill="x", pady=(0, 6))
        # Advanced: category buttons (CTkTabview's own clip bold labels on scaled displays), one page per category
        # The bar keeps the same height in both views (Main shows a note there), so switching views never
        # resizes the settings pages: resizing makes every control on them redraw, which is what was slow.
        holder = ctk.CTkFrame(mid, fg_color="transparent", height=40)
        holder.pack(fill="x", pady=(0, 8))
        holder.pack_propagate(False)
        self.main_note = ctk.CTkLabel(holder, text="The settings that change fps the most. Advanced has all the others.",
                                      font=font(12), text_color=DIM, anchor="w")
        self.adv_bar = bar = ctk.CTkFrame(holder, fg_color="transparent")
        self.tab_btns = {}
        for i, g in enumerate(options.GROUPS):
            short = {"Cars & mirrors": "Cars", "Track & world": "Track", "Shadows & lights": "Lighting",
                     "Effects & image": "Effects", "Advanced": "Other"}.get(g, g)
            b = ctk.CTkButton(bar, text=short, height=32, corner_radius=16, font=font(13, "bold"), fg_color=CARD2,
                              hover_color=LINE, text_color=TEXT, width=40, command=lambda g=g: self.show_tab(g))
            b.grid(row=0, column=i, sticky="ew", padx=(0 if i == 0 else 5, 0))
            bar.grid_columnconfigure(i, weight=1)
            self.tab_btns[g] = b
        self.tabs = ctk.CTkFrame(mid, fg_color=CARD, corner_radius=14)
        self.tabs.pack(fill="both", expand=True)
        self.tabs.grid_rowconfigure(0, weight=1)
        self.tabs.grid_columnconfigure(0, weight=1)
        self.pages = {}
        for g in ["Main"] + options.GROUPS:
            sf = ctk.CTkScrollableFrame(self.tabs, fg_color="transparent", scrollbar_button_color=LINE,
                                        scrollbar_button_hover_color=DIM)
            sf.grid_columnconfigure(0, weight=1)
            # all share one cell; each is put in it the first time it's shown, then just raised
            self.pages[g] = sf
        # Main: the settings that matter most, under small headings (rows are placed by fill())
        for i, item in enumerate(options.MAIN_LAYOUT):
            if isinstance(item, tuple):
                ctk.CTkLabel(self.pages["Main"], text=item[0], font=font(11, "bold"), text_color=DIM, anchor="w"
                             ).grid(row=i, column=0, sticky="w", padx=4, pady=(14 if i else 2, 2))
        self.tab = options.GROUPS[0]
        self.view_seg.set("Main")
        self.show_view("Main")

        # run panel
        right = ctk.CTkFrame(self, fg_color=CARD, corner_radius=14, width=330)
        right.grid(row=0, column=2, sticky="ns", padx=(0, 16), pady=16)
        right.pack_propagate(False)     # fixed width, so changing the screen option never moves the layout
        ctk.CTkLabel(right, text="Run", font=font(22, "bold"), text_color=TEXT).pack(anchor="w", padx=20, pady=(18, 0))
        ctk.CTkLabel(right, text="Pick a scene, then launch its replay in iRacing\nwhen asked. About 5 minutes.",
                     font=font(12), text_color=MUTED, justify="left").pack(anchor="w", padx=20)
        ctk.CTkLabel(right, text="SCREEN", font=font(11, "bold"), text_color=DIM).pack(anchor="w", padx=20, pady=(12, 2))
        self.mode_menu = ctk.CTkOptionMenu(right, values=list(self.MODES), font=font(13, "bold"), height=34,
                                           dropdown_font=font(13), fg_color=CARD2, button_color=BLUE,
                                           button_hover_color="#3d7fe8", text_color=TEXT, dropdown_fg_color=CARD2,
                                           dropdown_hover_color=LINE, command=self.mode_changed,
                                           dynamic_resizing=False)
        own = engine.screen_setup()
        start_mode = next((lbl for lbl, k in self.MODES.items() if k == own), None) \
            if own and engine.standard_fits(own) else None
        start_mode = start_mode or self.DEFAULT_MODE
        self.mode_menu.set(start_mode)
        self.mode_menu.pack(fill="x", padx=20)
        # fixed height, so the panel below doesn't jump when the note changes length
        note_box = ctk.CTkFrame(right, fg_color="transparent", height=46)
        note_box.pack(fill="x", padx=20, pady=(4, 0))
        note_box.pack_propagate(False)
        self.mode_note = ctk.CTkLabel(note_box, text="", font=font(11), text_color=MUTED, justify="left", anchor="nw",
                                      wraplength=280)
        self.mode_note.pack(fill="both", expand=True)
        self.mode_changed(start_mode)
        self.run_btn = ctk.CTkButton(right, text="▶  Run benchmark", height=48, corner_radius=12, font=font(16, "bold"),
                                     fg_color=ACCENT, hover_color=ACCENT_HOVER, text_color="#111111", command=self.start)
        self.run_btn.pack(fill="x", padx=20, pady=(14, 0))
        self.stop_btn = ctk.CTkButton(right, text=f"Stop   ·   {STOP_KEY} in iRacing", height=32, font=font(13), fg_color=CARD2, hover_color=LINE,
                                      text_color=TEXT, state="disabled", command=self.stop)
        self.stop_btn.pack(fill="x", padx=20, pady=(8, 0))
        self.overlay_var = tk.BooleanVar(value=True)
        ctk.CTkSwitch(right, text="Show overlay with progress and PC stats", variable=self.overlay_var,
                      font=font(12), text_color=MUTED, progress_color=ACCENT, switch_width=36, switch_height=18
                      ).pack(anchor="w", padx=20, pady=(10, 0))
        status_box = ctk.CTkFrame(right, fg_color="transparent", height=58)   # room for 3 lines
        status_box.pack(fill="x", padx=20, pady=(14, 4))
        status_box.pack_propagate(False)
        self.status = ctk.CTkLabel(status_box, text="Ready.", font=font(13, "bold"), text_color=TEXT, wraplength=260,
                                   justify="left", anchor="sw")
        self.status.pack(fill="both", expand=True)
        self.bar = ctk.CTkProgressBar(right, height=8, progress_color=ACCENT, fg_color=CARD2)
        self.bar.set(0)
        self.bar.pack(fill="x", padx=20)

        sc = ctk.CTkFrame(right, fg_color=CARD2, corner_radius=12)
        sc.pack(fill="x", padx=20, pady=16)
        sc.grid_columnconfigure((0, 1), weight=1)
        self.fps = ctk.CTkLabel(sc, text="–", font=font(40, "bold"), text_color=TEXT)
        self.fps.grid(row=0, column=0, pady=(12, 0))
        self.low = ctk.CTkLabel(sc, text="–", font=font(40, "bold"), text_color=MUTED)
        self.low.grid(row=0, column=1, pady=(12, 0))
        ctk.CTkLabel(sc, text="AVG FPS", font=font(11, "bold"), text_color=DIM).grid(row=1, column=0, pady=(0, 12))
        ctk.CTkLabel(sc, text="1% LOW", font=font(11, "bold"), text_color=DIM).grid(row=1, column=1, pady=(0, 12))
        self.run_info = ctk.CTkLabel(sc, text="", font=font(11), text_color=MUTED, wraplength=250, justify="center")
        self.run_info.grid(row=2, column=0, columnspan=2, padx=10)
        self.run_info.grid_remove()
        self.submit_btn = ctk.CTkButton(right, text="Submit to leaderboard", height=38, font=font(14, "bold"),
                                        fg_color=BLUE, hover_color="#3d7fe8", state="disabled", command=self.submit)
        self.submit_btn.pack(fill="x", padx=20)

        ctk.CTkLabel(right, text="YOUR SETTINGS FOR AN FPS GOAL", font=font(11, "bold"), text_color=DIM
                     ).pack(anchor="w", padx=20, pady=(14, 2))
        gl = ctk.CTkFrame(right, fg_color="transparent")
        gl.pack(fill="x", padx=20)
        self.goal = ctk.CTkEntry(gl, width=64, height=34, justify="center", font=font(14, "bold"), fg_color=CARD2,
                                 border_color=LINE, text_color=TEXT)
        self.goal.insert(0, "90")
        self.goal.pack(side="left")
        ctk.CTkLabel(gl, text="fps", font=font(12), text_color=MUTED).pack(side="left", padx=(6, 10))
        self.reco_btn = ctk.CTkButton(gl, text="Recommend settings", height=34, font=font(13, "bold"), fg_color=CARD2,
                                      hover_color=LINE, text_color=TEXT, command=self.recommend)
        self.reco_btn.pack(side="left", fill="x", expand=True)
        self.undo_btn = ctk.CTkButton(right, text="", height=28, font=font(12), fg_color="transparent",
                                      hover_color=CARD2, text_color=MUTED, command=self.undo_change)
        self.undo_btn.pack(fill="x", padx=20, pady=(6, 0))
        self.show_undo()

        ctk.CTkLabel(right, text="LOG", font=font(11, "bold"), text_color=DIM).pack(anchor="w", padx=20, pady=(16, 2))
        self.logbox = ctk.CTkTextbox(right, font=ctk.CTkFont(family="Consolas", size=11), fg_color=BG, text_color=MUTED,
                                     corner_radius=10, wrap="word")
        self.logbox.pack(fill="both", expand=True, padx=20, pady=(0, 20))
        self.logbox.configure(state="disabled")

    # screen tests: the standards (same window, screens and view angle on every PC) and the user's own setup
    MODES = {f"Standard {v[0]}": k for k, v in engine.STANDARDS.items()}
    OWN_SHORT, OWN_LONG = engine.own_screens()
    MODES[f"My own screens ({OWN_SHORT})" if OWN_SHORT else "My own screens"] = "mine"
    MODES["VR headset"] = "vr"
    DEFAULT_MODE = "Standard 1080p 16:9"

    def mode_changed(self, label):
        key = self.MODES[label]
        if key == "vr":
            rt = engine.vr_runtime()
            note = ("In your headset, with your own VR resolution" + (f" ({rt})" if rt else "") + ". Launch the replay "
                    "in VR when asked. Listed on the leaderboard under VR.")
            if not engine.vr_ini_path().exists():
                note = "Run iRacing in VR once first (pick OpenXR), so it has its VR settings file."
        elif key == "mine":
            note = (f"Your own setup as it is: {self.OWN_LONG}. " if self.OWN_LONG else "Your own resolution, screens "
                    "and view angle. ") + "Listed on the leaderboard under Own screens."
        else:
            _, w, h, n, fov = engine.STANDARDS[key]
            note = (f"{w}x{h} window{' over 3 screens' if n == 3 else ''}, {fov}° view, the same on every PC. "
                    "Your own screen settings are put back after.")
            if not engine.standard_fits(key):
                note = f"Doesn't fit on your screens ({w}x{h} needed). Pick a smaller standard."
        self.mode_note.configure(text=note, text_color=ACCENT if note.startswith(("Doesn't", "Run iRacing")) else MUTED)
        # the VR preset is made for the headset test, and the headset test starts from it
        base = getattr(self, "base", {}).get("key")
        if hasattr(self, "rows") and self.rows:
            if key == "vr" and base != "vr":
                self.load_preset("vr")
            elif key != "vr" and base == "vr":
                self.load_preset("medium")
        if hasattr(self, "est_total"):
            self.load_estimator()

    def warm_up(self):
        """While the window sits idle, build the hidden pages a couple of rows at a time, so opening a
        page later is instant and nothing ever blocks for long."""
        cold = [r for r in self.rows.values() if not r.ui]
        if not cold:
            self.update_estimates()
            return
        page = self.pages[cold[0].page]
        if not page._parent_frame.winfo_manager():
            page.grid(row=0, column=0, sticky="nsew", padx=10, pady=10)
            page._parent_frame.lower()               # under the page being looked at
        for r in cold[:2]:
            if r.page != cold[0].page:
                break
            r.catch_up()
        self.update_idletasks()        # draw these now: left to pile up, the drawing came due all at once
        self.after(20, self.warm_up)

    def show_view(self, view):
        if view == "Main":
            self.adv_bar.pack_forget()
            self.main_note.pack(fill="both", expand=True)
            self.show_page("Main")
        else:
            self.main_note.pack_forget()
            self.adv_bar.pack(fill="both", expand=True)
            self.show_tab(self.tab)

    def show_tab(self, g):
        self.tab = g
        self.show_page(g)
        for name, b in self.tab_btns.items():
            b.configure(fg_color=ACCENT if name == g else CARD2, hover_color=ACCENT_HOVER if name == g else LINE,
                        text_color="#111111" if name == g else TEXT)

    def show_page(self, g):
        # Every page sits in the same grid cell; raising one doesn't resize anything (a resize redraws every
        # control). Controls on hidden pages catch up with their values only when their page is shown.
        self.page = g
        fresh = False
        for r in self.rows.values():
            if r.page == g:
                fresh |= not r.ui
                r.catch_up()
        if fresh:
            self.update_estimates()
        pf = self.pages[g]._parent_frame
        if not pf.winfo_manager():
            self.pages[g].grid(row=0, column=0, sticky="nsew", padx=10, pady=10)
        pf.tkraise()

    def section(self, parent, text):
        ctk.CTkLabel(parent, text=text, font=font(11, "bold"), text_color=DIM).pack(anchor="w", padx=24, pady=(22, 6))

    # ---------- history ----------
    def show_run(self, r, startup=False):
        """Show a saved run: its score, and its scene, screen test and settings loaded into the window."""
        sc = r["score"]
        self.result = r
        self.fps.configure(text=f"{sc['avg_fps']:.1f}")
        self.low.configure(text=f"{sc['low1_fps']:.1f}")
        self.submit_btn.configure(state="normal", text="Submit to leaderboard")
        sc_obj = next((x for x in self.scenes if x["id"] == r.get("replay")), None)
        if sc_obj:
            self.scene = sc_obj
            self.draw_scenes()
        key = run_screen_key(r)
        lbl = next((l for l, k in self.MODES.items() if k == key), None)
        if lbl and not startup:        # on opening, the screen test stays on the user's own setup
            self.mode_menu.set(lbl)
            self.mode_changed(lbl)
        name = preset_name(r)
        base = next((p for p in presets.all_presets() if p["name"] == name), None)
        self.base = base or presets.load("medium")
        self.preset_seg.set(self.base["name"])
        self.fill({**self.base["settings"], **{k: str(v) for k, v in r.get("settings", {}).items()}})
        self.set_status(("Your last run. " if startup else "") + "Its settings are loaded.")
        self.run_info.configure(text=f"{run_when(r)}  ·  {run_title(r, self.scenes)}")
        self.run_info.grid(pady=(0, 10))
        self.load_estimator()

    # ---------- settings ----------
    def load_preset(self, key):
        self.base = presets.load(key)
        self.preset_seg.set(self.base["name"])
        self.fill(self.base["settings"])
        vr_label = next(l for l, k in self.MODES.items() if k == "vr")
        if key == "vr" and self.mode_menu.get() != vr_label:
            self.mode_menu.set(vr_label)
            self.mode_changed(vr_label)

    def fill(self, settings):
        order = list(options.OPTIONS)
        keys = sorted(settings, key=lambda k: (order.index(k) if k in order else 999, k.lower()))
        for k in keys:
            if k not in self.rows:
                if k in options.MAIN:
                    page = self.pages["Main"]
                    r = Row(page, self, k, "Main")
                    r.grid(row=options.MAIN_LAYOUT.index(k), column=0, sticky="ew", pady=1)
                else:
                    page = self.pages[options.info(k)[1]]
                    r = Row(page, self, k, options.info(k)[1])
                    r.grid(row=len(page.winfo_children()), column=0, sticky="ew", pady=1)
                self.rows[k] = r
            self.rows[k].set(settings[k])
        self.changed()

    def current(self):
        return {k: r.value for k, r in self.rows.items()}

    def changed(self):
        kind = presets.classify(self.current())
        n = sum(1 for k, r in self.rows.items() if str(self.base["settings"].get(k)) != r.value)
        self.kind.configure(text=f"●  Leaderboard: {kind}" + (f"   ({n} changed)" if n else ""),
                            text_color=GOOD if kind != "Custom" else ACCENT)
        adv = sum(1 for k, r in self.rows.items() if k not in options.MAIN
                  and str(self.base["settings"].get(k)) != r.value)
        self.adv_note.configure(text=f"{adv} advanced setting{'s' if adv != 1 else ''} changed" if adv else "")
        self.update_estimates()

    # ---------- fps estimates ----------
    def load_estimator(self):
        """Start the estimates from the newest run for this scene and screen test (or any run if there's none)."""
        mode = self.MODES[self.mode_menu.get()]
        best, fallback = estimate.latest(self.scene["id"], mode if mode in ("mine", "vr") else "standard",
                                         None if mode in ("mine", "vr") else mode)
        r = best or (None if mode == "vr" else fallback)     # monitor runs say little about a headset
        self.est, self.est_from = None, ""
        if r:
            sc = next((x for x in self.scenes if x["id"] == r.get("replay")), None) or r.get("scene")
            try:
                self.est = estimate.Estimator(r, sc)
            except (KeyError, TypeError, ZeroDivisionError):
                self.est = None
            if self.est and not best:
                self.est_from = "  ·  from a run on another scene or screen test"
        self.update_estimates()

    def update_estimates(self):
        if not hasattr(self, "est_total"):
            return
        cur = self.current()
        for r in self.rows.values():
            r.show_estimate(self.est, cur)
        if self.est is None:
            self.est_total.configure(text="Run a benchmark to see fps estimates for each setting", text_color=DIM)
            return
        fps0 = self.est.fps0
        new = self.est.fps(cur)
        if abs(new - fps0) < 0.5:
            text = f"Your last run: {fps0:.1f} fps. Change a setting to see its estimated effect{self.est_from}"
        else:
            text = f"Estimated with these settings ≈ {new:.0f} fps  ·  last run {fps0:.1f}{self.est_from}"
        self.est_total.configure(text=text, text_color=TEXT if abs(new - fps0) >= 0.5 else MUTED)

    def save_profile(self):
        PROFILES.mkdir(parents=True, exist_ok=True)
        f = filedialog.asksaveasfilename(initialdir=PROFILES, defaultextension=".json",
                                         filetypes=[("Benchmark profile", "*.json")])
        if f:
            json.dump({"base": self.base["key"], "settings": self.current()}, open(f, "w"), indent=1)
            self.log(f"Saved profile {f}")

    def load_profile(self):
        f = filedialog.askopenfilename(initialdir=PROFILES, filetypes=[("Benchmark profile", "*.json")])
        if f:
            d = json.load(open(f))
            self.base = presets.load(d.get("base", "medium"))
            self.preset_seg.set(self.base["name"])
            self.fill(d["settings"])

    # ---------- run ----------
    STAGES = [("Collecting PC info", .03, "Getting ready..."), ("settings applied", .06, None),
              ("Open iRacing", .08, "Waiting for you: in iRacing, go to Replays and click Launch on the benchmark replay."),
              ("Replay is loading", .12, "Replay is loading in iRacing. Hands off from here."),
              ("replay loaded", .2, "Replay loaded. Taking over..."), ("Warm-up", .25, "Warm-up pass (30 s)"),
              ("Measured pass 1", .4, "Measuring: pass 1 of 3"), ("Measured pass 2", .6, "Measuring: pass 2 of 3"),
              ("Measured pass 3", .8, "Measuring: pass 3 of 3"), ("Closing", .92, "Closing iRacing and putting your settings back..."),
              ("Done:", 1.0, "Done.")]

    def set_status(self, text):
        """The line above the progress bar: at most 3 lines (about 100 characters); the full text is in the log."""
        text = str(text)
        if len(text) > 100:
            text = text[:97].rsplit(" ", 1)[0] + "... (see log)"
        self.status.configure(text=text)

    def log(self, msg):
        self.logbox.configure(state="normal")
        self.logbox.insert("end", msg + "\n")
        self.logbox.see("end")
        self.logbox.configure(state="disabled")

    # ---------- iRacing folder ----------
    def check_iracing_folder(self):
        """Make sure we know where iRacing keeps its settings. Usually found by itself (OneDrive included);
        otherwise ask once and remember the answer. Returns True when the folder is known."""
        if inifile.found():
            return True
        messagebox.showinfo("Find your iRacing folder",
                            "Couldn't find iRacing's settings (rendererDX11Monitor.ini) in your Documents folder.\n\n"
                            "Pick the iRacing folder that holds it. It's usually Documents\\iRacing, which can be "
                            "inside OneDrive. Start iRacing once first if it has never run on this PC.", parent=self)
        while True:
            d = filedialog.askdirectory(parent=self, title="Pick your iRacing folder (the one with rendererDX11Monitor.ini)",
                                        initialdir=str(inifile.iracing_folder().parent))
            if not d:
                self.log("iRacing folder not set. Pick it when you press Run benchmark.")
                return False
            d = Path(d)
            if not (d / inifile.INI_NAME).exists() and (d / "iRacing" / inifile.INI_NAME).exists():
                d = d / "iRacing"
            try:
                inifile.choose_folder(d)
                break
            except FileNotFoundError:
                if not messagebox.askretrycancel("Not that one", f"There's no {inifile.INI_NAME} in\n{d}\n\nPick "
                                                 "the iRacing folder inside Documents.", parent=self):
                    return False
        self.log(f"Using iRacing folder: {d}")
        self.folder_changed()
        return True

    def folder_changed(self):
        """Re-read everything that came from iRacing's settings after the folder was picked."""
        try:
            self.descr = {k: c for k, (v, c) in inifile.Ini(inifile.default_path()).options().items()}
        except OSError:
            pass
        short, self.OWN_LONG = engine.own_screens()
        self.MODES = {k: v for k, v in type(self).MODES.items() if v not in ("mine", "vr")}
        self.MODES[f"My own screens ({short})" if short else "My own screens"] = "mine"
        self.MODES["VR headset"] = "vr"
        self.mode_menu.configure(values=list(self.MODES))
        own = engine.screen_setup()
        mode = next((lbl for lbl, k in self.MODES.items() if k == own), None)             if own and engine.standard_fits(own) else None
        mode = mode or self.DEFAULT_MODE
        self.mode_menu.set(mode)
        self.mode_changed(mode)

    def start(self):
        if not self.check_iracing_folder():
            return
        self.result = None
        self.submit_btn.configure(state="disabled")
        self.fps.configure(text="–")
        self.run_info.grid_remove()
        self.low.configure(text="–")
        self.bar.set(0)
        self.run_btn.configure(state="disabled", text="Running...")
        self.stop_btn.configure(state="normal")
        self.stop_key = StopKey(lambda: self.q.put({"hotkey": "stop"}))
        self.run_obj = engine.Run(self.current(), nickname=self.nick.get(), status=self.q.put,
                                  test_mode=self.MODES[self.mode_menu.get()], scene=self.scene,
                                  scene_list=self.scenes)
        if self.overlay_var.get():
            if self.overlay and self.overlay.winfo_exists():
                self.overlay.destroy()
            self.overlay = Overlay(self, ASSETS / "logo_badge.png", self.run_obj.warmup, self.run_obj.seconds,
                                   self.run_obj.passes)
            ct = self.overlay.stats.ctemp
            self.log(f"CPU temperature from: {ct.source}" if ct.source else
                     f"CPU temperature not available ({ct.why}). Install PawnIO ({cputemp.PAWNIO_URL}) "
                     "or run HWiNFO with Shared Memory Support on.")

        def work():
            try:
                self.q.put({"result": self.run_obj.run()})
            except engine.Cancelled:
                self.q.put({"msg": "Stopped.", "end": True})
            except Exception as e:          # show any failure in the window
                self.q.put({"msg": f"Problem: {e}", "end": True})
        threading.Thread(target=work, daemon=True).start()

    def stop(self):
        if self.run_obj and not self.run_obj.stop_flag.is_set():
            self.run_obj.stop_flag.set()
            self.set_status("Stopping and putting your settings back...")
            self.stop_btn.configure(state="disabled")
            self.q.put({"msg": "Stopping. Closing iRacing and putting your settings back...", "stopping": True})

    def poll(self):
        try:
            while True:
                s = self.q.get_nowait()
                if s.get("hotkey") == "stop":
                    self.stop()
                    continue
                if "scenes" in s:
                    self.scenes = s["scenes"]
                    if self.scene["id"] not in [x["id"] for x in self.scenes]:
                        self.scene = self.scenes[0]
                    self.draw_scenes()
                    continue
                if self.overlay and self.overlay.winfo_exists():
                    self.overlay.status(s)
                if "msg" in s:
                    self.log(f"[{s.get('time', '')}] {s['msg']}" if s.get("time") else s["msg"])
                    for needle, p, text in self.STAGES:
                        if needle in s["msg"]:
                            self.bar.set(p)
                            if text:
                                self.set_status(text)
                    if s["msg"].startswith(("Problem", "Stopped")):
                        self.set_status(s["msg"])
                if "result" in s:
                    self.result = s["result"]
                    sc = self.result["score"]
                    self.fps.configure(text=f"{sc['avg_fps']:.1f}")
                    self.low.configure(text=f"{sc['low1_fps']:.1f}")
                    self.run_info.configure(text=f"Just now  ·  {run_title(self.result, self.scenes)}")
                    self.run_info.grid(pady=(0, 10))
                    self.bar.set(1)
                    self.set_status("Done. Submit your result if you'd like to share it.")
                    self.submit_btn.configure(state="normal")
                    self.load_estimator()
                if "result" in s or s.get("end"):
                    self.run_obj = None
                    if getattr(self, "stop_key", None):
                        self.stop_key.close()
                        self.stop_key = None
                    self.run_btn.configure(state="normal", text="▶  Run benchmark")
                    self.stop_btn.configure(state="disabled")
        except queue.Empty:
            pass
        self.after(200, self.poll)

    # ---------- recommended settings for an fps goal ----------
    def reco_estimator(self):
        """The estimator for the user's own screens: a run on their own screens, or on the standard that
        matches them. Otherwise the current one, with a note that it was measured on other screens."""
        own = engine.screen_setup()
        for mode, std in ((("standard", own),) if own else ()) + (("mine", None),):
            best, _ = estimate.latest(self.scene["id"], mode, std)
            best = best or estimate.latest(None, mode, std)[0]
            if best:
                sc = next((x for x in self.scenes if x["id"] == best.get("replay")), None) or best.get("scene")
                return estimate.Estimator(best, sc), ""
        return self.est, ("Measured on a different screen setup from yours, so the fps figures are only a guide. "
                          "Run the benchmark on My own screens for better ones.")

    def recommend(self):
        try:
            goal = float(self.goal.get())
        except ValueError:
            messagebox.showinfo("FPS goal", "Type the average fps you'd like, e.g. 90.")
            return
        est, warn = self.reco_estimator()
        if est is None:
            messagebox.showinfo("Run a benchmark first", "Run the benchmark once, then the estimates can work out "
                                "settings for your goal.")
            return
        from .inifile import Ini
        try:
            mine = {k: v for k, (v, _c) in Ini(engine.default_path()).options().items()}
        except OSError as e:
            messagebox.showerror("iRacing settings", f"Couldn't read your iRacing settings: {e}")
            return
        changes, f0, f1 = estimate.recommend(est, mine, goal)
        RecoWindow(self, goal, changes, f0, f1, warn)

    def apply_changes(self, changes):
        lines = "\n".join(f"{options.info(k)[0]}:  {_shown(k, a)}  >  {_shown(k, b)}" for k, (a, b) in changes.items())
        if not messagebox.askyesno("Change your iRacing settings?",
                                   f"These settings will be changed in your own iRacing graphics settings:\n\n{lines}\n\n"
                                   "Nothing else changes: not your screens, resolution or view angle. A backup is made "
                                   "first, and Undo puts it back."):
            return False
        try:
            backup = engine.change_own({k: b for k, (a, b) in changes.items()})
        except (engine.BenchError, OSError) as e:
            messagebox.showerror("Not changed", str(e))
            return False
        self.log(f"Changed {len(changes)} of your iRacing settings. Backup: {backup}")
        self.set_status("Your iRacing settings were changed. Undo is below.")
        self.show_undo()
        return True

    def show_undo(self):
        if engine.LAST_CHANGE.exists():
            self.undo_btn.configure(text="↺  Undo my last settings change", state="normal")
        else:
            self.undo_btn.configure(text="", state="disabled")

    def undo_change(self):
        if not engine.LAST_CHANGE.exists():
            return
        m = json.loads(engine.LAST_CHANGE.read_text())
        lines = "\n".join(f"{options.info(k)[0]}" for k in m.get("changes", {}))
        if not messagebox.askyesno("Undo", f"Put back your iRacing settings from before the change on {m.get('time')}?"
                                   f"\n\nChanged then:\n{lines}"):
            return
        try:
            engine.undo_own()
        except (engine.BenchError, OSError) as e:
            messagebox.showerror("Not undone", str(e))
            return
        self.log("Your iRacing settings are back as they were before the change.")
        self.set_status("Your settings are back as they were.")
        self.show_undo()

    def open_results(self):
        engine.RESULTS.mkdir(parents=True, exist_ok=True)
        os.startfile(engine.RESULTS)

    def submit(self):
        if not self.result:
            return
        if not messagebox.askyesno("Submit", "Send this result to the public leaderboard? It includes your "
                                   "nickname, hardware, settings and the names of apps running during the test."):
            return
        if self.nick.get().strip() and not self.result.get("nickname"):
            self.result["nickname"] = self.nick.get().strip()
        ok, msg = upload.submit(self.result)
        self.log(msg)
        self.set_status(msg)
        if ok:
            self.submit_btn.configure(state="disabled", text="Submitted ✓")


def history():
    """Saved results, newest first."""
    out = []
    if engine.RESULTS.exists():
        for f in engine.RESULTS.glob("*.json"):
            try:
                r = json.loads(f.read_text())
            except (ValueError, OSError):
                continue
            if r.get("score", {}).get("avg_fps"):
                r["_file"] = str(f)
                out.append(r)
    out.sort(key=lambda r: r.get("time_utc") or r["_file"], reverse=True)
    return out


def run_screen_key(r):
    mode = r.get("test_mode", "mine")
    return (r.get("test_standard") or "1080p") if mode == "standard" else "vr" if mode == "vr" else "mine"


def run_screen(r):
    key = run_screen_key(r)
    if key == "vr":
        rt = (r.get("test_display") or {}).get("runtime")
        return "VR headset" + (f" ({rt})" if rt else "")
    if key == "mine":
        d = r.get("test_display") or r.get("display") or {}
        n = d.get("monitors", 1)
        return f"Own screens {d.get('width')}x{d.get('height')}" + (f" ×{n}" if n and n > 1 else "")
    return engine.STANDARDS.get(key, (key,))[0]


def preset_name(r):
    return {"Race": "Medium"}.get(r.get("preset"), r.get("preset") or "Custom")


def run_when(r):
    from datetime import datetime
    try:
        t = datetime.fromisoformat(r["time_utc"]).astimezone()
        return f"{t:%b} {t.day}, {t:%H:%M}"
    except (KeyError, ValueError):
        return Path(r.get("_file", "")).stem[:15].replace("_", " ")


def run_title(r, scene_list):
    sc = next((x for x in scene_list if x["id"] == r.get("replay")), None)
    return f"{sc['short'] if sc else r.get('replay', '?')}, {run_screen(r)}, {preset_name(r)}"


class HistoryWindow(ctk.CTkToplevel):
    """Every saved run, newest first. Clicking one loads its score, scene, screen test and settings."""

    def __init__(self, app):
        super().__init__(app, fg_color=BG)
        self.app = app
        self.title("Your benchmark history")
        self.geometry("880x620")
        self.transient(app)
        self.after(100, self.lift)
        runs = history()
        ctk.CTkLabel(self, text="Your runs", font=font(22, "bold"), text_color=TEXT).pack(anchor="w", padx=24, pady=(20, 0))
        ctk.CTkLabel(self, text="Newest first. Load one to see its settings and score in the window.", font=font(12),
                     text_color=MUTED).pack(anchor="w", padx=24)
        box = ctk.CTkScrollableFrame(self, fg_color=CARD, corner_radius=14)
        box.pack(fill="both", expand=True, padx=24, pady=16)
        heads = ["When", "Scene", "Screen", "Preset", "Avg fps", "1% low", ""]
        for c, h in enumerate(heads):
            ctk.CTkLabel(box, text=h.upper(), font=font(10, "bold"), text_color=DIM, anchor="w"
                         ).grid(row=0, column=c, sticky="w", padx=8, pady=(4, 6))
        box.grid_columnconfigure(2, weight=1)
        if not runs:
            ctk.CTkLabel(box, text="No runs yet.", font=font(13), text_color=MUTED).grid(row=1, column=0, columnspan=7,
                                                                                       sticky="w", padx=8)
        for i, r in enumerate(runs, start=1):
            sc = next((x for x in app.scenes if x["id"] == r.get("replay")), None)
            cells = [run_when(r), sc["short"] if sc else r.get("replay", "?"), run_screen(r), preset_name(r),
                     f"{r['score']['avg_fps']:.1f}", f"{r['score'].get('low1_fps', 0):.1f}"]
            for c, t in enumerate(cells):
                ctk.CTkLabel(box, text=t, font=font(13, "bold" if c == 4 else "normal"),
                             text_color=TEXT if c in (0, 4) else MUTED, anchor="w"
                             ).grid(row=i, column=c, sticky="w", padx=8, pady=3)
            ctk.CTkButton(box, text="Load", width=60, height=28, font=font(12, "bold"), fg_color=CARD2,
                          hover_color=LINE, text_color=TEXT, command=lambda r=r: self.load(r)
                          ).grid(row=i, column=6, padx=8, pady=3)
        ctk.CTkButton(self, text="Close", height=36, font=font(13), fg_color=CARD2, hover_color=LINE, text_color=TEXT,
                      command=self.destroy).pack(anchor="e", padx=24, pady=(0, 20))

    def load(self, r):
        if self.app.run_obj:
            return
        self.app.show_run(r)
        self.destroy()


def _shown(key, v):
    """A value as the window shows it (Low/Medium/High, On/Off)."""
    kind = options.info(key)[2]
    v = str(v)
    if kind[0] == "choice" and v in kind[2]:
        return kind[1][kind[2].index(v)]
    if kind[0] == "switch" and v in ("0", "1"):
        return "On" if v == "1" else "Off"
    return v


class RecoWindow(ctk.CTkToplevel):
    """The recommended changes, before and after, with a button that makes them in the user's iRacing."""

    def __init__(self, app, goal, changes, f0, f1, warn):
        super().__init__(app, fg_color=BG)
        self.app, self.changes = app, changes
        self.title("Recommended settings")
        self.geometry("620x640")
        self.transient(app)
        self.after(100, self.lift)
        pad = dict(padx=24)
        ctk.CTkLabel(self, text=f"Settings for {goal:.0f} fps", font=font(22, "bold"), text_color=TEXT
                     ).pack(anchor="w", pady=(20, 0), **pad)
        if not changes:
            head = f"Your own settings already fit: estimated ≈ {f0:.0f} fps. Nothing to change."
        elif f1 + 0.5 < goal:
            head = (f"Estimated ≈ {f0:.0f} fps with your own settings, ≈ {f1:.0f} with these. That's as close as "
                    "settings alone get (cars, screen size or the PC itself are the limit).")
        elif f1 < f0:
            head = f"Estimated ≈ {f0:.0f} fps with your own settings, ≈ {f1:.0f} fps with these."
        else:
            head = f"You have room to spare: ≈ {f0:.0f} fps now. These add detail and keep ≈ {f1:.0f} fps."
        ctk.CTkLabel(self, text=head, font=font(13), text_color=MUTED, wraplength=560, justify="left"
                     ).pack(anchor="w", pady=(4, 0), **pad)
        if warn:
            ctk.CTkLabel(self, text=warn, font=font(12, "bold"), text_color=ACCENT, wraplength=560, justify="left"
                         ).pack(anchor="w", pady=(6, 0), **pad)
        box = ctk.CTkScrollableFrame(self, fg_color=CARD, corner_radius=14)
        box.pack(fill="both", expand=True, pady=14, **pad)
        box.grid_columnconfigure(0, weight=1)
        for i, (k, (a, b)) in enumerate(changes.items()):
            rough = "" if k in estimate.MEASURED else "  (rough)"
            ctk.CTkLabel(box, text=options.info(k)[0] + rough, font=font(13, "bold"), text_color=TEXT, anchor="w"
                         ).grid(row=i, column=0, sticky="w", padx=10, pady=4)
            ctk.CTkLabel(box, text=_shown(k, a), font=font(13), text_color=MUTED).grid(row=i, column=1, padx=6)
            ctk.CTkLabel(box, text="→", font=font(13), text_color=DIM).grid(row=i, column=2, padx=4)
            ctk.CTkLabel(box, text=_shown(k, b), font=font(13, "bold"), text_color=ACCENT).grid(row=i, column=3,
                                                                                               padx=(6, 10))
        ctk.CTkLabel(self, text="Only graphics detail is changed. Your screens, resolution, view angle (FOV), "
                     "cockpit mirrors, wheel and reflections stay as they are.", font=font(11), text_color=DIM,
                     wraplength=560, justify="left").pack(anchor="w", **pad)
        bt = ctk.CTkFrame(self, fg_color="transparent")
        bt.pack(fill="x", pady=(10, 20), **pad)
        ctk.CTkButton(bt, text="Close", height=38, font=font(13), fg_color=CARD2, hover_color=LINE, text_color=TEXT,
                      command=self.destroy).pack(side="right")
        if changes:
            ctk.CTkButton(bt, text="Change my iRacing settings", height=38, font=font(14, "bold"), fg_color=ACCENT,
                          hover_color=ACCENT_HOVER, text_color="#111111", command=self.apply
                          ).pack(side="right", padx=(0, 10))

    def apply(self):
        if self.app.apply_changes(self.changes):
            self.destroy()


def main():
    import ctypes
    k32 = ctypes.windll.kernel32
    try:        # own taskbar group, so Windows shows the benchmark icon rather than Python's
        ctypes.windll.shell32.SetCurrentProcessExplicitAppUserModelID("iRacingBenchmark.App")
    except (AttributeError, OSError):
        pass
    _mutex = k32.CreateMutexW(None, False, r"Local\iRacingBenchmarkApp")  # noqa: F841 (held while the app runs)
    if k32.GetLastError() == 183:                       # ERROR_ALREADY_EXISTS: bring the open window forward
        u = ctypes.windll.user32
        h = u.FindWindowW(None, f"iRacing Benchmark {engine.__version__}")
        if h:
            u.ShowWindow(h, 9)
            u.SetForegroundWindow(h)
        return
    App().mainloop()
