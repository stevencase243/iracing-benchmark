import pytest


@pytest.fixture
def tmp_appdata(monkeypatch, tmp_path):
    """Point irbench's per-user folders at a temp dir. Modules read APPDATA at import time, so the
    module-level paths are patched directly."""
    from irbench import engine
    monkeypatch.setenv("LOCALAPPDATA", str(tmp_path))
    app = tmp_path / "irbench"
    monkeypatch.setattr(engine, "APPDATA", app)
    monkeypatch.setattr(engine, "BACKUPS", app / "backups")
    monkeypatch.setattr(engine, "RESULTS", app / "results")
    monkeypatch.setattr(engine, "MARKER", app / "restore_pending.json")
    monkeypatch.setattr(engine, "LAST_RUN", app / "last_run_settings.json")
    monkeypatch.setattr(engine, "LAST_CHANGE", app / "last_settings_change.json")
    try:
        from irbench import sweep
        monkeypatch.setattr(sweep, "SWEEPS", app / "sweeps")
    except ImportError:
        pass
    return app


@pytest.fixture(autouse=True)
def no_real_iracing_update(monkeypatch):
    """Tests never see the real iRacing updater (it may be running on this PC)."""
    from irbench import launcher
    monkeypatch.setattr(launcher, "updating", lambda: None)
