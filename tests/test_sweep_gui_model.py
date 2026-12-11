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


def test_scenario_choices_map_to_planner_kinds():
    from irbench.sweep_plan import SCENARIOS
    assert [k for k, _label in sweep_gui.SWEEP_KINDS] == ["calibration", "remaining", "full", "research"]
    assert {k for k, _label in sweep_gui.SWEEP_KINDS} == set(SCENARIOS)


def test_legend_lists_each_setting_once_with_its_options():
    from irbench import sweep_levels as sl
    rows = sweep_gui.legend_rows()
    common = [r for r in rows if r["group"] == "Common"]
    rest = [r for r in rows if r["group"] == "Remaining"]
    assert [r["key"] for r in common] == sl.CALIBRATION
    assert rest and not {r["key"] for r in rest} & set(sl.CALIBRATION)
    assert len({r["key"] for r in rows}) == len(rows)
    assert not {r["key"] for r in rows} & (set(sl.NEUTRAL) | sl.EXCLUDED)
    ssao = next(r for r in rows if r["key"] == "SSAO")
    assert (ssao["setting"], ssao["options"]) == ("Ambient occlusion", "Off / On")
    cars = next(r for r in rows if r["key"] == "MaxCarsToDraw")
    assert cars["options"] == "%s to %s" % sl.slider_range("MaxCarsToDraw")
    obj = next(r for r in rows if r["key"] == "ObjectDetail")
    assert obj["options"] == " / ".join(sweep_gui.level_label("ObjectDetail", v) for v in sl.levels("ObjectDetail"))


def test_profile_label_names_date_kind_and_replay():
    titles = {"daytona-night-dry-v1": "Daytona Night Dry"}
    old = {"sweep": "2026-12-07_100126_calibration", "scene": "daytona-night-dry-v1"}     # before "scenario" was saved
    assert sweep_gui.profile_label(old, titles) == "7 Dec 10:01 · Common settings · Daytona Night Dry · VR"
    both = {"sweep": "2026-12-07_131500_remaining", "scenario": "remaining", "scene": "daytona-night-dry-v1",
            "merged_from": ["2026-12-07_100126_calibration"]}
    assert sweep_gui.profile_label(both, titles) == ("7 Dec 13:15 · Remaining settings + common from 7 Dec 10:01 "
                                                     "· Daytona Night Dry · VR")
    full = {"sweep": "2026-12-08_010000_full", "scenario": "full", "scene": "unknown-scene"}
    assert sweep_gui.profile_label(full, titles) == "8 Dec 01:00 · Full sweep · unknown-scene · VR"


def test_scene_menu_defaults_to_the_newest_sweeps_replay():
    scenes = [{"id": "daytona-night-rain-v1", "title": "Rain"}, {"id": "daytona-night-dry-v1", "title": "Dry"}]
    assert sweep_gui.default_scene_title(scenes, {"scene": "daytona-night-rain-v1"}) == "Rain"
    assert sweep_gui.default_scene_title(scenes, None) == "Dry"                 # no sweep yet: the usual one
    assert sweep_gui.default_scene_title(scenes, {"scene": "gone-v1"}) == "Dry"
    assert sweep_gui.default_scene_title([], None) == ""


def test_variant_text_is_readable():
    assert sweep_gui.variant_text({"kind": "baseline", "changes": {}}) == "Your own settings (baseline)"
    assert sweep_gui.variant_text({"kind": "single", "changes": {"MaxCarsToDraw": "64"}}) == "Cars drawn: 64"
    assert sweep_gui.variant_text({"kind": "single", "changes": {"SSAO": "1"}}) == "Ambient occlusion: On"
    group = {"kind": "group", "changes": {"HeatHaze": "1", "DepthOfField": "1", "Distortion": "1"}}
    assert sweep_gui.variant_text(group) == "3 settings at once: Heat haze, Depth of field, Distortion"
    assert sweep_gui.variant_text(None) == "Nothing: this is the last test"


def test_upcoming_is_what_the_planner_runs_next():
    a, b = {"kind": "single", "changes": {"SSAO": "1"}}, {"kind": "single", "changes": {"SSAO": "0"}}
    assert sweep_gui.upcoming({"queue": [a, b], "since_baseline": 3, "final_done": False}) == a
    # ten tests since the last baseline: the planner slots one in first
    assert sweep_gui.upcoming({"queue": [a], "since_baseline": 10, "final_done": False})["kind"] == "baseline"
    assert sweep_gui.upcoming({"queue": [], "since_baseline": 2, "final_done": False})["kind"] == "baseline"
    assert sweep_gui.upcoming({"queue": [], "since_baseline": 0, "final_done": True}) is None


def test_profile_label_names_the_display_mode():
    p = {"sweep": "2026-12-08_010000_full", "scenario": "full", "scene": "s", "mode": "triples-1440p"}
    assert sweep_gui.profile_label(p, {}).endswith(" · Triples 1440p")
    assert sweep_gui.profile_label(dict(p, mode="mine"), {}).endswith(" · My own screens")


def test_checklist_follows_the_display_mode():
    vr = sweep_gui.checklist("vr")
    assert any("Headset" in line for line in vr) and any("VR (OpenXR)" in line for line in vr)
    for mode in ("1080p", "triples-1440p", "mine"):
        lines = sweep_gui.checklist(mode)
        assert not any("eadset" in line for line in lines)
        assert any("Monitor" in line for line in lines)


def test_where_measured_names_vr_rate_or_uncapped_screen():
    assert sweep_gui.where_measured({"refresh_hz": 120}) == "VR at 120 Hz."                 # older VR profile
    assert sweep_gui.where_measured({"mode": "1440p", "refresh_hz": None}) == "1440p, frame rate uncapped."


def test_sweep_runs_include_a_merged_sweep():
    from irbench.sweep_gui import sweep_runs
    runs = [{"sweep": "a"}, {"sweep": "b"}, {"sweep": "c"}, {}]
    assert sweep_runs({"sweep": "b", "merged_from": ["a"]}, runs) == [{"sweep": "a"}, {"sweep": "b"}]
