"""The benchmark window: pick a preset, change any option with switches and sliders, run, submit."""
import json
import os
import queue
import subprocess
import threading
import time
import tkinter as tk
import webbrowser
from pathlib import Path
from tkinter import filedialog, messagebox

import customtkinter as ctk
from PIL import Image

from . import account, charts, engine, estimate, inifile, login, options, presets, scenes, timeline, upload
from . import bundle, cputemp, journey, score, update
from .hotkey import LABEL as STOP_KEY, StopKey
from .overlay import Overlay
from . import screen_tiles
from .screen_tiles import ScreenTiles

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
HOT = "#ff4d4d"
BAD = "#ff6b6b"
PRESET_COLORS = {"Low": "#3ccf7a", "Medium": "#ff5a1f", "High": "#3b82f6", "Highest": "#a78bfa", "My settings": "#22d3ee",
                 "Custom": "#8a93a8"}
CPU_COLOR, GPU_COLOR = "#f5b83d", "#4fd1e8"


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
        if estimate.beyond_measured(self.key, est.base[self.key], self.value):
            self.est_text(f"not measured past {estimate.MEASURED_UP_TO[self.key]}")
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
        was = "yours" if self.app.base.get("key") == presets.MINE else "preset"
        state = (f"changed ({was} {base})" if diff else "", diff)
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
        self.started_at = time.time()
        self.pv = {}            # --new-user: steps done in this session only
        self.title(f"iRacing Benchmark {engine.__version__}")
        self.geometry("1400x900")
        self.minsize(1240, 780)
        try:
            self.iconbitmap(str(ASSETS / "app.ico"))
        except tk.TclError:
            pass
        self.q = queue.Queue()
        self.avatar_src, self.avatar_cache = None, {}
        self.res_icons = {}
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
        self.after(700, self.check_left_on_test)
        self._own_sig = {}
        self.after(2000, self.watch_own)
        threading.Thread(target=self.refresh_scenes, daemon=True).start()
        threading.Thread(target=estimate.load_data, daemon=True).start()     # newer estimate figures, if any
        threading.Thread(target=self.check_update, daemon=True).start()
        threading.Thread(target=self.check_whats_new, daemon=True).start()
        if PREVIEW_NEW:
            self.title(self.title() + "  (preview: new user)")
        if PREVIEW_NEW or (not account.load().get("onboarded") and not history()):
            self.after(900, lambda: WelcomeWindow(self))

    # ---------- updates ----------
    def check_update(self):
        """Ask GitHub for the latest release, off the UI thread; quietly skip when offline."""
        if not update.app_dir():
            return
        try:
            info = update.check(engine.__version__)
        except Exception:
            return
        if info:
            self.q.put({"update": info})

    def check_whats_new(self):
        """After an update, fetch what changed since the version the user had, for the What's new window."""
        prev = update.just_updated(engine.__version__)
        if not prev:
            return
        try:
            items = update.fetch_changes(prev, engine.__version__)
        except Exception:
            items = []
        self.q.put({"whats_new": items or [(engine.__version__, [], None)], "prev": prev})

    def show_update(self, info):
        self.update_info = info
        self.update_btn.configure(text=f"Update to {info['version']}", state="normal")
        self.update_btn.pack(side="right", padx=(0, _px(10)))

    def start_update(self):
        info = self.update_info
        if not info or getattr(self, "_updating", False):
            return
        if self.run_obj or getattr(self, "sweep_busy", False):
            messagebox.showinfo("Update", "Let the test or sweep finish (or stop it) first, then update.", parent=self)
            return
        notes = "\n".join(f"•  {n}" for n in info["notes"]) or "See the release page for what's new."
        mb = info["size"] / 1e6
        if not messagebox.askyesno(
                f"Update to {info['version']}",
                f"You have {engine.__version__}. What's new in {info['version']}:\n\n{notes}\n\n"
                f"Download {mb:.0f} MB, close the app, update it and open it again? "
                "Your results, settings and sign-in stay as they are.", parent=self):
            return
        self._updating = True
        self.update_btn.configure(text="Downloading... 0%", state="disabled")

        def work():
            try:
                new = update.download(info, lambda f: self.q.put({"update_progress": f}))
                self.q.put({"update_ready": str(new)})
            except Exception as e:
                self.q.put({"update_failed": str(e)})
        threading.Thread(target=work, daemon=True).start()

    def finish_update(self, new_dir):
        try:
            update.apply_and_restart(new_dir, self.update_info["version"])
        except Exception as e:
            self.update_failed(str(e))
            return
        self.update_btn.configure(text="Restarting...")
        self.after(300, lambda: (self.destroy(), os._exit(0)))   # the helper waits for this process to end

    def update_failed(self, why):
        self._updating = False
        self.update_btn.configure(text=f"Update to {self.update_info['version']}", state="normal")
        messagebox.showerror("Update", f"Couldn't update: {why}\n\nYour app is unchanged.", parent=self)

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
        """The Home scene card (big picture, name, facts) and the small tiles to pick another scene."""
        sc = self.scene
        self.scene_img = ctk.CTkImage(Image.open(scenes.icon_path(sc)), size=(300, 300))
        self.scene_pic.configure(image=self.scene_img)
        title = sc.get("title", sc["short"]).replace("iRacing Benchmark - ", "")
        words = title.split()
        self.scene_title.configure(text=" ".join(words[:1]) + "\n" + " ".join(words[1:]) if len(words) > 1 else title)
        self.scene_track.configure(text=sc.get("track", ""))
        self.facts["CARS"].configure(text=f"{sc['cars']}" if sc.get("cars") else "–")
        self.facts["LENGTH"].configure(text="3 passes of 45 s, about 5 min")
        self.facts["WEATHER"].configure(text=f"{sc.get('weather', '')}, {str(sc.get('time', '')).lower()}".strip(", "))
        for w in self.scene_picker.winfo_children():
            w.destroy()
        self.thumbs = []
        for x in self.scenes:
            on = x["id"] == sc["id"]
            tile = ctk.CTkFrame(self.scene_picker, fg_color="#0c141b", corner_radius=10, border_width=2,
                                border_color=ACCENT if on else LINE)
            tile.pack(side="left", padx=(0, 10))
            img = ctk.CTkImage(Image.open(scenes.icon_path(x)), size=(52, 52))
            self.thumbs.append(img)
            pic = ctk.CTkLabel(tile, text="", image=img, fg_color="transparent")
            pic.grid(row=0, column=0, rowspan=2, padx=(8, 10), pady=8)
            name = tk.Label(tile, text=x["short"].capitalize(), font=tkfont(13, "bold"), fg=TEXT if on else MUTED,
                            bg="#0c141b", anchor="w")
            name.grid(row=0, column=1, sticky="sw", padx=(0, _px(16)), pady=(_px(10), 0))
            sub = tk.Label(tile, text=f"{x.get('track', '').split()[0]} · {x.get('cars', '?')} cars", font=tkfont(11),
                           fg=DIM, bg="#0c141b", anchor="w")
            sub.grid(row=1, column=1, sticky="nw", padx=(0, _px(16)), pady=(0, _px(10)))
            for w in (tile, pic, name, sub):
                w.bind("<Button-1>", lambda e, x=x: self.pick_scene(x))
                w.configure(cursor="hand2")
        self.show_presets()

    def pick_scene(self, sc):
        if self.run_obj:
            return                                 # not while a test is running
        self.scene = sc
        self.draw_scenes()
        self.load_estimator()

    # ---------- layout ----------
    def build(self):
        self.grid_columnconfigure(0, weight=1)
        self.grid_rowconfigure(1, weight=1)
        self.build_header()
        body = tk.Frame(self, bg=BG)
        body.grid(row=1, column=0, sticky="nsew")
        body.grid_rowconfigure(0, weight=1)
        body.grid_columnconfigure(0, weight=1)
        self.views = {}
        for name in ("Home", "Results", "Tune", "Test settings", "Settings"):
            f = tk.Frame(body, bg=BG)
            f.grid(row=0, column=0, sticky="nsew", padx=_px(28), pady=(_px(22), _px(18)))
            self.views[name] = f
        self.build_home(self.views["Home"])
        self.build_results(self.views["Results"])
        self.build_settings(self.views["Test settings"])
        self.build_app(self.views["Settings"])
        from .sweep_gui import SweepPage
        self.sweep_page = SweepPage(self.views["Tune"], self)
        self.go("Home")

    # top bar: logo, the four tabs, the signed-in account
    NAV = [("Home", "home"), ("Tune", "sweep"), ("Results", "results"), ("Leaderboard", "board"),
           ("Settings", "gear")]       # Test settings opens from Home (Advanced)

    def build_header(self):
        bar = tk.Frame(self, bg=SIDE, height=_px(74))
        bar.grid(row=0, column=0, sticky="ew")
        bar.grid_propagate(False)
        bar.grid_columnconfigure(1, weight=1)
        tk.Frame(self, bg=LINE, height=1).grid(row=0, column=0, sticky="sew")
        brand = tk.Frame(bar, bg=SIDE)
        brand.grid(row=0, column=0, sticky="w", padx=(_px(26), 0), pady=_px(12))
        self.logo_img = ctk.CTkImage(Image.open(ASSETS / "logo_badge.png"), size=(58, 44))
        ctk.CTkLabel(brand, text="", image=self.logo_img, fg_color=SIDE).pack(side="left")
        words = tk.Frame(brand, bg=SIDE)
        words.pack(side="left", padx=(_px(12), 0))
        tk.Label(words, text="iRacing", font=tkfont(22, "bold"), fg=TEXT, bg=SIDE).pack(anchor="w")
        tk.Label(words, text="B E N C H M A R K", font=tkfont(10, "bold"), fg=ACCENT, bg=SIDE).pack(anchor="w")
        acts = tk.Frame(bar, bg=SIDE)
        acts.grid(row=0, column=1, sticky="e", padx=(0, _px(10)))
        ctk.CTkButton(acts, text="Report a problem", height=34, width=150, font=font(12, "bold"), fg_color=SIDE,
                      hover_color=CARD2, text_color=MUTED, border_width=1, border_color=LINE,
                      command=lambda: ReportWindow(self)).pack(side="right")
        self.update_btn = ctk.CTkButton(acts, text="", height=34, font=font(13, "bold"), fg_color=GOOD,
                                        hover_color=GOOD, text_color="#0b1a10", command=self.start_update)
        self.update_info = None          # shown only once GitHub has a newer release
        nav = tk.Frame(bar, bg=SIDE)
        nav.grid(row=0, column=2, sticky="e")
        self.nav = {}
        for name, icon in self.NAV:
            cell = tk.Frame(nav, bg=SIDE, cursor="hand2")
            cell.pack(side="left", padx=_px(16))
            ic = tk.Canvas(cell, width=_px(22), height=_px(20), bg=SIDE, highlightthickness=0)
            ic.pack(pady=(_px(12), _px(2)))
            lb = tk.Label(cell, text=name.upper() + (" ↗" if name == "Leaderboard" else ""), font=tkfont(12, "bold"),
                          fg=MUTED, bg=SIDE)
            lb.pack()
            line = tk.Frame(cell, bg=SIDE, height=_px(3))
            line.pack(fill="x", pady=(_px(8), 0))
            for w in (cell, ic, lb):
                w.bind("<Button-1>", lambda e, n=name: self.go(n))
                w.bind("<Enter>", lambda e, n=name: self.nav_hover(n, True))
                w.bind("<Leave>", lambda e, n=name: self.nav_hover(n, False))
            self.nav[name] = (ic, lb, line, icon)
            self.draw_icon(name, MUTED)
        tk.Frame(bar, bg=LINE, width=1).grid(row=0, column=3, sticky="ns", pady=_px(18), padx=(_px(14), _px(18)))
        self.chip = tk.Frame(bar, bg=SIDE, cursor="hand2")
        self.chip.grid(row=0, column=4, sticky="e", padx=(0, _px(26)))
        self.chip_avatar = tk.Canvas(self.chip, width=_px(36), height=_px(36), bg=SIDE, highlightthickness=0)
        self.chip_avatar.pack(side="left")
        cw = tk.Frame(self.chip, bg=SIDE)
        cw.pack(side="left", padx=(_px(10), 0))
        self.chip_name = tk.Label(cw, text="", font=tkfont(13, "bold"), fg=TEXT, bg=SIDE, anchor="w")
        self.chip_name.pack(anchor="w")
        self.chip_sub = tk.Label(cw, text="", font=tkfont(11), fg=MUTED, bg=SIDE, anchor="w")
        self.chip_sub.pack(anchor="w")
        self.chip_line = tk.Frame(cw, bg=SIDE, height=_px(3))
        self.chip_line.pack(fill="x", pady=(_px(6), 0))
        for w in (self.chip, self.chip_avatar, cw, self.chip_name, self.chip_sub):
            w.bind("<Button-1>", lambda e: self.toggle_account())
            w.bind("<Enter>", lambda e: self.chip_light(True))
            w.bind("<Leave>", lambda e: self.chip_light(False))

    def chip_light(self, hover=False):
        """Light the name up like the tabs: on hover, and in the accent colour while its drop-down is open."""
        if not hasattr(self, "account_menu"):
            return
        open_ = self.account_menu.winfo_ismapped()
        self.chip_name.configure(fg=ACCENT if open_ else (ACCENT_HOVER if hover else TEXT))
        self.chip_sub.configure(fg=TEXT if (open_ or hover) else MUTED)
        self.chip_line.configure(bg=ACCENT if open_ else SIDE)

    def set_progress(self, p):
        self.bar.set(p)
        self.prog_pct.configure(text=f"{p:.0%}")

    def toggle_account(self, show=None):
        """Open or close the account drop-down under the name in the top right corner."""
        m = self.account_menu
        show = not m.winfo_ismapped() if show is None else show
        if show:
            m.place(relx=1.0, x=-_px(20), y=_px(78), anchor="ne")
            m.lift()
        else:
            m.place_forget()
        self.update_idletasks()
        self.chip_light()

    def draw_icon(self, name, color):
        ic, _lb, _line, kind = self.nav[name]
        ic.delete("all")
        p = _px(1)
        if kind == "home":
            ic.create_polygon(11 * p, 2 * p, 20 * p, 10 * p, 18 * p, 10 * p, 18 * p, 18 * p, 4 * p, 18 * p,
                              4 * p, 10 * p, 2 * p, 10 * p, fill=color, outline="")
            ic.create_rectangle(9 * p, 12 * p, 13 * p, 18 * p, fill=SIDE, outline="")
        elif kind == "results":
            for x, h in ((4, 8), (10, 14), (16, 10)):
                ic.create_rectangle(x * p, (18 - h) * p, (x + 3) * p, 18 * p, fill=color, outline="")
        elif kind == "sweep":          # three sliders
            for y, x in ((5, 7), (10, 14), (15, 9)):
                ic.create_line(3 * p, y * p, 19 * p, y * p, fill=color, width=2 * p)
                ic.create_oval((x - 2.5) * p, (y - 2.5) * p, (x + 2.5) * p, (y + 2.5) * p, fill=color, outline="")
        elif kind == "board":
            ic.create_polygon(5 * p, 2 * p, 17 * p, 2 * p, 16 * p, 9 * p, 11 * p, 12 * p, 6 * p, 9 * p, fill=color, outline="")
            ic.create_rectangle(10 * p, 12 * p, 12 * p, 16 * p, fill=color, outline="")
            ic.create_rectangle(7 * p, 16 * p, 15 * p, 18 * p, fill=color, outline="")
        elif kind == "screen":         # a monitor on a stand
            ic.create_rectangle(2 * p, 2 * p, 20 * p, 14 * p, outline=color, width=2 * p)
            ic.create_rectangle(10 * p, 14 * p, 12 * p, 17 * p, fill=color, outline="")
            ic.create_rectangle(6 * p, 17 * p, 16 * p, 19 * p, fill=color, outline="")
        else:
            ic.create_oval(5 * p, 4 * p, 17 * p, 16 * p, outline=color, width=2.5 * p)
            for a in range(0, 360, 45):
                import math
                x, y = 11 * p + 8 * p * math.cos(math.radians(a)), 10 * p + 8 * p * math.sin(math.radians(a))
                ic.create_line(11 * p + 5.5 * p * math.cos(math.radians(a)), 10 * p + 5.5 * p * math.sin(math.radians(a)),
                               x, y, fill=color, width=2.5 * p)
            ic.create_oval(9 * p, 8 * p, 13 * p, 12 * p, fill=SIDE, outline="")

    def nav_hover(self, name, on):
        if name != getattr(self, "view", None) and not (name == "Home" and self.view == "Test settings"):
            self.nav[name][1].configure(fg=TEXT if on else MUTED)
            self.draw_icon(name, TEXT if on else MUTED)

    def go(self, name):
        if name == "Leaderboard":
            webbrowser.open(upload.PAGE_URL)
            return
        self.view = name
        self.toggle_account(False)
        for n, (ic, lb, line, _k) in self.nav.items():
            on = n == name or (name == "Test settings" and n == "Home")
            lb.configure(fg=ACCENT if on else MUTED)
            line.configure(bg=ACCENT if on else SIDE)
            self.draw_icon(n, ACCENT if on else MUTED)
        # fill the page while it's still hidden, then show it whole: raising it first showed half of the
        # old page and half of the new one while it was being rebuilt
        if name == "Home":
            self.show_steps()
        if name == "Tune":
            self.sweep_page.refresh()
        if name == "Results":
            self.refresh_results()
        elif name == "Test settings" and not getattr(self, "settings_shown", False):
            self.settings_shown = True
            self.show_page(self.page if getattr(self, "page", None) else "Main")
        self.update_idletasks()
        self.views[name].tkraise()

    # ---------- the guided steps ----------
    def journey_state(self):
        runs = history()
        a = account.load()
        if PREVIEW_NEW:     # as if new: only what's done since the app started counts
            runs = [r for r in runs if Path(r.get("_file", "")).exists()
                    and Path(r["_file"]).stat().st_mtime > self.started_at]
            a = {"screen_set": self.pv.get("screen_set"), "improved": self.pv.get("improved"),
                 "retest_due": self.pv.get("retest_due")}
            return {"signed_in": bool((account.discord() or {}).get("token")), "screen_set": a["screen_set"],
                    "runs": len(runs), "mine_runs": sum(1 for r in runs if is_mine(r)),
                    "improved": a["improved"], "retest_due": a["retest_due"],
                    "submitted": any(r.get("_submitted") for r in runs),
                    "who": limited_by(runs[0]) if runs else "–"}
        return {"signed_in": bool((account.discord() or {}).get("token")), "screen_set": a.get("screen_set"),
                "runs": len(runs), "mine_runs": sum(1 for r in runs if is_mine(r)),
                "improved": a.get("improved") or bool(estimate.saved_profiles()),
                "retest_due": a.get("retest_due"), "submitted": any(r.get("_submitted") for r in runs),
                "who": limited_by(runs[0]) if runs else "–"}

    def show_steps(self):
        """Home's step row, in place of the scene notes until the needed steps are done."""
        if not hasattr(self, "steps_card"):
            return
        st = self.journey_state()
        if journey.finished(st) and not account.load().get("show_steps"):
            self.steps_card.grid_forget()
            self.home_more.grid(row=1, column=0, sticky="ew", pady=(_px(18), 0))
            return
        self.home_more.grid_forget()
        c = self.steps_card
        c.grid(row=1, column=0, sticky="nsew", pady=(_px(18), 0))
        for w in c.winfo_children():
            w.destroy()
        d, now = journey.done(st), journey.current(st)
        head = tk.Frame(c, bg=CARD)
        head.pack(fill="x", padx=_px(20), pady=(_px(14), _px(8)))
        tk.Label(head, text="YOUR STEPS", font=tkfont(10, "bold"), fg=DIM, bg=CARD).pack(side="left")
        if journey.finished(st):
            hide = tk.Label(head, text="Hide", font=tkfont(10, "bold"), fg=MUTED, bg=CARD, cursor="hand2")
            hide.pack(side="right")
            hide.bind("<Button-1>", lambda e: (account.save(show_steps=False), self.show_steps()))
        else:
            tk.Label(head, text="Click a step to do it", font=tkfont(10), fg=DIM, bg=CARD).pack(side="right")
        row = tk.Frame(c, bg=CARD)
        row.pack(fill="x", padx=_px(14), pady=(0, _px(16)))
        for i, (key, title, sub, optional) in enumerate(journey.STEPS):
            row.grid_columnconfigure(i, weight=1, uniform="steps")
            on, ok = key == now, d[key]
            border = ACCENT if on else CARD2
            t = ctk.CTkFrame(row, fg_color=CARD2, corner_radius=10, border_width=2, border_color=border, height=78)
            t.grid(row=0, column=i, sticky="nsew", padx=_px(5))
            t.pack_propagate(False)
            mark = f"✓  {i + 1}" if ok else (f"{i + 1}  ·  now" if on else str(i + 1))
            a = tk.Label(t, text=mark, font=tkfont(11, "bold"), fg=GOOD if ok else ACCENT if on else DIM, bg=CARD2)
            a.pack(anchor="w", padx=_px(12), pady=(_px(9), 0))
            b = tk.Label(t, text=title, font=tkfont(13, "bold"), fg=TEXT if (ok or on) else MUTED, bg=CARD2)
            b.pack(anchor="w", padx=_px(12))
            info = self.step_info(key, ok) or sub
            cl = tk.Label(t, text=info, font=tkfont(10), fg=MUTED if (ok or on) else DIM, bg=CARD2, anchor="w",
                          justify="left", wraplength=_px(120))
            cl.pack(anchor="w", padx=_px(12))
            for w in (t, a, b, cl):
                w.bind("<Button-1>", lambda e, k=key: self.do_step(k))
                w.configure(cursor="hand2")

    def show_guide_again(self):
        account.save(show_steps=True)
        self.go("Home")
        WelcomeWindow(self)

    def step_info(self, key, ok):
        if not ok:
            return ""
        if key == "signin":
            return (account.discord() or {}).get("name") or "signed in"
        if key == "screen":
            return self.mode_menu.get()
        return {"bench": "done", "improve": "done", "share": "on the leaderboard"}[key]

    def do_step(self, key):
        if key == "signin":
            if (account.discord() or {}).get("token"):
                self.toggle_account(True)
            else:
                self.sign_in()
        elif key == "screen":
            self.flash(self.mode_menu)
            account.save(screen_set=True)
            self.pv["screen_set"] = True
            self.show_steps()
        elif key == "bench":
            self.ready_mine()
        elif key == "improve":
            self.go("Tune")
        elif key == "share":
            self.go("Results")

    def ready_mine(self):
        """Pick My settings on the user's own screens and point at Run."""
        own = engine.screen_setup()
        lbl = next((l for l, k in self.MODES.items() if k == own), None) if own and engine.standard_fits(own) else None
        lbl = lbl or next((l for l, k in self.MODES.items() if k == "mine"), None)
        if lbl and not self.run_obj:
            self.mode_menu.set(lbl)
            self.mode_changed(lbl)
            self.pick_preset(presets.MINE)
        self.go("Home")
        self.flash(self.run_btn)

    def flash(self, w, n=6):
        """Draw the eye to a widget: its border blinks in the accent colour a few times."""
        try:
            if isinstance(w, ctk.CTkButton):
                c0 = w.cget("fg_color")
                w.configure(fg_color=ACCENT_HOVER if n % 2 else c0)
                if n > 0:
                    self.after(220, lambda: (w.configure(fg_color=c0), self.flash(w, n - 1) if n > 1 else None))
                return
            c0 = w.cget("highlightbackground") if "highlightbackground" in w.keys() else None
            w.configure(highlightthickness=2, highlightbackground=ACCENT if n % 2 else CARD)
            if n > 0:
                self.after(220, lambda: self.flash(w, n - 1))
            else:
                w.configure(highlightthickness=0, highlightbackground=c0 or CARD)
        except tk.TclError:
            pass

    def next_action(self, action):
        if action == "bench":
            self.ready_mine()
        elif action == "retest":
            self.ready_mine()
        elif action == "improve":
            self.go("Tune")
        elif action == "share":
            self.submit()

    def show_next_btn(self):
        """Results' orange button: the next step when there is one, else Run again."""
        nxt = journey.next_step(self.journey_state())
        labels = {"bench": "Run my first benchmark", "retest": "Benchmark my new settings",
                  "improve": "Next: improve my fps  ›"}
        if nxt and nxt[1] in labels:
            self.next_btn.configure(text=labels[nxt[1]], command=lambda a=nxt[1]: self.next_action(a))
        else:
            self.next_btn.configure(text="Run again", command=self.run_again)

    # ---------- Home ----------
    def card(self, parent, **kw):
        kw = {"fg_color": CARD, "corner_radius": 16, "border_width": 1, "border_color": LINE, **kw}
        return ctk.CTkFrame(parent, **kw)

    def build_home(self, home):
        home.grid_columnconfigure(0, weight=1)
        home.grid_rowconfigure(0, weight=1)
        left = tk.Frame(home, bg=BG)
        left.grid(row=0, column=0, sticky="nsew", padx=(0, _px(20)))
        left.grid_columnconfigure(0, weight=1)

        # the scene, big, with the picker under it
        sc = self.card(left, fg_color="#101a22")
        sc.grid(row=0, column=0, sticky="ew")
        sc.grid_columnconfigure(1, weight=1)
        self.scene_pic = ctk.CTkLabel(sc, text="")
        self.scene_pic.grid(row=0, column=0, padx=(26, 26), pady=(26, 18), sticky="nw")
        info = tk.Frame(sc, bg="#101a22")
        info.grid(row=0, column=1, sticky="nw", pady=(_px(30), 0))
        tk.Label(info, text="SCENE", font=tkfont(11, "bold"), fg="#4fd1e8", bg="#101a22").pack(anchor="w")
        self.scene_title = tk.Label(info, text="", font=tkfont(34, "bold"), fg=TEXT, bg="#101a22", justify="left",
                                    anchor="w")
        self.scene_title.pack(anchor="w", pady=(_px(2), 0))
        self.scene_track = tk.Label(info, text="", font=tkfont(13), fg=MUTED, bg="#101a22", anchor="w")
        self.scene_track.pack(anchor="w", pady=(_px(10), _px(18)))
        facts = tk.Frame(info, bg="#101a22")
        facts.pack(anchor="w", fill="x")
        self.facts = {}
        for i, k in enumerate(("CARS", "LENGTH", "WEATHER")):
            f = tk.Frame(facts, bg="#101a22")
            f.grid(row=i // 2, column=i % 2, sticky="w", padx=(0, _px(60)), pady=(0, _px(14)))
            tk.Label(f, text=k, font=tkfont(10, "bold"), fg=DIM, bg="#101a22").pack(anchor="w")
            self.facts[k] = tk.Label(f, text="–", font=tkfont(15, "bold" if k != "WEATHER" else "normal"), fg=TEXT,
                                     bg="#101a22")
            self.facts[k].pack(anchor="w")
        pick = tk.Frame(sc, bg="#101a22")
        pick.grid(row=1, column=0, columnspan=2, sticky="ew", padx=_px(26), pady=(0, _px(24)))
        tk.Label(pick, text="PICK A SCENE", font=tkfont(10, "bold"), fg=DIM, bg="#101a22").pack(anchor="w")
        self.scene_picker = tk.Frame(pick, bg="#101a22")
        self.scene_picker.pack(anchor="w", pady=(_px(8), 0))

        # under the scene: what it puts your PC through, and how your runs on it went
        more = self.home_more = tk.Frame(left, bg=BG)
        more.grid(row=1, column=0, sticky="ew", pady=(_px(18), 0))
        self.steps_card = self.card(left)
        more.grid_columnconfigure(0, weight=1, uniform="more")
        more.grid_columnconfigure(1, weight=1, uniform="more")
        tests = self.card(more)
        tests.grid(row=0, column=0, sticky="nsew", padx=(0, _px(9)))
        tk.Label(tests, text="WHAT THIS SCENE TESTS", font=tkfont(10, "bold"), fg=DIM, bg=CARD).pack(
            anchor="w", padx=_px(20), pady=(_px(16), _px(6)))
        self.scene_tests = tk.Frame(tests, bg=CARD)
        self.scene_tests.pack(fill="x", padx=_px(20))
        tk.Label(tests, text="Worst case: real races usually run faster.",
                 font=tkfont(11, "bold"), fg="#f5b942", bg=CARD, anchor="w", justify="left",
                 wraplength=_px(290)).pack(fill="x", padx=_px(20), pady=(_px(8), _px(16)))
        mine = self.card(more)
        mine.grid(row=0, column=1, sticky="nsew", padx=(_px(9), 0))
        tk.Label(mine, text="YOUR BEST ON THIS SCENE", font=tkfont(10, "bold"), fg=DIM, bg=CARD).pack(
            anchor="w", padx=_px(20), pady=(_px(16), _px(6)))
        self.scene_runs = tk.Frame(mine, bg=CARD)
        self.scene_runs.pack(fill="x", padx=_px(20))
        self.scene_runs_foot = tk.Label(mine, text="", font=tkfont(11), fg=MUTED, bg=CARD, anchor="w",
                                        cursor="hand2")
        self.scene_runs_foot.pack(fill="x", padx=_px(20), pady=(_px(8), _px(16)))
        self.scene_runs_foot.bind("<Button-1>", lambda e: self.go("Results"))

        # account: Discord, this PC's name, the PCs that have run (the leaderboard shows the Discord name).
        # It drops down from the name in the top right corner.
        ac = self.account_menu = self.card(self, width=380)
        ac.grid_columnconfigure(1, weight=1)
        self.ac_avatar = tk.Canvas(ac, width=_px(48), height=_px(48), bg=CARD, highlightthickness=0)
        self.ac_avatar.grid(row=0, column=0, sticky="n", padx=(_px(20), _px(14)), pady=(_px(20), 0))
        who = tk.Frame(ac, bg=CARD)
        who.grid(row=0, column=1, sticky="w", padx=(0, _px(20)), pady=(_px(20), 0))
        self.ac_title = tk.Label(who, text="", font=tkfont(14, "bold"), fg=TEXT, bg=CARD, anchor="w")
        self.ac_title.pack(anchor="w")
        self.ac_sub = tk.Label(who, text="", font=tkfont(12), fg=MUTED, bg=CARD, anchor="w", justify="left",
                               wraplength=_px(230))
        self.ac_sub.pack(anchor="w")
        self.ac_btn = ctk.CTkButton(who, text="Sign in with Discord", width=170, height=32, corner_radius=8,
                                    font=font(12, "bold"), fg_color="#5865F2", hover_color="#4752c4",
                                    command=self.sign_in)
        self.ac_btn.pack(anchor="w", pady=(_px(8), 0))
        tk.Frame(ac, bg=LINE, height=1).grid(row=1, column=0, columnspan=2, sticky="ew", padx=_px(20), pady=_px(16))
        fields = tk.Frame(ac, bg=CARD)
        fields.grid(row=2, column=0, columnspan=2, sticky="w", padx=_px(20), pady=(0, _px(18)))
        for col, (label, attr, val, hint) in enumerate((
                ("THIS PC'S NAME", "pc_entry", account.pc_name(), "e.g. SimRig"),)):
            f = tk.Frame(fields, bg=CARD)
            f.grid(row=0, column=col, sticky="w", padx=(0 if col == 0 else _px(12), 0))
            tk.Label(f, text=label, font=tkfont(10, "bold"), fg=DIM, bg=CARD).pack(anchor="w")
            e = ctk.CTkEntry(f, width=220, height=34, font=font(13), fg_color=CARD2, border_color=LINE,
                             text_color=TEXT, placeholder_text=hint)
            if val:
                e.insert(0, val)
            e.pack(anchor="w", pady=(_px(4), 0))
            e.bind("<FocusOut>", lambda ev: self.save_account())
            e.bind("<Return>", lambda ev: self.save_account())
            setattr(self, attr, e)
        self.pcs = tk.Label(fields, text="", font=tkfont(11), fg=MUTED, bg=CARD, justify="left", anchor="w",
                            wraplength=_px(320))
        self.pcs.grid(row=1, column=0, columnspan=2, sticky="w", pady=(_px(8), 0))
        self.show_account()

        # run panel: screen, then preset, then run
        right = self.card(home, width=430)
        right.grid(row=0, column=1, sticky="nsew")
        right.pack_propagate(False)
        sh = tk.Frame(right, bg=CARD)
        sh.pack(fill="x", padx=_px(22), pady=(_px(20), _px(6)))
        tk.Label(sh, text="1. SCREEN", font=tkfont(10, "bold"), fg=DIM, bg=CARD).pack(side="left")
        adv = tk.Label(sh, text="Advanced: test settings ›", font=tkfont(10, "bold"), fg=MUTED, bg=CARD, cursor="hand2")
        adv.pack(side="right")
        adv.bind("<Button-1>", lambda e: self.go("Test settings"))
        adv.bind("<Enter>", lambda e: adv.configure(fg=ACCENT))
        adv.bind("<Leave>", lambda e: adv.configure(fg=MUTED))
        self.mode_menu = ScreenTiles(right, self.MODES, self.OWN_SHORT,
                                     {"card": CARD, "tile": CARD2, "on_bg": "#241a16", "accent": ACCENT, "text": TEXT,
                                      "muted": MUTED, "dim": DIM, "font": tkfont(10, "bold")},
                                     self.mode_changed, fits=lambda k: k not in engine.STANDARDS or engine.standard_fits(k))
        self.mode_menu.modes_source = lambda: self.MODES
        own = engine.screen_setup()
        start_mode = next((lbl for lbl, k in self.MODES.items() if k == own), None) \
            if own and engine.standard_fits(own) else None
        start_mode = start_mode or self.DEFAULT_MODE
        self.mode_menu.set(start_mode)
        self.mode_menu.pack(fill="x", padx=_px(19))
        note_box = tk.Frame(right, bg=CARD, height=_px(36))
        note_box.pack(fill="x", padx=_px(22), pady=(_px(4), 0))
        note_box.pack_propagate(False)
        self.mode_note = ctk.CTkLabel(note_box, text="", font=font(11), text_color=MUTED, justify="left", anchor="nw",
                                      wraplength=370, fg_color=CARD)
        self.mode_note.pack(fill="both", expand=True)
        ph = tk.Frame(right, bg=CARD)
        ph.pack(fill="x", padx=_px(22), pady=(_px(8), _px(6)))
        tk.Label(ph, text="2. PRESET", font=tkfont(10, "bold"), fg=DIM, bg=CARD).pack(side="left")
        tk.Label(ph, text="Your latest run on this scene and screen", font=tkfont(10), fg=DIM, bg=CARD).pack(side="right")
        self.preset_rows = {}
        for p in presets.all_presets() + [presets.mine()]:
            self.preset_rows[p["key"]] = self.preset_row(right, p)
        self.sweep_picked = False
        self.sweep_row = self.sweep_preset_row(right)
        self.kind = tk.Label(right, text="", font=tkfont(11), fg=MUTED, bg=CARD, anchor="w", justify="left",
                             wraplength=_px(380), cursor="hand2")
        self.kind.pack(fill="x", padx=_px(22), pady=(_px(2), 0))
        self.kind.bind("<Button-1>", lambda e: self.go("Test settings"))
        runrow = tk.Frame(right, bg=CARD)            # Run and Stop share a row, so the panel fits a small window
        runrow.pack(fill="x", padx=_px(22), pady=(_px(8), 0))
        self.stop_btn = ctk.CTkButton(runrow, text="Stop\n" + STOP_KEY, width=110, height=52, font=font(11),
                                      fg_color=CARD2, hover_color=LINE, text_color=MUTED, state="disabled",
                                      command=self.stop, corner_radius=10)
        self.stop_btn.pack(side="right", padx=(_px(8), 0))
        self.run_btn = ctk.CTkButton(runrow, text="▶  Run Medium", height=52, corner_radius=10, font=font(17, "bold"),
                                     fg_color=ACCENT, hover_color=ACCENT_HOVER, text_color="#ffffff", command=self.start)
        self.run_btn.pack(side="left", fill="x", expand=True)
        self.overlay_var = tk.BooleanVar(value=True)
        self.overlay_sw = ctk.CTkSwitch(right, text="Show overlay with progress and PC stats", variable=self.overlay_var,
                      font=font(12), text_color=MUTED, progress_color=ACCENT, switch_width=36, switch_height=18,
                      fg_color=LINE, bg_color=CARD)
        self.overlay_sw.pack(anchor="w", padx=_px(22), pady=(_px(6), 0))
        self.status_box = status_box = tk.Frame(right, bg=CARD)          # grows with the message
        status_box.pack(fill="x", padx=_px(22), pady=(_px(8), _px(4)))
        self.status = ctk.CTkLabel(status_box, text="Ready.", font=font(12, "bold"), text_color=TEXT, wraplength=370,
                                   justify="left", anchor="sw", fg_color=CARD)
        self.status.pack(fill="both", expand=True)
        # how far the run has got: only shown while a benchmark runs
        self.prog_box = tk.Frame(right, bg=CARD)
        head = tk.Frame(self.prog_box, bg=CARD)
        head.pack(fill="x")
        tk.Label(head, text="RUN PROGRESS", font=tkfont(10, "bold"), fg=DIM, bg=CARD).pack(side="left")
        self.prog_pct = tk.Label(head, text="0%", font=tkfont(10, "bold"), fg=MUTED, bg=CARD)
        self.prog_pct.pack(side="right")
        self.bar = ctk.CTkProgressBar(self.prog_box, height=6, progress_color=ACCENT, fg_color=CARD2)
        self.bar.set(0)
        self.bar.pack(fill="x", pady=(_px(4), 0))
        self.mode_changed(start_mode)
        self.draw_scenes()

    def preset_row(self, parent, p):
        color = pcolor(p["name"], MUTED)
        row = ctk.CTkFrame(parent, fg_color=CARD2, corner_radius=10, border_width=2, border_color=CARD2, height=46)
        row.pack(fill="x", padx=_px(22), pady=(0, _px(4)))
        row.pack_propagate(False)
        inner = tk.Frame(row, bg=CARD2)
        inner.pack(fill="both", expand=True, padx=_px(14), pady=_px(2))
        dot = tk.Canvas(inner, width=_px(10), height=_px(10), bg=CARD2, highlightthickness=0)
        dot.create_oval(0, 0, _px(10), _px(10), fill=color, outline="")
        dot.pack(side="left")
        name = tk.Label(inner, text=p["name"], font=tkfont(14, "bold"), fg=TEXT, bg=CARD2)
        name.pack(side="left", padx=(_px(10), 0))
        r = tk.Frame(inner, bg=CARD2)
        r.pack(side="right")
        top = tk.Frame(r, bg=CARD2)
        top.pack(anchor="e")
        fps = tk.Label(top, text="", font=tkfont(19, "bold"), fg=TEXT, bg=CARD2)
        fps.pack(side="left")
        unit = tk.Label(top, text="", font=tkfont(11), fg=MUTED, bg=CARD2)
        unit.pack(side="left", padx=(_px(3), 0), pady=(_px(6), 0))
        sub = tk.Label(r, text="", font=tkfont(11), fg=MUTED, bg=CARD2)
        sub.pack(anchor="e")
        parts = (row, inner, dot, name, r, top, fps, unit, sub)
        for w in parts:
            w.bind("<Button-1>", lambda e, k=p["key"]: self.pick_preset(k))
            w.configure(cursor="hand2")
        return {"row": row, "fps": fps, "unit": unit, "sub": sub, "parts": parts, "name": p["name"]}

    SWEEP_BG, SWEEP_ON = "#1d2233", "#26203a"

    def sweep_preset_row(self, parent):
        """Full sweep as the last 'preset': stands out, and Run then starts it."""
        bg = self.SWEEP_BG
        row = ctk.CTkFrame(parent, fg_color=bg, corner_radius=10, border_width=2, border_color=BLUE, height=50)
        row.pack(fill="x", padx=_px(22), pady=(_px(2), _px(4)))
        row.pack_propagate(False)
        inner = tk.Frame(row, bg=bg)
        inner.pack(fill="both", expand=True, padx=_px(14), pady=_px(2))
        left = tk.Frame(inner, bg=bg)
        left.pack(side="left")
        name = tk.Label(left, text="Full sweep", font=tkfont(14, "bold"), fg=TEXT, bg=bg)
        name.pack(anchor="w")
        what = tk.Label(left, text="Measures every setting on your PC", font=tkfont(11), fg=MUTED, bg=bg)
        what.pack(anchor="w")
        r = tk.Frame(inner, bg=bg)
        r.pack(side="right")
        big = tk.Label(r, text="about 3 h", font=tkfont(17, "bold"), fg=TEXT, bg=bg)
        big.pack(anchor="e")
        sub = tk.Label(r, text="hands-off", font=tkfont(11), fg=MUTED, bg=bg)
        sub.pack(anchor="e")
        parts = (row, inner, left, name, what, r, big, sub)
        for w in parts:
            w.bind("<Button-1>", lambda e: self.pick_sweep())
            w.configure(cursor="hand2")
        return {"row": row, "parts": parts, "sub": sub}

    def pick_sweep(self):
        if self.run_obj or getattr(self, "sweep_busy", False):
            return
        self.sweep_picked = True
        self.show_presets()

    def draw_scene_info(self):
        """Fill the two cards under the scene: what it tests, and your best run on it on each screen test."""
        if not hasattr(self, "scene_tests"):
            return
        for box in (self.scene_tests, self.scene_runs):
            for w in box.winfo_children():
                w.destroy()
        for line in scene_traits(self.scene):
            tk.Label(self.scene_tests, text="•  " + line, font=tkfont(12), fg=TEXT, bg=CARD, anchor="w",
                     justify="left", wraplength=_px(290)).pack(fill="x", pady=(0, _px(3)))
        best, count, last = scene_bests(history(), self.scene["id"])
        if not best:
            tk.Label(self.scene_runs, text="No runs on this scene yet. Your best on each screen test shows here.",
                     font=tkfont(12), fg=MUTED, bg=CARD, anchor="w", justify="left", wraplength=_px(290)).pack(fill="x")
            self.scene_runs_foot.configure(text="")
            return
        for screen, r in best[:4]:
            row = tk.Frame(self.scene_runs, bg=CARD)
            row.pack(fill="x", pady=(0, _px(3)))
            tk.Label(row, text=screen, font=tkfont(12), fg=TEXT, bg=CARD).pack(side="left")
            tk.Label(row, text=f"{r['score']['avg_fps']:.1f} fps", font=tkfont(12, "bold"), fg=TEXT, bg=CARD).pack(side="right")
            tk.Label(row, text=preset_name(r), font=tkfont(11), fg=MUTED, bg=CARD).pack(side="right", padx=(0, _px(10)))
        self.scene_runs_foot.configure(text=f"{count} run{'s' if count != 1 else ''}, last on {run_day(last)}.  All in Results ›")

    def pick_preset(self, key):
        if self.run_obj:
            return
        self.sweep_picked = False
        self.load_preset(key)

    def show_presets(self):
        """Each preset row: the latest run on this scene and screen test, and which one is picked."""
        if not getattr(self, "preset_rows", None):
            return
        mode = self.MODES[self.mode_menu.get()]
        if mode == "mine":
            mode = engine.own_standard() or "mine"
        runs = [r for r in history() if r.get("replay") == self.scene["id"] and run_screen_key(r) == mode]
        kind = self.run_kind()
        for key, w in self.preset_rows.items():
            name = w["name"]
            mine = [r for r in runs if preset_name(r) == name]
            if mine:
                r = mine[0]
                w["fps"].configure(text=score.fmt(score.scores(r["score"])["score"]))
                w["unit"].configure(text="score")
                w["sub"].configure(text=f"{r['score']['avg_fps']:.1f} fps · 1% low {r['score'].get('low1_fps', 0):.1f} · "
                                        f"{run_day(r)} · "
                                        f"{len(mine)} run{'s' if len(mine) > 1 else ''}")
            else:
                w["fps"].configure(text="")
                w["unit"].configure(text="")
                w["sub"].configure(text="Not run yet")
            on = key == self.base["key"] and not getattr(self, "sweep_picked", False)
            w["row"].configure(border_color=ACCENT if on else CARD2, fg_color="#241a16" if on else CARD2)
            for part in w["parts"][1:]:
                part.configure(bg="#241a16" if on else CARD2)
        sw = getattr(self, "sweep_row", None)
        if sw:
            on = getattr(self, "sweep_picked", False)
            bg = self.SWEEP_ON if on else self.SWEEP_BG
            sw["row"].configure(fg_color=bg, border_color=ACCENT if on else BLUE)
            for part in sw["parts"][1:]:
                part.configure(bg=bg)
            p = estimate.latest_profile()
            try:
                import datetime
                last = datetime.datetime.strptime(p["sweep"][:10], "%Y-%m-%d").strftime("%b %d").replace(" 0", " ")
                sw["sub"].configure(text=f"hands-off · last {last}")
            except (TypeError, KeyError, ValueError):
                sw["sub"].configure(text="hands-off")
        n = self.n_changed()
        # the note under the presets only when it says something the rows don't
        quiet = getattr(self, "sweep_picked", False) or (self.base["key"] == presets.MINE and not n)
        if quiet:
            self.kind.pack_forget()
        elif not self.kind.winfo_ismapped():
            self.kind.pack(fill="x", padx=_px(22), pady=(_px(2), 0), before=self.run_btn.master)
        if getattr(self, "sweep_picked", False):
            if not self.run_obj:
                self.run_btn.configure(text="▶  Start full sweep")
            self.draw_scene_info()
            return
        if self.base["key"] == presets.MINE:
            self.kind.configure(text="Your own settings, as they are in iRacing (never changed)."
                                     + (f" {n} changed in Test settings." if n else ""), fg=pcolor("My settings"))
        elif kind == "Custom":
            self.kind.configure(text=f"Custom: {n} setting{'s' if n != 1 else ''} changed from {self.base['name']} in "
                                     "Test settings. Listed as Custom on the leaderboard.", fg=ACCENT)
        else:
            self.kind.configure(text="Change single settings in Test settings.  Compare all presets in Results ›", fg=MUTED)
        if not self.run_obj:
            self.run_btn.configure(text=f"▶  Run {kind}")
        self.draw_scene_info()

    # ---------- account ----------
    def save_account(self):
        account.save(pc_name=self.pc_entry.get().strip()[:32])
        self.show_account()

    def show_account(self):
        dc = account.discord()
        pc = account.pc_name()
        name = dc["name"] if dc else "Not signed in"
        for cv, size, bg in ((self.ac_avatar, 48, CARD), (self.chip_avatar, 36, SIDE)):
            cv.delete("all")
            s = _px(size)
            cv.create_oval(1, 1, s - 1, s - 1, fill="#5865F2" if dc else CARD2, outline="")
            ini = "".join(w[0] for w in name.split()[:2]).upper() if dc else "?"
            cv.create_text(s / 2, s / 2, text=ini, fill="#ffffff" if dc else MUTED, font=tkfont(int(size * 0.36), "bold"))
            pic = self.avatar_pic(s) if dc else None
            if pic:
                cv.create_image(s / 2, s / 2, image=pic)
        if dc and not self.avatar_src:
            self.fetch_avatar(dc)
        if dc:
            self.ac_title.configure(text=f"Signed in as {dc['name']}")
            self.ac_sub.configure(text="Your runs from every PC are tied to your Discord account.")
            self.ac_btn.configure(text="Sign out", fg_color=CARD2, hover_color=LINE, text_color=MUTED,
                                  command=self.sign_out)
        else:
            self.ac_title.configure(text="Not signed in")
            self.ac_sub.configure(text="Sign in with Discord to tie your runs from every PC to you on the leaderboard.")
            self.ac_btn.configure(text="Sign in with Discord", fg_color="#5865F2", hover_color="#4752c4",
                                  text_color="#ffffff", command=self.sign_in)
        self.chip_name.configure(text=name)
        self.chip_sub.configure(text=(f"● Discord · on {pc}  ▼" if dc else "Click to sign in  ▼"), fg=MUTED)
        others = sorted({r.get("pc_name") for r in history() if r.get("pc_name") and r.get("pc_name") != pc})
        self.pcs.configure(text=f"Your PCs:  {pc} (this one)" + "".join(f",  {o}" for o in others))

    def avatar_pic(self, size):
        """The Discord picture cut to a circle, size px across, or None until it has been downloaded."""
        if not self.avatar_src:
            return None
        if size not in self.avatar_cache:
            from PIL import ImageDraw, ImageTk
            big = size * 4
            img = self.avatar_src.resize((big, big), Image.LANCZOS)
            mask = Image.new("L", (big, big), 0)
            ImageDraw.Draw(mask).ellipse((0, 0, big - 1, big - 1), fill=255)
            img.putalpha(mask)
            self.avatar_cache[size] = ImageTk.PhotoImage(img.resize((size, size), Image.LANCZOS))
        return self.avatar_cache[size]

    def fetch_avatar(self, dc):
        """Download the Discord picture once (kept next to the account file), then redraw."""
        url = dc.get("avatar_url") or ""
        if not url and str(dc.get("id") or "").isdigit():
            url = f"https://cdn.discordapp.com/embed/avatars/{(int(dc['id']) >> 22) % 6}.png"   # Discord's default
        if not url:
            return
        cache = account.FILE.parent / "avatar.png"
        tag = account.FILE.parent / "avatar.url"

        def work():
            try:
                if not (cache.exists() and tag.exists() and tag.read_text() == url):
                    import urllib.request
                    req = urllib.request.Request(url + ("&" if "?" in url else "?") + "size=128",
                                                 headers={"User-Agent": "iRacingBenchmark"})
                    with urllib.request.urlopen(req, timeout=15) as r:
                        cache.write_bytes(r.read())
                    tag.write_text(url)
                self.q.put({"avatar": Image.open(cache).convert("RGBA")})
            except Exception:
                pass
        threading.Thread(target=work, daemon=True).start()

    def sign_in(self):
        try:
            state = login.start()
        except Exception as e:
            messagebox.showerror("Discord", f"Couldn't open the sign-in page: {e}")
            return
        self.ac_sub.configure(text="Finish signing in in your browser: click Continue with Discord, then Authorize.")
        self.ac_btn.configure(state="disabled", text="Waiting for Discord...")

        def work():
            try:
                dc = login.wait(state)
                self.q.put({"login": "ok" if dc else "timeout"})
            except login.NotReady as e:
                self.q.put({"login": "off", "why": str(e)})
        threading.Thread(target=work, daemon=True).start()

    def signed_in(self, s):
        self.ac_btn.configure(state="normal")
        if s["login"] == "off":
            messagebox.showinfo("Discord", "Discord sign-in isn't switched on for the leaderboard yet. You can still "
                                "run and submit; your PC name goes with each result.")
        elif s["login"] == "timeout":
            self.log("Discord sign-in wasn't finished.")
        self.show_account()

    def sign_out(self):
        login.sign_out()
        self.avatar_src, self.avatar_cache = None, {}
        self.show_account()

    TEST_BLUE = "#4f8cff"

    def mode_banner(self, parent, test):
        """The strip that says whether a page only sets up test runs or changes the settings you race with."""
        color = self.TEST_BLUE if test else ACCENT
        box = tk.Frame(parent, bg=color)
        inner = tk.Frame(box, bg=CARD2)
        inner.pack(fill="both", expand=True, padx=(_px(4), 0))
        if test:
            head = "ONLY FOR BENCHMARK RUNS"
            body = "These settings are used for test runs. Your real iRacing settings are never changed here."
            link, dest = "Change the settings you race with: Tune ›", "Tune"
        else:
            head = "CHANGES YOUR REAL IRACING SETTINGS"
            body = "Applying changes the settings you race with. Your file is backed up first, and Undo puts it back."
            link, dest = "Only try settings in a test run: Test settings ›", "Test settings"
        tk.Label(inner, text=head, font=tkfont(11, "bold"), fg=color, bg=CARD2, anchor="w").pack(
            fill="x", padx=_px(12), pady=(_px(8), 0))
        tk.Label(inner, text=body, font=tkfont(11), fg=TEXT, bg=CARD2, anchor="w", justify="left",
                 wraplength=_px(260 if not test else 640)).pack(fill="x", padx=_px(12))
        go = tk.Label(inner, text=link, font=tkfont(11, "bold"), fg=MUTED, bg=CARD2, anchor="w", cursor="hand2")
        go.pack(fill="x", padx=_px(12), pady=(_px(2), _px(8)))
        go.bind("<Button-1>", lambda e: self.go(dest))
        go.bind("<Enter>", lambda e: go.configure(fg=TEXT))
        go.bind("<Leave>", lambda e: go.configure(fg=MUTED))
        return box

    # ---------- Settings ----------
    def build_settings(self, page):
        page.grid_columnconfigure(0, weight=1)
        page.grid_rowconfigure(0, weight=1)
        mid = tk.Frame(page, bg=BG)
        mid.grid(row=0, column=0, sticky="nsew", padx=(0, _px(20)))
        gh = tk.Frame(mid, bg=BG)
        gh.pack(fill="x")
        back = tk.Label(gh, text="‹ Home", font=tkfont(13, "bold"), fg=MUTED, bg=BG, cursor="hand2")
        back.pack(side="left", padx=(0, _px(14)))
        back.bind("<Button-1>", lambda e: self.go("Home"))
        back.bind("<Enter>", lambda e: back.configure(fg=ACCENT))
        back.bind("<Leave>", lambda e: back.configure(fg=MUTED))
        tk.Label(gh, text="Test settings", font=tkfont(22, "bold"), fg=TEXT, bg=BG).pack(side="left")
        self.view_seg = ctk.CTkSegmentedButton(gh, values=["Main", "Advanced"], font=font(13, "bold"), height=32,
                                               selected_color=ACCENT, selected_hover_color=ACCENT_HOVER,
                                               unselected_color=CARD2, unselected_hover_color=LINE, fg_color=CARD2,
                                               command=self.show_view)
        self.view_seg.pack(side="right")
        self.adv_note = ctk.CTkLabel(gh, text="", font=font(12, "bold"), text_color=ACCENT)
        self.adv_note.pack(side="right", padx=(0, 10))
        self.mode_banner(mid, test=True).pack(fill="x", pady=(_px(8), _px(6)))
        self.est_total = ctk.CTkLabel(mid, text="", font=font(12, "bold"), text_color=MUTED, anchor="w")
        self.est_total.pack(fill="x", pady=(0, 6))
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
            self.pages[g] = sf
        for i, item in enumerate(options.MAIN_LAYOUT):
            if isinstance(item, tuple):
                ctk.CTkLabel(self.pages["Main"], text=item[0], font=font(11, "bold"), text_color=DIM, anchor="w"
                             ).grid(row=i, column=0, sticky="w", padx=4, pady=(14 if i else 2, 2))
        self.tab = options.GROUPS[0]
        self.view_seg.set("Main")
        self.main_note.pack(fill="both", expand=True)
        self.page = "Main"

        side = self.card(page, width=360)
        side.grid(row=0, column=1, sticky="nsew")
        side.pack_propagate(False)
        tk.Label(side, text="PRESET", font=tkfont(10, "bold"), fg=DIM, bg=CARD).pack(anchor="w", padx=_px(20), pady=(_px(20), _px(6)))
        self.preset_seg = ctk.CTkSegmentedButton(
            side, values=[p["name"] for p in presets.all_presets()] + ["My settings"], font=font(12, "bold"), height=34,
            selected_color=ACCENT, selected_hover_color=ACCENT_HOVER, unselected_color=CARD2,
            unselected_hover_color=LINE, fg_color=CARD2, command=lambda n: self.load_preset(presets.MINE if n == "My settings" else n.lower()))
        self.preset_seg.pack(fill="x", padx=_px(20))
        self.kind2 = tk.Label(side, text="", font=tkfont(12, "bold"), fg=GOOD, bg=CARD, anchor="w")
        self.kind2.pack(fill="x", padx=_px(20), pady=(_px(8), 0))
        prof = tk.Frame(side, bg=CARD)
        prof.pack(fill="x", padx=_px(20), pady=(_px(8), 0))
        for i, (t, c) in enumerate([("Load settings file", self.load_profile), ("Save settings file", self.save_profile)]):
            ctk.CTkButton(prof, text=t, height=30, font=font(12), fg_color=CARD2, hover_color=LINE, text_color=TEXT,
                          command=c).grid(row=0, column=i, sticky="ew", padx=(0 if i == 0 else 4, 0))
            prof.grid_columnconfigure(i, weight=1)
        ctk.CTkButton(side, text="Find settings for an fps goal  ›", height=34, font=font(13, "bold"), fg_color=CARD2,
                      hover_color=LINE, text_color=TEXT, command=lambda: self.go("Tune")).pack(
            fill="x", padx=_px(20), pady=(_px(22), 0))
        ctk.CTkButton(side, text="⇄  Make replay settings match in-car", height=32, font=font(12), fg_color=CARD2,
                      hover_color=LINE, text_color=TEXT, command=self.sync_replay).pack(fill="x", padx=_px(20),
                                                                                        pady=(_px(14), 0))
        tk.Label(side, text="Your own iRacing settings are backed up before a run and put back after it. "
                 "Community tool, not made or endorsed by iRacing.", font=tkfont(10), fg=DIM, bg=CARD,
                 wraplength=_px(310), justify="left").pack(side="bottom", anchor="w", padx=_px(20), pady=(0, _px(14)))

    # ---------- App ----------
    def build_app(self, page):
        """Settings for the app itself, kept apart from the benchmark's graphics settings."""
        page.grid_columnconfigure(0, weight=1)
        page.grid_rowconfigure(0, weight=1)
        left = tk.Frame(page, bg=BG)
        left.grid(row=0, column=0, sticky="nsew")
        tk.Label(left, text="App settings", font=tkfont(22, "bold"), fg=TEXT, bg=BG).pack(anchor="w")
        tk.Label(left, text="How the app finds iRacing and keeps its files. The benchmark's graphics are on Test settings.",
                 font=tkfont(12), fg=MUTED, bg=BG).pack(anchor="w", pady=(0, _px(14)))

        def row(title, sub, btn, cmd):
            c = self.card(left)
            c.pack(fill="x", pady=(0, _px(10)))
            c.grid_columnconfigure(0, weight=1)
            tk.Label(c, text=title, font=tkfont(14, "bold"), fg=TEXT, bg=CARD, anchor="w").grid(
                row=0, column=0, sticky="w", padx=_px(20), pady=(_px(14), 0))
            lb = tk.Label(c, text=sub, font=tkfont(12), fg=MUTED, bg=CARD, anchor="w", justify="left",
                          wraplength=_px(440))
            lb.grid(row=1, column=0, sticky="w", padx=_px(20), pady=(_px(2), _px(14)))
            ctk.CTkButton(c, text=btn, width=170, height=34, font=font(13, "bold"), fg_color=CARD2, hover_color=LINE,
                          text_color=TEXT, command=cmd).grid(row=0, column=1, rowspan=2, padx=_px(20))
            return lb

        self.app_folder = row("iRacing folder", "", "Change folder", self.change_iracing_folder)
        row("Results and analysis files", f"Every run's result and analysis zip: {engine.RESULTS}",
            "Open folder", self.open_results)
        row("Backups of your settings", "Your own iRacing settings are copied here before every run, "
            "and the first run keeps ORIGINAL_ copies that are never overwritten.", "Open folder", self.open_backups)
        row("Getting started", "The welcome guide and the steps on Home, shown again.", "Show again",
            self.show_guide_again)
        c = self.card(left)
        c.pack(fill="x", pady=(0, _px(10)))
        c.grid_columnconfigure(0, weight=1)
        tk.Label(c, text="Upload results automatically", font=tkfont(14, "bold"), fg=TEXT, bg=CARD, anchor="w").grid(
            row=0, column=0, sticky="w", padx=_px(20), pady=(_px(14), 0))
        tk.Label(c, text="Every finished run goes to the leaderboard without asking, while you're signed in with "
                 "Discord. It sends what Submit sends: your Discord name, PC name, hardware, settings and the names "
                 "of apps running during the test.", font=tkfont(12), fg=MUTED, bg=CARD, anchor="w", justify="left",
                 wraplength=_px(440)).grid(row=1, column=0, sticky="w", padx=_px(20), pady=(_px(2), _px(14)))
        self.auto_var = tk.BooleanVar(value=bool(account.load().get("auto_submit")))
        ctk.CTkSwitch(c, text="", variable=self.auto_var, width=50, progress_color=ACCENT, fg_color=LINE,
                      bg_color=CARD, command=lambda: account.save(auto_submit=self.auto_var.get())).grid(
            row=0, column=1, rowspan=2, padx=_px(20))
        tk.Label(left, text=f"iRacing Benchmark {engine.__version__}.  Community tool, not made or endorsed by iRacing.",
                 font=tkfont(11), fg=DIM, bg=BG).pack(anchor="w", pady=(_px(6), 0))
        self.show_app_folder()

        side = self.card(page, width=460)
        side.grid(row=0, column=1, sticky="nsew", padx=(_px(20), 0))
        side.pack_propagate(False)
        tk.Label(side, text="LOG", font=tkfont(10, "bold"), fg=DIM, bg=CARD).pack(anchor="w", padx=_px(20), pady=(_px(20), 0))
        tk.Label(side, text="What the app did this session. Useful if something goes wrong.", font=tkfont(11),
                 fg=MUTED, bg=CARD).pack(anchor="w", padx=_px(20), pady=(0, _px(8)))
        self.logbox = ctk.CTkTextbox(side, font=ctk.CTkFont(family="Consolas", size=11), fg_color=BG, text_color=MUTED,
                                     corner_radius=10, wrap="word")
        self.logbox.pack(fill="both", expand=True, padx=_px(20), pady=(0, _px(20)))
        self.logbox.configure(state="disabled")

    def show_app_folder(self):
        if inifile.found():
            self.app_folder.configure(text=f"Using {inifile.iracing_folder()}", fg=MUTED)
        else:
            self.app_folder.configure(text="Not found yet. Pick the folder that holds rendererDX11Monitor.ini.", fg=HOT)

    def change_iracing_folder(self):
        self.pick_iracing_folder()
        self.show_app_folder()

    def open_backups(self):
        d = engine.BACKUPS
        d.mkdir(parents=True, exist_ok=True)
        os.startfile(d)

    # ---------- Results ----------
    def build_results(self, page):
        page.grid_columnconfigure(2, weight=1)
        page.grid_rowconfigure(0, weight=1)
        # scene, then every preset and screen test you've run on it, to switch between
        nav = self.card(page, width=250)
        nav.grid(row=0, column=0, sticky="nsew", padx=(0, _px(20)))
        nav.pack_propagate(False)
        self.res_scene_pic = ctk.CTkLabel(nav, text="")
        self.res_scene_pic.pack(padx=18, pady=(18, 0))
        self.res_scene = tk.Label(nav, text="", font=tkfont(15, "bold"), fg=TEXT, bg=CARD, anchor="w")
        self.res_scene.pack(fill="x", padx=_px(18), pady=(_px(8), 0))
        tk.Label(nav, text="PRESET", font=tkfont(10, "bold"), fg=DIM, bg=CARD, anchor="w"
                 ).pack(fill="x", padx=_px(18), pady=(_px(12), _px(4)))
        self.res_presets = tk.Frame(nav, bg=CARD)
        self.res_presets.pack(fill="x", padx=_px(18))
        tk.Label(nav, text="SCREEN", font=tkfont(10, "bold"), fg=DIM, bg=CARD, anchor="w"
                 ).pack(fill="x", padx=_px(18), pady=(_px(12), _px(4)))
        self.res_screens = tk.Frame(nav, bg=CARD)
        self.res_screens.pack(fill="x", padx=_px(18))

        left = self.card(page, width=340)
        left.grid(row=0, column=1, sticky="nsew", padx=(0, _px(20)))
        left.pack_propagate(False)
        head = tk.Frame(left, bg=CARD)
        head.pack(fill="x", padx=_px(20), pady=(_px(16), 0))
        self.res_title = tk.Label(head, text="No runs yet", font=tkfont(22, "bold"), fg=TEXT, bg=CARD, anchor="w")
        self.res_title.pack(anchor="w")
        self.res_screen = tk.Label(head, text="", font=tkfont(14, "bold"), fg=TEXT, bg=CARD, anchor="w")
        self.res_screen.pack(anchor="w")
        self.res_sub = tk.Label(head, text="Run the benchmark from Home.", font=tkfont(11), fg=MUTED, bg=CARD,
                                anchor="w", justify="left", wraplength=_px(300))
        self.res_sub.pack(anchor="w")
        s = ctk.ScalingTracker.get_widget_scaling(self)
        self.gauge = charts.Gauge(left, CARD, _px(184), CARD2, ACCENT, TEXT, DIM, scale=s)
        self.gauge.pack(pady=(_px(8), 0))
        self.verdict = tk.Label(left, text="", font=tkfont(16, "bold"), fg=GOOD, bg=CARD)
        self.verdict.pack()
        self.verdict_sub = tk.Label(left, text="", font=tkfont(11), fg=MUTED, bg=CARD, wraplength=_px(290),
                                    justify="center")
        self.verdict_sub.pack()
        pts = tk.Frame(left, bg=CARD)
        pts.pack(fill="x", padx=_px(14), pady=(_px(4), 0))
        self.res_pts = {}
        for i, k in enumerate(("Score", "CPU score", "GPU score")):     # the lower of CPU and GPU is coloured
            f = tk.Frame(pts, bg=CARD)
            f.grid(row=0, column=i, sticky="ew")
            pts.grid_columnconfigure(i, weight=1)
            tk.Label(f, text=k, font=tkfont(11), fg=MUTED, bg=CARD).pack()
            self.res_pts[k] = tk.Label(f, text="–", font=tkfont(17 if k == "Score" else 14, "bold"), fg=TEXT, bg=CARD)
            self.res_pts[k].pack()
        tk.Frame(left, bg=LINE, height=1).pack(fill="x", padx=_px(20), pady=(_px(6), _px(6)))
        nums = tk.Frame(left, bg=CARD)
        nums.pack(fill="x", padx=_px(14))
        self.res_nums = {}
        # your own numbers only: league comparisons live on the leaderboard
        for i, k in enumerate(("1% low", "0.1% low", "CPU per frame", "GPU per frame")):
            f = tk.Frame(nums, bg=CARD)
            f.grid(row=i // 2, column=i % 2, sticky="ew", pady=(0, _px(6)))
            nums.grid_columnconfigure(i % 2, weight=1)
            tk.Label(f, text=k, font=tkfont(11), fg=MUTED, bg=CARD).pack()
            self.res_nums[k] = tk.Label(f, text="–", font=tkfont(17, "bold"), fg=TEXT, bg=CARD)
            self.res_nums[k].pack()
        bt = tk.Frame(left, bg=CARD)
        bt.pack(side="bottom", fill="x", padx=_px(20), pady=(0, _px(20)), before=head)   # buttons always fit
        bt.grid_columnconfigure((0, 1, 2), weight=1, uniform="bt")
        ctk.CTkButton(bt, text="History", height=40, font=font(13, "bold"), fg_color=CARD2, hover_color=LINE,
                      text_color=TEXT, command=lambda: HistoryWindow(self)).grid(row=0, column=0, sticky="ew", padx=(0, 4))
        ctk.CTkButton(bt, text="Ask an AI", height=40, font=font(13, "bold"), fg_color=CARD2, hover_color=LINE,
                      text_color=TEXT, command=self.ask_ai).grid(row=0, column=1, sticky="ew", padx=4)
        ctk.CTkButton(bt, text="Run again", height=40, font=font(13, "bold"), fg_color=CARD2, hover_color=LINE,
                      text_color=TEXT, command=self.run_again).grid(row=0, column=2, sticky="ew", padx=(4, 0))
        self.submit_btn = ctk.CTkButton(bt, text="Submit to leaderboard", height=40, font=font(14, "bold"), fg_color=BLUE,
                                        hover_color="#3d7fe8", state="disabled", command=self.submit)
        self.submit_btn.grid(row=1, column=0, columnspan=3, sticky="ew", pady=(_px(8), 0))
        self.next_btn = ctk.CTkButton(bt, text="Run again", height=40, font=font(14, "bold"), fg_color=ACCENT,
                                      hover_color=ACCENT_HOVER, text_color="#ffffff", command=self.run_again)
        self.next_btn.grid(row=2, column=0, columnspan=3, sticky="ew", pady=(_px(8), 0))

        right = self.card(page)
        right.grid(row=0, column=2, sticky="nsew")
        rh = tk.Frame(right, bg=CARD)
        rh.pack(fill="x", padx=_px(20), pady=(_px(18), 0))
        tk.Label(rh, text="Compare runs", font=tkfont(19, "bold"), fg=TEXT, bg=CARD).pack(side="left")
        tk.Label(rh, text="Your latest run of each preset. Click to show or hide.",
                 font=tkfont(11), fg=MUTED, bg=CARD).pack(side="left", padx=(_px(12), 0), pady=(_px(5), 0))
        r2 = tk.Frame(right, bg=CARD)
        r2.pack(fill="x", padx=_px(20), pady=(_px(10), 0))
        self.chips = tk.Frame(r2, bg=CARD)
        self.chips.pack(side="left")
        self.smooth_seg = ctk.CTkSegmentedButton(r2, values=["Off", "Light", "Heavy"], font=font(12), height=28,
                                                 selected_color=ACCENT, selected_hover_color=ACCENT_HOVER,
                                                 unselected_color=CARD2, unselected_hover_color=LINE, fg_color=CARD2,
                                                 command=lambda v: self.draw_compare())
        self.smooth_seg.set("Light")
        self.smooth_seg.pack(side="right")
        tk.Label(r2, text="Smoothing", font=tkfont(11), fg=MUTED, bg=CARD).pack(side="right", padx=(0, _px(8)))
        tk.Label(right, text="Frame rate over a measured pass", font=tkfont(11), fg=MUTED, bg=CARD, anchor="w"
                 ).pack(fill="x", padx=_px(20), pady=(_px(10), 0))
        self.fps_chart = charts.Lines(right, CARD, _px(250), scale=s)
        self.fps_chart.pack(fill="x", padx=_px(14))
        lh = tk.Frame(right, bg=CARD)
        lh.pack(fill="x", padx=_px(20), pady=(_px(8), 0))
        self.load_title = tk.Label(lh, text="Load", font=tkfont(11), fg=MUTED, bg=CARD)
        self.load_title.pack(side="left")
        for t, c in (("iRacing main thread (% of a core)", CPU_COLOR), ("GPU", GPU_COLOR)):
            tk.Frame(lh, bg=c, width=_px(10), height=_px(3)).pack(side="left", padx=(_px(14), _px(5)))
            tk.Label(lh, text=t, font=tkfont(11), fg=MUTED, bg=CARD).pack(side="left")
        self.load_chart = charts.Lines(right, CARD, _px(120), scale=s, y_max=100)
        self.load_chart.lap_label = False
        self.load_chart.pack(fill="x", padx=_px(14))
        self.table = tk.Frame(right, bg=CARD)
        self.table.pack(fill="x", padx=_px(20), pady=(_px(10), _px(16)))
        self.hidden = set()
        self.compare = []

    def run_again(self):
        if self.result:
            self.show_run(self.result)
        self.go("Home")
        self.start()

    def refresh_results(self):
        """Fill the Results screen for self.result (the run just done, or the last one opened)."""
        r = self.result
        if not r:
            return
        sig = (id(r), r.get("_file"), r.get("_submitted"), history_sig())
        if sig == getattr(self, "_results_sig", None):
            return                      # nothing new since it was last drawn
        self._results_sig = sig
        sc = r["score"]
        scene = next((x for x in self.scenes if x["id"] == r.get("replay")), None)
        self.res_scene.configure(text=scene["short"].capitalize() if scene else r.get("replay", "?"))
        if scene and getattr(self, "_res_pic_for", None) != scene["id"]:
            self._res_pic_for = scene["id"]
            self.res_scene_img = ctk.CTkImage(Image.open(scenes.icon_path(scene)), size=(214, 214))
            self.res_scene_pic.configure(image=self.res_scene_img)
        self.res_title.configure(text=preset_name(r), fg=pcolor(preset_name(r), TEXT))
        self.res_screen.configure(text=run_screen(r))
        self.res_sub.configure(text=f"{r.get('pc_name') or account.pc_name()} · {run_when(r)}")
        self.draw_switchers(r)
        self.show_submit()
        self.gauge.set(sc["avg_fps"], color=pcolor(preset_name(r), ACCENT))
        pts = score.scores(sc)
        lower = None
        if pts["cpu_score"] and pts["gpu_score"]:
            lower = "CPU score" if pts["cpu_score"] < pts["gpu_score"] else "GPU score"
        for k, key in (("Score", "score"), ("CPU score", "cpu_score"), ("GPU score", "gpu_score")):
            self.res_pts[k].configure(text=score.fmt(pts[key]),
                                      fg=pcolor(preset_name(r), ACCENT) if k == "Score" else
                                      (CPU_COLOR if k == "CPU score" else GPU_COLOR) if k == lower else TEXT)
        self.res_nums["1% low"].configure(text=_fps(sc.get("low1_fps")))
        self.res_nums["0.1% low"].configure(text=_fps(sc.get("low01_fps")))
        self.res_nums["CPU per frame"].configure(text=_ms(sc.get("cpu_ms")), fg=CPU_COLOR)
        self.res_nums["GPU per frame"].configure(text=_ms(sc.get("gpu_ms")), fg=GPU_COLOR)
        self.show_next_btn()
        head, why = held_back(r)
        tip = estimate.advice_text(r.get("settings") or {}, limited_by(r), scene or r.get("scene"), short=True)
        why = tip or why            # the per-frame numbers are just below
        self.verdict.configure(text=head, fg=CPU_COLOR if head.startswith("CPU") else GPU_COLOR if head.startswith("GPU")
                               else MUTED)
        self.verdict_sub.configure(text=why)
        # compare: latest run of each preset on this scene and screen test
        mode = run_screen_key(r)
        latest = {}
        for x in history():
            if x.get("replay") == r.get("replay") and run_screen_key(x) == mode:
                latest.setdefault(preset_name(x), x)
        latest[preset_name(r)] = r
        order = [p["name"] for p in presets.all_presets()] + ["My settings"] + [f"My settings +{i}" for i in range(1, 300)] + ["Custom"]
        self.compare = sorted(latest.values(), key=lambda x: order.index(preset_name(x)) if preset_name(x) in order else 99)
        for w in self.chips.winfo_children():
            w.destroy()
        for x in self.compare:
            name = preset_name(x)
            on = name not in self.hidden
            c = pcolor(name, MUTED)
            b = ctk.CTkButton(self.chips, text=f"●  {name}", width=90, height=28, corner_radius=14, font=font(12, "bold"),
                              fg_color=CARD2 if on else CARD, border_width=2, border_color=c if on else LINE,
                              text_color=TEXT if on else DIM, hover_color=LINE,
                              command=lambda n=name: self.toggle_line(n))
            b.pack(side="left", padx=(0, 6))
        self.draw_compare()

    def draw_switchers(self, r):
        """Buttons for each preset and screen test on this scene. One you have no run of is greyed out."""
        runs = [x for x in history() if x.get("replay") == r.get("replay")]
        here = run_screen_key(r)
        for w in self.res_presets.winfo_children() + self.res_screens.winfo_children():
            w.destroy()
        have = {preset_name(x) for x in runs if run_screen_key(x) == here} | {preset_name(r)}
        names = ([p["name"] for p in presets.all_presets()] + ["My settings"] +
                 sorted((n for n in have if n.startswith("My settings +")), key=lambda n: int(n.split("+")[1])) + ["Custom"])
        for i, name in enumerate(names):
            sel, ok = name == preset_name(r), name in have
            c = pcolor(name, MUTED)
            b = ctk.CTkButton(self.res_presets, text=name, height=30, corner_radius=8, font=font(12, "bold"),
                              fg_color=c if sel else CARD2, hover_color=c if sel else LINE,
                              text_color="#ffffff" if sel else (TEXT if ok else DIM),
                              border_width=0 if sel else 2, border_color=c if ok else CARD2,
                              state="normal" if ok and not sel else "disabled", text_color_disabled="#ffffff" if sel else DIM,
                              command=lambda n=name: self.switch_run(preset=n))
            b.grid(row=i // 2, column=i % 2, sticky="ew", padx=(0 if i % 2 == 0 else 3, 3 if i % 2 == 0 else 0), pady=3)
        self.res_presets.grid_columnconfigure((0, 1), weight=1, uniform="p")
        order = list(engine.STANDARDS) + ["mine", "vr"]
        latest = {}
        for x in runs:
            latest.setdefault(run_screen_key(x), x)
        latest[here] = r
        for key in sorted(latest, key=lambda k: order.index(k) if k in order else 99):
            sel = key == here
            ik = (screen_tiles.kind_of(key, self.OWN_SHORT), "#ffffff" if sel else MUTED)
            if ik not in self.res_icons:
                self.res_icons[ik] = screen_tiles.icon(ik[0], ik[1], width=26)
            b = ctk.CTkButton(self.res_screens, text=run_screen(latest[key]), height=32, corner_radius=8, anchor="w",
                              image=self.res_icons[ik], compound="left",
                              font=font(12, "bold"), fg_color=ACCENT if sel else CARD2,
                              hover_color=ACCENT if sel else LINE, text_color="#ffffff" if sel else TEXT,
                              state="disabled" if sel else "normal", text_color_disabled="#ffffff",
                              command=lambda k=key: self.switch_run(screen=k))
            b.pack(fill="x", pady=3)

    def switch_run(self, preset=None, screen=None):
        """Open your latest run on this scene with another preset or screen test (keeping the other one if you can)."""
        r = self.result
        if not r or self.run_obj:
            return
        preset = preset or preset_name(r)
        screen = screen or run_screen_key(r)
        runs = [x for x in history() if x.get("replay") == r.get("replay") and run_screen_key(x) == screen]
        pick = next((x for x in runs if preset_name(x) == preset), None) or (runs[0] if runs else None)
        if pick:
            self.result = pick
            self.refresh_results()

    def toggle_line(self, name):
        self.hidden ^= {name}
        self.refresh_results()

    def draw_compare(self):
        k = {"Off": 1, "Light": 5, "Heavy": 13}[self.smooth_seg.get()]
        series, laps, dt = [], [], 0.5
        sel = self.result
        rows = []
        for x in self.compare:
            name = preset_name(x)
            tl = timeline.for_result(x)
            rows.append((x, name, tl))
            if tl and name not in self.hidden:
                width = 3 if x is sel else 2
                series.append((charts.smooth(tl["fps"], k), pcolor(name, MUTED), width))
                if x is sel:
                    laps, dt = charts.lap_marks(tl.get("pos")), tl.get("dt", 0.5)
        self.fps_chart.set(series, dt, laps)
        tl = timeline.for_result(sel) if sel else None
        self.load_title.configure(text=f"Load for {preset_name(sel)}" if sel else "Load")
        if tl:
            self.load_chart.set([(charts.smooth(tl["cpu"], k), CPU_COLOR, 2), (charts.smooth(tl["gpu"], k), GPU_COLOR, 2)],
                                tl.get("dt", 0.5), charts.lap_marks(tl.get("pos")))
        else:
            self.load_chart.set([], 0.5)
        for w in self.table.winfo_children():
            w.destroy()
        for c, h in enumerate(("PRESET", "AVG FPS", "1% LOW", "LIMITED BY", "WHEN", "")):
            tk.Label(self.table, text=h, font=tkfont(10, "bold"), fg=DIM, bg=CARD, anchor="w"
                     ).grid(row=0, column=c, sticky="w", padx=(0, _px(28)), pady=(0, _px(4)))
        for i, (x, name, tl) in enumerate(rows, start=1):
            bg = "#241a16" if x is sel else CARD
            cells = [f"●  {name}", f"{x['score']['avg_fps']:.1f}", f"{x['score'].get('low1_fps') or 0:.1f}",
                     limited_by(x), run_when(x), "hidden" if name in self.hidden else "shown"]
            for c, t in enumerate(cells):
                fg = (pcolor(name, MUTED) if c == 0 else TEXT if c in (1, 2) else
                      (CPU_COLOR if t == "CPU" else GPU_COLOR if t == "GPU" else MUTED) if c == 3 else MUTED)
                lb = tk.Label(self.table, text=t, font=tkfont(12, "bold" if c == 1 else "normal"), fg=fg, bg=bg, anchor="w")
                lb.grid(row=i, column=c, sticky="ew", padx=(0, _px(28)), ipady=_px(3))
                lb.bind("<Button-1>", lambda e, x=x: self.open_run(x))
                lb.configure(cursor="hand2")

    def open_run(self, r):
        """Make a run the selected one on Results (its gauge, numbers and load chart)."""
        if not self.run_obj:
            self.result = r
            self.refresh_results()

    # screen tests: the standards (same window, screens and view angle on every PC) and the user's own setup
    MODES = {f"Standard {v[0]}": k for k, v in engine.STANDARDS.items()}
    OWN_SHORT, OWN_LONG = engine.own_screens()
    MODES[f"My own screens ({OWN_SHORT})" if OWN_SHORT else "My own screens"] = "mine"
    MODES["VR headset"] = "vr"
    DEFAULT_MODE = "Standard 1080p"

    def mode_changed(self, label):
        key = self.MODES[label]
        if key == "vr":
            rt = engine.vr_runtime()
            note = ("In your headset, with your own VR resolution" + (f" ({rt})" if rt else "") + ". The replay is "
                    "launched for you; put your headset on. Listed on the leaderboard under VR.")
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
        if getattr(self, "base", {}).get("key") == presets.MINE and getattr(self, "rows", None):
            self.load_preset(presets.MINE)            # the headset test has its own settings file
        if hasattr(self, "est_total"):
            self.load_estimator()
        self.show_presets()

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
        self.result = r
        self.show_submit()
        sc_obj = next((x for x in self.scenes if x["id"] == r.get("replay")), None)
        if sc_obj:
            self.scene = sc_obj
            self.draw_scenes()
        key = "mine" if r.get("test_mode") == "mine" else run_screen_key(r)   # an own-screens run reopens on own screens
        lbl = next((l for l, k in self.MODES.items() if k == key), None)
        if lbl and not startup:        # on opening, the screen test stays on the user's own setup
            self.mode_menu.set(lbl)
            self.mode_changed(lbl)
        name = preset_name(r)
        base = next((p for p in presets.all_presets() if p["name"] == name), None)
        if (r.get("base") or {}).get("key") == presets.MINE:
            base = presets.load(presets.MINE, self.own_ini())
        self.base = base or presets.load("medium")
        self.preset_seg.set(self.base["name"])
        self.fill({**self.base["settings"], **{k: str(v) for k, v in r.get("settings", {}).items()}})
        self.set_status(("Your last run. " if startup else "") + "Its settings are loaded.")
        if self.view == "Results":
            self.refresh_results()
        self.load_estimator()

    # ---------- settings ----------
    def n_changed(self):
        return sum(1 for k, r in self.rows.items() if str(self.base["settings"].get(k)) != r.value)

    def run_kind(self):
        """What the run will be called here: a preset, My settings (+ changes) or Custom."""
        if not self.rows:
            return self.base["name"]
        kind = presets.classify(self.current())
        if kind == "Custom" and self.base["key"] == presets.MINE:
            n = self.n_changed()
            return "My settings" + (f" +{n}" if n else "")
        return kind

    def own_ini(self):
        """The settings file the current screen test uses (the VR one for the headset test)."""
        return engine.vr_ini_path() if self.MODES.get(self.mode_menu.get()) == "vr" else inifile.default_path()

    def own_files_quiet(self):
        """True when the person's iRacing files hold their own settings and nothing here is writing them: no
        test or sweep running (a test's settings are in the file then), none left unfinished."""
        return not (self.run_obj or getattr(self, "sweep_busy", False) or engine.MARKER.exists()
                    or engine.unrestored())

    def refresh_own(self, say=True):
        """Re-read My settings from the person's iRacing file if it changed since it was read (they changed a
        setting in iRacing). Rows they edited here keep their edit. Never while a test is using the file."""
        path = self.own_ini()
        sig = file_sig(path)
        if sig is None or sig == self._own_sig.get(str(path)) or not self.own_files_quiet():
            return
        self._own_sig[str(path)] = sig
        if path == inifile.default_path():
            _short, self.OWN_LONG = engine.own_screens()
        if self.base.get("key") != presets.MINE or not self.rows:
            return
        new = presets.load(presets.MINE, path)
        merged, moved = merge_own(self.base["settings"], self.current(), new["settings"])
        self.base = new
        if moved:
            self.fill(merged)
            if say:
                names = ", ".join(options.info(k)[0] for k in moved[:4]) + (" and more" if len(moved) > 4 else "")
                self.log(f"Your iRacing settings changed ({names}). My settings now has the new values.")
                self.set_status("My settings updated from your iRacing file.")
        else:
            self.changed()

    def watch_own(self):
        try:
            self.refresh_own()
        except Exception as e:          # a half-read file or the like: try again on the next check
            self.log(f"Couldn't re-read your iRacing settings: {e}")
        self.after(2000, self.watch_own)

    def own_busy(self):
        """Refuse a change to the person's own files while a test or sweep is using them. True if refused."""
        if self.run_obj or getattr(self, "sweep_busy", False):
            messagebox.showinfo("A test is running", "Your iRacing settings are in use by the test that's running. "
                                "Wait for it to finish (or stop it), then try again.")
            return True
        return False

    def load_preset(self, key):
        if key == presets.MINE:
            self._own_sig[str(self.own_ini())] = file_sig(self.own_ini())
        self.base = presets.load(key, self.own_ini() if key == presets.MINE else None)
        self.preset_seg.set(self.base["name"])
        self.fill(self.base["settings"])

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
        self.kind2.configure(text=f"●  Leaderboard: {kind}" + (f"   ({n} changed)" if n else ""),
                             fg=GOOD if kind != "Custom" else ACCENT)
        self.show_presets()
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

    def build_goal(self, parent, bg):
        """The fps goal controls, built into the Tune page: goal, average or 1% low, Recommend, and Undo."""
        gl = tk.Frame(parent, bg=bg)
        gl.pack(fill="x", padx=_px(18))
        self.goal = ctk.CTkEntry(gl, width=70, height=38, justify="center", font=font(16, "bold"), fg_color=CARD2,
                                 border_color=LINE, text_color=TEXT)
        self.goal.insert(0, "90")
        self.goal.pack(side="left")
        ctk.CTkLabel(gl, text="fps", font=font(13), text_color=MUTED).pack(side="left", padx=(6, 12))
        self.goal_kind = ctk.CTkSegmentedButton(gl, values=["Average", "1% low"], font=font(12), height=30,
                                                selected_color=ACCENT, selected_hover_color=ACCENT_HOVER,
                                                unselected_color=CARD2, unselected_hover_color=LINE, fg_color=CARD2)
        self.goal_kind.set("Average")
        self.goal_kind.pack(side="left")
        tk.Label(parent, text="1% low = steady frame rate in a pack of cars", font=tkfont(10), fg=DIM, bg=bg
                 ).pack(anchor="w", padx=_px(18), pady=(_px(4), 0))
        self.reco_btn = ctk.CTkButton(parent, text="Recommend settings", height=38, font=font(14, "bold"),
                                      fg_color=ACCENT, hover_color=ACCENT_HOVER, text_color="#ffffff")
        self.reco_btn.pack(fill="x", padx=_px(18), pady=(_px(10), 0))
        self._goal_kind_row = self.reco_btn
        self.undo_btn = ctk.CTkButton(parent, text="", height=28, font=font(12), fg_color="transparent",
                                      hover_color=CARD2, text_color=MUTED, command=self.undo_change)
        self.show_undo()
        return self.reco_btn

    def save_profile(self):
        PROFILES.mkdir(parents=True, exist_ok=True)
        f = filedialog.asksaveasfilename(initialdir=PROFILES, defaultextension=".json",
                                         filetypes=[("Benchmark settings", "*.json")])
        if f:
            json.dump({"base": self.base["key"], "settings": self.current()}, open(f, "w"), indent=1)
            self.log(f"Saved settings file {f}")

    def load_profile(self):
        f = filedialog.askopenfilename(initialdir=PROFILES, filetypes=[("Benchmark settings", "*.json")])
        if f:
            d = json.load(open(f))
            self.base = presets.load(d.get("base", "medium"))
            self.preset_seg.set(self.base["name"])
            self.fill(d["settings"])

    # ---------- run ----------
    STAGES = [("Collecting PC info", .03, "Getting ready..."), ("settings applied", .06, None),
              ("Launching", .08, "Pressing Launch on the benchmark replay in the iRacing app for you..."),
              ("Open iRacing", .08, "Waiting for you: in iRacing, go to Replays and click Launch on the benchmark replay."),
              ("Replay is loading", .12, "Replay is loading in iRacing. Hands off from here."),
              ("replay loaded", .2, "Replay loaded. Taking over..."), ("Warm-up", .25, "Warm-up pass (30 s)"),
              ("Measured pass 1", .4, "Measuring: pass 1 of 3"), ("Measured pass 2", .6, "Measuring: pass 2 of 3"),
              ("Measured pass 3", .8, "Measuring: pass 3 of 3"), ("Closing", .92, "Closing iRacing and putting your settings back..."),
              ("Done:", 1.0, "Done.")]

    def set_status(self, text):
        """The message above the progress bar, whole (the box grows to fit). Problems show in the warning colour."""
        text = str(text)
        if len(text) > 260:
            text = text[:257].rsplit(" ", 1)[0] + "... (see Settings, Log)"
        bad = text.startswith(("Problem", "Couldn't", "Please close", "Doesn't fit"))
        self.status.configure(text=text, text_color=HOT if bad else TEXT)

    def log(self, msg):
        try:        # kept in a file too, so a problem can be looked at after the app is closed
            f = engine.APPDATA / "app.log"
            if f.exists() and f.stat().st_size > 1_000_000:
                f.replace(f.with_suffix(".old.log"))
            with open(f, "a", encoding="utf-8") as fh:
                fh.write(time.strftime("[%Y-%m-%d %H:%M:%S] ") + msg + "\n")
        except OSError:
            pass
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
        return self.pick_iracing_folder()

    def pick_iracing_folder(self):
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
        self.mode_menu.own_short = short
        self.mode_menu.configure(values=list(self.MODES))
        own = engine.screen_setup()
        mode = next((lbl for lbl, k in self.MODES.items() if k == own), None)             if own and engine.standard_fits(own) else None
        mode = mode or self.DEFAULT_MODE
        self.mode_menu.set(mode)
        self.mode_changed(mode)

    def check_left_on_test(self, before_run=False):
        """Crash check: if the user's iRacing files still hold a test's settings (the app closed mid-run, or
        iRacing wrote them back afterwards), offer to put the user's own back. True when all is well."""
        m = engine.unrestored()
        if not m:
            return True
        names = {"View/drivingCamFOV": "View angle (FOV)", "Display/windowedWidth": "Window width",
                 "Display/windowedHeight": "Window height", "Display/windowedXPos": "Window position",
                 "MonitorSetup/NumMonitors": "Number of screens", "Display/fullScreen": "Full screen"}
        lines = []
        for k, (yours, test) in list(m["still"].items())[:10]:
            key = k.split("/", 1)[1]
            label = names.get(k) or (options.info(key)[0] if key in options.OPTIONS else key)
            lines.append(f"{label}:  now {test}, yours {yours}")
        more = len(m["still"]) - len(lines)
        when = m["time"].replace("T", " ")[:16]
        if not messagebox.askyesno(
                "Your iRacing settings weren't put back",
                f"Your iRacing settings still hold the benchmark test's settings from {when}, so that test never "
                "finished putting yours back.\n\n" + "\n".join(lines) + (f"\n...and {more} more" if more > 0 else "")
                + "\n\nPut your own settings back now? (What's there now is saved as a backup first.)", parent=self):
            if before_run:
                return False
            self.log("Your iRacing settings are still on a test's settings. Runs are blocked until they're put back.")
            return False
        try:
            engine.restore_unrestored(m)
        except (engine.BenchError, OSError) as e:
            messagebox.showerror("Not put back", str(e), parent=self)
            return False
        self.log(f"Your own iRacing settings are back (from the backup made before the test at {when}).")
        self.set_status("Your own iRacing settings are back.")
        self.folder_changed()
        return True

    def start(self):
        if getattr(self, "sweep_picked", False):
            return self.home_sweep()
        self._launch_why = None
        if getattr(self, "sweep_busy", False):
            messagebox.showinfo("A sweep is running", "Stop the sweep on the Sweep page first.")
            return
        if not self.check_iracing_folder():
            return
        if not self.check_left_on_test(before_run=True):
            return
        try:
            self.refresh_own()          # run with My settings as the file is right now
        except (OSError, ValueError):
            pass
        self.result = None
        self.submit_btn.configure(state="disabled")
        self.set_progress(0)
        self.overlay_sw.pack_forget()       # the run's progress takes its place (it only matters at the start)
        self.prog_box.pack(fill="x", padx=_px(22), pady=(_px(10), 0), before=self.status_box)
        self.run_btn.configure(state="disabled", text="Running...")
        self.stop_btn.configure(state="normal")
        self.stop_key = StopKey(lambda: self.q.put({"hotkey": "stop"}))
        self.save_account()
        self.run_obj = engine.Run(self.current(), status=self.q.put,
                                  test_mode=self.MODES[self.mode_menu.get()], scene=self.scene,
                                  scene_list=self.scenes, **run_kwargs(getattr(self, "run_overrides", {})),
                                  base={"key": self.base["key"], "name": self.base["name"], "changed": self.n_changed()})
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
                if "login" in s:
                    self.signed_in(s)
                    continue
                if "avatar" in s:
                    self.avatar_src, self.avatar_cache = s["avatar"], {}
                    self.show_account()
                    continue
                if s.get("hotkey") == "stop":
                    self.stop()
                    continue
                if "update" in s:
                    self.show_update(s["update"])
                    continue
                if "whats_new" in s:
                    WhatsNewWindow(self, s["whats_new"], s["prev"])
                    continue
                if "auto_submitted" in s:
                    ok, msg, r = s["auto_submitted"]
                    self.log("Auto-upload: " + msg)
                    if ok:
                        mark_submitted(r)
                        if r is self.result:
                            self.show_submit()
                            self.set_status(msg)
                    continue
                if "update_progress" in s:
                    self.update_btn.configure(text=f"Downloading... {s['update_progress']:.0%}")
                    continue
                if "update_ready" in s:
                    self.finish_update(s["update_ready"])
                    continue
                if "update_failed" in s:
                    self.update_failed(s["update_failed"])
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
                    if s["msg"].startswith("Couldn't press Launch for you"):
                        self._launch_why = s["msg"].split(": ", 1)[-1].rstrip(".")
                    for needle, p, text in self.STAGES:
                        if needle in s["msg"]:
                            self.set_progress(p)
                            if text and needle == "Open iRacing" and getattr(self, "_launch_why", None):
                                text = f"{text} (Couldn't do it for you: {self._launch_why}.)"
                            if text:
                                self.set_status(text)
                    if s["msg"].startswith(("Problem", "Stopped")):
                        self.set_status(s["msg"])
                if "result" in s:
                    self.result = s["result"]
                    self.set_progress(1)
                    self.set_status("Done. Submit your result if you'd like to share it.")
                    self.show_submit()
                    self.auto_submit(s["result"])
                    if is_mine(s["result"]):
                        account.save(retest_due=False)
                        self.pv["retest_due"] = False
                    self.load_estimator()
                    self.show_presets()
                    self.go("Results")
                    if getattr(self, "reco_plan", None):
                        self.reco_tested(s["result"])
                if s.get("end") and not s.get("result"):
                    self.reco_plan = None
                if "result" in s or s.get("end"):
                    self.run_obj = None
                    if getattr(self, "stop_key", None):
                        self.stop_key.close()
                        self.stop_key = None
                    self.run_btn.configure(state="normal")
                    self.show_presets()
                    self.stop_btn.configure(state="disabled")
                    self.prog_box.pack_forget()
                    self.overlay_sw.pack(anchor="w", padx=_px(22), pady=(_px(6), 0), before=self.status_box)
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

    def recommend(self, profile=None):
        """Settings for the fps goal: from the sweep profile given (the Sweep page's pick), else the newest sweep
        of this scene, else the estimates."""
        try:
            goal = float(self.goal.get())
        except ValueError:
            messagebox.showinfo("FPS goal", "Type the average fps you'd like, e.g. 90.")
            return
        st = self.reco_setup(profile)
        if not st:
            return
        est, warn, src, mine = st["est"], st["warn"], st["src"], st["own"]
        target = "low" if self.goal_kind.get() == "1% low" else "avg"
        goal_avg = goal / est.low_ratio if target == "low" else goal
        changes, f0, f1 = estimate.recommend(est, mine, goal_avg, keep=self.neutral_keep(src))
        RecoWindow(self, {"goal": goal, "target": target, "goal_avg": goal_avg, "est": est, "own": mine,
                          "changes": drop_neutral(changes), "f0": f0, "f1": f1, "warn": warn, "round": 0,
                          "keep": set(), "src": src})

    def reco_setup(self, profile=None, quiet=False):
        """What a recommendation works from: {est, warn, src, own (the user's own settings)}, or None (with a
        message unless quiet) when there's no run to estimate from or the settings file can't be read."""
        mode = self.MODES[self.mode_menu.get()]
        profile = pick_profile(profile, mode, estimate.latest_profile(self.scene["id"], mode=mode))
        src = reco_source(profile)
        if profile:
            est, warn = estimate.MeasuredEstimator(profile, self.scene), ""
        else:
            est, warn = self.reco_estimator()
        if est is None:
            if not quiet:
                messagebox.showinfo("Run a benchmark first", "Run the benchmark once, then the estimates can work "
                                    "out settings for you.")
            return None
        from .inifile import Ini
        try:
            mine = {k: v for k, (v, _c) in Ini(src["ini_path"]).options().items()}
        except OSError as e:
            if not quiet:
                messagebox.showerror("iRacing settings", f"Couldn't read your iRacing settings: {e}")
            return None
        return {"est": est, "warn": warn, "src": src, "own": mine}

    def balance_options(self, profile=None):
        """[(option, changes, fps before, fps after)] for the three looks-versus-fps options, or None."""
        st = self.reco_setup(profile, quiet=True)
        if not st:
            return None
        keep = self.neutral_keep(st["src"])
        out = []
        for name in estimate.OPTIONS:
            ch, f0, f1 = estimate.balance(st["est"], st["own"], name, keep=keep)
            out.append((name, drop_neutral(ch), f0, f1))
        return out

    def open_option(self, name, profile=None):
        st = self.reco_setup(profile)
        if not st:
            return
        ch, f0, f1 = estimate.balance(st["est"], st["own"], name, keep=self.neutral_keep(st["src"]))
        RecoWindow(self, {"option": name, "goal": f1, "target": "avg", "goal_avg": f1, "est": st["est"],
                          "own": st["own"], "changes": drop_neutral(ch), "f0": f0, "f1": f1, "warn": st["warn"],
                          "round": 0, "keep": set(), "src": st["src"]})

    @staticmethod
    def neutral_keep(src):
        from .sweep_levels import NEUTRAL
        return set(NEUTRAL)

    def test_reco(self, plan):
        """Run the benchmark on the user's own screens with their own settings plus the recommended changes.
        The recommendation window comes back with the measured result."""
        if self.run_obj:
            return False
        src = plan.get("src") or reco_source(None)
        lbl = next((l for l, k in self.MODES.items() if k == src["test_mode"]), None)
        if lbl:
            self.mode_menu.set(lbl)
            self.mode_changed(lbl)
        self.load_preset(presets.MINE)
        extra = {}
        if src["measured"]:
            # tested like the sweep measured: neutral settings, short passes, Launch pressed for us
            from .sweep_levels import NEUTRAL
            from . import launcher
            extra = dict(NEUTRAL)
            self.run_overrides = {"passes": src["passes"], "seconds": src["seconds"], "warmup": src["warmup"],
                                  "launcher": launcher.press_launch}
        self.fill({**self.current(), **extra, **{k: str(b) for k, (a, b) in plan["testing"].items()}})
        self.reco_plan = plan
        self.go("Home")
        self.start()
        self.run_overrides = {}
        if not self.run_obj:
            self.reco_plan = None
            return False
        return True

    def reco_tested(self, result):
        """A recommendation test finished: measure it against the goal and work out a next step if it's short."""
        p, self.reco_plan = self.reco_plan, None
        if (p.get("src") or {}).get("measured"):
            self.reco_tested_measured(p, result)
            return
        sc = next((x for x in self.scenes if x["id"] == result.get("replay")), None) or result.get("scene")
        try:
            est = estimate.Estimator(result, sc)
        except (KeyError, TypeError, ZeroDivisionError):
            return
        p["tested"], p["tested_est"], p["tested_changes"] = result, p["testing_est"], p["testing"]
        got = result["score"].get("low1_fps") if p["target"] == "low" else result["score"]["avg_fps"]
        p["changes_next"] = {}
        if (got or 0) < p["goal"] - 0.5 and p["round"] < RecoWindow.ROUNDS:
            p["est"] = est
            p["goal_avg"] = p["goal"] / est.low_ratio if p["target"] == "low" else p["goal"]
            tested = {k: str(v) for k, v in result.get("settings", {}).items()}
            p["changes_next"], _f0, p["f1"] = estimate.recommend(est, tested, p["goal_avg"], keep=p.get("keep", ()))
        p["est"] = est
        p["warn"] = ""
        RecoWindow(self, p)

    def reco_tested_measured(self, p, result):
        """A VR recommendation test finished. The headset caps fps, so the goal is judged as a frame-time
        budget (work x 1.08 <= 1000 / goal) and the next step starts from the profile shifted by how far the
        test landed from its estimate."""
        import copy
        from . import sweep
        m = sweep.measurement(result)
        if not m:
            return
        tested = {**p["own"], **{k: str(b) for k, (a, b) in p["testing"].items()}}
        est = copy.copy(p["est"])
        est.work0 += m["work_ms"] - est.work_ms(tested)
        est.p99_0 += m["work_p99_ms"] - est.work_ms(tested, p99=True)
        est.fps0, est.low_ratio = 1000 / est.work0, min(1.0, est.work0 / est.p99_0)
        work = m["work_p99_ms"] if p["target"] == "low" else m["work_ms"]
        p["met"] = work * estimate.HEADROOM <= 1000 / p["goal"]
        p["tested"], p["tested_est"], p["tested_changes"] = result, p["testing_est"], p["testing"]
        p["changes_next"] = {}
        if not p["met"] and p["round"] < RecoWindow.ROUNDS:
            p["goal_avg"] = p["goal"] / est.low_ratio if p["target"] == "low" else p["goal"]
            nxt, _f0, p["f1"] = estimate.recommend(est, tested, p["goal_avg"],
                                                   keep=set(p.get("keep", ())) | self.neutral_keep(p["src"]))
            p["changes_next"] = drop_neutral(nxt)
        p["est"] = est
        p["warn"] = ""
        RecoWindow(self, p)

    def apply_changes(self, changes, ini_path=None, expect=None):
        """expect: the person's settings the recommendation was worked out from; if their file differs now,
        nothing is written (it would overwrite what they changed since)."""
        if self.own_busy():
            return False
        lines = "\n".join(f"{options.info(k)[0]}:  {_shown(k, a)}  >  {_shown(k, b)}" for k, (a, b) in changes.items())
        where = file_label(ini_path or engine.default_path())
        if not messagebox.askyesno("Change your iRacing settings?",
                                   f"These settings will be changed in your own {where} iRacing graphics settings, for "
                                   f"driving and for replays:\n\n{lines}\n\n"
                                   "Nothing else changes: not your screens, resolution or view angle. A backup is made "
                                   "first, and Undo puts it back."):
            return False
        try:
            backup = engine.change_own({k: b for k, (a, b) in drop_neutral(changes).items()}, ini_path,
                                       expect=expect)
        except (engine.BenchError, OSError) as e:
            messagebox.showerror("Not changed", str(e))
            return False
        self.log(f"Changed {len(changes)} of your iRacing settings. Backup: {backup}")
        account.save(improved=True, retest_due=True)
        self.pv.update(improved=True, retest_due=True)
        self.set_status("Your iRacing settings were changed. Undo is below.")
        self.show_undo()
        self.refresh_own(say=False)
        return True

    def sync_replay(self):
        """Copy the in-car graphics settings to the replay ones, in the file for the display mode chosen on Home."""
        if self.own_busy():
            return
        mode = self.MODES[self.mode_menu.get()]
        path = display_file(mode)
        where = file_label(path)
        if not path.exists():
            messagebox.showinfo("Replay settings", f"Couldn't find your {where} iRacing settings ({path.name}). "
                                "Run iRacing in that display mode once, close it, then try again.")
            return
        try:
            diff = engine.replay_differences(path)
        except OSError as e:
            messagebox.showerror("Replay settings", f"Couldn't read your iRacing settings: {e}")
            return
        if not diff:
            messagebox.showinfo("Replay settings", f"Your {where} replay settings already match in-car.")
            return
        lines = "\n".join(f"{options.info(k)[0]}:  {_shown(k, old)}  >  {_shown(k, new)}"
                          for k, (old, new) in list(diff.items())[:20])
        more = f"\n...and {len(diff) - 20} more" if len(diff) > 20 else ""
        if not messagebox.askyesno("Make replay settings match in-car?",
                                   f"Your {where} replay settings will be set to your in-car ones (the display mode "
                                   f"chosen on Home):\n\n{lines}{more}\n\nIn-car settings don't change. A backup is "
                                   "made first, and Undo puts it back."):
            return
        try:
            engine.sync_replay([path])
        except (engine.BenchError, OSError) as e:
            messagebox.showerror("Not changed", str(e))
            return
        self.log(f"Your {where} replay settings now match in-car ({len(diff)} changed).")
        self.set_status("Replay settings now match in-car. Undo is below.")
        self.show_undo()
        self.refresh_own(say=False)

    def show_undo(self):
        """The Undo button, only while there's a settings change of ours to take back (no empty gap otherwise)."""
        if engine.LAST_CHANGE.exists():
            self.undo_btn.configure(text="↺  Undo my last settings change", state="normal")
            self.undo_btn.pack(fill="x", padx=_px(20), pady=(_px(6), 0), after=self._goal_kind_row)
        else:
            self.undo_btn.pack_forget()

    def undo_change(self):
        if not engine.LAST_CHANGE.exists() or self.own_busy():
            return
        m = json.loads(engine.LAST_CHANGE.read_text())
        lines = "\n".join(sorted(undo_names(m)))
        if not messagebox.askyesno("Undo", f"Take back the settings change from {m.get('time')}?\n\nChanged then:\n"
                                   f"{lines}\n\nOnly these go back. Any you've changed again since stay as you set "
                                   "them, and nothing else is touched."):
            return
        try:
            done = engine.undo_own()
        except (engine.BenchError, OSError) as e:
            messagebox.showerror("Not undone", str(e))
            return
        kept = done.get("kept") or {}
        if kept:
            names = "\n".join(f"{undo_names({'undo': {'': {k: 0}}}).pop()}: {v}" for k, v in kept.items())
            messagebox.showinfo("Undone", "Taken back, except these, which you changed again since (yours stay):"
                                f"\n\n{names}")
        self.log("Your iRacing settings change was taken back" + (f" ({len(kept)} you changed since kept)." if kept
                                                                 else "."))
        self.set_status("Your settings are back as they were.")
        self.show_undo()
        self.refresh_own(say=False)

    def open_results(self):
        engine.RESULTS.mkdir(parents=True, exist_ok=True)
        os.startfile(engine.RESULTS)

    def open_run_files(self):
        """The results folder in Explorer with the shown run's analysis zip selected, ready to give to an AI."""
        z = Path((self.result or {}).get("_file", "")).with_suffix(".zip")
        if (self.result or {}).get("_file") and z.exists():
            subprocess.Popen(["explorer", "/select,", str(z)])
        else:
            self.open_results()

    def home_sweep(self):
        """Start a full sweep from Home on the scene and screens picked here."""
        from . import sweep_gui
        if self.run_obj or getattr(self, "sweep_busy", False):
            messagebox.showinfo("Already running", "Wait for the test that's running to finish first.")
            return
        sp = self.sweep_page
        sp.kind_menu.set(dict(sweep_gui.SWEEP_KINDS)["full"])
        if self.scene and self.scene.get("title"):
            sp.scene_menu.set(self.scene["title"])
        if self.mode_menu.get() in self.MODES:
            sp.mode_pick.set(self.mode_menu.get())
        sp.show_checklist()
        checks = "\n".join("•  " + line for line in sweep_gui.checklist(sp.mode()))
        if not messagebox.askyesno(
                "Full sweep", f"{sweep_gui.finish_text(sweep_gui.HOURS['full'])}\n\nThe replay runs about 40 times, "
                "one setting changed each time, so the app can measure what every setting costs on your PC. It's "
                "hands-off: leave the PC alone. Your own settings are put back after every test.\n\n"
                f"Before you start:\n{checks}\n\nStart the full sweep now?"):
            return
        self.go("Tune")
        sp.start()

    def ask_ai(self):
        """The shown run as one file in Documents, with the question to paste, ready for an AI chat."""
        r = self.result or {}
        if not r.get("_file") or not Path(r["_file"]).with_suffix(".zip").exists():
            messagebox.showinfo("Ask an AI", "This run has no analysis file (it's saved with every run since "
                                "version 0.4). Run the benchmark again and try once it's done.")
            return
        AskAIWindow(self, "run", lambda: bundle.run_for_ai(r))

    def submit(self):
        if not self.result:
            return
        if not (account.discord() or {}).get("token"):
            if messagebox.askyesno("Sign in to submit", "Results on the leaderboard are tied to a Discord account, "
                                   "so you need to sign in with Discord before you submit.\n\nSign in now? Your browser "
                                   "opens; come back here and press Submit again once you're signed in."):
                self.sign_in()
            return
        if not messagebox.askyesno("Submit", "Send this result to the public leaderboard? It includes your "
                                   "Discord name, PC name, hardware, settings and the names of apps running during the test."):
            return
        ok, msg = upload.submit(self.result)
        self.log(msg)
        self.set_status(msg)
        if ok:
            mark_submitted(self.result)
            self.show_submit()

    def auto_submit(self, r):
        """With Auto-upload on (Settings) and signed in, a finished full run goes to the leaderboard by itself.
        Short test runs (a recommendation's quick check) aren't sent."""
        if not account.load().get("auto_submit") or not (account.discord() or {}).get("token"):
            return
        import inspect
        if r.get("sweep") or len(r.get("passes") or []) < inspect.signature(engine.Run).parameters["passes"].default:
            return

        def work():
            ok, msg = upload.submit(r)
            self.q.put({"auto_submitted": (ok, msg, r)})
        threading.Thread(target=work, daemon=True).start()

    def show_submit(self):
        """Submit, or Submitted ✓ for a run already sent (remembered in its result file)."""
        done = bool((self.result or {}).get("_submitted"))
        self.submit_btn.configure(state="disabled" if done or not self.result else "normal",
                                  text="Submitted ✓" if done else "Submit to leaderboard")


def mark_submitted(r):
    """Remember in the run's own file that it went to the leaderboard, so Submit stays done for good.
    The key starts with _ so it is never sent."""
    import datetime
    r["_submitted"] = datetime.datetime.now(datetime.timezone.utc).isoformat(timespec="seconds")
    f = r.get("_file")
    if not f:
        return
    try:
        saved = json.loads(Path(f).read_text())
        saved["_submitted"] = r["_submitted"]
        Path(f).write_text(json.dumps(saved, indent=1))
    except (OSError, ValueError):
        pass



def worst_case_note(parent, bg, wrap):
    """The fps goal is set against the benchmark replay, which is close to the hardest race iRacing gives a PC."""
    box = tk.Frame(parent, bg=bg)
    tk.Label(box, text="WORST CASE", font=tkfont(10, "bold"), fg="#f5b942", bg=bg, anchor="w").pack(fill="x")
    tk.Label(box, text="Your goal is measured on the benchmark replay: 60 cars, multiclass, in a big "
             "endurance race. That's about as hard as iRacing gets. In a normal official race you'll usually be "
             "well above it.", font=tkfont(11), fg=MUTED, bg=bg, anchor="w", justify="left",
             wraplength=_px(wrap)).pack(fill="x")
    return box

def history_sig():
    """Changes whenever a result is added, removed or rewritten: cheap, without reading the files."""
    if not engine.RESULTS.exists():
        return ()
    files = list(engine.RESULTS.glob("*.json"))
    return len(files), max((f.stat().st_mtime_ns for f in files), default=0)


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


def scene_traits(sc):
    """What a scene puts a PC through, in plain words, from its cars, time of day and weather."""
    out = []
    cars = sc.get("cars") or 0
    if cars:
        out.append(f"{cars}-car endurance pack: hard on the CPU")
    if str(sc.get("time", "")).lower() == "night":
        out.append("Night: every car's headlights light the track")
    w = str(sc.get("weather", "")).lower()
    if w == "rain":
        out.append("Rain: spray, wet track, puddle reflections")
    elif w == "dry":
        out.append("Dry: a little lighter than rain")
    return out


def scene_bests(runs, scene_id):
    """Your best run on a scene for each screen test (fastest first), how many runs, and the newest one."""
    mine = [r for r in runs if r.get("replay") == scene_id]
    best = {}
    for r in mine:
        k = run_screen(r)
        if k not in best or r["score"]["avg_fps"] > best[k]["score"]["avg_fps"]:
            best[k] = r
    order = sorted(best.items(), key=lambda kv: -kv[1]["score"]["avg_fps"])
    return order, len(mine), (mine[0] if mine else None)


def run_screen_key(r):
    mode = r.get("test_mode", "mine")
    if mode == "standard":
        return r.get("test_standard") or "1080p"
    if mode == "vr":
        return "vr"
    d = r.get("test_display") or r.get("display") or {}       # own screens that match a standard test count as it
    return engine.standard_for(d.get("width"), d.get("height"), d.get("monitors", 1)) or "mine"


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


def is_mine(r):
    """A run of the user's own settings (on any screen), as Improve needs."""
    return preset_name(r).startswith("My settings") or (r.get("base") or {}).get("key") == presets.MINE


def preset_name(r):
    name = {"Race": "Medium", "VR": "Custom"}.get(r.get("preset"), r.get("preset") or "Custom")
    base = r.get("base") or {}
    if name == "Custom" and base.get("key") == presets.MINE:
        n = base.get("changed") or 0
        return "My settings" + (f" +{n}" if n else "")       # your own settings, and with n of them changed
    return name


def pcolor(name, default=None):
    if name in PRESET_COLORS:
        return PRESET_COLORS[name]
    if name and name.startswith("My settings"):
        return PRESET_COLORS["My settings"]
    return default if default is not None else PRESET_COLORS["Custom"]


def run_when(r):
    from datetime import datetime
    try:
        t = datetime.fromisoformat(r["time_utc"]).astimezone()
        return f"{t:%b} {t.day}, {t:%H:%M}"
    except (KeyError, ValueError):
        return Path(r.get("_file", "")).stem[:15].replace("_", " ")


def run_day(r):
    """'today', or the date of a run."""
    from datetime import datetime
    try:
        t = datetime.fromisoformat(r["time_utc"]).astimezone()
    except (KeyError, ValueError):
        return run_when(r)
    return "today" if t.date() == datetime.now().date() else f"{t:%b} {t.day}"


def _fps(v):
    return f"{v:.1f} fps" if v else "–"


def _ms(v):
    return f"{v:.1f} ms" if v else "–"


def held_back(r):
    """('CPU limited', why) in plain words: which part set the frame rate, with the numbers that show it."""
    sc = r.get("score") or {}
    cpu, gpu = sc.get("cpu_ms"), sc.get("gpu_ms")
    who = limited_by(r)
    if who == "–" or not (cpu and gpu):
        return "", ""
    vals = [p.get("gpu_bound_pct") for p in r.get("passes", []) if p.get("gpu_bound_pct") is not None]
    import statistics
    share = statistics.median(vals) if who == "GPU" else 100 - statistics.median(vals)
    part = "processor" if who == "CPU" else "graphics card"
    return (f"{who} limited",
            f"The {part} set the pace on {share:.0f}% of frames ({cpu:.1f} ms CPU vs {gpu:.1f} ms GPU per frame).")


def limited_by(r):
    """CPU or GPU: which one held the frame rate back for most of the run."""
    vals = [p.get("gpu_bound_pct") for p in r.get("passes", []) if p.get("gpu_bound_pct") is not None]
    if not vals:
        return "–"
    import statistics
    return "GPU" if statistics.median(vals) >= 50 else "CPU"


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


def reco_source(profile):
    """Where recommendations read and write settings, and how a recommendation is tested: from a sweep profile
    when there is one (its display mode's settings file, short tests in that mode, as the sweep measured), else
    the monitor file and normal tests."""
    if profile:
        mode = profile.get("mode", "vr")
        return {"ini_path": display_file(mode), "test_mode": mode, "passes": 1, "seconds": 40, "warmup": 15,
                "measured": True}
    import inspect
    d = inspect.signature(engine.Run).parameters
    return {"ini_path": engine.default_path(), "test_mode": "mine", "passes": d["passes"].default,
            "seconds": d["seconds"].default, "warmup": d["warmup"].default, "measured": False}


def run_kwargs(overrides):
    """Extra engine.Run arguments for a run from the window: Launch on the replay is pressed in the iRacing app
    for the person (as in a sweep), unless the overrides say otherwise."""
    from . import launcher
    return {"launcher": launcher.press_launch, **overrides}


def file_sig(path):
    """(modified time, size) of a file, or None if it isn't there: changes whenever the file is saved."""
    try:
        st = Path(path).stat()
    except OSError:
        return None
    return st.st_mtime_ns, st.st_size


def merge_own(old_base, rows, new_base):
    """The settings rows after the person's own iRacing file changed: a row still on the value read before takes
    the new one; a row they changed here in the app keeps their change. Returns (rows, keys that moved)."""
    merged, moved = {}, []
    for k, v in rows.items():
        if str(old_base.get(k)) == v and k in new_base and str(new_base[k]) != v:
            merged[k] = str(new_base[k])
            moved.append(k)
        else:
            merged[k] = v
    return merged, moved


def display_file(mode):
    """The settings file iRacing uses in this display mode: the VR (OpenXR) file in VR, else the monitor one."""
    return engine.vr_ini_path() if mode == "vr" else engine.default_path()


def file_label(path):
    """How a settings file is named to the person: by its display mode."""
    return "VR (OpenXR)" if "openxr" in Path(path).name.lower() else "monitor"


def pick_profile(given, mode, latest):
    """The sweep profile a recommendation works from: the one picked on the Sweep page; else, on the Home page,
    the newest sweep in the display mode chosen there (latest: that one, or None; then the estimates)."""
    if given:
        return given
    return latest if latest and latest.get("mode", "vr") == mode else None


def undo_names(m):
    """The settings a change record covers, as the person knows them (replay ones marked)."""
    out = set()
    plan = m.get("undo")
    if plan is None:
        ch = m.get("changes") or {}
        plan = {"": {f"{inifile.REPLAY if m.get('pairs') else inifile.DRIVE}/{k}": 0
                     for k in (set().union(*ch.values()) if m.get("pairs") else ch)}}
    for keys in plan.values():
        for sk in keys:
            sec, _, k = sk.rpartition("/")
            name = options.info(k)[0] if k in options.OPTIONS else k
            out.add(f"{name} (replay)" if sec.endswith(inifile.REPLAY) else name)
    return out


def drop_neutral(changes):
    """Recommendations never change the settings a sweep holds neutral (dynamic detail, frame limiter, V-Sync)."""
    from .sweep_levels import NEUTRAL
    return {k: v for k, v in changes.items() if k not in NEUTRAL}


def _shown(key, v):
    """A value as the window shows it (Low/Medium/High, On/Off)."""
    kind = options.info(key)[2]
    v = str(v)
    if kind[0] == "choice" and v in kind[2]:
        return kind[1][kind[2].index(v)]
    if kind[0] == "switch" and v in ("0", "1"):
        return "On" if v == "1" else "Off"
    return v


class WelcomeWindow(ctk.CTkToplevel):
    """The first start: what the app does, sign in, which screens. Ends on Home with My settings ready to run.
    Shown once; Skip ends it too."""

    def __init__(self, app):
        super().__init__(app, fg_color=BG)
        self.app = app
        self.title("Welcome")
        self.geometry("600x520")
        self.resizable(False, False)
        self.transient(app)
        self.after(100, self.lift)
        self.protocol("WM_DELETE_WINDOW", self.skip)
        self.body = ctk.CTkFrame(self, fg_color="transparent")
        self.body.pack(fill="both", expand=True, padx=28, pady=22)
        self.page(1)

    def head(self, n, title, sub):
        ctk.CTkLabel(self.body, text=f"Step {n} of 3", font=font(12), text_color=DIM).pack(anchor="w")
        ctk.CTkLabel(self.body, text=title, font=font(24, "bold"), text_color=TEXT).pack(anchor="w")
        ctk.CTkLabel(self.body, text=sub, font=font(13), text_color=MUTED, wraplength=540, justify="left").pack(
            anchor="w", pady=(4, 14))

    def buttons(self, main, cmd, other="Skip", other_cmd=None):
        row = ctk.CTkFrame(self.body, fg_color="transparent")
        row.pack(side="bottom", fill="x")
        ctk.CTkButton(row, text=main, height=40, width=200, font=font(14, "bold"), fg_color=ACCENT,
                      hover_color=ACCENT_HOVER, text_color="#ffffff", command=cmd).pack(side="right")
        ctk.CTkButton(row, text=other, height=40, width=110, font=font(13), fg_color=CARD2, hover_color=LINE,
                      text_color=TEXT, command=other_cmd or self.skip).pack(side="right", padx=(0, 10))

    def page(self, n):
        for w in self.body.winfo_children():
            w.destroy()
        if n == 1:
            self.head(1, "Welcome to iRacing Benchmark", "Three quick steps and you're ready for your first run.")
            for t in ("Measures your fps on the same hard replay as everyone else: 60 cars, night, rain.",
                      "Tells you what holds your PC back and what to change for more fps or better looks.",
                      "You just press Run and leave the PC alone for about 5 minutes. The app opens the replay in "
                      "iRacing for you, then only watches: it reads your frame times and doesn't click anything else.",
                      "Changes nothing for good: your own iRacing settings are put back after every test.",
                      "At the end you can hand everything to an AI chat (ChatGPT, Claude...) in one file and ask it "
                      "what to change."):
                ctk.CTkLabel(self.body, text="•  " + t, font=font(13), text_color=TEXT, wraplength=530,
                             justify="left").pack(anchor="w", pady=(0, 8))
            self.buttons("Get started  ›", lambda: self.page(2))
        elif n == 2:
            self.head(2, "Sign in with Discord", "Your runs are kept under your Discord name, so you can compare "
                      "your PCs and, if you want, share results on the league leaderboard. Nothing is shared "
                      "until you choose to.")
            if (account.discord() or {}).get("token"):
                ctk.CTkLabel(self.body, text=f"✓  Signed in as {(account.discord() or {}).get('name', '')}",
                             font=font(14, "bold"), text_color=GOOD).pack(anchor="w")
                self.buttons("Next  ›", lambda: self.page(3), "Back", lambda: self.page(1))
            else:
                ctk.CTkButton(self.body, text="Sign in with Discord", height=40, width=220, font=font(14, "bold"),
                              fg_color="#5865F2", hover_color="#4752c4",
                              command=lambda: (self.app.sign_in(), self.page(3))).pack(anchor="w")
                ctk.CTkLabel(self.body, text="Your browser opens; come back here afterwards.", font=font(11),
                             text_color=DIM).pack(anchor="w", pady=(6, 0))
                self.buttons("Next  ›", lambda: self.page(3), "Back", lambda: self.page(1))
        else:
            self.head(3, "Monitors or VR?", "Your first test runs on the screens you race on.")
            own = engine.screen_setup()
            labels = {k: l for l, k in self.app.MODES.items()}
            if own and own in labels and engine.standard_fits(own):
                mon_key, mon_sub = own, f"We found {engine.STANDARDS[own][0]} on this PC."
            else:
                mon_key, mon_sub = "mine", "However your screens are set up in iRacing."
            for key, title, sub in (( mon_key, "Monitors", mon_sub),
                                    ("vr", "VR headset", "Put the headset on before you press Run.")):
                card = ctk.CTkFrame(self.body, fg_color=CARD2, corner_radius=10, border_width=2, border_color=CARD2,
                                    cursor="hand2")
                card.pack(fill="x", pady=(0, 10))
                t = ctk.CTkLabel(card, text=title, font=font(16, "bold"), text_color=TEXT, cursor="hand2")
                t.pack(anchor="w", padx=16, pady=(12, 0))
                d = ctk.CTkLabel(card, text=sub, font=font(12), text_color=MUTED, cursor="hand2")
                d.pack(anchor="w", padx=16, pady=(0, 12))
                for w in (card, t, d):
                    w.bind("<Button-1>", lambda e, k=key: self.finish(labels.get(k)))
                    w.bind("<Enter>", lambda e, c=card: c.configure(border_color=ACCENT))
                    w.bind("<Leave>", lambda e, c=card: c.configure(border_color=CARD2))
            row = ctk.CTkFrame(self.body, fg_color="transparent")
            row.pack(side="bottom", fill="x")
            ctk.CTkButton(row, text="Back", height=40, width=110, font=font(13), fg_color=CARD2, hover_color=LINE,
                          text_color=TEXT, command=lambda: self.page(2)).pack(side="right")

    def finish(self, label):
        a = self.app
        if label:
            a.mode_menu.set(label)
            a.mode_changed(label)
            a.pick_preset(presets.MINE)
        account.save(onboarded=True, screen_set=True)
        a.pv["screen_set"] = True
        self.destroy()
        a.go("Home")
        a.flash(a.run_btn)

    def skip(self):
        account.save(onboarded=True)
        self.destroy()
        self.app.go("Home")


PREVIEW_NEW = False     # --new-user: the welcome guide and steps as a first-time user sees them

AI_CHATS = [("ChatGPT", "https://chatgpt.com/"), ("Claude", "https://claude.ai/new"),
            ("Gemini", "https://gemini.google.com/app")]


class AskAIWindow(ctk.CTkToplevel):
    """Hand a run or a sweep to an AI chat: one file in Documents\\iRacing Benchmark, the question copied, and the
    three things to do, in order."""

    def __init__(self, app, kind, make):
        super().__init__(app, fg_color=BG)
        self.app, self.kind = app, kind
        self.prompt = bundle.SWEEP_PROMPT if kind == "sweep" else bundle.PROMPT
        self.title("Ask an AI")
        self.geometry("620x500")
        self.resizable(False, False)
        self.transient(app)
        self.after(100, self.lift)
        self.body = ctk.CTkFrame(self, fg_color="transparent")
        self.body.pack(fill="both", expand=True, padx=28, pady=22)
        ctk.CTkLabel(self.body, text="Ask an AI what to change", font=font(24, "bold"), text_color=TEXT).pack(anchor="w")
        what = "this sweep" if kind == "sweep" else "this run"
        ctk.CTkLabel(self.body, text=f"Everything the app recorded for {what} goes in one file. An AI chat can read "
                     "it and tell you in plain words what holds your PC back and what to change.", font=font(13),
                     text_color=MUTED, wraplength=560, justify="left").pack(anchor="w", pady=(4, 14))
        self.status = ctk.CTkLabel(self.body, text="Making the file...", font=font(13), text_color=MUTED)
        self.status.pack(anchor="w")
        self.path = None
        self.after(60, lambda: self.build(make))

    def step(self, n, title):
        f = ctk.CTkFrame(self.body, fg_color=CARD, corner_radius=12)
        f.pack(fill="x", pady=(0, 10))
        head = ctk.CTkFrame(f, fg_color="transparent")
        head.pack(fill="x", padx=14, pady=(10, 0))
        ctk.CTkLabel(head, text=str(n), font=font(14, "bold"), text_color="#ffffff", fg_color=ACCENT, width=26,
                     height=26, corner_radius=13).pack(side="left")
        ctk.CTkLabel(head, text=title, font=font(14, "bold"), text_color=TEXT).pack(side="left", padx=10)
        inner = ctk.CTkFrame(f, fg_color="transparent")
        inner.pack(fill="x", padx=(50, 14), pady=(4, 12))
        return inner

    def build(self, make):
        try:
            self.path = make()
        except Exception as e:
            self.status.configure(text=f"Couldn't make the file: {e}", text_color=BAD)
            return
        if not self.path:
            self.status.configure(text="There's nothing recorded to put in the file.", text_color=BAD)
            return
        self.status.destroy()
        self.copy(quiet=True)
        p = Path(self.path)
        s1 = self.step(1, "Your file is ready")
        ctk.CTkLabel(s1, text=f"{p.name}  ({max(1, p.stat().st_size // 1024):,} KB)\nin Documents\\{p.parent.name}",
                     font=font(12), text_color=MUTED, justify="left", wraplength=370).pack(side="left")
        ctk.CTkButton(s1, text="Show file", width=110, height=32, font=font(12, "bold"), fg_color=CARD2,
                      hover_color=LINE, text_color=TEXT, command=self.show).pack(side="right")
        s2 = self.step(2, "Open an AI chat in your browser")
        for name, url in AI_CHATS:
            ctk.CTkButton(s2, text=name, width=110, height=32, font=font(12, "bold"), fg_color=CARD2,
                          hover_color=LINE, text_color=TEXT,
                          command=lambda u=url: webbrowser.open(u)).pack(side="left", padx=(0, 8))
        s3 = self.step(3, "Drag the file into the chat, paste the question, send")
        ctk.CTkLabel(s3, text="The question is already copied: click in the chat's message box and press Ctrl+V.",
                     font=font(12), text_color=MUTED, wraplength=480, justify="left").pack(anchor="w")
        row = ctk.CTkFrame(s3, fg_color="transparent")
        row.pack(fill="x", pady=(6, 0))
        self.copy_btn = ctk.CTkButton(row, text="Copy the question again", width=190, height=32, font=font(12, "bold"),
                                      fg_color=CARD2, hover_color=LINE, text_color=TEXT, command=self.copy)
        self.copy_btn.pack(side="left")
        see = ctk.CTkLabel(row, text="See the question", font=font(12, "bold"), text_color=MUTED, cursor="hand2")
        see.pack(side="left", padx=12)
        see.bind("<Button-1>", lambda e: messagebox.showinfo("The question", self.prompt, parent=self))
        bottom = ctk.CTkFrame(self.body, fg_color="transparent")
        bottom.pack(side="bottom", fill="x")
        ctk.CTkButton(bottom, text="Done", height=40, width=120, font=font(14, "bold"), fg_color=ACCENT,
                      hover_color=ACCENT_HOVER, text_color="#ffffff", command=self.destroy).pack(side="right")
        ctk.CTkLabel(bottom, text="The file stays on your PC until you upload it. It holds your hardware, settings\n"
                     "and the names of apps that were running; no passwords or personal files.", font=font(11),
                     text_color=DIM, justify="left").pack(side="left")
        self.app.log(f"File for an AI: {p}")

    def copy(self, quiet=False):
        self.clipboard_clear()
        self.clipboard_append(self.prompt)
        if not quiet:
            self.copy_btn.configure(text="Copied ✓")
            self.after(1500, lambda: self.copy_btn.winfo_exists() and self.copy_btn.configure(
                text="Copy the question again"))

    def show(self):
        subprocess.Popen(["explorer", "/select,", str(self.path)])


def report_details(app):
    """What goes with a problem report besides the person's words: app, PC and the latest run, no files."""
    from . import sysinfo
    d = {"app_version": engine.__version__, "page": getattr(app, "page", None),
         "screen": app.mode_menu.get() if getattr(app, "mode_menu", None) else None,
         "scene": (getattr(app, "scene", None) or {}).get("id")}
    try:
        s = sysinfo.collect()
        d["system"] = {k: s.get(k) for k in ("cpu", "gpus", "ram", "windows", "iracing_version") if k in s}
    except Exception as e:
        d["system_error"] = str(e)
    runs = history()
    if runs:
        r = runs[0]
        d["latest_run"] = {k: r.get(k) for k in ("app_version", "test_mode", "test_standard", "preset", "replay",
                                                 "score", "display", "test_display", "iracing")}
        d["latest_run"]["file"] = Path(r.get("_file", "")).name
    return d


def report_log(n=400):
    """The end of the app's log file."""
    f = engine.APPDATA / "app.log"
    try:
        return "\n".join(f.read_text(encoding="utf-8", errors="replace").splitlines()[-n:])
    except OSError:
        return ""


class ReportWindow(ctk.CTkToplevel):
    """Report a problem: a few words from the person, plus the app's log and PC details, sent to the developer."""

    def __init__(self, app):
        super().__init__(app, fg_color=BG)
        self.app = app
        self.title("Report a problem")
        self.geometry("560x470")
        self.resizable(False, False)
        self.transient(app)
        self.after(100, self.lift)
        b = ctk.CTkFrame(self, fg_color="transparent")
        b.pack(fill="both", expand=True, padx=26, pady=20)
        ctk.CTkLabel(b, text="Report a problem", font=font(22, "bold"), text_color=TEXT).pack(anchor="w")
        ctk.CTkLabel(b, text="Tell us what went wrong and what you were doing. It goes straight to the developer.",
                     font=font(13), text_color=MUTED, wraplength=500, justify="left").pack(anchor="w", pady=(4, 10))
        self.text = ctk.CTkTextbox(b, height=150, font=font(13), fg_color=CARD, border_width=1, border_color=LINE,
                                   text_color=TEXT, wrap="word")
        self.text.pack(fill="x")
        self.text.focus_set()
        self.with_log = tk.BooleanVar(value=True)
        ctk.CTkCheckBox(b, text="Include the app's log and my PC details (helps a lot)", variable=self.with_log,
                        font=font(12), text_color=TEXT, fg_color=ACCENT, hover_color=ACCENT_HOVER,
                        border_color=LINE).pack(anchor="w", pady=(10, 2))
        who = (account.discord() or {}).get("name")
        ctk.CTkLabel(b, text=(f"Sent as {who}, so we can follow up on Discord." if who else
                              "Sign in with Discord first if you'd like us to be able to follow up."),
                     font=font(11), text_color=DIM).pack(anchor="w")
        ctk.CTkLabel(b, text="The log and details hold your hardware, settings and app messages: no passwords "
                     "or personal files.", font=font(11), text_color=DIM, wraplength=500, justify="left").pack(anchor="w")
        self.msg = ctk.CTkLabel(b, text="", font=font(12, "bold"), text_color=MUTED, wraplength=500, justify="left")
        self.msg.pack(anchor="w", pady=(8, 0))
        row = ctk.CTkFrame(b, fg_color="transparent")
        row.pack(side="bottom", fill="x")
        self.send_btn = ctk.CTkButton(row, text="Send report", height=40, width=150, font=font(14, "bold"),
                                      fg_color=ACCENT, hover_color=ACCENT_HOVER, text_color="#ffffff", command=self.send)
        self.send_btn.pack(side="right")
        ctk.CTkButton(row, text="Cancel", height=40, width=100, font=font(13), fg_color=CARD2, hover_color=LINE,
                      text_color=TEXT, command=self.destroy).pack(side="right", padx=(0, 10))

    def send(self):
        text = self.text.get("1.0", "end").strip()
        if not text:
            self.msg.configure(text="Write a few words about what went wrong first.", text_color=BAD)
            return
        self.send_btn.configure(state="disabled", text="Sending...")
        log, details = (report_log(), report_details(self.app)) if self.with_log.get() else ("", {})
        pc = account.pc_name()

        def work():
            res = upload.report(text, log, details, engine.__version__, pc)
            self.after(0, lambda: self.done(*res))
        threading.Thread(target=work, daemon=True).start()

    def done(self, ok, message):
        if not self.winfo_exists():
            return
        self.app.log(f"Problem report: {message}")
        if ok:
            self.msg.configure(text=message + " You can close this window.", text_color=GOOD)
            self.send_btn.configure(text="Sent ✓")
            self.after(2500, lambda: self.winfo_exists() and self.destroy())
        else:
            self.msg.configure(text=message, text_color=BAD)
            self.send_btn.configure(state="normal", text="Send report")


class WhatsNewWindow(ctk.CTkToplevel):
    """Shown once after the app updates itself: every change since the version the user had before."""

    def __init__(self, app, items, prev):
        super().__init__(app, fg_color=BG)
        self.title("What's new")
        self.geometry("620x560")
        self.transient(app)
        self.after(100, self.lift)
        self.after(150, self.focus_force)
        cur = engine.__version__
        ctk.CTkLabel(self, text=f"Updated to {cur}", font=font(22, "bold"), text_color=TEXT).pack(
            anchor="w", padx=24, pady=(22, 0))
        since = f"Everything new since {prev}." if prev != "?" else "What's new in this version."
        ctk.CTkLabel(self, text=since + " Your results, settings and sign-in are as they were.", font=font(12),
                     text_color=MUTED).pack(anchor="w", padx=24, pady=(2, 12))
        box = ctk.CTkScrollableFrame(self, fg_color=CARD, corner_radius=14, scrollbar_button_color=LINE,
                                     scrollbar_button_hover_color=DIM)
        box.pack(fill="both", expand=True, padx=24)
        for ver, bullets, _page in items:
            ctk.CTkLabel(box, text=f"Version {ver}", font=font(14, "bold"), text_color=ACCENT).pack(
                anchor="w", padx=14, pady=(14, 4))
            if not bullets:
                bullets = ["The full list is on the release page."]
            for b in bullets:
                ctk.CTkLabel(box, text="•  " + b, font=font(12), text_color=TEXT, wraplength=490,
                             justify="left").pack(anchor="w", padx=14, pady=(0, 6))
        row = ctk.CTkFrame(self, fg_color="transparent")
        row.pack(fill="x", padx=24, pady=16)
        page = next((p for _v, _b, p in items if p), None) or "https://github.com/stevencase243/iracing-benchmark/releases"
        ctk.CTkButton(row, text="Release notes ↗", width=150, height=36, font=font(13), fg_color=CARD2,
                      hover_color=LINE, text_color=TEXT, command=lambda: webbrowser.open(page)).pack(side="left")
        ctk.CTkButton(row, text="Got it", width=120, height=36, font=font(13, "bold"), fg_color=ACCENT,
                      hover_color=ACCENT_HOVER, command=self.destroy).pack(side="right")


class RecoWindow(ctk.CTkToplevel):
    """Recommended settings for an fps goal. Each line can be kept as it is; Test these settings runs the
    benchmark with them on the user's own screens, and the window comes back with the measured fps, adjusting
    from the real result when it falls short. Change my iRacing settings writes them to the user's own file."""

    ROUNDS = 3

    def __init__(self, app, plan):
        super().__init__(app, fg_color=BG)
        self.app, self.plan = app, plan
        self.keep = set(plan.get("keep", ()))
        self.title("Recommended settings")
        self.geometry("660x700")
        self.transient(app)
        self.after(100, self.lift)
        self.body = ctk.CTkFrame(self, fg_color="transparent")
        self.body.pack(fill="both", expand=True)
        self.draw()

    # plan: goal, target ("avg" or "low"), est (Estimator), own (user's settings), start (settings the
    # recommendation starts from), changes {key: (own, new)}, f0/f1 (estimated avg), tested (result or None),
    # round, warn
    def figures(self, avg):
        p = self.plan
        low = avg * p["est"].low_ratio
        cap = getattr(p["est"], "refresh_hz", None)
        if cap:         # the headset shows at most its refresh rate
            return f"≈ {min(avg, cap):.0f} fps, 1% low ≈ {min(low, cap):.0f} (frame work {1000 / avg:.1f} ms)"
        return f"≈ {avg:.0f} fps, 1% low ≈ {low:.0f}"

    def draw(self):
        for w in self.body.winfo_children():
            w.destroy()
        p, pad = self.plan, dict(padx=24)
        what = "1% low" if p["target"] == "low" else "average"
        title = p["option"] if p.get("option") else f"Settings for {p['goal']:.0f} fps ({what})"
        ctk.CTkLabel(self.body, text=title, font=font(22, "bold"),
                     text_color=TEXT).pack(anchor="w", pady=(20, 0), **pad)
        worst_case_note(self.body, CARD, 600).pack(anchor="w", pady=(6, 0), **pad)
        t = p.get("tested")
        if t:
            sc = t["score"]
            got = sc.get("low1_fps") if p["target"] == "low" else sc["avg_fps"]
            met = p["met"] if "met" in p else got and got >= p["goal"] - 0.5
            head = (f"Tested on your PC: {sc['avg_fps']:.1f} fps, 1% low {sc.get('low1_fps') or 0:.1f} "
                    f"(estimated {self.figures(p['tested_est'])}). ")
            if met:
                head += ("As estimated. " if p.get("option") else "Goal reached. ") + \
                    "These are the settings to race with."
            elif p["changes_next"]:
                head += (f"Short of the goal, so the next step below starts from what was measured: "
                         f"{self.figures(p['f1'])}.")
            else:
                head += "That's as close as settings alone get: cars, screen size or the PC itself are the limit."
            color = GOOD if met else ACCENT
            ctk.CTkLabel(self.body, text=head, font=font(13, "bold"), text_color=color, wraplength=600,
                         justify="left").pack(anchor="w", pady=(4, 0), **pad)
        else:
            if not p["changes"]:
                head = f"Your own settings already fit: {self.figures(p['f0'])}. Nothing to change."
            elif p["f1"] + 0.5 < p["goal_avg"]:
                head = (f"Your own settings: {self.figures(p['f0'])}. With these: {self.figures(p['f1'])}. That's as "
                        "close as settings alone get (cars, screen size or the PC itself are the limit).")
            else:
                head = f"Your own settings: {self.figures(p['f0'])}. With these: {self.figures(p['f1'])}."
            ctk.CTkLabel(self.body, text=head, font=font(13), text_color=MUTED, wraplength=600, justify="left"
                         ).pack(anchor="w", pady=(4, 0), **pad)
            ctk.CTkLabel(self.body, text="These are estimates. Test these settings runs the benchmark with them on "
                         "your own screens and checks.", font=font(12), text_color=DIM, wraplength=600,
                         justify="left").pack(anchor="w", pady=(2, 0), **pad)
        if p.get("warn"):
            ctk.CTkLabel(self.body, text=p["warn"], font=font(12, "bold"), text_color=ACCENT, wraplength=600,
                         justify="left").pack(anchor="w", pady=(6, 0), **pad)
        box = ctk.CTkScrollableFrame(self.body, fg_color=CARD, corner_radius=14)
        box.pack(fill="both", expand=True, pady=14, **pad)
        box.grid_columnconfigure(1, weight=1)
        shown = p["changes"]
        if t and p["changes_next"]:
            shown = p["changes_next"]
            tk.Label(box, text="NEXT STEP, FROM THE TESTED SETTINGS", font=tkfont(10, "bold"), fg=DIM, bg=CARD
                     ).grid(row=0, column=0, columnspan=5, sticky="w", padx=10, pady=(4, 2))
        elif t:
            tk.Label(box, text="TESTED CHANGES FROM YOUR OWN SETTINGS", font=tkfont(10, "bold"), fg=DIM, bg=CARD
                     ).grid(row=0, column=0, columnspan=5, sticky="w", padx=10, pady=(4, 2))
        rows = list(shown.items())
        if not t:
            rows += [(k, (p["own"].get(k, ""), None)) for k in sorted(self.keep)]
        for i, (k, (a, b)) in enumerate(rows, start=1):
            if not t:
                var = tk.BooleanVar(value=k in self.keep)
                ctk.CTkCheckBox(box, text="", variable=var, width=22, checkbox_width=18, checkbox_height=18,
                                fg_color=ACCENT, hover_color=ACCENT_HOVER, border_color=LINE,
                                command=lambda k=k: self.toggle_keep(k)).grid(row=i, column=0, padx=(10, 0))
            if hasattr(p["est"], "measured"):
                name = options.info(k)[0] + ("  (measured on your PC)" if p["est"].measured(k) else "  (rough)")
            else:
                name = options.info(k)[0] + ("" if k in estimate.MEASURED else "  (rough)")
            ctk.CTkLabel(box, text=name, font=font(13, "bold"), text_color=TEXT, anchor="w"
                         ).grid(row=i, column=1, sticky="w", padx=8, pady=4)
            ctk.CTkLabel(box, text=_shown(k, a), font=font(13), text_color=MUTED).grid(row=i, column=2, padx=6)
            ctk.CTkLabel(box, text="→", font=font(13), text_color=DIM).grid(row=i, column=3, padx=4)
            ctk.CTkLabel(box, text="kept" if b is None else _shown(k, b), font=font(13, "bold"),
                         text_color=MUTED if b is None else ACCENT).grid(row=i, column=4, padx=(6, 10))
        note = ("Tick a line to keep that setting as it is; the rest is worked out again. " if not t else "") + \
            ("Only graphics detail is changed. Your screens, resolution, view angle (FOV), cockpit mirrors, wheel "
             "and reflections stay as they are. (rough) means the cost of that setting is a guess, not measured yet.")
        ctk.CTkLabel(self.body, text=note, font=font(11), text_color=DIM, wraplength=600, justify="left"
                     ).pack(anchor="w", **pad)
        bt = ctk.CTkFrame(self.body, fg_color="transparent")
        bt.pack(fill="x", pady=(10, 20), **pad)
        ctk.CTkButton(bt, text="Close", height=38, font=font(13), fg_color=CARD2, hover_color=LINE, text_color=TEXT,
                      command=self.destroy).pack(side="right")
        final = self.final_changes()
        if final:
            ctk.CTkButton(bt, text="Change my iRacing settings", height=38, font=font(13, "bold"), fg_color=CARD2,
                          hover_color=LINE, text_color=TEXT, command=self.apply).pack(side="right", padx=(0, 10))
        nxt = self.next_test()
        if nxt is not None:
            label = "Test these settings" if not t else f"Test again ({p['round'] + 1} of {self.ROUNDS})"
            ctk.CTkButton(bt, text="▶  " + label, height=38, font=font(14, "bold"), fg_color=ACCENT,
                          hover_color=ACCENT_HOVER, text_color="#ffffff", command=self.test
                          ).pack(side="right", padx=(0, 10))

    def toggle_keep(self, k):
        self.keep ^= {k}
        p = self.plan
        neutral = self.app.neutral_keep(p["src"]) if p.get("src") else set()
        if p.get("option"):
            changes, p["f0"], p["f1"] = estimate.balance(p["est"], p["own"], p["option"], keep=self.keep | neutral)
            p["goal"] = p["goal_avg"] = p["f1"]
        else:
            changes, p["f0"], p["f1"] = estimate.recommend(p["est"], p["own"], p["goal_avg"], keep=self.keep | neutral)
        p["changes"] = drop_neutral(changes)
        p["keep"] = set(self.keep)
        self.draw()

    def final_changes(self):
        """What would be written to the user's own file: the tested settings when there's a test, else the plan."""
        p = self.plan
        return p["tested_changes"] if p.get("tested") else p["changes"]

    def next_test(self):
        """The full change set the next test would run, or None when there's nothing more to test."""
        p = self.plan
        if not p.get("tested"):
            return p["changes"] or None
        if p["round"] >= self.ROUNDS or not p["changes_next"]:
            return None
        merged = dict(p["tested_changes"])
        for k, (_a, b) in p["changes_next"].items():
            merged[k] = (p["own"].get(k), b)
        return {k: v for k, v in merged.items() if str(v[0]) != str(v[1])}

    def test(self):
        changes = self.next_test()
        if changes is None:
            return
        p = dict(self.plan)
        p["round"] = p.get("round", 0) + 1
        p["testing"] = changes
        p["testing_est"] = p["est"].fps({**p["own"], **{k: b for k, (a, b) in changes.items()}}) \
            if not p.get("tested") else p["f1"]
        if self.app.test_reco(p):
            self.destroy()

    def apply(self):
        if self.app.apply_changes(self.final_changes(), (self.plan.get("src") or {}).get("ini_path"),
                                  expect=self.plan.get("own")):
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
