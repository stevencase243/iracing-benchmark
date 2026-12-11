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


def test_play_window_starts_settle_seconds_after_replay_moves(tmp_path, monkeypatch):
    monkeypatch.setattr(frames, "qpc_freq", lambda: 10)
    p = tmp_path / "s.csv"
    with open(p, "w", newline="", encoding="utf-8") as f:
        w = csv.writer(f)
        w.writerow(["qpc", "ReplayFrameNum"])
        for q in range(0, 100):                   # paused until qpc 20, then playing
            w.writerow([q, 500 if q < 20 else 500 + q])
    assert frames.play_window(str(p), settle=3.0) == (19 + 30, 99)


def test_play_window_none_without_qpc(tmp_path):
    p = _sim_csv(tmp_path / "s.csv", [(90, 0.5, 0.5)] * 30)
    with open(p, "w", newline="", encoding="utf-8") as f:
        f.write("FrameRate\n90\n90\n")
    assert frames.play_window(p) is None


def test_summarise_leaves_out_frames_outside_window(tmp_path):
    p = tmp_path / "pm.csv"
    with open(p, "w", newline="", encoding="utf-8") as f:
        w = csv.writer(f)
        w.writerow(["Application", "TimeInQPC", "MsBetweenPresents", "MsGPUBusy", "MsCPUBusy"])
        for i in range(400):
            ft = 5.0 if i < 100 else 20.0         # a fast burst at the start, then 50 fps
            w.writerow(["iRacingSim64DX11.exe", i, ft, 4.0, 4.0])
    assert frames.summarise(str(p))["avg_fps"] > 55
    assert frames.summarise(str(p), window=(100, 399))["avg_fps"] == pytest.approx(50.0)


def test_replay_speed(tmp_path):
    from irbench import frames
    p = tmp_path / "pass1_sim.csv"
    f = frames.qpc_freq()
    rows = ["qpc,ReplayFrameNum,SessionTime"] + [f"{int(i * f / 10)},{i},{10 + i / 10 * s}"
                                                  for i, s in [(i, 1.0) for i in range(100)]]
    p.write_text("\n".join(rows))
    assert frames.replay_speed(p) == pytest.approx(1.0)
    rows = ["qpc,ReplayFrameNum,SessionTime"] + [f"{int(i * f / 10)},{i},{10 + i / 10 * 0.8}" for i in range(100)]
    p.write_text("\n".join(rows))
    assert frames.replay_speed(p) == pytest.approx(0.8)
