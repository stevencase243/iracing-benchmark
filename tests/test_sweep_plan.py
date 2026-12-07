from irbench import presets, sweep_levels as sl
from irbench.sweep_plan import Planner

NIGHT = {"id": "daytona-night-dry-v1", "time": "Night", "weather": "Dry"}
BASE = dict(presets.load("medium")["settings"])


def meas(work):
    return {"cpu_ms": work, "gpu_ms": work - 1, "work_ms": work, "work_p99_ms": work + 2, "avg_fps": 1000 / work,
            "low1_fps": 1000 / (work + 2), "vram_mb": 8000.0, "work_source": "presentmon"}


def drive(planner, cost=lambda changes: 0.0, base_works=None, fail=lambda v: False, limit=500):
    """Run the planner to the end with fake measurements: work = 10 ms + cost(changes)."""
    seen, base_works = [], list(base_works or [])
    for _ in range(limit):
        v = planner.next_variant()
        if v is None:
            return seen
        seen.append(v)
        if fail(v):
            planner.record(v["id"], None)
        elif v["kind"] == "baseline":
            planner.record(v["id"], meas(base_works.pop(0) if base_works else 10.0))
        else:
            planner.record(v["id"], meas(10.0 + cost(v["changes"])))
    raise AssertionError("planner never finished")


def test_two_baselines_first_and_noise_floor():
    p = Planner("calibration", BASE, NIGHT)
    a, b = p.next_variant(), p.next_variant()
    assert a["kind"] == b["kind"] == "baseline"
    p.record(a["id"], meas(10.00))
    p.record(b["id"], meas(10.02))
    assert p.noise_ms == 0.15


def test_noise_is_twice_the_baseline_spread_when_larger():
    p = Planner("calibration", BASE, NIGHT)
    a, b = p.next_variant(), p.next_variant()
    p.record(a["id"], meas(10.0))
    p.record(b["id"], meas(10.5))
    assert abs(p.noise_ms - 1.0) < 1e-9


def test_calibration_orders_costly_first():
    p = Planner("calibration", BASE, NIGHT)
    drive_two = [p.next_variant(), p.next_variant()]
    for v in drive_two:
        p.record(v["id"], meas(10.0))
    first = p.next_variant()
    top = max((k for k in sl.CALIBRATION if sl.applicable(k, NIGHT, BASE)), key=sl.expected_cost)
    assert first["kind"] == "single" and list(first["changes"]) == [top]


def _object_detail_levels(seen):
    return [v["changes"]["ObjectDetail"] for v in seen if v["kind"] == "single" and "ObjectDetail" in v["changes"]]


def test_middle_level_only_when_gap_matters():
    base = {**BASE, "ObjectDetail": "0"}
    small = drive(Planner("calibration", base, NIGHT),
                  cost=lambda c: {"0": 0, "1": 0.05, "2": 0.1}[c["ObjectDetail"]] if "ObjectDetail" in c else 0)
    assert _object_detail_levels(small) == ["2"]
    big = drive(Planner("calibration", base, NIGHT),
                cost=lambda c: {"0": 0, "1": 0.5, "2": 1.0}[c["ObjectDetail"]] if "ObjectDetail" in c else 0)
    assert sorted(_object_detail_levels(big)) == ["1", "2"]


def test_unmeasured_middle_is_interpolated():
    base = {**BASE, "ObjectDetail": "0"}
    p = Planner("calibration", base, NIGHT)
    drive(p, cost=lambda c: {"0": 0, "1": 0.05, "2": 0.1}[c["ObjectDetail"]] if "ObjectDetail" in c else 0)
    od = p.costs()["ObjectDetail"]
    assert od["1"]["how"] == "interpolated" and abs(od["1"]["d_work_ms"] - 0.05) < 1e-6
    assert od["2"]["how"] == "measured" and od["0"]["d_work_ms"] == 0


def test_slider_halving_stops_at_three_points():
    base = {**BASE, "MaxCarsToDraw": "64"}
    p = Planner("calibration", base, NIGHT)
    seen = drive(p, cost=lambda c: (64 - int(c["MaxCarsToDraw"])) * -0.1 if "MaxCarsToDraw" in c else 0)
    tried = [v["changes"]["MaxCarsToDraw"] for v in seen if "MaxCarsToDraw" in v["changes"]]
    assert tried == ["10", "37"]
    assert len(p.costs()["MaxCarsToDraw"]) == 3


def _extra(scene=NIGHT):
    return [k for k in sl.full_sweep_keys(scene, BASE) if k not in sl.CALIBRATION]


def test_group_without_cost_is_screened_in_one_run():
    p = Planner("full", BASE, NIGHT)
    seen = drive(p)
    groups = [v for v in seen if v["kind"] == "group"]
    extra = _extra()
    assert sum(len(v["changes"]) for v in groups) == len(extra)
    assert all(4 <= len(v["changes"]) <= 6 for v in groups)
    costs = p.costs()
    assert all(e["how"] == "screened" for k in extra for lvl, e in costs[k].items() if lvl != BASE.get(k))


def test_group_with_cost_is_split_until_isolated():
    costly = _extra()[3]          # inside the first group of 6
    p = Planner("full", BASE, NIGHT)
    seen = drive(p, cost=lambda c: 2.0 if costly in c else 0.0)
    first_group = next(i for i, v in enumerate(seen) if v["kind"] == "group")
    assert costly in seen[first_group]["changes"] and len(seen[first_group]["changes"]) == 6
    # the variants that narrow the first group down to the costly key
    narrowing = []
    for v in seen[first_group + 1:]:
        keys = set(v["changes"])
        if keys <= set(seen[first_group]["changes"]) and v["kind"] in ("group", "single"):
            narrowing.append(v)
            if keys == {costly}:
                break
    assert {costly} == set(narrowing[-1]["changes"]) and len(narrowing) <= 4
    assert p.costs()[costly][seen[first_group]["changes"][costly]]["how"] == "measured"


def test_baseline_every_ten_variants():
    seen = drive(Planner("calibration", BASE, NIGHT))
    run = 0
    for v in seen[2:]:
        if v["kind"] == "baseline":
            run = 0
        else:
            run += 1
            assert run <= 10
    assert seen[-1]["kind"] == "baseline"


def test_failed_variant_retried_once_then_marked_failed():
    p = Planner("calibration", BASE, NIGHT)
    target = {}

    def fail(v):
        if v["kind"] == "single" and not target:
            target["id"] = v["id"]
        return v["id"] == target.get("id")
    seen = drive(p, fail=fail)
    assert [v["id"] for v in seen].count(target["id"]) == 2


def test_state_round_trip_continues_identically():
    cost = lambda c: 1.0 if c.get("SSAO") == "0" else 0.3 * len(c)
    a = Planner("full", BASE, NIGHT)
    first = drive(a, cost=cost, limit=10**6)
    b = Planner("full", BASE, NIGHT)
    head = []
    for _ in range(7):
        v = b.next_variant()
        head.append(v)
        b.record(v["id"], meas(10.0 if v["kind"] == "baseline" else 10.0 + cost(v["changes"])))
    c = Planner.from_state(b.to_state())
    rest = drive(c, cost=cost)
    assert [v["id"] for v in head + rest] == [v["id"] for v in first]
    assert c.costs() == a.costs()


def test_neutral_and_excluded_keys_never_varied():
    seen = drive(Planner("full", BASE, NIGHT), cost=lambda c: 0.5 * len(c))
    varied = {k for v in seen for k in v["changes"]}
    assert not varied & (set(sl.NEUTRAL) | sl.EXCLUDED)


def _keys_tested(seen):
    return {k for v in seen if v["kind"] != "baseline" for k in v["changes"]}


def test_remaining_skips_the_common_settings():
    seen = drive(Planner("remaining", BASE, NIGHT))
    tested = _keys_tested(seen)
    assert tested and not tested & set(sl.CALIBRATION)
    assert tested == set(sl.full_sweep_keys(NIGHT, BASE)) - set(sl.CALIBRATION)


def test_full_is_common_plus_remaining():
    full = _keys_tested(drive(Planner("full", BASE, NIGHT)))
    common = _keys_tested(drive(Planner("calibration", BASE, NIGHT)))
    rest = _keys_tested(drive(Planner("remaining", BASE, NIGHT)))
    assert full == common | rest


def test_unknown_scenario_is_refused():
    import pytest
    with pytest.raises(ValueError):
        Planner("heavy", BASE, NIGHT)


def run_remaining(base_works, cost, rest=10.85, limit=400):
    """A remaining sweep where tests other than baselines measure `rest` + cost(changes) ms."""
    p, seen, works = Planner("remaining", BASE, NIGHT), [], list(base_works)
    for _ in range(limit):
        v = p.next_variant()
        if v is None:
            return p, seen
        seen.append(v)
        w = (works.pop(0) if works else rest) if v["kind"] == "baseline" else rest + cost(v["changes"])
        p.record(v["id"], meas(w))
    raise AssertionError("planner never finished")


def test_noise_uses_every_baseline():
    import statistics
    p, _seen = run_remaining([10.66, 10.99, 10.84, 10.85], lambda c: 0.0)
    works = [p.results[i]["m"]["work_ms"] for i in p.baselines]
    assert len(works) >= 4
    assert abs(p.noise_ms - max(0.15, 2 * 2 ** 0.5 * statistics.stdev(works))) < 1e-9
    assert p.noise_ms < 0.66                       # the first two alone would say 0.66


def test_group_cleared_on_early_noise_is_rechecked_at_the_end():
    # the afternoon's sweep: one odd baseline made the noise 0.66 ms, so the mirror group's -0.45 ms looked free
    mirror = lambda c: -0.45 if "VirtualMirrors" in c else 0.0       # whichever way the test changes it
    p, seen = run_remaining([10.66, 10.99, 10.84, 10.85], mirror)
    assert p.keys["VirtualMirrors"]["status"] == "active"
    tested = next(v["changes"]["VirtualMirrors"] for v in seen if "VirtualMirrors" in v["changes"])
    assert abs(p.costs()["VirtualMirrors"][tested]["d_work_ms"] + 0.45) < 0.05
    assert seen[-1]["kind"] == "baseline"          # the sweep still ends on the person's own settings
    assert p.keys["MirrorDetail"]["status"] == "screened"


def test_steady_sweep_needs_no_recheck():
    p, seen = run_remaining([10.85, 10.86], lambda c: 0.0)
    groups = [v for v in seen if v["kind"] == "group"]
    assert len(groups) == len({tuple(v["changes"]) for v in groups})     # no group ran twice
    assert all(p.keys[k]["status"] == "screened" for k in p.keys)
