import json
import zipfile

from irbench import bundle


def _run(results, name, sweep, kind, label):
    f = results / f"{name}.json"
    f.write_text(json.dumps({"sweep": sweep, "variant": {"kind": kind, "label": label}, "score": {"avg_fps": 50}}))
    with zipfile.ZipFile(f.with_suffix(".zip"), "w") as z:
        z.writestr("pass1.csv", "frames")
    return f


def test_sweep_bundle_is_one_zip_with_every_test_and_baseline_logs(tmp_path):
    results, sweeps = tmp_path / "results", tmp_path / "sweeps"
    results.mkdir()
    (sweeps / "S1").mkdir(parents=True)
    (sweeps / "S1" / "profile.json").write_text("{}")
    _run(results, "a", "S1", "baseline", "Your settings (baseline)")
    _run(results, "b", "S1", "setting", "Mirrors: 1")
    _run(results, "c", "OTHER", "baseline", "x")
    out = bundle.write_sweep(tmp_path / "out.zip", sweeps / "S1", results)
    names = zipfile.ZipFile(out).namelist()
    assert "SWEEP_GUIDE.md" in names and "profile.json" in names
    assert [n for n in names if n.startswith("tests/")] == ["tests/01_Your_settings__baseline.json",
                                                           "tests/02_Mirrors__1.json"]
    assert "baseline/pass1.csv" in names


def test_run_for_ai_copies_the_zip_to_the_easy_folder(tmp_path, monkeypatch):
    results = tmp_path / "results"
    results.mkdir()
    f = _run(results, "2026-12-18_101010_x", None, "", "")
    monkeypatch.setattr(bundle, "for_ai_folder", lambda: tmp_path)
    out = bundle.run_for_ai({"_file": str(f)})
    assert out.exists() and out.name == "iRacing benchmark 2026-12-18_101010_x.zip"
    assert bundle.run_for_ai({}) is None


def test_prompts_are_in_the_guides():
    assert bundle.PROMPT in bundle.GUIDE and bundle.SWEEP_PROMPT in bundle.SWEEP_GUIDE


def test_report_sends_the_words_log_and_details(monkeypatch):
    import io
    from irbench import upload
    sent = {}

    def fake(req, timeout):
        sent.update(json.loads(req.data.decode()))
        return io.BytesIO(b'{"ok": true, "id": "R0007"}')
    monkeypatch.setattr(upload.urllib.request, "urlopen", fake)
    monkeypatch.setattr(upload.account, "discord", lambda: None)
    ok, msg = upload.report("it froze", "log line", {"a": 1}, "0.6.7", "SimRig")
    assert ok and "R0007" in msg
    assert sent["action"] == "report" and sent["text"] == "it froze" and "account" not in sent


def test_guide_explains_windows_recording_and_power_mode():
    assert "HistoricalCaptureEnabled" in bundle.GUIDE and "power_mode" in bundle.GUIDE
