import io
import json
import zipfile

import pytest

from irbench import update


def test_versions():
    assert update.newer("v0.6.10", "0.6.2")
    assert not update.newer("v0.6.2", "0.6.2")
    assert not update.newer("v0.6.1", "0.6.2")
    assert not update.newer("garbage", "0.6.2")


NOTES = """intro

## Recent changes

**v0.6.3: thing**
- **Fix:** one
- two

**v0.6.2**: older
- not this
"""


def test_summary_takes_newest_block():
    assert update.summary(NOTES) == ["Fix: one", "two"]


class Resp(io.BytesIO):
    def __init__(self, data, headers=None):
        super().__init__(data)
        self.headers = headers or {}

    def __enter__(self):
        return self

    def __exit__(self, *a):
        return False


def fake_zip(with_app=True):
    buf = io.BytesIO()
    with zipfile.ZipFile(buf, "w") as z:
        if with_app:
            z.writestr("iRacingBenchmark/iRacingBenchmark.exe", b"MZ")
            z.writestr("iRacingBenchmark/_internal/base_library.zip", b"x")
        z.writestr("iRacingBenchmark/README.md", b"hi")
    return buf.getvalue()


def release(tag="v0.6.3", size=100):
    return json.dumps({"tag_name": tag, "body": NOTES, "html_url": "u", "assets": [
        {"name": update.ASSET, "browser_download_url": "https://example/zip", "size": size}]}).encode()


def test_check_newer_and_same(monkeypatch):
    monkeypatch.setattr(update.urllib.request, "urlopen", lambda *a, **k: Resp(release()))
    info = update.check("0.6.2")
    assert info["version"] == "0.6.3" and info["url"] == "https://example/zip" and info["notes"]
    assert update.check("0.6.3") is None


@pytest.mark.parametrize("ok", [True, False])
def test_download_unpacks_and_checks(monkeypatch, tmp_path, ok):
    data = fake_zip(ok)
    monkeypatch.setattr(update, "WORK", tmp_path)
    monkeypatch.setattr(update.urllib.request, "urlopen",
                        lambda *a, **k: Resp(data, {"Content-Length": str(len(data))}))
    info = {"version": "0.6.3", "url": "https://example/zip", "size": len(data)}
    if ok:
        got = update.download(info)
        assert (got / "iRacingBenchmark.exe").exists() and (got / "_internal").is_dir()
    else:
        with pytest.raises(OSError):
            update.download(info)


def _rel(tag, *bullets):
    body = "intro\n\n## Recent changes\n\n**" + tag + ": x**\n" + "".join(f"- {b}\n" for b in bullets)
    return {"tag_name": tag, "body": body, "html_url": "u/" + tag}


def test_whats_new_lists_every_skipped_release():
    rels = [_rel("v0.6.6", "future"), _rel("v0.6.5", "five"), _rel("v0.6.4", "four"), _rel("v0.6.3", "three")]
    got = update.changes_since("0.6.3", "0.6.5", rels)
    assert [(v, b) for v, b, _p in got] == [("0.6.5", ["five"]), ("0.6.4", ["four"])]
    assert [v for v, _b, _p in update.changes_since("?", "0.6.5", rels)] == ["0.6.5"]


def test_just_updated_remembers_the_version(tmp_path, monkeypatch):
    monkeypatch.setattr(update, "SEEN", tmp_path / "last_version.txt")
    monkeypatch.setattr(update, "WORK", tmp_path / "update")
    assert update.just_updated("0.6.5") is None            # first start ever: nothing to show
    assert update.just_updated("0.6.5") is None            # same version again
    assert update.just_updated("0.6.7") == "0.6.5"         # updated
    (tmp_path / "last_version.txt").unlink()
    (tmp_path / "update").mkdir()
    (tmp_path / "update" / "update.log").write_text("[t] Updated to 0.6.7\n")
    assert update.just_updated("0.6.7") == "?"             # updated from a copy that didn't remember
