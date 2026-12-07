"""Apply after Test: the settings a recommendation test ran are then the person's own choice, so the
leftover-test check must not offer to "put back" the settings from before the test."""
import pytest

from irbench import engine

INI = """[Graphics Options]
SSAO=0
ShadowDetail=0
MaxCarsToDraw=20
SSRLevel=0
"""
TESTED = {"SSAO": "1", "ShadowDetail": "1", "MaxCarsToDraw": "15", "SSRLevel": "2"}


@pytest.fixture
def ini(tmp_path, tmp_appdata, monkeypatch):
    monkeypatch.setattr(engine, "sim_running", lambda: False)
    tmp_appdata.mkdir(parents=True, exist_ok=True)
    engine.BACKUPS.mkdir(parents=True, exist_ok=True)
    p = tmp_path / "rendererDX11OpenXR.ini"
    p.write_text(INI)
    return p


def run_test_that_restores(ini):
    """What a recommendation test leaves behind: its record, and the person's own file back in place."""
    backup = engine.BACKUPS / "before_test.ini"
    backup.write_text(ini.read_text())
    user = engine._values(ini, None)
    text = ini.read_text()
    for k, v in TESTED.items():
        text = text.replace(f"{k}={user['Graphics Options/' + k]}", f"{k}={v}")
    ini.write_text(text)
    engine.remember_run(ini, backup, None, None, user)
    ini.write_text(backup.read_text())          # the test put the person's settings back


def test_apply_of_the_tested_settings_is_not_a_leftover_test(ini):
    run_test_that_restores(ini)
    assert engine.unrestored() is None
    engine.change_own(TESTED, ini)
    assert engine.unrestored() is None


def test_apply_refuses_while_a_test_was_left_on_the_settings(ini):
    run_test_that_restores(ini)
    ini.write_text(INI.replace("SSAO=0", "SSAO=1").replace("ShadowDetail=0", "ShadowDetail=1")
                   .replace("MaxCarsToDraw=20", "MaxCarsToDraw=15"))       # a test that never put them back
    assert engine.unrestored()
    with pytest.raises(engine.BenchError, match="test"):
        engine.change_own({"SSRLevel": "2"}, ini)
    assert "SSRLevel=0" in ini.read_text()
