import pytest

from irbench import sweep_gui


def e(d, how="measured"):
    return {"d_cpu_ms": d, "d_gpu_ms": d / 2, "d_work_ms": d, "d_work_p99_ms": d, "d_fps": 0.0, "d_low1": 0.0,
            "d_vram_mb": 120.0, "how": how}


PROFILE = {"baseline": {"work_ms": 10.0},
           "costs": {"CrowdDetail": {"0": e(0.0), "3": e(1.0)},
                     "HeatHaze": {"0": e(0.0, "screened"), "1": e(0.0, "screened")}}}


def test_cost_rows_use_friendly_names_and_labels():
    rows = sweep_gui.cost_rows(PROFILE)
    r = next(r for r in rows if r["key"] == "CrowdDetail" and r["level"] == "High")
    assert (r["setting"], r["level"]) == ("Crowd", "High")
    assert r["d_cpu_ms"] == 1.0 and r["d_gpu_ms"] == 0.5 and r["d_vram_mb"] == 120.0
    assert r["d_fps"] == pytest.approx(1000 / 11 - 100)      # from frame work: the headset caps measured fps


def test_cost_rows_mark_screened():
    rows = [r for r in sweep_gui.cost_rows(PROFILE) if r["key"] == "HeatHaze"]
    assert rows and all(r["how"] == "screened" for r in rows)
    assert {r["level"] for r in rows} == {"Off", "On"}


def test_eta_uses_mean_variant_time():
    state = {"queue": [{}, {}, {}, {}], "since_baseline": 8, "final_done": False}
    # 4 queued + 1 baseline (8 + 4 crosses 10) + 1 final baseline = 6 tests at 120 s
    assert sweep_gui.eta_seconds(state, [100, 140]) == 720
    assert sweep_gui.eta_seconds({"queue": [], "since_baseline": 0, "final_done": True}, [100]) == 0
