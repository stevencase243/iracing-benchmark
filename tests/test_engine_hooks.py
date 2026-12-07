import json
import types

import pytest

from irbench import engine

SCENE = {"id": "daytona-night-dry-v1", "title": "Daytona Night Dry", "short": "Daytona night",
         "file": "iRacing Benchmark - Daytona Night Dry.rpy"}
INFO = {"fake": True}


class Clock:
    """Stands in for engine.time: sleep() moves the clock on instead of waiting."""

    def __init__(self):
        self.now = 1000.0

    def time(self):
        return self.now

    def sleep(self, s):
        self.now += s


class Sim:
    """A fake sim that starts `delay` seconds after Launch is pressed (None: never)."""

    def __init__(self, clock, delay=None):
        self.clock, self.delay, self.started_at = clock, delay, None

    def launch(self):
        if self.delay is not None and self.started_at is None:
            self.started_at = self.clock.now + self.delay

    def running(self):
        return self.started_at is not None and self.clock.now >= self.started_at


@pytest.fixture
def world(monkeypatch, tmp_path):
    clock = Clock()
    sim = Sim(clock)
    monkeypatch.setattr(engine, "time", types.SimpleNamespace(time=clock.time, sleep=clock.sleep))
    monkeypatch.setattr(engine, "open_ui", lambda: False)
    monkeypatch.setattr(engine, "sim_running", sim.running)
    monkeypatch.setattr(engine, "sim_in_vr", lambda: None)
    monkeypatch.setattr(engine.irsdk, "snapshot", lambda *a, **k: ({}, INFO if sim.running() else None))
    monkeypatch.setattr(engine.irsdk, "player", lambda info: (0, 7))
    monkeypatch.setattr(engine.irsdk, "cockpit_group", lambda info: 1)
    monkeypatch.setattr(engine.irsdk, "live", lambda *a: True)
    monkeypatch.setattr(engine.irsdk, "info_value", lambda info, k: "x")
    monkeypatch.setattr(engine.irsdk, "car_count", lambda info: 20)
    monkeypatch.setattr(engine.scenes, "match", lambda scenes, got: SCENE)
    return types.SimpleNamespace(clock=clock, sim=sim, tmp=tmp_path)


def make_run(world, msgs, vr=False, **kw):
    return engine.Run({}, status=msgs.append, scene=SCENE, scene_list=[SCENE],
                      test_mode="vr" if vr else "mine", ini_path=world.tmp / "x.ini", **kw)


def test_launcher_called_with_scene_file(world):
    calls, msgs = [], []

    def launcher(f):
        calls.append(f)
        world.sim.delay = 10
        world.sim.launch()
        return True

    make_run(world, msgs, launcher=launcher).wait_for_replay()
    assert calls == ["iRacing Benchmark - Daytona Night Dry.rpy"]


def test_launcher_false_falls_back_to_prompt(world):
    msgs = []
    run = make_run(world, msgs, launcher=lambda f: False)
    world.sim.delay = 0
    # the human clicks Launch 30 s after the prompt
    real_sleep = world.clock.sleep

    def sleep(s):
        real_sleep(s)
        if world.clock.now > 1030:
            world.sim.launch()
    engine.time.sleep = sleep
    run.wait_for_replay()
    texts = [m["msg"] for m in msgs]
    assert any("click Launch" in t for t in texts)
    assert any("Replay is loading" in t for t in texts)


def test_launcher_retried_once_when_sim_does_not_start(world):
    calls, msgs = [], []

    def launcher(f):
        calls.append(f)
        return True
    run = make_run(world, msgs, launcher=launcher)
    # the sim never starts on its own: the human launches it two minutes in
    real_sleep = world.clock.sleep

    def sleep(s):
        real_sleep(s)
        if world.clock.now > 1120:
            world.sim.delay = 0
            world.sim.launch()
    engine.time.sleep = sleep
    run.wait_for_replay()
    assert len(calls) == 2
    prompts = [m for m in msgs if "click Launch" in m["msg"]]
    assert prompts, "the human prompt should show once both launches failed"


def test_no_human_prompt_while_the_launcher_works(world):
    msgs = []

    def launcher(f):
        world.sim.delay = 20
        world.sim.launch()
        return True
    make_run(world, msgs, launcher=launcher).wait_for_replay()
    assert not [m for m in msgs if "click Launch" in m["msg"]]


def test_vr_test_started_without_vr_raises_display_mode_error(world, monkeypatch):
    msgs = []
    monkeypatch.setattr(engine, "sim_in_vr", lambda: False)
    world.sim.delay = 0
    world.sim.launch()
    with pytest.raises(engine.BenchError, match="display mode"):
        make_run(world, msgs, vr=True).wait_for_replay()


def _stub_steps(monkeypatch, run, pass_results):
    it = iter(pass_results)
    monkeypatch.setattr(engine, "sim_running", lambda: False)
    monkeypatch.setattr(engine.scenes, "present", lambda s: True)
    monkeypatch.setattr(engine.sysinfo, "collect", lambda: {})
    monkeypatch.setattr(engine.presets, "classify", lambda s: "custom")
    monkeypatch.setattr(engine.account, "pc_name", lambda: "PC")
    monkeypatch.setattr(engine.timeline, "build", lambda work, passes: None)
    monkeypatch.setattr(engine.bundle, "write", lambda *a: "b.zip")

    def apply():
        run.backup, run.user_hw, run.user_display, run.test_display = engine.Path("b.ini"), {}, {}, {}
        run.applied_ini = "a.ini"

    def ready():
        run.replay_id, run.scene, run.cars = SCENE["id"], SCENE, 20
    run.backup_and_apply = apply
    run.wait_for_replay = ready
    run.to_start = lambda: None
    run.play = lambda secs, log=None: {}
    run.measured_pass = lambda i: dict(next(it))
    run.restore = lambda: None


PASS = {"avg_fps": 120.0, "low1_fps": 110.0, "low01_fps": 100.0, "cpu_ms": 5.0, "gpu_ms": 7.0}


def test_tags_saved_in_result_json(world, monkeypatch, tmp_appdata):
    msgs = []
    run = make_run(world, msgs, passes=1, tags={"sweep": "s1", "variant": "SSAO=0"})
    _stub_steps(monkeypatch, run, [PASS])
    result = run.run()
    saved = json.loads(open(result["_file"]).read())
    assert saved["sweep"] == "s1" and saved["variant"] == "SSAO=0"


def test_more_if_adds_a_second_pass_in_the_same_launch(world, monkeypatch, tmp_appdata):
    msgs = []
    run = make_run(world, msgs, passes=1, more_if=lambda p: True)
    _stub_steps(monkeypatch, run, [PASS, PASS, PASS])
    assert len(run.run()["passes"]) == 2          # never more than max_passes = 2


def test_more_if_false_keeps_one_pass(world, monkeypatch, tmp_appdata):
    msgs = []
    run = make_run(world, msgs, passes=1, more_if=lambda p: False)
    _stub_steps(monkeypatch, run, [PASS, PASS])
    assert len(run.run()["passes"]) == 1


def test_monitor_test_started_in_vr_raises_display_mode_error(world, monkeypatch):
    # auto-launch skips the "check the display mode is Monitor" message, so this check is what catches it
    msgs = []
    monkeypatch.setattr(engine, "sim_in_vr", lambda: True)
    world.sim.delay = 0
    world.sim.launch()
    with pytest.raises(engine.BenchError, match="Monitor"):
        make_run(world, msgs, vr=False).wait_for_replay()
