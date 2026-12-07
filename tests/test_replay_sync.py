"""The person's own settings: in-car ([Graphics Options]) and replay ([Replay Graphics]) kept 1-1."""
import pytest

from irbench import engine
from irbench.inifile import DRIVE, REPLAY, Ini

INI = """[Graphics Options]
SSAO=0
MaxCarsToDraw=30
FoliageDetail=3
DriverHands=1
[Display]
fullScreen=1
[Replay Graphics]
SSAO=1
MaxCarsToDraw=20
FoliageDetail=3
"""


@pytest.fixture
def ini(tmp_path, tmp_appdata, monkeypatch):
    monkeypatch.setattr(engine, "sim_running", lambda: False)
    monkeypatch.setattr(engine.time, "sleep", lambda s: None)      # put_back's wait for iRacing's late writes
    engine.BACKUPS.mkdir(parents=True, exist_ok=True)
    p = tmp_path / "rendererDX11OpenXR.ini"
    p.write_text(INI)
    return p


def sec(path, name):
    return {k: v for k, (v, _c) in Ini(path).section(name).items()}


def test_change_own_writes_in_car_and_replay(ini):
    engine.change_own({"MaxCarsToDraw": "40", "DriverHands": "0"}, ini)
    assert sec(ini, DRIVE)["MaxCarsToDraw"] == "40" and sec(ini, REPLAY)["MaxCarsToDraw"] == "40"
    assert sec(ini, DRIVE)["DriverHands"] == "0"
    assert "DriverHands" not in sec(ini, REPLAY)          # a shared setting: nothing to add to the replay set
    assert sec(ini, REPLAY)["SSAO"] == "1"               # untouched keys stay as they were


def test_replay_differences_lists_what_sync_would_change(ini):
    assert engine.replay_differences(ini) == {"SSAO": ("1", "0"), "MaxCarsToDraw": ("20", "30")}


def test_sync_makes_replay_match_in_car_and_undo_puts_it_back(ini, tmp_path):
    other = tmp_path / "rendererDX11Monitor.ini"
    other.write_text(INI.replace("SSAO=1", "SSAO=0"))
    changed = engine.sync_replay([ini, other])
    assert changed == {str(ini): {"SSAO": ("1", "0"), "MaxCarsToDraw": ("20", "30")},
                       str(other): {"MaxCarsToDraw": ("20", "30")}}
    for p in (ini, other):
        assert engine.replay_differences(p) == {}
        assert sec(p, "Display") == {"fullScreen": "1"}           # nothing outside the replay set changes
    engine.undo_own()
    assert ini.read_text() == INI and other.read_text() == INI.replace("SSAO=1", "SSAO=0")


def test_sync_with_nothing_to_change_writes_nothing(ini):
    engine.sync_replay([ini])
    record = engine.LAST_CHANGE.read_text()
    synced = ini.read_text()
    assert engine.sync_replay([ini]) == {}
    assert ini.read_text() == synced
    assert engine.LAST_CHANGE.read_text() == record          # Undo still goes back to before the first sync


def test_sync_refuses_while_the_sim_runs(ini, monkeypatch):
    monkeypatch.setattr(engine, "sim_running", lambda: True)
    with pytest.raises(engine.BenchError, match="sim"):
        engine.sync_replay([ini])
    assert ini.read_text() == INI
