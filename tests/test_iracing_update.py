from irbench import launcher


def test_update_text_reads_the_updaters_title():
    assert launcher.update_text("40% Installed - iRacing.com Updater") == "iRacing is updating (40% installed)."
    assert launcher.update_text("iRacing.com Updater") == "iRacing is updating."


def test_press_launch_stops_and_says_why_while_iracing_updates(monkeypatch):
    said = []
    monkeypatch.setattr(launcher, "_uia", lambda: (None, None))
    monkeypatch.setattr(launcher, "_ui_running", lambda: True)
    monkeypatch.setattr(launcher, "updating", lambda: "12% Downloaded - iRacing.com Updater")
    assert launcher.press_launch("x.rpy", timeout=5, say=said.append) is False
    assert said == ["Couldn't press Launch for you yet: iRacing is updating (12% downloaded)."]
