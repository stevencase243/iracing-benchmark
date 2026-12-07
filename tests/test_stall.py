"""The sweep's headset-asleep check: iRacing's own frame rate (sampled 10 times a second) collapsing."""
import csv

from irbench import frames


def sim_csv(path, rates):
    with open(path, "w", newline="", encoding="utf-8") as f:
        w = csv.writer(f)
        w.writerow(["qpc", "SessionTime", "FrameRate"])
        for i, r in enumerate(rates):
            w.writerow([i, i / 10, r])
    return path


def test_headset_asleep_is_a_long_stall(tmp_path):
    rates = [10.0] * 153 + [91.0] * 245            # what test 12 recorded: 15 s at about 10 fps
    assert frames.longest_stall_s(sim_csv(tmp_path / "a.csv", rates)) == 15.3


def test_normal_pass_has_no_stall(tmp_path):
    assert frames.longest_stall_s(sim_csv(tmp_path / "a.csv", [91.0, 84.0, 95.0] * 133)) == 0.0


def test_a_brief_hitch_is_short(tmp_path):
    rates = [91.0] * 200 + [12.0] * 3 + [91.0] * 200
    assert frames.longest_stall_s(sim_csv(tmp_path / "a.csv", rates)) == 0.3


def test_a_slow_pc_running_near_25_is_not_a_stall(tmp_path):
    rates = [24.0, 22.0, 26.0, 21.0] * 100           # slow but steady: not below half its usual rate
    assert frames.longest_stall_s(sim_csv(tmp_path / "a.csv", rates)) == 0.0
    rates = [24.0] * 200 + [8.0] * 30 + [24.0] * 200  # the same PC with the headset asleep
    assert frames.longest_stall_s(sim_csv(tmp_path / "b.csv", rates)) == 3.0


def test_missing_file_is_no_stall(tmp_path):
    assert frames.longest_stall_s(tmp_path / "none.csv") == 0.0
