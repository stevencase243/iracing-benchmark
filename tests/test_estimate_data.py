import json
from pathlib import Path

import pytest

from irbench import estimate

SHIPPED = Path(__file__).resolve().parent.parent / "data" / "estimates.json"


@pytest.fixture
def restore():
    yield
    estimate.use(estimate.parse(estimate.BUILT_IN), "built in")


def test_shipped_file_is_valid_and_covers_everything():
    data = json.loads(SHIPPED.read_text())
    parsed = estimate.parse(data)
    assert set(parsed["table"]) == set(estimate.BUILT_IN["table"])
    assert set(parsed["curves"]) == set(estimate.BUILT_IN["curves"])


def test_new_figures_change_the_estimate(restore, tmp_appdata, monkeypatch):
    monkeypatch.setattr(estimate, "DATA_CACHE", tmp_appdata / "estimates.json")
    before = estimate._cost({"DNSMEnable": "1"})[0]
    data = {"format": 1, "updated": "2026-12-11", "table": {**estimate.BUILT_IN["table"],
                                                             "DNSMEnable": {"0": [0, 0], "1": [5.0, 0.6]}}}
    (tmp_appdata).mkdir(parents=True, exist_ok=True)
    estimate.DATA_CACHE.write_text(json.dumps(data))
    assert estimate.load_data(download=False) == "kept copy"
    assert estimate._cost({"DNSMEnable": "1"})[0] - before == pytest.approx(5.0 - 3.51)
    assert estimate.source["updated"] == "2026-12-11"
    assert "CarDetail" in estimate.TABLE and "MaxCarsToDraw" in estimate.CURVES     # left-out parts kept


@pytest.mark.parametrize("bad", [
    {"format": 2, "table": {}},
    {"format": 1, "table": {"CarDetail": {"0": ["x", 0]}}},
    {"format": 1, "curves": {"MaxCarsToDraw": [[10, 1, 1], [5, 2, 2]]}},
    {"format": 1, "linear": {"MaxPitObjsToDraw": [1e9, 0]}},
    ["not", "a", "dict"],
])
def test_bad_files_are_ignored(restore, tmp_appdata, monkeypatch, bad):
    monkeypatch.setattr(estimate, "DATA_CACHE", tmp_appdata / "estimates.json")
    tmp_appdata.mkdir(parents=True, exist_ok=True)
    estimate.DATA_CACHE.write_text(json.dumps(bad))
    with pytest.raises(ValueError):
        estimate.parse(bad)
    table = {k: dict(v) for k, v in estimate.TABLE.items()}
    estimate.load_data(download=False)
    assert estimate.TABLE == table


def test_download_failure_falls_back(restore, tmp_appdata, monkeypatch):
    monkeypatch.setattr(estimate, "DATA_CACHE", tmp_appdata / "estimates.json")
    monkeypatch.setattr(estimate, "DATA_URL", "http://127.0.0.1:9/nothing")
    assert estimate.load_data(download=True, timeout=1) in ("built in", "kept copy")
