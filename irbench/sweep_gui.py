"""The Sweep page: run a common, remaining or full settings sweep in any display mode (VR, a standard screen
test, or the person's own screens) and show what each setting costs on this PC.

The pure helpers at the top (cost_rows, eta_seconds) are what the page shows; SweepPage is the window part.
The sweep runs on a worker thread; its messages come back through a queue the page polls with after()."""
import json
import math
import queue
import threading
import tkinter as tk
from tkinter import messagebox

from . import options

DEFAULT_GOAL = 90
DEFAULT_SCENE = "daytona-night-dry"
TEST_SECONDS = 150          # a first guess at one test (launch, load, warm-up, pass, close) before any is timed
CHECKLIST = ["Headset at 120 Hz (Virtual Desktop streaming settings)",
             "Synchronous Spacewarp off",
             "Headset sleep off, so it doesn't sleep between tests",
             "iRacing display mode VR (OpenXR), top right of the iRacing app",
             "iRacing app open and signed in"]
MONITOR_CHECKLIST = ["iRacing display mode Monitor, top right of the iRacing app",
                     "iRacing app open and signed in",
                     "Other heavy programs closed (games, video, browser tabs playing video)",
                     "Leave the PC alone while it runs: tests take over the screen"]


def checklist(mode):
    """What to check before a sweep in this display mode."""
    return CHECKLIST if mode == "vr" else MONITOR_CHECKLIST


def mode_label(mode):
    from . import sweep
    return sweep.mode_label(mode)


def where_measured(profile):
    """How a sweep's tests ran: in VR at the headset's rate, or on screens with the frame rate uncapped."""
    mode = profile.get("mode", "vr")
    if mode == "vr":
        return f"VR at {profile.get('refresh_hz') or 120} Hz."
    return f"{mode_label(mode)}, frame rate uncapped."
SWEEP_KINDS = [("calibration", "Common settings (about 1.5 h)"),
               ("remaining", "Remaining settings (about 1–2 h)"),
               ("full", "Full sweep: both (about 3 h)"),
               ("research", "Research leads: hidden settings (about 1.5 h)")]
NEUTRAL_NOTE = ("Every test ran with dynamic detail (LOD fps target), the frame-rate limit and V-Sync off, so no "
                "setting's cost was hidden. Recommendations never change those three.")


def level_label(key, level):
    kind = options.info(key)[2]
    if kind[0] == "switch":
        return {"0": "Off", "1": "On"}.get(str(level), str(level))
    if kind[0] == "choice":
        labels, values = kind[1], kind[2]
        if str(level) in values:
            return labels[values.index(str(level))]
    return str(level)


HOURS = {"calibration": 1.5, "remaining": 1.5, "full": 3.0, "research": 1.5}


def finish_text(hours, now=None):
    """'About 3 h: done around 6:10 PM if you start now.'"""
    import datetime
    end = (now or datetime.datetime.now()) + datetime.timedelta(hours=hours)
    clock = end.strftime("%I:%M %p").lstrip("0")
    return f"About {hours:g} h: done around {clock} if you start now."


KIND_NAMES = {"calibration": "Common settings", "remaining": "Remaining settings", "full": "Full sweep",
              "research": "Research leads"}
MONTHS = "Jan Feb Mar Apr May Jun Jul Aug Sep Oct Nov Dec".split()


def _when_and_kind(sweep_id):
    """('7 Dec 10:01', 'calibration') from a sweep id like 2026-12-07_100126_calibration."""
    try:
        date, clock, kind = sweep_id.split("_", 2)
        _y, m, d = date.split("-")
        return f"{int(d)} {MONTHS[int(m) - 1]} {clock[:2]}:{clock[2:4]}", kind
    except (ValueError, IndexError):
        return sweep_id, ""


def profile_label(profile, scene_titles):
    """How a saved sweep shows in the picker: when, which settings, and which replay."""
    when, kind = _when_and_kind(profile.get("sweep", ""))
    kind = profile.get("scenario") or kind
    what = KIND_NAMES.get(kind, kind or "Sweep")
    for other in profile.get("merged_from") or []:
        o_when, o_kind = _when_and_kind(other)
        what += f" + {KIND_NAMES.get(o_kind, 'sweep').split()[0].lower()} from {o_when}"
    scene = profile.get("scene") or ""
    return f"{when} · {what} · {scene_titles.get(scene, scene)} · {mode_label(profile.get('mode'))}"


def default_scene_title(scenes, newest_profile):
    """The replay the scene menu starts on: the newest sweep's, so a follow-up sweep (remaining after common)
    measures the same replay and their results combine; else the usual benchmark replay."""
    if newest_profile:
        hit = next((s["title"] for s in scenes if s["id"] == newest_profile.get("scene")), None)
        if hit:
            return hit
    return next((s["title"] for s in scenes if s["id"].startswith(DEFAULT_SCENE)),
                scenes[0]["title"] if scenes else "")


def variant_text(v):
    """A sweep test as the person reads it: 'Cars drawn: 64', or the settings a group test changes."""
    if not v:
        return "Nothing: this is the last test"
    if v.get("kind") == "baseline":
        return "Your own settings (baseline)"
    ch = v.get("changes") or {}
    if len(ch) == 1:
        (key, level), = ch.items()
        from . import sweep_levels as sl
        if "/" in key or key not in options.OPTIONS:
            return f"{sl.research_label(key)}: {level}"
        return f"{options.info(key)[0]}: {level_label(key, level)}"
    return f"{len(ch)} settings at once: " + ", ".join(options.info(k)[0] for k in ch)


def upcoming(state):
    """The test the planner will run after the current one (state: Planner.to_state() taken after it handed
    out the current test), following its rules: a baseline every 10 tests, and a final one at the end."""
    from .sweep_plan import BASELINE_EVERY
    queue = state.get("queue") or []
    if state.get("since_baseline", 0) >= BASELINE_EVERY and not (queue and queue[0]["kind"] == "baseline"):
        return {"kind": "baseline", "changes": {}}
    if queue:
        return queue[0]
    return None if state.get("final_done") else {"kind": "baseline", "changes": {}}


def options_text(key):
    """The levels a setting can take, as the person sees them."""
    from . import sweep_levels as sl
    if sl.is_slider(key):
        return "%s to %s" % sl.slider_range(key)
    return " / ".join(level_label(key, v) for v in sl.levels(key))


def legend_rows():
    """Which settings each sweep tests: the common ones (in the order a sweep tests them), then the rest, each
    with its options and a note when only some replays can show it."""
    from . import estimate, sweep_levels as sl
    rows = []
    for group, keys in (("Common", sl.CALIBRATION), ("Remaining", sl.remaining_keys())):
        for key in keys:
            note = ("day replays only" if key in estimate.NIGHT_OFF else
                    "night replays only" if key in estimate.DAY_OFF else
                    "only when anti-aliasing is MSAA" if key == "MSAASamples" else "")
            rows.append({"group": group, "key": key, "setting": options.info(key)[0], "options": options_text(key),
                         "note": note})
    return rows


def _level_order(key, level):
    kind = options.info(key)[2]
    if kind[0] == "choice" and str(level) in kind[2]:
        return kind[2].index(str(level))
    try:
        return float(level)
    except ValueError:
        return 0


def cost_rows(profile):
    """One row per setting and level: friendly names, CPU / GPU ms per frame against the baseline, the fps
    change that frame work means (in VR the measured fps is capped by the headset), VRAM, and how it was found."""
    w0 = (profile.get("baseline") or {}).get("work_ms") or 0
    order = list(options.OPTIONS)
    rows = []
    for key in sorted(profile.get("costs", {}), key=lambda k: order.index(k) if k in order else 999):
        for level in sorted(profile["costs"][key], key=lambda lv: _level_order(key, lv)):
            c = profile["costs"][key][level]
            dw = c.get("d_work_ms")
            d_fps = 1000 / (w0 + dw) - 1000 / w0 if w0 and dw is not None and w0 + dw > 0 else None
            rows.append({"key": key, "setting": options.info(key)[0], "level": level_label(key, level),
                         "value": level, "d_cpu_ms": c.get("d_cpu_ms"), "d_gpu_ms": c.get("d_gpu_ms"),
                         "d_work_ms": dw, "d_fps": d_fps, "d_vram_mb": c.get("d_vram_mb"), "how": c.get("how")})
    return rows


def eta_seconds(planner_state, done_durations):
    """Seconds left: tests still queued, the baselines that will be added between them and at the end, each
    taking as long as the tests so far did on average."""
    q = len(planner_state.get("queue", []))
    extra = (planner_state.get("since_baseline", 0) + q) // 10
    final = 0 if planner_state.get("final_done") else 1
    left = q + extra + final
    each = sum(done_durations) / len(done_durations) if done_durations else TEST_SECONDS
    return int(round(left * each))


def research_rows(profile):
    """Table rows for a research profile: setting, your value, tested value, fps and 1% low change, each run's
    fps (marked * where the replay was slowed), and the spread between runs."""
    def signed(x):
        return "" if x is None else "0" if abs(x) < 0.05 else f"{x:+.1f}"
    out = []
    for r in profile.get("research") or []:
        runs = ", ".join(f"{x['avg_fps']:.1f}" + ("*" if (x.get("replay_speed") or 1) < 0.97 else "")
                         for x in r["runs"] if x.get("avg_fps") is not None)
        out.append((r["label"], str(r.get("own") or "not set"), r["level"], signed(r.get("d_fps")),
                    signed(r.get("d_low1")), runs, "" if r.get("spread_fps") is None else f"{r['spread_fps']:.1f}"))
    return out


def _fmt_ms(x):
    return "" if x is None else f"{x:+.2f}"


def sweep_runs(profile, runs):
    """The saved runs that make up a sweep's results (a combined result covers both sweeps)."""
    ids = {profile.get("sweep")} | set(profile.get("merged_from") or [])
    ids.discard(None)
    return [r for r in runs if r.get("sweep") in ids]


class SweepPage:
    """Built into the app's "Sweep" view frame."""

    def __init__(self, master, app):
        import customtkinter as ctk
        from . import gui as G
        self.G, self.ctk, self.app, self.master = G, ctk, app, master
        self.q = queue.Queue()
        self.thread = None
        self.stop_flag = None
        self.durations, self.t_variant = [], None
        self.build()
        self.refresh()
        self.master.after(300, self.poll)

    # ---------- layout ----------
    def build(self):
        G, ctk = self.G, self.ctk
        m = self.master
        m.grid_columnconfigure(1, weight=1)
        m.grid_rowconfigure(0, weight=1)
        left = ctk.CTkScrollableFrame(m, fg_color=G.CARD, corner_radius=14, width=340, scrollbar_button_color=G.CARD,
                                      scrollbar_button_hover_color=G.LINE)
        left.grid(row=0, column=0, sticky="nsw", padx=(0, 18))
        pad = dict(padx=18, anchor="w")
        self.app.mode_banner(left, test=False).pack(fill="x", padx=18, pady=(14, 0))
        # 1. what holds the PC back, and three ready-made balances of looks and fps
        self.balance_box = ctk.CTkFrame(left, fg_color="transparent")
        self.balance_box.pack(fill="x")
        G.worst_case_note(left, G.CARD, 300).pack(fill="x", padx=18, pady=(12, 0))
        # 2. or a goal
        tk.Frame(left, bg=G.LINE, height=1).pack(fill="x", padx=18, pady=(18, 12))
        ctk.CTkLabel(left, text="Or hit an fps goal", font=G.font(17, "bold"), text_color=G.TEXT).pack(pady=(0, 2), **pad)
        ctk.CTkLabel(left, text="Changes from your own iRacing settings to reach the goal, with the fps each one "
                     "should give. You can test them before anything is changed.", font=G.font(12),
                     text_color=G.MUTED, wraplength=310, justify="left").pack(pady=(0, 8), **pad)
        btn = self.app.build_goal(left, G.CARD)
        btn.configure(command=self.recommend)
        # 2. measuring every setting on this PC, for exact numbers
        tk.Frame(left, bg=G.LINE, height=1).pack(fill="x", padx=18, pady=(18, 12))
        ctk.CTkLabel(left, text="Measure my PC", font=G.font(17, "bold"), text_color=G.TEXT).pack(**pad)
        ctk.CTkLabel(left, text="Runs the replay over and over, one setting changed at a time, hands-off. "
                     "Recommendations then use your own numbers instead of estimates.", font=G.font(12),
                     text_color=G.MUTED, wraplength=310, justify="left").pack(pady=(0, 8), **pad)
        ctk.CTkLabel(left, text="Which settings", font=G.font(12, "bold"), text_color=G.TEXT).pack(**pad)
        self.kind_menu = ctk.CTkOptionMenu(left, values=[label for _k, label in SWEEP_KINDS], fg_color=G.CARD2,
                                           button_color=G.LINE, text_color=G.TEXT, width=300,
                                           dynamic_resizing=False, command=lambda _l: self.show_finish())
        self.kind_menu.set(dict(SWEEP_KINDS)["full"])
        self.kind_menu.pack(pady=(4, 0), **pad)
        ctk.CTkLabel(left, text="Full measures every setting. Common is the 16 that cost the most; Remaining adds "
                     "the rest later. Research leads tests hidden settings (threads, tyre flex, dynamic detail) "
                     "twice each, only to show what they do.", font=G.font(11), text_color=G.DIM, wraplength=310,
                     justify="left").pack(**pad)
        ctk.CTkLabel(left, text="Replay", font=G.font(12, "bold"), text_color=G.TEXT).pack(pady=(10, 0), **pad)
        titles = [s["title"] for s in self.app.scenes]
        from . import estimate
        default = default_scene_title(self.app.scenes, estimate.latest_profile())
        self.scene_menu = ctk.CTkOptionMenu(left, values=titles or [""], fg_color=G.CARD2, button_color=G.LINE,
                                            text_color=G.TEXT, width=300)
        self.scene_menu.set(default)
        self.scene_menu.pack(pady=(4, 0), **pad)
        ctk.CTkLabel(left, text="Screen test", font=G.font(12, "bold"), text_color=G.TEXT).pack(pady=(10, 0), **pad)
        labels = list(self.app.MODES)
        home = self.app.mode_menu.get() if getattr(self.app, "mode_menu", None) else ""
        self.mode_pick = ctk.CTkOptionMenu(left, values=labels, fg_color=G.CARD2, button_color=G.LINE,
                                           text_color=G.TEXT, width=300, dynamic_resizing=False,
                                           command=lambda _l: self.show_checklist())
        self.mode_pick.set(home if home in labels else labels[0])
        self.mode_pick.pack(pady=(4, 0), **pad)
        ctk.CTkLabel(left, text="BEFORE YOU START", font=G.font(11, "bold"), text_color=G.DIM).pack(
            pady=(12, 2), **pad)
        self.check_box = ctk.CTkFrame(left, fg_color="transparent")
        self.check_box.pack(fill="x")
        self.show_checklist()
        bt = ctk.CTkFrame(left, fg_color="transparent")
        bt.pack(fill="x", pady=(12, 0), padx=18)
        self.start_btn = ctk.CTkButton(bt, text="▶  Measure my PC", height=38, font=G.font(14, "bold"),
                                       fg_color=G.CARD2, hover_color=G.LINE, text_color=G.TEXT, command=self.start)
        self.start_btn.pack(side="left")
        self.stop_btn = ctk.CTkButton(bt, text="Stop", height=38, width=80, fg_color=G.CARD2, hover_color=G.LINE,
                                      text_color=G.TEXT, command=self.stop, state="disabled")
        self.stop_btn.pack(side="left", padx=8)
        self.resume_btn = ctk.CTkButton(left, text="Resume the stopped measurement", height=34, fg_color=G.CARD2,
                                        hover_color=G.LINE, text_color=G.TEXT, command=self.resume)
        self.progress = ctk.CTkLabel(left, text="", font=G.font(12, "bold"), text_color=G.ACCENT, wraplength=310,
                                     justify="left")
        self.progress.pack(pady=(10, 14), **pad)
        self.show_finish()

        self.right = ctk.CTkScrollableFrame(m, fg_color=G.CARD, corner_radius=14)
        self.right.grid(row=0, column=1, sticky="nsew")

    def show_finish(self):
        """Before a start: when the picked measurement would end if started now."""
        if self.thread is not None and self.thread.is_alive():
            return
        scenario = next(k for k, label in SWEEP_KINDS if label == self.kind_menu.get())
        self.progress.configure(text=finish_text(HOURS[scenario]), text_color=self.G.MUTED)

    def recommend(self):
        """Recommend from the measured sweep shown on the right when there is one, else from the estimates."""
        p = getattr(self, "shown", None)
        if p:
            self.find_for_goal(p)
        else:
            self.app.recommend()

    def mode(self):
        """The display mode picked for the sweep ("vr", "mine" or a standard screen test's key)."""
        return self.app.MODES.get(self.mode_pick.get(), "vr")

    def show_checklist(self):
        for w in self.check_box.winfo_children():
            w.destroy()
        for line in checklist(self.mode()):
            self.ctk.CTkLabel(self.check_box, text="•  " + line, font=self.G.font(12), text_color=self.G.MUTED,
                              wraplength=290, justify="left").pack(padx=18, anchor="w")

    # ---------- results ----------
    def refresh(self):
        from . import estimate, sweep
        busy = self.thread is not None and self.thread.is_alive()
        if not busy and not self.app.run_obj and sweep.Sweep.unfinished():
            self.resume_btn.pack(pady=(8, 0), padx=18, anchor="w")
        else:
            self.resume_btn.pack_forget()
        self.profiles = estimate.saved_profiles()
        chosen = next((p for p in self.profiles if p.get("sweep") == getattr(self, "chosen", None)), None)
        shown = chosen or (self.profiles[0] if self.profiles else None)
        sig = json.dumps(shown, sort_keys=True, default=str) if shown else None
        if busy or sig != getattr(self, "_shown_sig", 0):      # rebuilding the table takes seconds: only when it changed
            self._shown_sig = sig
            self.show_profile(shown)
        from . import account
        bsig = (sig, self.G.history_sig(), self.app.scene["id"], self.app.mode_menu.get(),
                account.load().get("retest_due"))
        if bsig != getattr(self, "_balance_sig", None):
            self._balance_sig = bsig
            self.show_balance()

    def pick(self, label):
        """Show the sweep picked in the list at the top of the results."""
        titles = {sc["id"]: sc["title"] for sc in self.app.scenes}
        p = next((p for p in self.profiles if profile_label(p, titles) == label), None)
        if p:
            self.chosen = p.get("sweep")
            self.show_profile(p)

    # ---------- what holds the PC back, and the three balances ----------
    def show_balance(self):
        from . import estimate
        G, ctk = self.G, self.ctk
        for w in self.balance_box.winfo_children():
            w.destroy()
        pad = dict(padx=18, anchor="w")
        from . import journey
        nxt = journey.next_step(self.app.journey_state())
        if nxt and nxt[1] in ("retest", "bench"):
            box = ctk.CTkFrame(self.balance_box, fg_color=G.CARD2, corner_radius=10, border_width=2,
                               border_color=G.ACCENT)
            box.pack(fill="x", padx=18, pady=(14, 0))
            ctk.CTkLabel(box, text="NEXT STEP", font=G.font(11, "bold"), text_color=G.ACCENT).pack(
                padx=12, pady=(8, 0), anchor="w")
            ctk.CTkLabel(box, text=nxt[0], font=G.font(13, "bold"), text_color=G.TEXT, wraplength=270,
                         justify="left").pack(padx=12, anchor="w")
            ctk.CTkButton(box, text="Benchmark my settings  ›", height=32, font=G.font(12, "bold"),
                          fg_color=G.ACCENT, hover_color=G.ACCENT_HOVER, text_color="#ffffff",
                          command=lambda a=nxt[1]: self.app.next_action(a)).pack(padx=12, pady=(6, 10), anchor="w")
        best, fallback = estimate.latest(self.app.scene["id"])
        r = best or fallback
        if r:
            head, why = G.held_back(r)
            who = G.limited_by(r)
            scene = next((x for x in self.app.scenes if x["id"] == r.get("replay")), None) or r.get("scene")
            tip = estimate.advice_text(r.get("settings") or {}, who, scene)
            if head:
                ctk.CTkLabel(self.balance_box, text="WHAT HOLDS YOUR PC BACK", font=G.font(11, "bold"),
                             text_color=G.DIM).pack(pady=(14, 0), **pad)
                ctk.CTkLabel(self.balance_box, text=head, font=G.font(18, "bold"),
                             text_color=G.CPU_COLOR if who == "CPU" else G.GPU_COLOR).pack(**pad)
                ctk.CTkLabel(self.balance_box, text=f"{why} {tip}".strip(), font=G.font(12), text_color=G.MUTED,
                             wraplength=300, justify="left").pack(**pad)
        ctk.CTkLabel(self.balance_box, text="Pick a balance", font=G.font(20, "bold"), text_color=G.TEXT).pack(
            pady=(16, 0), **pad)
        ctk.CTkLabel(self.balance_box, text="Ready-made changes from your own settings, between looks and fps. "
                     "See them and test them before anything changes.", font=G.font(12), text_color=G.MUTED,
                     wraplength=300, justify="left").pack(pady=(0, 8), **pad)
        opts = self.app.balance_options(getattr(self, "shown", None))
        if not opts:
            ctk.CTkLabel(self.balance_box, text="Run the benchmark once and these appear.", font=G.font(12),
                         text_color=G.DIM).pack(**pad)
            return
        for name, ch, f0, f1 in opts:
            self.balance_card(name, ch, f0, f1)

    def balance_card(self, name, ch, f0, f1):
        from . import estimate
        G, ctk = self.G, self.ctk
        pick = name == "Balanced"
        card = ctk.CTkFrame(self.balance_box, fg_color=G.CARD2, corner_radius=10, border_width=2,
                            border_color=G.ACCENT if pick else G.CARD2)
        card.pack(fill="x", padx=18, pady=(0, 8))
        top = ctk.CTkFrame(card, fg_color="transparent")
        top.pack(fill="x", padx=12, pady=(8, 0))
        ctk.CTkLabel(top, text=name, font=G.font(14, "bold"), text_color=G.TEXT).pack(side="left")
        if pick:
            ctk.CTkLabel(top, text="suggested", font=G.font(11, "bold"), text_color=G.ACCENT).pack(side="left", padx=6)
        d = f1 - f0
        fig = f"≈ {f1:.0f} fps" + (f"  ({d:+.0f})" if abs(d) >= 0.5 else "")
        ctk.CTkLabel(top, text=fig, font=G.font(14, "bold"), text_color=G.TEXT).pack(side="right")
        ctk.CTkLabel(card, text=estimate.OPTION_TEXT[name], font=G.font(11), text_color=G.MUTED, wraplength=270,
                     justify="left").pack(padx=12, anchor="w")
        if ch:
            n = len(ch)
            link = ctk.CTkLabel(card, text=f"See the {n} change{'s' if n > 1 else ''} ›", font=G.font(11, "bold"),
                                text_color=G.ACCENT, cursor="hand2")
            link.pack(padx=12, pady=(2, 8), anchor="w")
            for w in (card, top, link):
                w.bind("<Button-1>", lambda _e, n=name: self.app.open_option(n, getattr(self, "shown", None)))
        else:
            ctk.CTkLabel(card, text="Your settings are already there.", font=G.font(11), text_color=G.DIM).pack(
                padx=12, pady=(2, 8), anchor="w")

    # ---------- submitting a whole sweep ----------
    def submit_all_row(self, profile):
        """A button that sends every run of this sweep to the leaderboard (the ones not sent yet)."""
        G, ctk = self.G, self.ctk
        runs = sweep_runs(profile, G.history())
        if not runs:
            return
        todo = [r for r in runs if not r.get("_submitted")]
        row = ctk.CTkFrame(self.right, fg_color="transparent")
        row.pack(fill="x", padx=16, pady=(10, 4))
        ctk.CTkButton(row, text="Ask an AI about this sweep", height=32, font=G.font(12, "bold"), fg_color=G.ACCENT,
                      hover_color=G.ACCENT_HOVER, text_color="#ffffff",
                      command=lambda: self.ask_ai(profile)).pack(side="right")
        self.sub_btn = ctk.CTkButton(row, height=32, font=G.font(12, "bold"), fg_color=G.CARD2, hover_color=G.LINE,
                                     text_color=G.TEXT, command=lambda: self.submit_all(profile))
        self.sub_btn.pack(side="left")
        self.sub_note = ctk.CTkLabel(row, text="", font=G.font(11), text_color=G.MUTED)
        self.sub_note.pack(side="left", padx=10)
        if todo:
            self.sub_btn.configure(text=f"Submit all {len(todo)} runs to the leaderboard", state="normal")
            self.sub_note.configure(text="Each lands on its own board, under your name." if len(todo) == len(runs)
                                    else f"{len(runs) - len(todo)} already submitted.")
        else:
            self.sub_btn.configure(text=f"All {len(runs)} runs submitted ✓", state="disabled")

    def ask_ai(self, profile):
        """The whole sweep as one file for an AI chat."""
        from . import bundle, engine, sweep
        self.G.AskAIWindow(self.app, "sweep",
                           lambda: bundle.sweep_for_ai(profile.get("sweep", ""), sweep.SWEEPS, engine.RESULTS))

    def submit_all(self, profile):
        from . import account, upload
        G = self.G
        if getattr(self, "_submitting", False):
            return
        todo = [r for r in sweep_runs(profile, G.history()) if not r.get("_submitted")]
        if not todo:
            return
        if not (account.discord() or {}).get("token"):
            messagebox.showinfo("Sign in to submit", "Sign in with Discord first: click your name in the top right.")
            return
        if not messagebox.askyesno("Submit all", f"Send all {len(todo)} runs of this measurement to the public "
                                   "leaderboard? Each includes your Discord name, PC name, hardware, settings and "
                                   "the names of apps running during the test."):
            return
        self._submitting = True
        state = {"done": 0, "failed": 0, "msg": "", "end": False}

        def work():
            for r in todo:
                ok, msg = upload.submit(r)
                if ok:
                    G.mark_submitted(r)
                    state["done"] += 1
                else:
                    state["failed"] += 1
                    state["msg"] = msg
                    if "Sign in" in msg or "isn't set up" in msg:
                        break               # the rest would fail the same way
            state["end"] = True
        threading.Thread(target=work, daemon=True).start()

        def watch():
            n = state["done"] + state["failed"]
            if not state["end"]:
                self.sub_btn.configure(text=f"Submitting {n + 1} of {len(todo)}...", state="disabled")
                self.right.after(300, watch)
                return
            self._submitting = False
            self.app.log(f"Sweep submitted: {state['done']} sent, {state['failed']} not sent. {state['msg']}".strip())
            if state["failed"]:
                messagebox.showwarning("Submit all", f"{state['done']} of {len(todo)} sent. The rest weren't: "
                                       f"{state['msg']}\n\nPress Submit all again to retry them.")
            self._shown_sig = None          # redraw with the new count
            self.refresh()
        watch()

    def show_profile(self, profile):
        G, ctk = self.G, self.ctk
        for w in self.right.winfo_children():
            w.destroy()
        pad = dict(padx=16, anchor="w")
        profiles = getattr(self, "profiles", [])
        if profile and profiles:
            titles = {sc["id"]: sc["title"] for sc in self.app.scenes}
            row = ctk.CTkFrame(self.right, fg_color="transparent")
            row.pack(fill="x", padx=16, pady=(14, 0))
            ctk.CTkLabel(row, text="Showing", font=G.font(12, "bold"), text_color=G.TEXT).pack(side="left")
            menu = ctk.CTkOptionMenu(row, values=[profile_label(p, titles) for p in profiles], fg_color=G.CARD2,
                                     button_color=G.LINE, text_color=G.TEXT, width=520, dynamic_resizing=False,
                                     command=self.pick)
            menu.set(profile_label(profile, titles))
            menu.pack(side="left", padx=10)
            if profile is not profiles[0]:
                ctk.CTkLabel(row, text="(an older sweep: Find settings uses this one)", font=G.font(11),
                             text_color=G.DIM).pack(side="left")
        if not profile:
            self.shown = None
            ctk.CTkLabel(self.right, text="Your PC hasn't been measured yet", font=G.font(18, "bold"),
                         text_color=G.TEXT).pack(pady=(14, 0), **pad)
            ctk.CTkLabel(self.right, text="Until it is, Recommend settings works from estimates: costs measured on a "
                         "reference PC and scaled to yours (within about 15% of real runs there). Measure my PC replaces them "
                         "with your own numbers and needs no clicks once it's going.", font=G.font(13),
                         text_color=G.MUTED, wraplength=640, justify="left").pack(pady=(2, 8), **pad)
            self.legend()
            return
        b = profile["baseline"]
        self.shown = profile
        when, _kind = _when_and_kind(profile.get("sweep", ""))
        ctk.CTkLabel(self.right, text="What each setting costs on your PC", font=G.font(18, "bold"),
                     text_color=G.TEXT).pack(pady=(14, 0), **pad)
        w0 = b.get("work_ms") or 0
        ctk.CTkLabel(self.right, text=(f"Measured on {when}, {where_measured(profile).rstrip('.')}. Your own settings ran at about "
                                       f"{1000 / w0:.0f} fps. " if w0 else f"Measured on {when}. ") +
                     "Recommend settings on the left now uses these numbers.", font=G.font(12),
                     text_color=G.MUTED, wraplength=640, justify="left").pack(**pad)
        self.submit_all_row(profile)
        self.cost_table(cost_rows(profile))
        details = ctk.CTkFrame(self.right, fg_color="transparent")
        link = ctk.CTkLabel(self.right, text="Show details ›", font=G.font(11), text_color=G.MUTED, cursor="hand2")
        link.pack(pady=(10, 0), **pad)

        def toggle(_e=None):
            if details.winfo_manager():
                details.pack_forget()
                link.configure(text="Show details ›")
            else:
                details.pack(fill="x", after=link)
                link.configure(text="Hide details ‹")
        link.bind("<Button-1>", toggle)
        ctk.CTkLabel(details, text=(f"Your settings: CPU {b.get('cpu_ms') or 0:.2f} ms, GPU "
                                    f"{b.get('gpu_ms') or 0:.2f} ms per frame (work {w0:.2f} ms, worst 1% "
                                    f"{b.get('work_p99_ms') or 0:.2f} ms)."), font=G.font(12),
                     text_color=G.DIM, wraplength=640, justify="left").pack(**pad)
        runs = profile.get("baseline_runs") or []
        if len(runs) >= 2:
            ctk.CTkLabel(details, text=(f"Baseline drift over the sweep: {min(runs):.2f}–{max(runs):.2f} ms "
                                        f"({len(runs)} baseline runs, noise ±{profile.get('noise_ms', 0):.2f} "
                                        "ms)."), font=G.font(12), text_color=G.DIM).pack(**pad)
        if profile.get("merged_from"):
            ctk.CTkLabel(details, text=("Combines this sweep with your earlier sweep "
                                        f"{', '.join(profile['merged_from'])}, which started from the same "
                                        "settings."), font=G.font(12), text_color=G.DIM, wraplength=640,
                         justify="left").pack(**pad)
        ctk.CTkLabel(details, text=NEUTRAL_NOTE, font=G.font(11), text_color=G.DIM, wraplength=640,
                     justify="left").pack(pady=(2, 4), **pad)
        self.cost_table(cost_rows(profile), parent=details, full=True)
        apps = profile.get("apps") or []
        if apps:
            ctk.CTkLabel(details, text="WHAT ELSE WAS RUNNING (average over the sweep)", font=G.font(11, "bold"),
                         text_color=G.DIM).pack(pady=(14, 2), **pad)
            t = tk.Frame(details, bg=G.CARD)
            t.pack(fill="x", padx=16)
            for j, h in enumerate(("App", "CPU %", "GPU %", "VRAM MB", "RAM MB")):
                tk.Label(t, text=h, font=G.tkfont(10, "bold"), fg=G.DIM, bg=G.CARD).grid(row=0, column=j, sticky="w",
                                                                                        padx=6)
            for i, a in enumerate(apps, start=1):
                vals = (a["process"], f"{a['cpu_avg']:.1f}", f"{a['gpu_avg']:.1f}", f"{a['vram_avg']:.0f}",
                        f"{a['ram_avg']:.0f}")
                for j, v in enumerate(vals):
                    tk.Label(t, text=v, font=G.tkfont(11), fg=G.TEXT if j == 0 else G.MUTED, bg=G.CARD
                             ).grid(row=i, column=j, sticky="w", padx=6)
        self.legend()

    def research_section(self):
        """The newest research-leads sweep: each hidden setting's fps change against your own value, both runs,
        the spread between them, and whether iRacing slowed the replay."""
        from . import estimate
        rp = estimate.saved_profiles(research=True)
        if not rp:
            return
        G, ctk, p = self.G, self.ctk, rp[0]
        when, _k = _when_and_kind(p.get("sweep", ""))
        ctk.CTkLabel(self.right, text="RESEARCH LEADS", font=G.font(11, "bold"), text_color=G.DIM).pack(
            pady=(18, 2), padx=16, anchor="w")
        base = [x for x in p.get("baseline_fps_runs") or [] if x]
        text = f"Measured on {when}, {where_measured(p).rstrip('.')}. "
        if base:
            text += (f"Your own settings ran at {min(base):.1f}–{max(base):.1f} fps over {len(base)} baseline runs. ")
        spd = p.get("replay_speed_min")
        if spd is not None:
            text += ("The replay always played at full speed." if spd >= 0.97 else
                     f"In at least one test iRacing slowed the replay to {spd:.0%} speed, which eases that test.")
        ctk.CTkLabel(self.right, text=text + " These are only shown: Recommend never changes them.", font=G.font(11),
                     text_color=G.DIM, wraplength=640, justify="left").pack(padx=16, anchor="w")
        t = tk.Frame(self.right, bg=G.CARD)
        t.pack(fill="x", padx=16, pady=(6, 0))
        for j, h in enumerate(("Setting", "Yours", "Tested", "fps", "1% low", "Runs (fps)", "Spread")):
            tk.Label(t, text=h, font=G.tkfont(10, "bold"), fg=G.DIM, bg=G.CARD).grid(row=0, column=j, sticky="w", padx=6)
        for i, r in enumerate(research_rows(p), start=1):
            for j, v in enumerate(r):
                tk.Label(t, text=v, font=G.tkfont(11, "bold" if j == 3 else "normal"),
                         fg=G.TEXT if j in (0, 3) else G.MUTED, bg=G.CARD).grid(row=i, column=j, sticky="w", padx=6)

    def legend(self):
        """Which settings each kind of sweep tests, with the options each one has."""
        self.research_section()
        G, ctk = self.G, self.ctk
        ctk.CTkLabel(self.right, text="WHICH SETTINGS EACH MEASUREMENT TESTS", font=G.font(11, "bold"),
                     text_color=G.DIM).pack(pady=(18, 2), padx=16, anchor="w")
        ctk.CTkLabel(self.right, text="Every test restarts the sim, so any setting can be in either list. Common "
                     "settings are the ones that usually cost the most; the full sweep tests both lists.",
                     font=G.font(11), text_color=G.DIM, wraplength=640, justify="left").pack(padx=16, anchor="w")
        t = tk.Frame(self.right, bg=G.CARD)
        t.pack(fill="x", padx=16, pady=(6, 16))
        last, i = None, 0
        for r in legend_rows():
            if r["group"] != last:
                last = r["group"]
                title = "COMMON SETTINGS" if last == "Common" else "REMAINING SETTINGS"
                tk.Label(t, text=title, font=G.tkfont(10, "bold"), fg=G.ACCENT, bg=G.CARD).grid(
                    row=i, column=0, columnspan=3, sticky="w", padx=6, pady=(8, 2))
                i += 1
            vals = (r["setting"], r["options"], r["note"])
            for j, v in enumerate(vals):
                tk.Label(t, text=v, font=G.tkfont(11, "bold" if j == 0 else "normal"),
                         fg=G.TEXT if j == 0 else (G.MUTED if j == 1 else G.DIM), bg=G.CARD, wraplength=380,
                         justify="left").grid(row=i, column=j, sticky="w", padx=6)
            i += 1

    def cost_table(self, rows, parent=None, full=False):
        """Each setting's cost on this PC, the most expensive first: fps change and a bar. full adds the CPU, GPU
        and VRAM columns (in Details)."""
        G = self.G
        t = tk.Frame(parent or self.right, bg=G.CARD)
        t.pack(fill="x", padx=16, pady=(12, 0))
        heads = ("Setting", "Level", "fps", "", "CPU ms", "GPU ms", "VRAM MB", "") if full else \
            ("Setting", "Level", "fps", "", "")
        for j, h in enumerate(heads):
            tk.Label(t, text=h, font=G.tkfont(10, "bold"), fg=G.DIM, bg=G.CARD).grid(row=0, column=j, sticky="w",
                                                                                    padx=6)
        top = max([abs(r["d_work_ms"] or 0) for r in rows] + [0.5])
        worst = {}
        for r in rows:
            worst[r["key"]] = max(worst.get(r["key"], 0), abs(r["d_work_ms"] or 0))
        rows = sorted(rows, key=lambda r: -worst[r["key"]])          # most expensive settings first, levels in order
        last = None
        for i, r in enumerate(rows, start=1):
            name = r["setting"] if r["key"] != last else ""
            last = r["key"]
            fps = "" if r["d_fps"] is None else "0" if abs(r["d_fps"]) < 0.05 else f"{r['d_fps']:+.1f}"
            vals = [name, r["level"], fps]
            for j, v in enumerate(vals):
                tk.Label(t, text=v, font=G.tkfont(11 if j != 2 else 12, "bold" if j in (0, 2) else "normal"),
                         fg=G.TEXT if j != 1 else G.MUTED, bg=G.CARD).grid(row=i, column=j, sticky="w", padx=6)
            bar = tk.Canvas(t, width=140, height=12, bg=G.CARD, highlightthickness=0)
            bar.grid(row=i, column=3, padx=6)
            dw = r["d_work_ms"] or 0
            wpx = int(abs(dw) / top * 64)
            color = G.ACCENT if dw > 0 else G.GOOD
            if wpx:
                bar.create_rectangle(70, 2, 70 + wpx, 10, fill=color, outline="") if dw > 0 else \
                    bar.create_rectangle(70 - wpx, 2, 70, 10, fill=color, outline="")
            bar.create_line(70, 0, 70, 12, fill=G.LINE)
            col = 4
            if full:
                for v in (_fmt_ms(r["d_cpu_ms"]), _fmt_ms(r["d_gpu_ms"]),
                          "" if r["d_vram_mb"] is None else f"{r['d_vram_mb']:+.0f}"):
                    tk.Label(t, text=v, font=G.tkfont(11), fg=G.MUTED, bg=G.CARD).grid(row=i, column=col, sticky="w",
                                                                                      padx=6)
                    col += 1
            how = {"screened": "no cost found", "interpolated": "estimated"}.get(r["how"], "")
            tk.Label(t, text=how, font=G.tkfont(10), fg=G.DIM, bg=G.CARD).grid(row=i, column=col, sticky="w", padx=6)

    def find_for_goal(self, profile):
        sc = next((s for s in self.app.scenes if s["id"] == profile.get("scene")), None)
        if sc:
            self.app.scene = sc
        self.app.recommend(profile)

    # ---------- running ----------
    def _scene(self):
        t = self.scene_menu.get()
        return next((s for s in self.app.scenes if s["title"] == t), self.app.scenes[0])

    def _go(self, make):
        from . import engine, sweep
        if self.app.run_obj:
            messagebox.showinfo("A benchmark is running", "Wait for the benchmark to finish, then start the sweep.")
            return
        if engine.sim_running():
            messagebox.showinfo("Close the sim", "Close the iRacing sim first (the iRacing app can stay open).")
            return
        self.stop_flag = threading.Event()
        try:
            sw = make(self.stop_flag)
        except (sweep.SweepError, OSError, ValueError, KeyError) as e:
            messagebox.showerror("Sweep", str(e))
            return
        self.app.sweep_busy = True
        self.start_btn.configure(state="disabled")
        self.stop_btn.configure(state="normal")
        self.resume_btn.pack_forget()
        self.durations, self.t_variant, self.sweep = [], None, sw
        self.open_overlay()

        def work():
            try:
                self.q.put({"profile": str(sw.run())})
            except engine.Cancelled:
                self.q.put({"end": "Stopped. Your own settings are back; Resume carries on from the test that was "
                                   "running."})
            except (sweep.SweepError, engine.BenchError) as e:
                self.q.put({"end": str(e)})
            except Exception as e:      # never leave the page stuck on "running"
                self.q.put({"end": f"The sweep stopped: {e}"})
        self.thread = threading.Thread(target=work, daemon=True)
        self.thread.start()

    def start(self):
        from . import sweep
        try:
            goal = float(self.app.goal.get())
        except ValueError:
            messagebox.showinfo("FPS goal", "Type the fps you'd like at the top, e.g. 90.")
            return
        scenario = next(k for k, label in SWEEP_KINDS if label == self.kind_menu.get())
        mode = self.mode()
        self._go(lambda flag: sweep.Sweep(scenario, self._scene(), goal, mode=mode, status=self.q.put,
                                          stop_flag=flag, confirm=self.ask_headset if mode == "vr" else None))

    def resume(self):
        from . import sweep
        ids = sweep.Sweep.unfinished()
        if ids:
            self._go(lambda flag: sweep.Sweep.resume(ids[0], status=self.q.put, stop_flag=flag,
                                                     confirm=self.ask_headset))

    def stop(self):
        if self.stop_flag:
            self.stop_flag.set()
            self.progress.configure(text="Stopping: putting your settings back...")

    def open_overlay(self):
        """The always-on-top sweep overlay, when the Home page's overlay switch is on."""
        from .gui import ASSETS
        from .overlay import SweepOverlay
        self.close_overlay()
        if getattr(self.app, "overlay_var", None) is not None and not self.app.overlay_var.get():
            return
        self.overlay = SweepOverlay(self.app, ASSETS / "logo_badge.png", stop=self.stop)

    def close_overlay(self):
        ov = getattr(self, "overlay", None)
        if ov is not None and ov.winfo_exists():
            ov.destroy()
        self.overlay = None

    def _overlay(self):
        ov = getattr(self, "overlay", None)
        return ov if ov is not None and ov.winfo_exists() else None

    def ask_headset(self, msg):
        """Called on the sweep's thread when a test's frames collapsed: ask on the window's thread and wait."""
        reply = {"done": threading.Event(), "yes": False}
        self.q.put({"ask": msg, "reply": reply})
        reply["done"].wait()
        return reply["yes"]

    def _answer_headset(self, msg, reply):
        app = self.app
        app.deiconify()
        app.lift()
        app.attributes("-topmost", True)           # come to the front: the person may be in the headset
        app.after(500, lambda: app.attributes("-topmost", False))
        app.bell()
        self.progress.configure(text="Waiting for you: is the headset asleep?")
        try:
            reply["yes"] = messagebox.askyesno("Is the headset asleep?", msg, parent=app)
        finally:
            reply["done"].set()

    def poll(self):
        import time
        try:
            while True:
                s = self.q.get_nowait()
                if "ask" in s:
                    self._answer_headset(s["ask"], s["reply"])
                    continue
                if self._overlay() and "variant" not in s and "profile" not in s and "end" not in s:
                    self.overlay.status(s)
                if "variant" in s:
                    now = time.time()
                    if self.t_variant:
                        self.durations.append(now - self.t_variant)
                    self.t_variant = now
                    pl = self.sweep.planner
                    left = eta_seconds(pl.to_state(), self.durations)
                    total = pl.order + len(pl.queue) + 1
                    self.progress.configure(text=f"{variant_text(s['variant'])}\nTest {pl.order + 1} of about {total}, "
                                                 f"{finish_text(left / 3600).split(': ', 1)[1].replace(' if you start now', '')}",
                                            text_color=self.G.ACCENT)
                    if self._overlay():
                        self.overlay.sweep_progress(pl.order + 1, total, left, variant_text(s["variant"]),
                                                    variant_text(upcoming(pl.to_state())))
                elif "msg" in s and not s.get("done"):
                    self.app.set_status(s["msg"])
                if "profile" in s or "end" in s:
                    self.app.sweep_busy = False
                    self.start_btn.configure(state="normal")
                    self.stop_btn.configure(state="disabled")
                    self.progress.configure(text=s.get("end", "Sweep finished."))
                    if self._overlay():
                        self.overlay.finish("Sweep finished. The results are in the benchmark window." if "profile"
                                            in s else s["end"], ok="profile" in s)
                    self.chosen = None          # show the sweep that just finished
                    self.refresh()
        except queue.Empty:
            pass
        busy = self.thread is not None and self.thread.is_alive()
        if not busy:
            self.start_btn.configure(state="disabled" if self.app.run_obj else "normal")
        self.master.after(300, self.poll)
