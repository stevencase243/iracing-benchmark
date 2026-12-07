import json
import os
import time

import pytest

from irbench import estimate, presets

BASE = dict(presets.load("medium")["settings"], SSAO="0", ShaderQuality="3", MaxCarsToDraw="64",
            DNSMEnable="1", CarDetail="2", ObjectDetail="2")
NIGHT = {"id": "daytona-night-dry-v1", "time": "Night", "weather": "Dry"}


def entry(d, how="measured"):
    return {"d_cpu_ms": d, "d_gpu_ms": d, "d_work_ms": d, "d_work_p99_ms": d * 1.5, "d_fps": None, "d_low1": None,
            "d_vram_mb": None, "how": how}


def profile(work=8.0, p99=10.0, costs=None):
    return {"version": 1, "sweep": "s1", "scene": NIGHT["id"], "refresh_hz": 120, "neutral": {},
            "baseline": {"settings": BASE, "cpu_ms": work, "gpu_ms": work - 1, "work_ms": work, "work_p99_ms": p99,
                         "avg_fps": 120.0, "low1_fps": 100.0},
            "costs": costs if costs is not None else {"SSAO": {"0": entry(0), "1": entry(1.2)}},
            "work_source": "presentmon", "apps": []}


def test_baseline_fps_from_work():
    est = estimate.MeasuredEstimator(profile(8.0), NIGHT)
    assert est.fps(BASE) == pytest.approx(125.0)
    assert est.shown_fps(BASE) == pytest.approx(120.0)
    assert est.fps0 == pytest.approx(125.0)


def test_measured_cost_adds_work():
    est = estimate.MeasuredEstimator(profile(8.0), NIGHT)
    s = dict(BASE, SSAO="1")
    assert est.work_ms(s) == pytest.approx(9.2)
    assert est.work_ms(s, p99=True) == pytest.approx(10.0 + 1.8)
    assert est.measured("SSAO")
    assert est.delta(s, "SSAO") == pytest.approx(1000 / 9.2 - 125.0)


def test_unmeasured_key_falls_back_and_is_flagged():
    est = estimate.MeasuredEstimator(profile(8.0), NIGHT)
    s = dict(BASE, ParticleDetail="2")
    assert not est.measured("ParticleDetail")
    assert est.work_ms(s) > 8.0


def test_slider_between_measured_points_is_interpolated():
    costs = {"MaxCarsToDraw": {"10": entry(-4.0), "37": entry(-1.0), "64": entry(0.0)}}
    est = estimate.MeasuredEstimator(profile(8.0, costs=costs), NIGHT)
    assert est.work_ms(dict(BASE, MaxCarsToDraw="50")) == pytest.approx(8.0 - 1.0 * 14 / 27, abs=1e-6)
    assert est.measured("MaxCarsToDraw")


def test_low_ratio_from_p99():
    est = estimate.MeasuredEstimator(profile(8.0, 10.0), NIGHT)
    assert est.low_ratio == pytest.approx(0.8)


def test_recommend_reaches_90_budget():
    costs = {"MaxCarsToDraw": {str(n): entry(-(64 - n) * 0.03) for n in (10, 37, 64)},
             "ShaderQuality": {"1": entry(-1.0), "2": entry(-0.4), "3": entry(0.0)},
             "DNSMEnable": {"0": entry(-1.5), "1": entry(0.0)}}
    est = estimate.MeasuredEstimator(profile(12.5, 15.0, costs), NIGHT)
    changes, before, after = estimate.recommend(est, BASE, 90)
    s = dict(BASE, **{k: v for k, (_b, v) in changes.items()})
    assert changes and est.work_ms(s) * 1.08 <= 1000 / 90


def test_latest_profile_prefers_newest_for_scene(tmp_appdata):
    from irbench import sweep
    for name, scene in (("a", NIGHT["id"]), ("b", "other"), ("c", NIGHT["id"])):
        d = sweep.SWEEPS / name
        d.mkdir(parents=True)
        p = profile()
        p["scene"], p["sweep"] = scene, name
        (d / "profile.json").write_text(json.dumps(p))
    now = time.time()
    for i, name in enumerate("abc"):
        os.utime(sweep.SWEEPS / name / "profile.json", (now + i, now + i))
    assert estimate.latest_profile(NIGHT["id"])["sweep"] == "c"
    assert estimate.latest_profile("other")["sweep"] == "b"
    assert estimate.latest_profile("missing") is None
    assert estimate.latest_profile()["sweep"] == "c"


def test_saved_profiles_lists_every_sweep_newest_first(tmp_appdata):
    from irbench import sweep
    now = time.time()
    for i, (name, scene) in enumerate((("a", NIGHT["id"]), ("b", "other"), ("c", NIGHT["id"]))):
        d = sweep.SWEEPS / name
        d.mkdir(parents=True)
        p = profile()
        p["scene"], p["sweep"] = scene, name
        (d / "profile.json").write_text(json.dumps(p))
        os.utime(d / "profile.json", (now + i, now + i))
    (sweep.SWEEPS / "broken").mkdir()
    (sweep.SWEEPS / "broken" / "profile.json").write_text("{not json")
    assert [p["sweep"] for p in estimate.saved_profiles()] == ["c", "b", "a"]


def test_latest_profile_for_a_display_mode(tmp_appdata):
    import json as _j
    from irbench import sweep
    for name, mode in (("a", None), ("b", "1080p"), ("c", "vr")):
        d = sweep.SWEEPS / name
        d.mkdir(parents=True)
        p = {"sweep": name, "scene": NIGHT["id"]}
        if mode:
            p["mode"] = mode
        (d / "profile.json").write_text(_j.dumps(p))
        import os, time
        os.utime(d / "profile.json", (time.time() + ord(name), time.time() + ord(name)))
    assert estimate.latest_profile(NIGHT["id"], mode="1080p")["sweep"] == "b"
    assert estimate.latest_profile(NIGHT["id"], mode="vr")["sweep"] == "c"
    assert estimate.latest_profile(NIGHT["id"], mode="1440p") is None


def test_an_older_profile_without_a_mode_counts_as_vr(tmp_appdata):
    import json as _j
    from irbench import sweep
    d = sweep.SWEEPS / "old"
    d.mkdir(parents=True)
    (d / "profile.json").write_text(_j.dumps({"sweep": "old", "scene": NIGHT["id"]}))
    assert estimate.latest_profile(NIGHT["id"], mode="vr")["sweep"] == "old"
    assert estimate.latest_profile(NIGHT["id"], mode="mine") is None


def test_a_monitor_profile_is_not_capped_at_a_headset_rate():
    p = profile()
    p["refresh_hz"], p["mode"] = None, "1080p"
    est = estimate.MeasuredEstimator(p, NIGHT)
    fast = {k: v for k, v in est.base.items()}
    assert est.shown_fps(fast) == pytest.approx(est.fps(fast))
