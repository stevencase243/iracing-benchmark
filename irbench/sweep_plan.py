"""Which settings variant a sweep measures next (pure: no files, no iRacing).

A sweep starts with two runs of the person's own settings (the baseline); how far apart those land is the
noise. Each later run changes one setting (a "single") or several at once (a "group") and is compared with the
baseline run closest to it in time. The planner spends runs where they tell something:

- costly settings first; for each, its two extreme levels, then a middle level only where the cost between
  two measured levels jumps by more than the noise (sliders stop at three measured points);
- in a full sweep the remaining settings are screened in groups of 4-6: a group that costs nothing clears all
  its members in one run, one that costs something is halved until the costly members are found;
- a baseline every 10 runs and one at the end, so drift over a long sweep is measured, not mistaken for cost;
  the noise is updated from every baseline, and at the end any group cleared on an earlier, wider noise is
  checked again and opened up if it now stands out;
- a run that fails is tried once more, then skipped.

The state is plain JSON (to_state / from_state) so a sweep can stop and resume where it left off."""
import json
import math
import statistics

from . import options, sweep_levels as sl

FIELDS = (("d_cpu_ms", "cpu_ms"), ("d_gpu_ms", "gpu_ms"), ("d_work_ms", "work_ms"), ("d_work_p99_ms", "work_p99_ms"),
          ("d_fps", "avg_fps"), ("d_low1", "low1_fps"), ("d_vram_mb", "vram_mb"))
BASELINE_EVERY = 10
MIN_NOISE_MS = 0.15
GROUP_MAX = 6


def _order_key(key):
    group = options.OPTIONS[key][1]
    return (options.GROUPS.index(group) if group in options.GROUPS else len(options.GROUPS),
            list(options.OPTIONS).index(key))


def _chunks(keys):
    """Split into chunks of at most GROUP_MAX, as even as possible (so at least 4 when there are 4 or more)."""
    if not keys:
        return []
    k = math.ceil(len(keys) / GROUP_MAX)
    size, extra = divmod(len(keys), k)
    out, i = [], 0
    for c in range(k):
        n = size + (1 if c < extra else 0)
        out.append(keys[i:i + n])
        i += n
    return out


# calibration: the common, costly settings; remaining: every other setting; full: both
SCENARIOS = ("calibration", "remaining", "full", "research")


class Planner:
    def __init__(self, scenario, baseline, scene, research_own=None):
        self.scenario = scenario
        self.baseline = {k: str(v) for k, v in baseline.items()}
        self.scene = dict(scene or {})
        self.n = 0                  # variants created (ids are v1, v2, ...)
        self.order = 0              # measurements recorded
        self.queue = []             # variants still to run
        self.meta = {}              # id -> what the variant is for
        self.fails = {}             # id -> failed attempts
        self.results = {}           # id -> {"order", "m", "d"}: measurement and work delta when recorded
        self.baselines = []         # ids of recorded baselines
        self.keys = {}              # key -> {"status", "points": {level: id}, "pending": [levels]}
        self.since_baseline = 0
        self.final_done = False
        self.noise_ms = MIN_NOISE_MS
        self._front = []
        self.every = BASELINE_EVERY
        self.research_own = dict(research_own or {})

        if scenario not in SCENARIOS:
            raise ValueError(f"Unknown sweep kind {scenario!r}: use one of {', '.join(SCENARIOS)}.")
        self._add(self._baseline())
        self._add(self._baseline())
        if scenario == "research":
            self.every = sl.RESEARCH_BASELINE_EVERY
            for rnd in range(1, sl.RESEARCH_ROUNDS + 1):
                for key, lvl in sl.research_variants(self.research_own):
                    self._add(self._new("single", {key: lvl}, f"{sl.research_label(key)} = {lvl}",
                                        role="research", key=key, level=lvl, round=rnd))
            return
        cal = [k for k in sl.CALIBRATION if sl.applicable(k, self.scene, self.baseline) and sl.levels(k)]
        if scenario == "remaining":
            cal = []
        cal.sort(key=sl.expected_cost, reverse=True)
        for key in cal:
            self.keys[key] = {"status": "active", "points": {}, "pending": []}
            for lvl in self._extremes(key):
                if lvl != self.baseline.get(key):
                    self._add(self._level(key, lvl))
        if scenario in ("full", "remaining"):
            extra = [k for k in sl.full_sweep_keys(self.scene, self.baseline) if k not in sl.CALIBRATION]
            extra.sort(key=_order_key)
            for key in extra:
                self.keys[key] = {"status": "pending", "points": {}, "pending": []}
            for chunk in _chunks(extra):
                self._add(self._screen(chunk))

    # ---------- making variants ----------
    def _new(self, kind, changes, label, **meta):
        self.n += 1
        vid = f"v{self.n}"
        self.meta[vid] = {"kind": kind, **meta}
        return {"id": vid, "kind": kind, "changes": changes, "label": label}

    def _baseline(self):
        return self._new("baseline", {}, "Your settings (baseline)", role="baseline")

    def _level(self, key, lvl):
        self.keys[key]["pending"].append(lvl)
        return self._new("single", {key: lvl}, f"{key} = {lvl}", role="level", key=key, level=lvl)

    def _group_level(self, key):
        lv = self._extremes(key)
        return lv[0] if self.baseline.get(key) == lv[-1] else lv[-1]

    def _screen(self, keys, sibling=None, parent_delta=None):
        changes = {k: self._group_level(k) for k in keys}
        if len(keys) == 1:
            k = keys[0]
            label = f"{k} = {changes[k]}"
        else:
            label = f"{len(keys)} settings at once: " + ", ".join(keys)
        return self._new("single" if len(keys) == 1 else "group", changes, label, role="screen", keys=list(keys),
                         sibling=sibling, parent_delta=parent_delta)

    def _add(self, v):
        self.queue.append(v)

    def _push_front(self, v):
        self._front.append(v)

    @staticmethod
    def _extremes(key):
        lv = sl.levels(key)
        return [lv[0], lv[-1]] if len(lv) > 1 else lv

    # ---------- running ----------
    def next_variant(self):
        if self.since_baseline >= getattr(self, "every", BASELINE_EVERY) and not (self.queue and self.queue[0]["kind"] == "baseline"):
            self.queue.insert(0, self._baseline())
        if not self.queue:
            if self.final_done:
                return None
            self.final_done = True
            self.queue.append(self._baseline())
        v = self.queue.pop(0)
        self.since_baseline = 0 if v["kind"] == "baseline" else self.since_baseline + 1
        return json.loads(json.dumps(v))


    def record(self, variant_id, m):
        meta = self.meta[variant_id]
        if m is None:
            self.fails[variant_id] = self.fails.get(variant_id, 0) + 1
            if self.fails[variant_id] == 1:
                self.queue.insert(0, self._rebuild(variant_id))
                return
            self._failed(variant_id, meta)
        else:
            self.order += 1
            d = m["work_ms"] - self._latest_baseline_work() if meta["role"] != "baseline" else 0.0
            self.results[variant_id] = {"order": self.order, "m": dict(m), "d": d}
            if meta["role"] == "baseline":
                self.baselines.append(variant_id)
                self._update_noise()
                if self.final_done and not self.queue and not self._front and not getattr(self, "rechecked", False):
                    self.recheck()
            elif meta["role"] == "research":
                pass                                    # only reported: research_summary()
            elif meta["role"] == "level":
                ks = self.keys[meta["key"]]
                ks["points"][meta["level"]] = variant_id
                self._done_level(meta["key"], meta["level"])
            else:
                self._process(meta["keys"], d, variant_id)
                if meta.get("sibling"):
                    self._process(meta["sibling"], meta["parent_delta"] - d, None)
        self.queue[0:0] = self._front
        self._front = []

    def _update_noise(self):
        """Noise from every baseline so far: 2 x sqrt(2) x their standard deviation, which for the first two is
        twice the gap between them; never below MIN_NOISE_MS."""
        works = [self.results[i]["m"]["work_ms"] for i in self.baselines]
        if len(works) >= 2:
            self.noise_ms = max(MIN_NOISE_MS, 2 * math.sqrt(2) * statistics.stdev(works))

    def recheck(self):
        """At the end, with the noise from every baseline: a group (or single) cleared as costing nothing whose
        change from its closest baseline is now beyond the noise is opened up and measured after all. Then
        the sweep ends on one more baseline. Runs once per sweep."""
        self.rechecked = True
        for vid, r in sorted(self.results.items(), key=lambda kv: kv[1]["order"]):
            meta = self.meta[vid]
            if meta["role"] != "screen" or not all(self.keys[k]["status"] == "screened" for k in meta["keys"]):
                continue
            d = self._deltas(vid)["d_work_ms"]
            if d is not None and abs(d) > self.noise_ms:
                for k in meta["keys"]:
                    self.keys[k]["status"] = "pending"
                r["d"] = d
                self._process(meta["keys"], d, vid)
            sib = meta.get("sibling")
            if sib and d is not None and all(self.keys[k]["status"] == "screened" for k in sib):
                if abs(meta["parent_delta"] - d) > self.noise_ms:
                    for k in sib:
                        self.keys[k]["status"] = "pending"
                    self._push_front(self._screen(sib))
        if self._front:
            self.final_done = False             # what the re-check queued ends on a baseline too

    def _rebuild(self, vid):
        """The variant again, for a retry (same id)."""
        meta = self.meta[vid]
        if meta["role"] == "baseline":
            return {"id": vid, "kind": "baseline", "changes": {}, "label": "Your settings (baseline)"}
        if meta["role"] in ("level", "research"):
            k, lvl = meta["key"], meta["level"]
            label = f"{sl.research_label(k)} = {lvl}" if meta["role"] == "research" else f"{k} = {lvl}"
            return {"id": vid, "kind": "single", "changes": {k: lvl}, "label": label}
        keys = meta["keys"]
        changes = {k: self._group_level(k) for k in keys}
        label = f"{keys[0]} = {changes[keys[0]]}" if len(keys) == 1 else \
            f"{len(keys)} settings at once: " + ", ".join(keys)
        return {"id": vid, "kind": meta["kind"], "changes": changes, "label": label}

    def _failed(self, vid, meta):
        if meta["role"] == "level":
            self._done_level(meta["key"], meta["level"])
        elif meta["role"] == "screen":
            for k in meta["keys"]:
                self.keys[k]["status"] = "failed"
            if meta.get("sibling"):         # nothing to infer the other half from: measure it on its own
                self._push_front(self._screen(meta["sibling"]))
        self.queue[0:0] = self._front
        self._front = []

    def _latest_baseline_work(self):
        if not self.baselines:
            return 0.0
        return self.results[self.baselines[-1]]["m"]["work_ms"]

    def _base_work(self):
        works = [self.results[i]["m"]["work_ms"] for i in self.baselines]
        return sum(works) / len(works) if works else 0.0

    def _threshold(self):
        return max(self.noise_ms, 0.02 * self._base_work())

    # ---------- deciding what to measure next ----------
    def _process(self, keys, delta, measured_id):
        if abs(delta) <= self.noise_ms:
            for k in keys:
                self.keys[k]["status"] = "screened"
        elif len(keys) == 1:
            if measured_id:
                self._isolate(keys[0], measured_id)
            else:
                self._push_front(self._screen(keys))
        else:
            half = len(keys) // 2
            self._push_front(self._screen(keys[:half], sibling=keys[half:], parent_delta=delta))

    def _isolate(self, key, vid):
        ks = self.keys[key]
        ks["status"] = "active"
        at = self._group_level(key)
        ks["points"][at] = vid
        for lvl in self._extremes(key):
            if lvl != self.baseline.get(key) and lvl != at and lvl not in ks["points"]:
                self._push_front(self._level(key, lvl))
        if not ks["pending"]:
            self._refine(key)

    def _done_level(self, key, lvl):
        ks = self.keys[key]
        if lvl in ks["pending"]:
            ks["pending"].remove(lvl)
        if not ks["pending"]:
            self._refine(key)

    def _known(self, key):
        """{position: work delta} of the measured levels plus the baseline's own level (delta 0)."""
        ks, pos = self.keys[key], self._pos(key)
        out = {}
        b = self.baseline.get(key)
        if b is not None and pos(b) is not None:
            out[pos(b)] = 0.0
        for lvl, vid in ks["points"].items():
            if pos(lvl) is not None:
                out[pos(lvl)] = self.results[vid]["d"]
        return out

    def _pos(self, key):
        if sl.is_slider(key):
            lo, hi = sl.slider_range(key)

            def pos(lvl):
                try:
                    x = int(float(lvl))
                except ValueError:
                    return None
                return x if lo <= x <= hi else None
            return pos
        lv = sl.levels(key)
        return lambda lvl: lv.index(lvl) if lvl in lv else None

    def _refine(self, key):
        known = self._known(key)
        pts = sorted(known)
        thr = self._threshold()
        pairs = [(a, b) for a, b in zip(pts, pts[1:]) if b - a > 1 and abs(known[b] - known[a]) > thr]
        if sl.is_slider(key):
            if len(pts) >= 3 or not pairs:
                return
            a, b = max(pairs, key=lambda p: abs(known[p[1]] - known[p[0]]))
            self._push_front(self._level(key, str(round((a + b) / 2))))
        else:
            lv = sl.levels(key)
            for a, b in pairs:
                self._push_front(self._level(key, lv[(a + b) // 2]))

    # ---------- results ----------
    def _closest_baseline(self, order):
        if not self.baselines:
            return None
        return min(self.baselines, key=lambda i: (abs(self.results[i]["order"] - order), self.results[i]["order"]))

    def _deltas(self, vid):
        r = self.results[vid]
        b = self.results[self._closest_baseline(r["order"])]["m"]
        out = {}
        for name, f in FIELDS:
            x, y = r["m"].get(f), b.get(f)
            out[name] = round(x - y, 3) if x is not None and y is not None else None
        return out

    @staticmethod
    def _zero(how):
        e = {name: 0.0 for name, _f in FIELDS}
        e["how"] = how
        return e

    def costs(self):
        """{key: {level: {d_cpu_ms, d_gpu_ms, d_work_ms, d_work_p99_ms, d_fps, d_low1, d_vram_mb, how}}}: each
        level's cost against the baseline (the baseline's own level costs 0)."""
        out = {}
        for key, ks in self.keys.items():
            b = self.baseline.get(key)
            if ks["status"] == "screened":
                e = {lvl: self._zero("screened") for lvl in sl.levels(key)}
                if b is not None:
                    e[b] = self._zero("measured")
                out[key] = e
                continue
            if ks["status"] != "active":
                continue
            e = {}
            if b is not None:
                e[b] = self._zero("measured")
            for lvl, vid in ks["points"].items():
                e[lvl] = {**self._deltas(vid), "how": "measured"}
            if len(e) <= 1:
                continue
            if not sl.is_slider(key):
                lv = sl.levels(key)
                have = [i for i, lvl in enumerate(lv) if lvl in e]
                for i, lvl in enumerate(lv):
                    if lvl in e or not have:
                        continue
                    lo = max((j for j in have if j < i), default=None)
                    hi = min((j for j in have if j > i), default=None)
                    if lo is None or hi is None:
                        near = e[lv[hi if lo is None else lo]]
                        e[lvl] = {**{n: near[n] for n, _f in FIELDS}, "how": "interpolated"}
                        continue
                    t = (i - lo) / (hi - lo)
                    a, c = e[lv[lo]], e[lv[hi]]
                    e[lvl] = {n: (round(a[n] + t * (c[n] - a[n]), 3) if a[n] is not None and c[n] is not None
                                  else None) for n, _f in FIELDS}
                    e[lvl]["how"] = "interpolated"
            out[key] = e
        return out

    def research_summary(self):
        """[{key, label, own, level, runs: [{round, avg_fps, low1_fps, d_fps, d_cpu_ms, d_gpu_ms, replay_speed}],
        d_fps, d_low1, spread_fps}] in test order: each research level against its closest baseline."""
        rows = {}
        for vid, r in sorted(self.results.items(), key=lambda kv: kv[1]["order"]):
            meta = self.meta[vid]
            if meta["role"] != "research":
                continue
            d, m = self._deltas(vid), r["m"]
            row = rows.setdefault((meta["key"], meta["level"]), {
                "key": meta["key"], "label": sl.research_label(meta["key"]), "level": meta["level"],
                "own": self.research_own.get(meta["key"], sl.RESEARCH_DEFAULTS.get(meta["key"], "not set")),
                "runs": []})
            row["runs"].append({"round": meta.get("round"), "avg_fps": m.get("avg_fps"), "low1_fps": m.get("low1_fps"),
                                "d_fps": d["d_fps"], "d_low1": d["d_low1"], "d_cpu_ms": d["d_cpu_ms"],
                                "d_gpu_ms": d["d_gpu_ms"], "replay_speed": m.get("replay_speed")})
        out = []
        for row in rows.values():
            def mean(k):
                vals = [x[k] for x in row["runs"] if x[k] is not None]
                return round(statistics.mean(vals), 2) if vals else None
            fps = [x["avg_fps"] for x in row["runs"] if x["avg_fps"] is not None]
            out.append({**row, "d_fps": mean("d_fps"), "d_low1": mean("d_low1"),
                        "spread_fps": round(max(fps) - min(fps), 2) if len(fps) >= 2 else None})
        return out

    # ---------- saving ----------
    def to_state(self):
        d = {k: v for k, v in self.__dict__.items() if k != "_front"}
        return json.loads(json.dumps(d))

    @classmethod
    def from_state(cls, d):
        p = cls.__new__(cls)
        p.__dict__.update(json.loads(json.dumps(d)))
        p._front = []
        return p
