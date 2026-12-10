"""Research tests can change iRacing's core.ini and other sections of the graphics file: those are backed up and
put back byte for byte, like the graphics file."""
import json

import pytest

from irbench import engine
from irbench.inifile import Ini

GFX = ("[Graphics Options]\r\nMaxCarsToDraw=20\r\nTireFlex=1\r\nLODMinFPSTarget=120\r\n"
       "[User Options]\r\nmaxParticleThreads=6                ; #workers (0 to 6)\r\n"
       "[Replay Graphics]\r\nMaxCarsToDraw=20\r\nLODMinFPSTarget=120\r\n")
CORE = "[Task]\r\ndisable_worker_boost=1   ; Disable boosts\r\ndrop_priority_during_load=1\r\n\r\n[Telemetry]\r\nid=\r\n"


@pytest.fixture
def folder(tmp_path, tmp_appdata, monkeypatch):
    monkeypatch.setattr(engine, "sim_running", lambda: False)
    monkeypatch.setattr(engine.time, "sleep", lambda s: None)
    monkeypatch.setattr(engine, "vr_runtime", lambda: "")
    d = tmp_path / "iRacing"
    d.mkdir()
    (d / "rendererDX11Monitor.ini").write_bytes(GFX.encode())
    (d / "core.ini").write_bytes(CORE.encode())
    return d


def test_split_settings():
    plain, q, core = engine.split_settings({"TireFlex": "0", "User Options/maxParticleThreads": "8",
                                            "core.ini:Task/max_num_default_worker_threads": "14"})
    assert plain == {"TireFlex": "0"}
    assert q == {("User Options", "maxParticleThreads"): "8"}
    assert core == {("Task", "max_num_default_worker_threads"): "14"}


def run_for(folder, settings):
    r = engine.Run(settings, ini_path=folder / "rendererDX11Monitor.ini", test_mode="mine", status=lambda s: None)
    r.backup_and_apply()
    return r


def test_core_and_user_options_applied_then_put_back(folder):
    r = run_for(folder, {"MaxCarsToDraw": "20", "User Options/maxParticleThreads": "8",
                         "core.ini:Task/disable_worker_boost": "0",
                         "core.ini:Task/max_num_default_worker_threads": "14"})
    core = Ini(folder / "core.ini").section("Task")
    assert core["disable_worker_boost"][0] == "0" and core["max_num_default_worker_threads"][0] == "14"
    assert Ini(folder / "rendererDX11Monitor.ini").section("User Options")["maxParticleThreads"][0] == "8"
    m = json.loads(engine.MARKER.read_text())
    assert m["core_backup"] and m["core_ini"].endswith("core.ini")
    r.restore()
    assert (folder / "core.ini").read_bytes() == CORE.encode()
    assert (folder / "rendererDX11Monitor.ini").read_bytes() == GFX.encode()
    assert not engine.MARKER.exists()


def test_crash_restore_puts_core_back(folder):
    run_for(folder, {"core.ini:Task/disable_worker_boost": "0"})
    assert engine.restore_pending().startswith("Restored")          # as on the next start after a crash
    assert (folder / "core.ini").read_bytes() == CORE.encode()


def test_core_untouched_without_core_keys(folder):
    r = run_for(folder, {"TireFlex": "0"})
    assert "core_backup" not in json.loads(engine.MARKER.read_text())
    r.restore()
    assert (folder / "core.ini").read_bytes() == CORE.encode()


def test_left_on_test_core_values_is_noticed(folder):
    run_for(folder, {"core.ini:Task/disable_worker_boost": "0"})
    engine.MARKER.unlink()                     # as if the marker were lost but the file kept the test's value
    left = engine.unrestored()
    assert left and "core/Task/disable_worker_boost" in left["still"]
    engine.restore_unrestored(left)
    assert (folder / "core.ini").read_bytes() == CORE.encode()
