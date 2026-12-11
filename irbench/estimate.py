"""Estimate how fps changes when settings change, starting from a real benchmark run on this PC.

Each setting has a cost in CPU and GPU time per frame, measured on the reference PC (Ryzen 7 5700X3D +
RTX 5070, triples 7680x1440, Daytona night rain, 60 cars: CPU 23.6 ms, GPU 17.3 ms per frame) by changing one
setting at a time. Costs are scaled to this PC by how its own CPU and GPU time compare with the reference
(a slower CPU pays more per car, a bigger screen pays more GPU time per effect). The frame takes as long as
the slower of the two, so a GPU-only setting costs little on a CPU-limited PC and the other way round.

MEASURED settings come from repeated sweep runs. The rest are rough figures from how iRacing usually
behaves; the window marks those estimates as rough."""
import json

from . import engine

REF_CPU, REF_GPU = 23.6, 17.3          # ms per frame on the reference run

# key -> {value: (cpu ms, gpu ms)} at the reference, absolute from the cheapest value
TABLE = {
    "CarDetail": {"0": (0, 0), "1": (0.1, 0.05), "2": (0.73, 0.25)},
    "ObjectDetail": {"0": (0, 0), "1": (0.29, 0.07), "2": (1.0, 0.5)},
    "GrandstandDetail": {"0": (0, 0), "1": (0.66, 0.6), "2": (0.62, 0.59)},
    "WeekendDetail": {"0": (0, 0), "1": (0.46, 0.15), "2": (0.6, 0.3)},
    "CrowdDetail": {"0": (0, 0), "1": (0.02, 0), "2": (0.03, 0), "3": (0.05, 0.02)},
    "PitObjectDetail": {"0": (0, 0), "1": (0.25, 0), "2": (0.5, 0.05), "3": (1.05, 0.1)},
    "FoliageDetail": {"0": (0, 0), "1": (0.1, 0.2), "2": (0.2, 0.5), "3": (0.39, 0.97)},
    "DNSMEnable": {"0": (0, 0), "1": (3.51, 0.64)},           # 7 Dec and 8 Dec sweeps averaged
    "HeadlightLevel": {"0": (0, 0), "1": (0, 0), "2": (0, 0)},
    "ShaderQuality": {"0": (0, 0), "1": (0.2, 0.2), "2": (0.22, 0.75), "3": (0.3, 1.25)},   # 2 and 3: 8 Dec sweep
    "SSAO": {"0": (0, 0), "1": (0.13, 0.61)},
    "TwoPassTrees": {"0": (0, 0), "1": (0, 0.02)},
    # measured 7 Dec 2026 on the reference PC (own triples, night dry, 2 paired runs each): fps change turned
    # into main-thread ms (the run was CPU limited), GPU ms from PresentMon
    "ShadowDetail": {"0": (0, 0), "1": (0.45, 0)},
    "SSRLevel": {"0": (0, 0), "1": (0, 3.45), "2": (0.68, 4.95)},
    "ParticleDetail": {"0": (0, 0), "1": (0.82, 0.02), "2": (1.05, 0.03)},    # 7 and 8 Dec averaged
    "VirtualMirrors": {"0": (0, 0), "1": (0.05, 0)},
    "MirrorDetail": {"0": (0, 0), "1": (0.27, 0.38)},
    "HeadlightsInMirrors": {"0": (0, 0), "1": (0.07, 0)},
    "HeatHaze": {"0": (0, 0), "1": (0.34, 0.56)},
    "EnableHDR": {"0": (0, 0), "1": (0.2, 1.03)},
    "DepthOfField": {"0": (0, 0), "1": (0.55, 0.87)},
    "EnableTireMarks": {"0": (0, 0), "1": (0.01, 0.25)},
    # rough
    "DynamicShadowMaps": {"0": (0, 0), "1": (1.5, 1.5)},
    "SteeringWheel": {"0": (0, 0), "1": (0.05, 0.05), "2": (0.05, 0.05), "3": (0.05, 0.05)},
    "DriverHands": {"0": (0, 0), "1": (0.1, 0.05)},
    # measured 8 Dec 2026 (full sweep, own triples, night rain): turning it off moves work onto the main thread
    "ParallelSorting": {"0": (2.09, 0), "1": (0, 0)},
}
# sliders whose cost isn't a straight line: (value, cpu ms, gpu ms) from the cheapest end, read between points.
# Measured 8 Dec 2026 on the reference PC (full sweep plus two rounds of single runs, own triples, night rain,
# a 60-car field): cars past about 30 hardly cost more, since only so many are in view at once, and each
# cockpit mirror costs about 2 ms of main-thread time as it draws the scene again.
CURVES = {
    "MaxCockpitMirrors": [(0, 0, 0), (1, 3.26, 0.88), (2, 5.39, 1.98), (3, 6.69, 2.93), (4, 8.7, 4.05)],
    "MaxCarsToDraw": [(0, 0, 0), (10, 2.7, 0.26), (15, 4.7, 0.42), (20, 5.44, 0.52), (30, 6.65, 0.78),
                      (40, 6.81, 0.83), (50, 6.81, 0.83), (64, 6.97, 0.83)],
    "MaxCarsToDrawInMirrors": [(0, 0, 0), (2, 0.1, 0.02), (4, 0.4, 0.1), (6, 1.0, 0.2), (8, 1.6, 0.32),
                               (64, 5.09, 0.88)],
}
# per unit (cpu ms, gpu ms) for sliders
LINEAR = {
    "MaxPitObjsToDraw": (0.01, 0.0),
}
MEASURED = {"CarDetail", "ObjectDetail", "GrandstandDetail", "WeekendDetail", "CrowdDetail", "PitObjectDetail",
            "FoliageDetail", "DNSMEnable", "HeadlightLevel", "ShaderQuality", "SSAO", "TwoPassTrees",
            "MaxCarsToDraw", "ShadowDetail", "SSRLevel", "ParticleDetail", "VirtualMirrors", "MirrorDetail",
            "HeadlightsInMirrors", "HeatHaze", "EnableHDR", "DepthOfField", "EnableTireMarks", "MaxCockpitMirrors",
            "MaxCarsToDrawInMirrors", "ParallelSorting", "AntiAliasMethod", "MSAASamples"}
# anti-aliasing: share of GPU time, measured 8 Dec 2026 (six single runs and the full sweep agreed)
AA = {("0", None): 0, ("2", None): 0.03, ("3", None): 0.085, ("1", "2"): 0.055, ("1", "4"): 0.11, ("1", "8"): 0.265}
NIGHT_OFF = {"DynamicShadowMaps"}       # day-only effects cost nothing at night
DAY_OFF = {"DNSMEnable", "HeadlightsInMirrors"}


# A CURVES slider is measured only up to here; past it the cost is a guess, so the app says "not measured"
# instead of showing the flat end of the curve as "no change".
MEASURED_UP_TO = {"MaxCarsToDraw": 64}     # 40, 50 and 64 measured 9 Dec 2026: past 40 is nearly free


# ---------- newer measurements without an app update ----------
# The figures above are the ones the app was built with. Newer ones are published as data/estimates.json in the
# repository; the app downloads it at start, keeps a copy, and uses it in place of the built-in figures. A file
# with a newer format than this app understands, or anything malformed, is ignored.
DATA_FORMAT = 1
DATA_URL = "https://raw.githubusercontent.com/stevencase243/iracing-benchmark/main/data/estimates.json"
DATA_CACHE = engine.APPDATA / "estimates.json"
BUILT_IN = None                 # what the app shipped with, set below; .source says which figures are in use
source = {"name": "built in", "updated": None}


def to_data():
    """The figures in use, in the estimates.json layout."""
    return {"format": DATA_FORMAT, "updated": source.get("updated"), "ref_cpu": REF_CPU, "ref_gpu": REF_GPU,
            "table": {k: {v: list(cg) for v, cg in t.items()} for k, t in TABLE.items()},
            "curves": {k: [list(p) for p in pts] for k, pts in CURVES.items()},
            "linear": {k: list(cg) for k, cg in LINEAR.items()},
            "aa": [[m, n, sh] for (m, n), sh in AA.items()],
            "measured": sorted(MEASURED), "measured_up_to": dict(MEASURED_UP_TO),
            "night_off": sorted(NIGHT_OFF), "day_off": sorted(DAY_OFF)}


def dumps(data):
    """estimates.json text with one line per setting, so a person can edit it by hand."""
    j = lambda x: json.dumps(x)
    lines = ["{"]
    items = list(data.items())
    for i, (k, v) in enumerate(items):
        end = "," if i < len(items) - 1 else ""
        if isinstance(v, dict) and v and k in ("table", "curves", "linear", "measured_up_to"):
            rows = [f'  {j(kk)}: {j(vv)}' for kk, vv in v.items()]
            lines.append(f' {j(k)}: {{\n' + ",\n".join(" " + r for r in rows) + f'\n }}{end}')
        elif k == "aa":
            lines.append(f' {j(k)}: [\n' + ",\n".join(f"  {j(r)}" for r in v) + f'\n ]{end}')
        else:
            lines.append(f' {j(k)}: {j(v)}{end}')
    return "\n".join(lines) + "\n}\n"


def _num(x):
    if isinstance(x, bool) or not isinstance(x, (int, float)) or x != x or not -1000 <= x <= 1000:
        raise ValueError(f"not a sensible number: {x!r}")
    return x


def _pair(cg):
    if not isinstance(cg, list) or len(cg) != 2:
        raise ValueError(f"expected [cpu ms, gpu ms], got {cg!r}")
    return _num(cg[0]), _num(cg[1])


def parse(data):
    """Check estimates data and turn it into the tables; raises ValueError if anything is off. Sections a file
    leaves out keep the built-in figures."""
    if not isinstance(data, dict) or not isinstance(data.get("format"), int):
        raise ValueError("not an estimates file")
    if data["format"] > DATA_FORMAT:
        raise ValueError(f"made for a newer app (format {data['format']})")
    out = {}
    if "ref_cpu" in data or "ref_gpu" in data:
        out["ref"] = (_num(data["ref_cpu"]), _num(data["ref_gpu"]))
    if "table" in data:
        out["table"] = {str(k): {str(v): _pair(cg) for v, cg in t.items()} for k, t in data["table"].items()}
    if "curves" in data:
        curves = {}
        for k, pts in data["curves"].items():
            pts = [tuple(_num(x) for x in p) for p in pts]
            if len(pts) < 2 or any(len(p) != 3 for p in pts) or [p[0] for p in pts] != sorted({p[0] for p in pts}):
                raise ValueError(f"curve {k}: needs 2+ points [value, cpu, gpu] in rising order")
            curves[str(k)] = pts
        out["curves"] = curves
    if "linear" in data:
        out["linear"] = {str(k): _pair(cg) for k, cg in data["linear"].items()}
    if "aa" in data:
        out["aa"] = {(str(m), None if n is None else str(n)): _num(sh) for m, n, sh in data["aa"]}
    for name in ("measured", "night_off", "day_off"):
        if name in data:
            out[name] = {str(k) for k in data[name]}
    if "measured_up_to" in data:
        out["measured_up_to"] = {str(k): _num(v) for k, v in data["measured_up_to"].items()}
    return out


def use(parsed, name, updated=None):
    """Swap the figures in use for these (the dicts are changed in place, so everything sees the new ones)."""
    global REF_CPU, REF_GPU
    if "ref" in parsed:
        REF_CPU, REF_GPU = parsed["ref"]
    for target, key in ((TABLE, "table"), (CURVES, "curves"), (LINEAR, "linear"), (AA, "aa"),
                        (MEASURED_UP_TO, "measured_up_to")):
        if key in parsed:
            target.clear()
            target.update(parsed[key])
    for target, key in ((MEASURED, "measured"), (NIGHT_OFF, "night_off"), (DAY_OFF, "day_off")):
        if key in parsed:
            target.clear()
            target.update(parsed[key])
    _BASE.clear()
    source.update(name=name, updated=updated)


def load_data(download=True, timeout=8):
    """Use the newest figures: downloaded if possible, else the last copy kept, else the built-in ones.
    Returns where they came from. Safe to call from a background thread at start."""
    if download:
        try:
            import urllib.request
            req = urllib.request.Request(DATA_URL, headers={"User-Agent": "iRacingBenchmark"})
            with urllib.request.urlopen(req, timeout=timeout) as r:
                raw = r.read().decode()
            data = json.loads(raw)
            parsed = parse(data)
            engine.APPDATA.mkdir(parents=True, exist_ok=True)
            DATA_CACHE.write_text(raw, encoding="utf-8")
            use(parsed, "downloaded", data.get("updated"))
            return source["name"]
        except Exception:
            pass                # offline, or a bad file: fall back to the copy kept last time
    try:
        data = json.loads(DATA_CACHE.read_text(encoding="utf-8"))
        use(parse(data), "kept copy", data.get("updated"))
    except Exception:
        pass
    return source["name"]


def beyond_measured(key, *values):
    """True when any of the values is past what was measured for this slider."""
    top = MEASURED_UP_TO.get(key)
    if top is None:
        return False
    for v in values:
        try:
            if float(v) > top:
                return True
        except (TypeError, ValueError):
            pass
    return False


def known(key):
    return key in TABLE or key in LINEAR or key in CURVES or key in ("AntiAliasMethod", "MSAASamples")


def curve(key, value):
    """(cpu ms, gpu ms) of a CURVES slider at `value`: read between the measured points, flat past the ends."""
    pts = CURVES[key]
    try:
        v = float(value)
    except (TypeError, ValueError):
        return 0.0, 0.0
    if v <= pts[0][0]:
        return pts[0][1], pts[0][2]
    for (x0, c0, g0), (x1, c1, g1) in zip(pts, pts[1:]):
        if v <= x1:
            t = (v - x0) / (x1 - x0)
            return c0 + t * (c1 - c0), g0 + t * (g1 - g0)
    return pts[-1][1], pts[-1][2]


def _cost(settings, scene=None):
    """Total (cpu ms, gpu ms, gpu share) of the settings at the reference."""
    night = (scene or {}).get("time", "Night") == "Night"
    wet = (scene or {}).get("weather", "Rain") == "Rain"
    c = g = 0.0
    for k, t in TABLE.items():
        if (night and k in NIGHT_OFF) or (not night and k in DAY_OFF):
            continue
        if k == "SSRLevel" and not wet and str(settings.get("SSRRainOnly", "1")) == "1":
            continue
        dc, dg = t.get(str(settings.get(k, "")), (0, 0))
        c, g = c + dc, g + dg
    for k, (pc, pg) in LINEAR.items():
        try:
            n = float(settings.get(k, 0))
        except ValueError:
            continue
        c, g = c + pc * n, g + pg * n
    for k in CURVES:
        if k in settings:
            dc, dg = curve(k, settings[k])
            c, g = c + dc, g + dg
    method = str(settings.get("AntiAliasMethod", "0"))
    share = AA.get((method, str(settings.get("MSAASamples")) if method == "1" else None), 0)
    return c, g, share


_BASE = []
BUILT_IN = to_data()


def _base():
    """(cpu ms, gpu ms) of a frame at the reference that no setting in the tables changes: the reference run
    (Medium-like race settings) less what those settings cost."""
    if not _BASE:
        from . import presets
        c, g, s = _cost(presets.load("medium")["settings"])
        _BASE.append((max(REF_CPU - c, 4.0), max(REF_GPU / (1 + s) - g, 3.0)))
    return _BASE[0]


class Estimator:
    """Built from one result (a run's JSON). fps(settings) estimates the fps with other settings."""

    def __init__(self, result, scene=None):
        self.result, self.scene = result, scene
        sc = result["score"]
        self.fps0 = sc["avg_fps"]
        self.cpu0 = sc.get("cpu_ms") or 1000 / self.fps0
        self.gpu0 = sc.get("gpu_ms") or 0.7 * 1000 / self.fps0
        self.base = {k: str(v) for k, v in result.get("settings", {}).items()}
        low = sc.get("low1_fps")
        # 1% low as a share of the average on this run: fps dips in a pack scale with the average
        self.low_ratio = min(1.0, low / self.fps0) if low else 0.75
        self.cost0 = _cost(self.base, scene)

    def fps(self, settings):
        """Frame time = this PC's speed x (the part no setting changes + what the settings cost), for the CPU
        and the GPU apart. The speed comes from the run itself, so a heavy run isn't taken for a slow PC."""
        c1, g1, s1 = _cost(settings, self.scene)
        c0, g0, s0 = self.cost0
        bc, bg = _base()
        kc = self.cpu0 / (bc + c0)
        kg = self.gpu0 / (1 + s0) / (bg + g0)
        cpu = kc * (bc + c1)
        gpu = kg * (bg + g1) * (1 + s1)
        return self.fps0 * max(self.cpu0, self.gpu0) / max(cpu, gpu, 1)

    def delta(self, settings, key):
        """What this key's change (from the run's value) adds to the estimate, other settings as they are now."""
        if key not in self.base or str(settings.get(key)) == self.base[key]:
            return 0.0
        s = dict(settings)
        s[key] = self.base[key]
        return self.fps(settings) - self.fps(s)


class MeasuredEstimator:
    """Built from a sweep's profile.json: what each setting costs on this PC, measured in the
    sweep's display mode. work_ms(settings)
    adds the measured cost of every setting that differs from the sweep's baseline; a setting or level the
    sweep didn't measure falls back to the reference table's figure (measured(key) is False for it)."""
    budget = True       # recommend() treats the goal as a frame-time budget with headroom

    def __init__(self, profile, scene=None):
        self.profile = profile
        self.scene = scene or {"id": profile.get("scene")}
        b = profile["baseline"]
        self.base = {k: str(v) for k, v in b["settings"].items()}
        self.work0 = b["work_ms"]
        self.p99_0 = b.get("work_p99_ms") or self.work0
        # the headset caps a VR sweep's frame rate; a monitor sweep runs uncapped (None)
        self.refresh_hz = profile.get("refresh_hz", 120) if "refresh_hz" in profile or profile.get("mode", "vr") == "vr" \
            else None
        self.costs = profile.get("costs", {})
        self.fps0 = 1000 / self.work0
        # 1% low as a share of the average: the mean frame work over the worst 1% frames' work
        self.low_ratio = min(1.0, self.work0 / self.p99_0)

    def measured(self, key):
        return key in self.costs

    def _table(self, key, value, field):
        """Reference-table cost of one key moving from the baseline value to `value` (ms, unscaled)."""
        c0, g0, _ = _cost(self.base, self.scene)
        c1, g1, _ = _cost(dict(self.base, **{key: value}), self.scene)
        return max(c1 - c0, g1 - g0)

    def _key_cost(self, key, value, field):
        e = self.costs.get(key)
        if e:
            if value in e and e[value].get(field) is not None:
                return e[value][field]
            pts = []
            for lvl, x in e.items():
                try:
                    if x.get(field) is not None:
                        pts.append((float(lvl), x[field]))
                except ValueError:
                    pass
            try:
                v = float(value)
            except ValueError:
                v = None
            if v is not None and len(pts) >= 2:         # a slider level between measured points
                pts.sort()
                lo = max([p for p in pts if p[0] <= v], default=pts[0])
                hi = min([p for p in pts if p[0] >= v and p[0] > lo[0]], default=None)
                if hi is None:          # beyond the measured range: carry on the last segment
                    lo, hi = pts[-2], pts[-1]
                return lo[1] + (v - lo[0]) * (hi[1] - lo[1]) / (hi[0] - lo[0])
        return self._table(key, value, field)

    def work_ms(self, settings, p99=False):
        field = "d_work_p99_ms" if p99 else "d_work_ms"
        w = self.p99_0 if p99 else self.work0
        for k, v in settings.items():
            v = str(v)
            if k in self.base and v != self.base[k]:
                w += self._key_cost(k, v, field)
        return max(w, 0.5)

    def fps(self, settings):
        return 1000 / self.work_ms(settings)

    def shown_fps(self, settings):
        fps = self.fps(settings)
        return min(fps, self.refresh_hz) if self.refresh_hz else fps

    def delta(self, settings, key):
        if key not in self.base or str(settings.get(key)) == self.base[key]:
            return 0.0
        s = dict(settings)
        s[key] = self.base[key]
        return self.fps(settings) - self.fps(s)


def saved_profiles(research=False):
    """Every finished sweep's profile, newest first (unreadable ones are skipped). Research sweeps measure
    hidden settings that are never recommended, so they're only listed when research=True (and then only
    they are)."""
    from . import sweep          # sweep imports this module (through sweep_levels)
    if not sweep.SWEEPS.exists():
        return []
    out = []
    for f in sorted(sweep.SWEEPS.glob("*/profile.json"), key=lambda p: p.stat().st_mtime, reverse=True):
        try:
            p = json.loads(f.read_text())
            if (p.get("scenario") == "research") == research:
                out.append(p)
        except (ValueError, OSError):
            continue
    return out


def latest_profile(scene_id=None, mode=None):
    """The newest sweep profile, for this scene and display mode when given (None if there isn't one). A profile
    from before sweeps had a display mode was VR."""
    return next((p for p in saved_profiles() if (scene_id is None or p.get("scene") == scene_id)
                 and (mode is None or p.get("mode", "vr") == mode)), None)


def latest(scene_id=None, test_mode=None, standard=None):
    """The newest saved result, preferring the same scene and screen test."""
    best, fallback = None, None
    if not engine.RESULTS.exists():
        return None, None
    for f in sorted(engine.RESULTS.glob("*.json"), key=lambda p: p.stat().st_mtime, reverse=True):
        try:
            r = json.loads(f.read_text())
        except (ValueError, OSError):
            continue
        if not r.get("score", {}).get("avg_fps"):
            continue
        fallback = fallback or r
        mode = r.get("test_mode", "mine")
        std = r.get("test_standard") or ("1080p" if mode == "standard" else None)
        if (scene_id is None or r.get("replay") == scene_id) and (test_mode is None or (
                mode == test_mode and std == standard)):
            best = r
            break
    return best, fallback


# ---------- recommendations for an fps goal ----------
# What the recommender may change, how noticeable each step is (bigger = keep it longer), and the lowest it
# goes. Nothing that changes what the driver sees of the car or cockpit (view angle, wheel, hands, cockpit
# mirrors, virtual mirror, hidden pillars), no display or screen setting, and reflections stay on so
# puddles show.
TUNE = {
    # key: (values low to high, weight per step, lowest allowed value)
    "MaxCarsToDraw": ([str(n) for n in range(15, 65, 5)], 1.0, "15"),
    "MaxCarsToDrawInMirrors": ([str(n) for n in range(8, 17, 2)], 0.6, "8"),    # more than 16 adds little
    "DNSMEnable": (["0", "1"], 2.0, "0"),
    "DynamicShadowMaps": (["0", "1"], 2.0, "0"),
    "ShadowDetail": (["0", "1"], 1.0, "0"),
    "CarDetail": (["0", "1", "2"], 1.5, "0"),
    "ObjectDetail": (["0", "1", "2"], 1.2, "0"),
    "GrandstandDetail": (["0", "1", "2"], 0.5, "0"),
    "WeekendDetail": (["0", "1", "2"], 0.5, "0"),
    "CrowdDetail": (["0", "1", "2", "3"], 0.3, "0"),
    "PitObjectDetail": (["0", "1", "2", "3"], 0.3, "0"),
    "FoliageDetail": (["0", "1", "2", "3"], 0.7, "0"),
    "ShaderQuality": (["0", "1", "2", "3"], 2.0, "1"),
    "SSAO": (["0", "1"], 1.0, "0"),
    "SSRLevel": (["0", "1", "2"], 1.5, "1"),
    "ParticleDetail": (["0", "1", "2"], 0.8, "0"),
    "MirrorDetail": (["0", "1"], 0.5, "0"),
    "HeadlightsInMirrors": (["0", "1"], 0.4, "0"),
    "TwoPassTrees": (["0", "1"], 0.2, "0"),
    "HeatHaze": (["0", "1"], 0.2, "0"),
    "EnableTireMarks": (["0", "1"], 0.3, "0"),
    "MSAASamples": (["2", "4", "8"], 1.2, "2"),      # only when MSAA is the anti-aliasing in use
}


def _unseen(scene):
    """Settings the scene can't measure (day shadows at night, night shadows by day): left as they are."""
    night = (scene or {}).get("time", "Night") == "Night"
    return NIGHT_OFF if night else DAY_OFF


def _moves(s, down, skip=()):
    for k, (vals, w, low) in TUNE.items():
        if k in skip:
            continue
        v = str(s.get(k, ""))
        if k == "MSAASamples" and str(s.get("AntiAliasMethod")) != "1":
            continue
        if v not in vals:
            if k in ("MaxCarsToDraw", "MaxCarsToDrawInMirrors") and v.lstrip("-").isdigit():
                n = int(v)          # a slider value between our steps: move to the next step
                nxt = [x for x in vals if (int(x) < n if down else int(x) > n)]
                if nxt and (not down or int(nxt[-1]) >= int(low)):
                    yield k, (nxt[-1] if down else nxt[0]), w
            continue
        i = vals.index(v) + (-1 if down else 1)
        if 0 <= i < len(vals) and (not down or vals.index(low) <= i):
            yield k, vals[i], w


HEADROOM = 1.08       # when adding detail, keep the estimate this far above the goal (fps dips in a crowd)


def recommend(est, start, goal, keep=()):
    """Settings changes from `start` (the user's own settings) that reach `goal` fps by the estimate.
    Below the goal it gives up the least noticeable detail per fps first; above it, it adds detail that
    keeps the goal. Settings in `keep` are left as they are. Returns (changes {key: (before, after)}, estimated fps before, estimated fps after)."""
    s = {k: str(v) for k, v in start.items()}
    f0 = f = est.fps(s)
    # a measured VR profile treats the goal as a frame-time budget with headroom: work x 1.08 <= 1000 / goal
    lift = HEADROOM if getattr(est, "budget", False) or f0 >= goal * HEADROOM else 1
    for _ in range(80):
        if f < goal * lift:
            best = None
            for k, v, w in _moves(s, True, set(_unseen(est.scene)) | set(keep)):
                t = dict(s, **{k: v})
                gain = est.fps(t) - f
                if gain > 0.3 and (best is None or gain / w > best[0]):
                    best = (gain / w, k, v)
        else:
            best = None
            for k, v, w in _moves(s, False, set(_unseen(est.scene)) | set(keep)):
                t = dict(s, **{k: v})
                cost = f - est.fps(t)
                if est.fps(t) >= goal * HEADROOM and (best is None or w / max(cost, 0.01) > best[0]):
                    best = (w / max(cost, 0.01), k, v)
        if not best:
            break
        s[best[1]] = best[2]
        f = est.fps(s)
    changes = {k: (str(start.get(k)), v) for k, v in s.items() if str(start.get(k)) != v}
    return changes, f0, f


# ---------- looks versus fps: three ready-made balances, no fps goal ----------
OPTIONS = ("Most fps", "Balanced", "Best looks")
OPTION_TEXT = {
    "Most fps": "Cuts what costs your PC the most. Looks plainer.",
    "Balanced": "Only the cuts that give a lot of fps for little you'd notice.",
    "Best looks": "About the fps you have now, with more detail where it's nearly free on your PC.",
}
BALANCED_MIN = 0.02     # Balanced takes a cut only if it gives at least 2% fps per unit of how much it shows
FREE = 0.01             # Best looks: a step up costing under 1% fps is "nearly free"
CHEAP_W = 0.8           # Best looks pays for detail only with cuts this hard to notice (crowds, pit objects...)


def _best(est, s, down, skip, f, min_gain=0.0):
    """The most worthwhile single step: down, the most fps per unit of looks (among steps that give at least
    min_gain fps); up, the least fps per unit."""
    best = None
    for k, v, w in _moves(s, down, skip):
        t = est.fps(dict(s, **{k: v}))
        if down and t - f < min_gain:
            continue
        score = (t - f) / w if down else w / max(f - t, 0.01)
        if best is None or score > best[0]:
            best = (score, k, v, w, t)
    return best


def balance(est, start, option, keep=()):
    """Changes from `start` for one of OPTIONS, by the estimate: (changes {key: (before, after)}, fps before,
    fps after). Which settings move depends on what holds the PC back, since the estimate does."""
    s = {k: str(v) for k, v in start.items()}
    skip = set(_unseen(est.scene)) | set(keep)
    f0 = f = est.fps(s)
    if option in ("Most fps", "Balanced"):
        for _ in range(80):
            b = _best(est, s, True, skip, f, min_gain=0.15)
            if not b:
                break
            if option == "Balanced" and b[0] < BALANCED_MIN * f0:
                break
            s[b[1]] = b[2]
            f = b[4]
    else:
        floor = f0 * (1 - FREE)
        raised, cut = set(), set()
        for _ in range(80):
            up = _best(est, s, False, skip | cut, f)
            if up and up[4] >= floor:
                s[up[1]] = up[2]
                raised.add(up[1])
                f = up[4]
                continue
            if not up:
                break
            # pay for the next step up with a cut nobody notices, if one gives enough
            t = dict(s, **{up[1]: up[2]})
            paid = None
            for k, v, w in _moves(t, True, skip | raised | {up[1]}):
                if w <= CHEAP_W and w < up[3]:
                    g = est.fps(dict(t, **{k: v}))
                    if g >= floor and (paid is None or w < paid[2]):
                        paid = (k, v, w, g)
            if not paid:
                break
            s, f = dict(t, **{paid[0]: paid[1]}), paid[3]
            raised.add(up[1])
            cut.add(paid[0])
    changes = {k: (str(start.get(k)), v) for k, v in s.items() if str(start.get(k)) != v}
    return changes, f0, f


# ---------- what holds the PC back, in plain words ----------
ADVICE_KEYS = ("MaxCockpitMirrors",) + tuple(k for k in TUNE if k != "MSAASamples")


def advice(settings, who, scene=None):
    """(helps, barely) setting names for a CPU- or GPU-limited PC with these settings: the ones whose cost
    falls mostly on the limiting side (cutting them wins fps) and the ones that cost mostly on the other side
    (they barely matter). Biggest first."""
    if who not in ("CPU", "GPU"):
        return [], []
    from . import options
    s = {k: str(v) for k, v in settings.items()}
    c0, g0, a0 = _cost(s, scene)
    rows = []
    for k in ADVICE_KEYS:
        if k not in s or k in _unseen(scene):
            continue
        low = "0" if k != "MaxCockpitMirrors" else "1"
        if k in TUNE:
            low = TUNE[k][2]
        if s[k] == low:
            continue
        c1, g1, _ = _cost(dict(s, **{k: low}), scene)
        rows.append((options.info(k)[0], c0 - c1, g0 - g1))
    side = 1 if who == "CPU" else 2
    other = 3 - side
    helps = [r[0] for r in sorted(rows, key=lambda r: -r[side]) if r[side] >= 0.3 and r[side] >= r[other]]
    barely = [r[0] for r in sorted(rows, key=lambda r: -r[other]) if r[other] >= 0.3 and r[side] < 0.5 * r[other]]
    if who == "CPU":
        barely = ["resolution", "anti-aliasing"] + barely
    elif a0:
        helps = ["anti-aliasing"] + helps
    return helps[:3], barely[:3]


def advice_text(settings, who, scene=None, short=False):
    helps, barely = advice(settings, who, scene)
    if short:
        helps, barely = helps[:2], barely[:2]

    def names(xs):
        xs = [x[0].lower() + x[1:] if x[:1].isupper() and not x[1:2].isupper() else x for x in xs]
        return xs[0] if len(xs) == 1 else ", ".join(xs[:-1]) + " and " + xs[-1]
    if short and helps and barely:
        h = names(helps)
        return f"{h[0].upper() + h[1:]} cost the most fps; {names(barely)} barely matter."
    out = []
    if helps:
        out.append(f"Cutting {names(helps)} wins the most fps.")
    if barely:
        out.append(f"{names(barely)[0].upper() + names(barely)[1:]} barely matter, so they can stay up.")
    return " ".join(out)
