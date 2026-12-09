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
