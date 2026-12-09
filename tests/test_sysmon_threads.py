import csv

from irbench import sysmon


def test_main_thread_ignores_reused_counter_slots(tmp_path):
    """A thread slot Windows reuses reads 1000%+ for a moment; the main thread must stay a share of one core."""
    pre = "\\\\PC\\Thread(" + sysmon.SIM + "/"
    head = ["time", pre + "0)\\% Processor Time", pre + "16)\\% Processor Time", pre + "16)\\Context Switches/sec"]
    rows = [head, ["t0", "", "", ""]]
    for i in range(10):
        rows.append([f"t{i + 1}", "93", "1008" if i == 3 else "40", "500"])
    rows.append(["end", "", "", ""])
    with open(tmp_path / "pass1_perf.csv", "w", newline="") as f:
        csv.writer(f).writerows(rows)
    out = sysmon.summarise(tmp_path / "pass1")
    assert out["main_thread_pct"] == 93
    assert 39 < out["thread2_pct"] < 41
