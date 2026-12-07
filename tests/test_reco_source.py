from irbench import engine, gui, sweep_levels as sl


def test_reco_source_vr_profile(monkeypatch, tmp_path):
    monkeypatch.setattr(engine, "vr_ini_path", lambda: tmp_path / "rendererDX11OpenXR.ini")
    src = gui.reco_source({"version": 1, "scene": "x"})
    assert src == {"ini_path": tmp_path / "rendererDX11OpenXR.ini", "test_mode": "vr", "passes": 1, "seconds": 40,
                   "warmup": 15, "measured": True}


def test_reco_source_without_profile_is_monitor(monkeypatch, tmp_path):
    monkeypatch.setattr(engine, "default_path", lambda: tmp_path / "rendererDX11Monitor.ini")
    src = gui.reco_source(None)
    assert src == {"ini_path": tmp_path / "rendererDX11Monitor.ini", "test_mode": "mine", "passes": 3, "seconds": 45,
                   "warmup": 30, "measured": False}


def test_recommend_never_changes_neutral_keys():
    changes = {"SSAO": ("1", "0"), "LODMinFPSTarget": ("60", "0"), "VerticalSync": ("1", "0")}
    assert gui.drop_neutral(changes) == {"SSAO": ("1", "0")}
    assert not set(gui.drop_neutral(changes)) & set(sl.NEUTRAL)


def test_display_file_follows_the_display_mode(monkeypatch, tmp_path):
    monkeypatch.setattr(engine, "vr_ini_path", lambda: tmp_path / "rendererDX11OpenXR.ini")
    monkeypatch.setattr(engine, "default_path", lambda: tmp_path / "rendererDX11Monitor.ini")
    assert gui.display_file("vr") == tmp_path / "rendererDX11OpenXR.ini"
    for mode in ("mine", "1080p", "triple"):
        assert gui.display_file(mode) == tmp_path / "rendererDX11Monitor.ini"


def test_file_label_names_the_display_mode(tmp_path):
    assert gui.file_label(tmp_path / "rendererDX11OpenXR.ini") == "VR (OpenXR)"
    assert gui.file_label(tmp_path / "rendererDX11Monitor.ini") == "monitor"


def test_home_recommendation_uses_the_sweep_for_its_display_mode():
    newest_for_mode = {"version": 1, "scene": "x", "mode": "1080p"}
    assert gui.pick_profile(None, "1080p", newest_for_mode) is newest_for_mode
    assert gui.pick_profile(None, "mine", None) is None                 # no sweep in this mode: the estimates
    picked = {"version": 1, "scene": "y", "mode": "vr"}
    assert gui.pick_profile(picked, "mine", newest_for_mode) is picked   # the Sweep page's pick wins


def test_reco_source_for_a_monitor_sweep(monkeypatch, tmp_path):
    monkeypatch.setattr(engine, "default_path", lambda: tmp_path / "rendererDX11Monitor.ini")
    src = gui.reco_source({"version": 1, "scene": "x", "mode": "triples-1440p"})
    assert src == {"ini_path": tmp_path / "rendererDX11Monitor.ini", "test_mode": "triples-1440p", "passes": 1,
                   "seconds": 40, "warmup": 15, "measured": True}
