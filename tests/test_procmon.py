import csv
from pathlib import Path

import pytest

from irbench import procmon

RAW = Path(__file__).parent / "fixtures" / "typeperf_apps.csv"


def _rows(path):
    with open(path, newline="", encoding="utf-8") as f:
        return list(csv.DictReader(f))


def test_convert_writes_the_agreed_columns(tmp_path):
    out = tmp_path / "x_apps.csv"
    procmon.convert(RAW, out, cores=8)
    with open(out, newline="", encoding="utf-8") as f:
        assert next(csv.reader(f)) == ["time", "process", "cpu_pct", "ram_mb", "gpu_pct", "vram_mb"]


def test_convert_folds_instances_and_maps_gpu_pids(tmp_path):
    out = tmp_path / "x_apps.csv"
    procmon.convert(RAW, out, cores=8)
    rows = _rows(out)
    chrome = [r for r in rows if r["process"] == "chrome"]
    assert len(chrome) == 3                                   # one row per sample, chrome#1 folded in
    assert float(chrome[0]["ram_mb"]) == pytest.approx(500.0)
    assert float(chrome[0]["gpu_pct"]) == pytest.approx(4.0)  # pid 200 + pid 201
    assert float(chrome[0]["vram_mb"]) == pytest.approx(500.0)
    assert not [r for r in rows if r["process"] in ("Idle", "_Total")]


def test_convert_normalises_cpu_by_cores(tmp_path):
    out = tmp_path / "x_apps.csv"
    procmon.convert(RAW, out, cores=8)
    sim = [r for r in _rows(out) if r["process"] == "iRacingSim64DX11"]
    assert float(sim[0]["cpu_pct"]) == pytest.approx(25.0)    # 200 % of one core on 8 cores
    assert float(sim[0]["gpu_pct"]) == pytest.approx(90.0)


def test_summary_puts_iracing_first_and_keeps_top_10(tmp_path):
    paths = []
    for k in range(2):
        p = tmp_path / f"p{k}_apps.csv"
        with open(p, "w", newline="", encoding="utf-8") as f:
            w = csv.writer(f)
            w.writerow(["time", "process", "cpu_pct", "ram_mb", "gpu_pct", "vram_mb"])
            w.writerow(["t", "iRacingSim64DX11", 10, 4000, 80, 8000])
            for i in range(15):
                w.writerow(["t", f"app{i}", i, 100, 0, 0])
        paths.append(p)
    s = procmon.summarise(paths)
    assert s[0]["process"] == "iRacingSim64DX11"
    assert len(s) == 10
    assert s[1]["process"] == "app14" and s[1]["cpu_avg"] == pytest.approx(14.0)
    assert set(s[0]) == {"process", "cpu_avg", "cpu_peak", "gpu_avg", "gpu_peak", "vram_avg", "vram_peak", "ram_avg"}
