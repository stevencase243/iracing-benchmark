import csv
import json
import tempfile
from pathlib import Path

import pytest

from irbench import engine, sweep_levels as sl
from irbench import sweep as sw

SCENE = {"id": "daytona-night-dry-v1", "title": "Daytona Night Dry", "short": "Daytona night",
         "file": "iRacing Benchmark - Daytona Night Dry.rpy", "time": "Night", "weather": "Dry"}
INI = """[Graphics Options]
MaxCarsToDraw=20                ; cars
SSAO=1                          ; ssao
LODMinFPSTarget=60              ; dynamic detail
VerticalSync=1
"""


def cost_of(changes):
    c = 0.0
    if changes.get("MaxCarsToDraw") == "64":
        c += 3.0
    if changes.get("SSAO") == "0":
        c -= 0.2               # borderline: between noise (0.15) and twice it
    return c


class Fake:
    """Stands in for engine.Run: work = 10 ms + cost_of(changes); `script(n, variant)` may raise."""

    def __init__(self, script=None, rates=None):
        self.calls, self.restored, self.more = [], [], []
        self.script = script or (lambda n, v: None)
        self.rates = rates or (lambda n, v: [90.0] * 400)       # iRacing's FrameRate, 10 samples a second

    def __call__(self, settings, **kw):
        fake = self

        class R:
            def __init__(self):
                self.stop_flag = None
                self.work = Path(tempfile.mkdtemp())

            def run(self):
                v = kw["tags"]["variant"]
                fake.calls.append({"settings": settings, "variant": v, **kw})
                try:
                    fake.script(len(fake.calls), v)
                finally:
                    fake.restored.append(v["id"])
                work = 10.0 + cost_of(v["changes"])
                p = {"avg_fps": 120.0, "low1_fps": 110.0, "cpu_ms": work, "gpu_ms": work - 2,
                     "work_p99_ms": work + 1, "work_source": "presentmon", "pc": {"vram_max_mb": 9000.0}}
                passes = [p]
                if kw.get("more_if"):
                    more = kw["more_if"](p)
                    fake.more.append((v["changes"], more))
                    if more:
                        passes.append(dict(p))
                with open(self.work / "pass1_sim.csv", "w", newline="", encoding="utf-8") as f:
                    w = csv.writer(f)
                    w.writerow(["qpc", "SessionTime", "FrameRate"])
                    for i, r in enumerate(fake.rates(len(fake.calls), v)):
                        w.writerow([i, i / 10, r])
                with open(self.work / "pass1_apps.csv", "w", newline="", encoding="utf-8") as f:
                    w = csv.writer(f)
                    w.writerow(["time", "process", "cpu_pct", "ram_mb", "gpu_pct", "vram_mb"])
                    w.writerow(["t", "iRacingSim64DX11", 12, 4000, 80, 8000])
                    w.writerow(["t", "chrome", 2, 500, 1, 300])
                return {"score": {"avg_fps": 120.0, "low1_fps": 110.0, "cpu_ms": work, "gpu_ms": work - 2},
                        "passes": passes, "_file": "x.json"}
        return R()


@pytest.fixture
def vr_ini(tmp_path, monkeypatch, tmp_appdata):
    p = tmp_path / "rendererDX11OpenXR.ini"
    p.write_text(INI)
    monkeypatch.setattr(engine, "vr_ini_path", lambda: p)
    return p


def make(fake, **kw):
    return sw.Sweep("calibration", SCENE, 90, status=lambda *a, **k: None, run_factory=fake, launcher=None,
                    sampler=None, **kw)


def test_calibration_writes_profile_with_costs_and_apps(vr_ini):
    fake = Fake()
    out = make(fake).run()
    prof = json.loads(out.read_text())
    assert out.name == "profile.json" and prof["version"] == 1 and prof["refresh_hz"] == 120
    assert prof["scene"] == SCENE["id"] and prof["neutral"] == sl.NEUTRAL
    assert prof["baseline"]["work_ms"] == pytest.approx(10.0)
    assert prof["costs"]["MaxCarsToDraw"]["64"]["d_work_ms"] == pytest.approx(3.0)
    assert prof["work_source"] == "presentmon"
    assert prof["apps"][0]["process"] == "iRacingSim64DX11"


def test_every_variant_gets_neutral_settings(vr_ini):
    fake = Fake()
    make(fake).run()
    assert fake.calls
    for c in fake.calls:
        assert all(c["settings"][k] == v for k, v in sl.NEUTRAL.items())
        assert c["test_mode"] == "vr" and c["passes"] == 1 and c["seconds"] == 40 and c["warmup"] == 15
        assert c["tags"]["sweep"]


def test_stop_mid_variant_restores_and_resume_reruns_it(vr_ini):
    def script(n, v):
        if n == 3:
            raise engine.Cancelled()
    fake = Fake(script)
    s = make(fake)
    with pytest.raises(engine.Cancelled):
        s.run()
    cancelled = fake.calls[2]["variant"]["id"]
    assert fake.restored[-1] == cancelled
    assert sw.Sweep.unfinished() == [s.id]

    fake2 = Fake()
    s2 = sw.Sweep.resume(s.id, status=lambda *a, **k: None, run_factory=fake2, launcher=None, sampler=None)
    s2.run()
    assert fake2.calls[0]["variant"]["id"] == cancelled
    ran_ok = [c["variant"]["id"] for c in fake.calls[:2]] + [c["variant"]["id"] for c in fake2.calls]
    assert ran_ok.count(cancelled) == 1
    assert sw.Sweep.unfinished() == []


def test_wrong_display_mode_stops_sweep(vr_ini):
    def script(n, v):
        if n == 3:
            raise engine.BenchError("iRacing started without VR, so it ignores the VR settings this test wrote. "
                                    "In the iRacing app, set the display mode (top right) to VR (OpenXR).")
    fake = Fake(script)
    with pytest.raises(sw.SweepError, match="display mode"):
        make(fake).run()
    assert len(fake.calls) == 3


def test_resume_with_changed_baseline_refuses(vr_ini):
    fake = Fake(lambda n, v: (_ for _ in ()).throw(engine.Cancelled()) if n == 3 else None)
    s = make(fake)
    with pytest.raises(engine.Cancelled):
        s.run()
    vr_ini.write_text(INI.replace("LODMinFPSTarget=60", "LODMinFPSTarget=0"))      # neutral keys don't count
    sw.Sweep.resume(s.id, run_factory=Fake())
    vr_ini.write_text(INI.replace("SSAO=1", "SSAO=0"))
    with pytest.raises(sw.SweepError, match="changed since this sweep started"):
        sw.Sweep.resume(s.id, run_factory=Fake())


def test_three_failures_stop_with_headset_hint(vr_ini):
    def script(n, v):
        if n > 2:
            raise engine.BenchError("The replay stopped playing.")
    fake = Fake(script)
    with pytest.raises(sw.SweepError, match="headset is awake"):
        make(fake).run()
    assert len(fake.calls) == 5          # v3, v3 again, v4: three in a row


def test_second_pass_only_when_noisy(vr_ini):
    fake = Fake()
    make(fake).run()
    asked = dict((json.dumps(c, sort_keys=True), m) for c, m in fake.more)
    assert asked[json.dumps({"SSAO": "0"})] is True             # 0.2 ms: between noise and twice it
    assert asked[json.dumps({"MaxCarsToDraw": "64"})] is False  # 3 ms: clearly a cost
    assert all(c["more_if"] is None for c in fake.calls if c["variant"]["kind"] == "baseline")


def _sweep(kind, fake):
    return sw.Sweep(kind, SCENE, 90, status=lambda *a, **k: None, run_factory=fake, launcher=None, sampler=None)


def test_remaining_profile_adds_the_earlier_common_results(vr_ini):
    common = _sweep("calibration", Fake())
    common.id = "2026-01-01_100000_calibration"
    common.run()
    rest = _sweep("remaining", Fake())
    rest.id = "2026-01-01_120000_remaining"
    prof = json.loads(rest.run().read_text())
    assert prof["scenario"] == "remaining"
    assert prof["costs"]["MaxCarsToDraw"]["64"]["d_work_ms"] == pytest.approx(3.0)
    assert prof["merged_from"] == [common.id]


def test_results_not_combined_when_settings_changed_between_sweeps(vr_ini):
    common = _sweep("calibration", Fake())
    common.id = "2026-01-01_100000_calibration"
    common.run()
    vr_ini.write_text(INI.replace("MaxCarsToDraw=20", "MaxCarsToDraw=30"))
    rest = _sweep("remaining", Fake())
    rest.id = "2026-01-01_120000_remaining"
    prof = json.loads(rest.run().read_text())
    assert "MaxCarsToDraw" not in prof["costs"] and not prof.get("merged_from")


ASLEEP = [10.0] * 150 + [90.0] * 250


def test_headset_asleep_asks_then_reruns_the_test(vr_ini):
    fake, asked = Fake(rates=lambda n, v: ASLEEP if n == 3 else [90.0] * 400), []
    s = make(fake)
    s.confirm = lambda msg: asked.append(msg) or True
    prof = json.loads(s.run().read_text())
    assert len(asked) == 1 and "headset" in asked[0] and "15" in asked[0]
    third = fake.calls[2]["variant"]
    assert fake.calls[3]["variant"]["id"] == third["id"]              # the same test ran again
    assert prof["costs"]["MaxCarsToDraw"]["64"]["d_work_ms"] == pytest.approx(3.0)
    assert s.consecutive_failures == 0


def test_headset_asleep_and_no_stops_the_sweep_for_resume(vr_ini):
    fake = Fake(rates=lambda n, v: ASLEEP if n == 3 else [90.0] * 400)
    s = make(fake)
    s.confirm = lambda msg: False
    with pytest.raises(engine.Cancelled):
        s.run()
    third = fake.calls[2]["variant"]["id"]
    assert third not in s.planner.results                              # not recorded: Resume runs it again
    assert sw.Sweep.unfinished() == [s.id]


def test_a_steady_pass_never_asks(vr_ini):
    s = make(Fake())
    s.confirm = lambda msg: pytest.fail("asked about the headset on a steady pass")
    s.run()


def test_settings_changed_between_tests_stops_the_sweep(vr_ini):
    def script(n, v):
        if n == 2:              # changed in iRacing while the sweep was between tests
            vr_ini.write_text(INI.replace("MaxCarsToDraw=20", "MaxCarsToDraw=30"))
    fake = Fake(script)
    with pytest.raises(sw.SweepError, match="changed since this sweep started"):
        make(fake).run()
    assert len(fake.calls) == 2


# ---------- any display mode, not just VR ----------
MON_INI = INI.replace("MaxCarsToDraw=20 ", "MaxCarsToDraw=40 ")


@pytest.fixture
def monitor_ini(vr_ini, tmp_path, monkeypatch):
    p = tmp_path / "rendererDX11Monitor.ini"
    p.write_text(MON_INI)
    monkeypatch.setattr(engine, "default_path", lambda: p)
    monkeypatch.setattr(engine, "standard_fits", lambda key: True)      # not this PC's real screens
    return p


@pytest.mark.parametrize("mode", ["1080p", "triples-1440p", "mine"])
def test_a_monitor_sweep_tests_that_screen_from_the_monitor_settings(monitor_ini, mode):
    fake = Fake()
    out = make(fake, mode=mode).run()
    assert {c["test_mode"] for c in fake.calls} == {mode}
    assert fake.calls[0]["settings"]["MaxCarsToDraw"] == "40"                # the monitor file, not the VR one
    prof = json.loads(out.read_text())
    assert prof["mode"] == mode and prof["refresh_hz"] is None              # no headset capping the frame rate


def test_a_vr_sweep_says_so_in_its_profile(vr_ini):
    prof = json.loads(make(Fake()).run().read_text())
    assert prof["mode"] == "vr" and prof["refresh_hz"] == 120


def test_a_monitor_sweep_never_asks_about_a_headset(monitor_ini):
    asked = []
    fake = Fake(rates=lambda n, v: [90.0] * 100 + [5.0] * 50 + [90.0] * 250)
    make(fake, mode="1080p", confirm=lambda m: asked.append(m) or True).run()
    assert asked == []


def test_a_monitor_sweep_resumes_in_its_mode(monitor_ini):
    fake = Fake(lambda n, v: (_ for _ in ()).throw(engine.Cancelled()) if n == 2 else None)
    s = make(fake, mode="1440p")
    with pytest.raises(engine.Cancelled):
        s.run()
    fake2 = Fake()
    sw.Sweep.resume(s.id, status=lambda *a, **k: None, run_factory=fake2, launcher=None, sampler=None).run()
    assert {c["test_mode"] for c in fake2.calls} == {"1440p"}


def test_a_monitor_sweep_watches_the_monitor_settings(monitor_ini):
    def script(n, v):
        if n == 2:
            monitor_ini.write_text(MON_INI.replace("SSAO=1", "SSAO=0"))
    with pytest.raises(sw.SweepError, match="monitor settings changed"):
        make(Fake(script), mode="1080p").run()


def test_wrong_display_mode_message_names_monitor(monitor_ini):
    def script(n, v):
        if n == 1:
            raise engine.BenchError("iRacing started in VR ... set the display mode (top right) to Monitor")
    with pytest.raises(sw.SweepError, match="to Monitor"):
        make(Fake(script), mode="1080p").run()


def test_results_not_combined_across_display_modes(monitor_ini):
    make(Fake(), mode="1080p").run()
    monitor_ini.write_text(INI)                                               # same settings as the VR file
    s = sw.Sweep("remaining", SCENE, 90, mode="1440p", status=lambda *a, **k: None, run_factory=Fake(),
                 launcher=None, sampler=None)
    prof = json.loads(s.run().read_text())
    assert "merged_from" not in prof


def test_unknown_mode_is_refused(vr_ini):
    with pytest.raises(ValueError):
        make(Fake(), mode="8k")


def test_a_standard_test_that_doesnt_fit_the_screens_is_refused(monitor_ini, monkeypatch):
    monkeypatch.setattr(engine, "standard_fits", lambda key: key != "triples-1440p")
    with pytest.raises(sw.SweepError, match="doesn't fit"):
        make(Fake(), mode="triples-1440p")
