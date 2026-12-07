import csv

import pytest

from irbench import frames


def _sim_csv(path, rows):
    with open(path, "w", newline="", encoding="utf-8") as f:
        w = csv.writer(f)
        w.writerow(["qpc", "ReplayFrameNum", "FrameRate", "CpuUsageFG", "CpuUsageBG", "GpuUsage"])
        for i, (fps, cpu, gpu) in enumerate(rows):
            w.writerow([i, i, fps, cpu, 0.1, gpu])
    return str(path)


def test_work_from_sim_uses_usage_times_frame_time(tmp_path):
    p = _sim_csv(tmp_path / "s.csv", [(120, 0.5, 0.75)] * 30)
    r = frames.work_from_sim(p)
    assert r["cpu_ms"] == pytest.approx(4.167, abs=0.01)
    assert r["gpu_ms"] == pytest.approx(6.25, abs=0.01)
    assert r["work_ms"] == pytest.approx(6.25, abs=0.01)
    assert r["samples"] == 30


def test_work_p99_picks_worst_samples(tmp_path):
    p = _sim_csv(tmp_path / "s.csv", [(100, 0.2, 0.5)] * 99 + [(100, 0.2, 1.0)])
    r = frames.work_from_sim(p)
    assert r["work_p99_ms"] == pytest.approx(10.0, abs=0.01)
    assert r["work_ms"] < 5.1


def test_work_from_sim_too_few_samples_returns_none(tmp_path):
    p = _sim_csv(tmp_path / "s.csv", [(90, 0.5, 0.5)] * 10)
    assert frames.work_from_sim(p) is None


def test_summarise_reports_work_p99(tmp_path):
    p = tmp_path / "pm.csv"
    with open(p, "w", newline="", encoding="utf-8") as f:
        w = csv.writer(f)
        w.writerow(["Application", "MsBetweenPresents", "MsGPUBusy", "MsCPUBusy"])
        for i in range(200):
            gpu = 12.0 if i == 0 or i == 1 else 6.0
            w.writerow(["iRacingSim64DX11.exe", 8.33, gpu, 4.0])
    r = frames.summarise(str(p))
    assert r["work_p99_ms"] == pytest.approx(12.0, abs=0.01)
