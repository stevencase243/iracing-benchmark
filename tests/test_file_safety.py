"""Nothing the person sets in iRacing is lost: saves are all-or-nothing, Undo only takes back what the app
changed, Apply refuses an out-of-date recommendation, and two writers never interleave."""
import threading

import pytest

from irbench import engine, inifile
from irbench.inifile import DRIVE, REPLAY, Ini

INI = """[Graphics Options]
SSAO=0
MaxCarsToDraw=20
ShadowDetail=0
FoliageDetail=1
[Replay Graphics]
SSAO=0
MaxCarsToDraw=20
"""


@pytest.fixture
def ini(tmp_path, tmp_appdata, monkeypatch):
    monkeypatch.setattr(engine, "sim_running", lambda: False)
    monkeypatch.setattr(engine.time, "sleep", lambda s: None)
    engine.BACKUPS.mkdir(parents=True, exist_ok=True)
    p = tmp_path / "rendererDX11OpenXR.ini"
    p.write_text(INI)
    return p


def val(path, sec, key):
    return Ini(path).section(sec)[key][0]


def set_in_iracing(path, sec, key, value):
    """The person changing a setting in iRacing (the sim saves its file)."""
    i = Ini(path)
    i.set(sec, key, value)
    i.save()


# ---------- saving ----------
def test_a_failed_save_leaves_the_file_whole(ini, monkeypatch):
    i = Ini(ini)
    i.set(DRIVE, "SSAO", "1")

    def boom(src, dst):
        raise OSError("disk full")
    monkeypatch.setattr(inifile.os, "replace", boom)
    with pytest.raises(OSError):
        i.save()
    assert ini.read_text() == INI
    assert not list(ini.parent.glob("*.tmp"))                           # no temp file left behind


def test_save_writes_the_new_content(ini):
    i = Ini(ini)
    i.set(DRIVE, "SSAO", "1")
    i.save()
    assert val(ini, DRIVE, "SSAO") == "1"


# ---------- undo ----------
def test_undo_keeps_what_the_person_changed_since(ini):
    engine.change_own({"SSAO": "1", "MaxCarsToDraw": "15"}, ini)
    set_in_iracing(ini, DRIVE, "FoliageDetail", "3")       # another setting, changed in iRacing afterwards
    set_in_iracing(ini, DRIVE, "MaxCarsToDraw", "30")      # and one the app had changed
    kept = engine.undo_own()["kept"]
    assert val(ini, DRIVE, "SSAO") == "0" and val(ini, REPLAY, "SSAO") == "0"     # taken back
    assert val(ini, DRIVE, "FoliageDetail") == "3"                                # theirs: kept
    assert val(ini, DRIVE, "MaxCarsToDraw") == "30"                               # theirs: kept
    assert kept == {f"{DRIVE}/MaxCarsToDraw": "30"}


def test_undo_of_a_replay_sync_keeps_later_changes(ini):
    set_in_iracing(ini, DRIVE, "MaxCarsToDraw", "40")
    engine.sync_replay([ini])
    set_in_iracing(ini, DRIVE, "ShadowDetail", "1")
    engine.undo_own()
    assert val(ini, REPLAY, "MaxCarsToDraw") == "20"          # the sync taken back
    assert val(ini, DRIVE, "MaxCarsToDraw") == "40" and val(ini, DRIVE, "ShadowDetail") == "1"


def test_undo_of_an_old_style_record_only_takes_back_its_own_keys(ini):
    import json
    backup = engine.BACKUPS / "before_change_old.ini"
    backup.write_text(INI)
    set_in_iracing(ini, DRIVE, "SSAO", "1")                    # what that Apply wrote
    set_in_iracing(ini, DRIVE, "FoliageDetail", "3")           # changed in iRacing since
    engine.LAST_CHANGE.write_text(json.dumps({"ini": str(ini), "backup": str(backup), "changes": {"SSAO": "1"},
                                              "time": "earlier"}))
    engine.undo_own()
    assert val(ini, DRIVE, "SSAO") == "0" and val(ini, DRIVE, "FoliageDetail") == "3"


# ---------- apply ----------
def test_apply_refuses_when_settings_changed_since_the_recommendation(ini):
    set_in_iracing(ini, DRIVE, "MaxCarsToDraw", "30")          # after the recommendation read 20
    with pytest.raises(engine.BenchError, match="changed"):
        engine.change_own({"MaxCarsToDraw": "15", "SSAO": "1"}, ini, expect={"MaxCarsToDraw": "20", "SSAO": "0"})
    assert val(ini, DRIVE, "MaxCarsToDraw") == "30" and val(ini, DRIVE, "SSAO") == "0"


def test_apply_goes_ahead_when_nothing_changed(ini):
    engine.change_own({"SSAO": "1"}, ini, expect={"SSAO": "0"})
    assert val(ini, DRIVE, "SSAO") == "1"


# ---------- one writer at a time ----------
def test_own_changes_wait_for_a_test_using_the_files(ini, monkeypatch):
    monkeypatch.setattr(engine, "LOCK_WAIT_S", 0.1)
    held, release = threading.Event(), threading.Event()

    def test_run():
        with engine.FILES:
            held.set()
            release.wait(5)
    t = threading.Thread(target=test_run)
    t.start()
    held.wait(5)
    try:
        for change in (lambda: engine.change_own({"SSAO": "1"}, ini), lambda: engine.sync_replay([ini])):
            with pytest.raises(engine.BenchError, match="busy"):
                change()
    finally:
        release.set()
        t.join()
    assert ini.read_text() == INI
