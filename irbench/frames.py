"""Summarise a PresentMon capture of iRacing (frame times, CPU and GPU time per frame)."""
import csv
import statistics


def _f(row, *names):
    for n in names:
        v = row.get(n)
        if v not in (None, "", "NA"):
            try:
                return float(v)
            except ValueError:
                pass
    return None


def summarise(path, target=45.0):
    frames, gpu, cpu = [], [], []
    with open(path, newline="", encoding="utf-8-sig") as f:
        for row in csv.DictReader(f):
            if "iracingsim" not in (row.get("Application") or "").lower():
                continue
            ft = _f(row, "MsBetweenPresents", "FrameTime")
            if not ft or ft <= 0:
                continue
            frames.append(ft)
            gpu.append(_f(row, "MsGPUBusy", "MsGPUTime"))
            cpu.append(_f(row, "MsCPUBusy"))
    if len(frames) < 100:
        return None
    secs = sum(frames) / 1000
    worst = sorted(frames, reverse=True)
    low = lambda frac: 1000 / statistics.mean(worst[: max(1, int(len(frames) * frac))])
    g = [x for x in gpu if x is not None]
    c = [x for x in cpu if x is not None]
    pairs = [(a, b) for a, b in zip(frames, gpu) if b is not None]
    return {
        "seconds": round(secs, 1),
        "frames": len(frames),
        "avg_fps": round(len(frames) / secs, 2),
        "low1_fps": round(low(0.01), 2),
        "low01_fps": round(low(0.001), 2),
        "frametime_sd_ms": round(statistics.pstdev(frames), 2),
        "pct_below_target": round(sum(1 for ft in frames if ft > 1000 / target) / len(frames) * 100, 1),
        "cpu_ms": round(statistics.median(c), 2) if c else None,
        "gpu_ms": round(statistics.median(g), 2) if g else None,
        "gpu_bound_pct": round(sum(1 for a, b in pairs if b >= 0.95 * a) / len(pairs) * 100, 1) if pairs else None,
    }
