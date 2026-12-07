"""Run a settings sweep: one replay test per variant the planner picks, in VR at the headset's 120 Hz.

Every test starts from the person's own VR settings plus the neutral ones (dynamic detail, the frame limiter
and V-Sync off, so no cost is hidden), changes only what the variant says, and puts the person's settings back
when it ends (engine.Run does that, also when it fails or is stopped). Progress is saved after every test in
<sweep>/state.json, so Stop and Resume pick up at the test that was running; the result is
<sweep>/profile.json: what each setting costs on this PC, in milliseconds of CPU and GPU work per frame."""
import hashlib
import json
import shutil
import statistics
from collections import Counter
from datetime import datetime

from . import engine, frames, launcher as launcher_mod, presets, procmon
from .inifile import DRIVE, Ini
from .sweep_levels import NEUTRAL
from .sweep_plan import Planner

SWEEPS = engine.APPDATA / "sweeps"
REFRESH_HZ = 120

DISPLAY_MODE_MSG = "Set iRacing's display mode (top right of the iRacing app) to VR (OpenXR), then press Resume."
FAILURES_MSG = ("Three tests in a row failed. Check the headset is awake (sleep timer off) and the iRacing app is "
                "signed in, then press Resume.")
CHANGED_MSG = ("Your iRacing VR settings changed since this sweep started. Start a new sweep to measure from your "
               "current settings.")


STALL_S = 1.0          # a second or more of collapsed frames means the test didn't measure the settings


def asleep_msg(seconds):
    return (f"The frame rate collapsed for {seconds:.0f} seconds during that test, as it does when the headset "
            "goes to sleep, so the test wasn't counted.\n\nWake the headset (and set its sleep timer off), then "
            "choose Yes to run that test again, or No to stop the sweep (Resume carries on from that test).")


class SweepError(Exception):
    pass


def graphics_sha256(ini_path):
    """Fingerprint of the person's [Graphics Options], leaving out the neutral keys every test sets anyway."""
    sec = Ini(ini_path).section(DRIVE)
    text = "\n".join(f"{k}={v[0]}" for k, v in sorted(sec.items()) if k not in NEUTRAL)
    return hashlib.sha256(text.encode("utf-8")).hexdigest()


def measurement(result):
    """What the planner needs from one engine.Run result."""
    s, passes = result.get("score") or {}, result.get("passes") or []
    cpu, gpu, fps = s.get("cpu_ms"), s.get("gpu_ms"), s.get("avg_fps")
    if cpu is not None and gpu is not None:
        work = max(cpu, gpu)
    elif fps:
        work = 1000 / fps           # no work counters: the frame time is all there is
    else:
        return None
    p99 = [p["work_p99_ms"] for p in passes if p.get("work_p99_ms") is not None]
    vram = [p["pc"]["vram_max_mb"] for p in passes if (p.get("pc") or {}).get("vram_max_mb") is not None]
    return {"cpu_ms": cpu, "gpu_ms": gpu, "work_ms": round(work, 3),
            "work_p99_ms": round(statistics.median(p99), 3) if p99 else round(work, 3),
            "avg_fps": fps, "low1_fps": s.get("low1_fps"), "vram_mb": max(vram) if vram else None,
            "work_source": (passes[0].get("work_source") if passes else None) or "fps"}


class Sweep:
    def __init__(self, scenario, scene, goal, status=print, stop_flag=None, run_factory=engine.Run,
                 launcher=launcher_mod.press_launch, sampler=procmon.sampler, confirm=None, _state=None):
        """confirm(message) -> bool asks the person (Yes: run the test again; No: stop); None reruns without
        asking."""
        self.status, self.stop_flag, self.confirm = status, stop_flag, confirm
        self.run_factory, self.launcher, self.sampler = run_factory, launcher, sampler
        if _state:
            self.id, self.scenario, self.scene, self.goal = (_state[k] for k in ("id", "scenario", "scene", "goal"))
            self.baseline, self.baseline_sha256 = _state["baseline"], _state["baseline_sha256"]
            self.planner = Planner.from_state(_state["planner"])
            self.consecutive_failures = 0           # Resume means the person has fixed what was failing
            return
        ini = engine.vr_ini_path()
        if not ini.exists():
            raise SweepError("Couldn't find iRacing's VR settings. Run iRacing in VR once (pick OpenXR when it "
                             "asks), close it, then try again.")
        self.scenario, self.scene, self.goal = scenario, dict(scene), goal
        self.id = f"{datetime.now():%Y-%m-%d_%H%M%S}_{scenario}"
        self.baseline = {k: v for k, v in presets.mine(ini)["settings"].items() if k not in NEUTRAL}
        self.baseline_sha256 = graphics_sha256(ini)
        self.planner = Planner(scenario, self.baseline, self.scene)
        self.consecutive_failures = 0

    @property
    def dir(self):
        return SWEEPS / self.id

    def say(self, msg, **kw):
        self.status({"time": datetime.now().strftime("%H:%M:%S"), "msg": msg, **kw})

    # ---------- saving ----------
    def save(self):
        self.dir.mkdir(parents=True, exist_ok=True)
        state = {"id": self.id, "scenario": self.scenario, "scene": self.scene, "goal": self.goal,
                 "baseline": self.baseline, "baseline_sha256": self.baseline_sha256,
                 "planner": self.planner.to_state(), "consecutive_failures": self.consecutive_failures}
        tmp = self.dir / "state.json.tmp"
        tmp.write_text(json.dumps(state, indent=1))
        tmp.replace(self.dir / "state.json")

    @classmethod
    def resume(cls, sweep_id, **kw):
        state = json.loads((SWEEPS / sweep_id / "state.json").read_text())
        if graphics_sha256(engine.vr_ini_path()) != state["baseline_sha256"]:
            raise SweepError(CHANGED_MSG)
        return cls(state["scenario"], state["scene"], state["goal"], _state=state, **kw)

    @staticmethod
    def unfinished():
        """Ids of sweeps that were stopped before the end, newest first."""
        if not SWEEPS.exists():
            return []
        return [d.name for d in sorted(SWEEPS.iterdir(), reverse=True)
                if (d / "state.json").exists() and not (d / "profile.json").exists()]

    # ---------- running ----------
    def _more_if(self, p):
        """A second pass only when this one lands near the line between "costs nothing" and "costs something"."""
        pl = self.planner
        if len(pl.baselines) < 2 or p.get("cpu_ms") is None or p.get("gpu_ms") is None:
            return False
        d = abs(max(p["cpu_ms"], p["gpu_ms"]) - pl.results[pl.baselines[-1]]["m"]["work_ms"])
        return pl.noise_ms < d <= 2 * pl.noise_ms

    def _keep_apps(self, run, vid):
        work = getattr(run, "work", None)
        if not work:
            return
        apps = self.dir / "apps"
        apps.mkdir(parents=True, exist_ok=True)
        for f in sorted(work.glob("pass*_apps.csv")):
            shutil.copy2(f, apps / f"{vid}_{f.name}")

    @staticmethod
    def _stall_s(run):
        work = getattr(run, "work", None)
        if not work:
            return 0.0
        return max([frames.longest_stall_s(f) for f in sorted(work.glob("pass*_sim.csv"))] + [0.0])

    def _headset_awake(self, seconds):
        """The test's frames collapsed: ask whether to run it again (True) or stop (raises Cancelled, so the
        test isn't recorded and Resume runs it again)."""
        msg = asleep_msg(seconds)
        self.say(f"Frame rate collapsed for {seconds:.0f} s: is the headset asleep?", asleep=True)
        if self.confirm is not None and not self.confirm(msg):
            raise engine.Cancelled()

    def run(self):
        self.save()
        v = None
        while True:
            if self.stop_flag is not None and self.stop_flag.is_set():
                raise engine.Cancelled()
            v = v or self.planner.next_variant()        # v is kept when its test runs again
            if v is None:
                break
            if graphics_sha256(engine.vr_ini_path()) != self.baseline_sha256:
                # changed in iRacing (or by the app) between tests: the rest would be measured from other settings
                raise SweepError(CHANGED_MSG)
            self.say(f"Test {self.planner.order + 1}: {v['label']}", variant=v)
            settings = {**self.baseline, **NEUTRAL, **v["changes"]}
            run = self.run_factory(settings, passes=1, seconds=40, warmup=15, test_mode="vr", scene=self.scene,
                                   status=self.status, launcher=self.launcher, sampler=self.sampler,
                                   tags={"sweep": self.id, "variant": v},
                                   more_if=None if v["kind"] == "baseline" else self._more_if)
            if self.stop_flag is not None:
                run.stop_flag = self.stop_flag
            try:
                result = run.run()          # engine.Cancelled goes up: this variant isn't recorded, Resume reruns it
                m = measurement(result)
                if m is None:
                    raise engine.BenchError("The test gave no frame rate or frame work.")
                stall = self._stall_s(run)
                if stall >= STALL_S:
                    self._headset_awake(stall)
                    continue                            # the same test again
            except engine.BenchError as e:
                if "display mode" in str(e):
                    raise SweepError(DISPLAY_MODE_MSG) from e
                self.say(f"That test failed: {e}")
                self.planner.record(v["id"], None)
                self.consecutive_failures += 1
                self.save()
                if self.consecutive_failures >= 3:
                    raise SweepError(FAILURES_MSG) from e
                v = None
                continue
            self._keep_apps(run, v["id"])
            self.planner.record(v["id"], m)
            self.consecutive_failures = 0
            self.save()
            v = None
        return self._write_profile()

    def _add_earlier(self, profile):
        """A common or remaining sweep measures only part of the settings: add what the newest earlier sweep of
        the same replay measured for the other settings, when it started from exactly the same settings (each
        cost is measured against those settings, so after a change they no longer add up)."""
        if not SWEEPS.exists():
            return
        found = []
        for f in SWEEPS.glob("*/profile.json"):
            if f.parent.name == self.id:
                continue
            try:
                other = json.loads(f.read_text())
            except (OSError, ValueError):
                continue
            if other.get("scene") == profile["scene"] and other.get("baseline", {}).get("settings") == self.baseline:
                found.append((f.stat().st_mtime, other))
        if not found:
            return
        other = max(found, key=lambda t: t[0])[1]
        added = {k: v for k, v in (other.get("costs") or {}).items() if k not in profile["costs"]}
        if added:
            profile["costs"].update(added)
            profile["merged_from"] = [other["sweep"]]

    def _write_profile(self):
        pl = self.planner
        base = [pl.results[i]["m"] for i in pl.baselines]

        def mean(k):
            vals = [b[k] for b in base if b.get(k) is not None]
            return round(statistics.mean(vals), 3) if vals else None
        sources = Counter(r["m"].get("work_source") for r in pl.results.values())
        profile = {
            "version": 1, "sweep": self.id, "scenario": self.scenario, "scene": self.scene.get("id"),
            "refresh_hz": REFRESH_HZ,
            "goal": self.goal, "neutral": NEUTRAL,
            "baseline": {"settings": self.baseline,
                         **{k: mean(k) for k in ("cpu_ms", "gpu_ms", "work_ms", "work_p99_ms", "avg_fps", "low1_fps")}},
            "costs": pl.costs(),
            "noise_ms": round(pl.noise_ms, 3),
            "baseline_runs": [pl.results[i]["m"]["work_ms"] for i in pl.baselines],
            "work_source": sources.most_common(1)[0][0] if sources else None,
            "apps": procmon.summarise(sorted((self.dir / "apps").glob("*_apps.csv"))),
        }
        if self.scenario != "full":
            self._add_earlier(profile)
        out = self.dir / "profile.json"
        out.write_text(json.dumps(profile, indent=1))
        self.say(f"Sweep finished: {out}", done=True, profile=str(out))
        return out
