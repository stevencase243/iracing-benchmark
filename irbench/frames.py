"""Summarise a PresentMon capture of iRacing (frame times, CPU and GPU time per frame).

A pass is scored only over its play window (see play_window): the paused frames before the replay plays and
its first seconds, while the scene catches up and the frame rate is far above normal, are left out."""
import csv
import ctypes
import statistics

SETTLE_S = 3.0      # seconds left out at the start of each pass, once the replay plays


def qpc_freq():
    f = ctypes.c_longlong()
    try:
        ctypes.windll.kernel32.QueryPerformanceFrequency(ctypes.byref(f))
    except AttributeError:          # not Windows (tests)
        pass
    return f.value or 10_000_000


def play_window(sim_path, settle=SETTLE_S):
    """(start, end) in QPC ticks of the part of a pass that counts: from `settle` seconds after the replay
    starts playing (its frame number first moves) to the end of the sim log. None if the log doesn't show it
    (older logs, tests), and then nothing is trimmed."""
    try:
        with open(sim_path, newline="", encoding="utf-8") as f:
            rows = [(_f(r, "qpc"), r.get("ReplayFrameNum")) for r in csv.DictReader(f)]
    except OSError:
        return None
    rows = [(q, n) for q, n in rows if q is not None and n not in (None, "")]
    start = next((rows[i][0] for i in range(len(rows) - 1) if rows[i + 1][1] != rows[i][1]), None)
    if start is None:
        return None
    start += settle * qpc_freq()
    end = rows[-1][0]
    return (start, end) if end > start else None


def replay_speed(sim_path, window=None):
    """How fast the replay played during the measured part: seconds of session time per second of real
    time (1.0 = normal speed). iRacing slows a replay when its main thread is too busy (app.ini [Replay]
    CPUUsageAtWhichToReducePlaybackRate), which would make that pass easier than real driving. None when
    the log can't tell."""
    try:
        with open(sim_path, newline="", encoding="utf-8") as f:
            rows = [(_f(r, "qpc"), _f(r, "SessionTime")) for r in csv.DictReader(f)]
    except OSError:
        return None
    rows = [(q, t) for q, t in rows if q is not None and t is not None and _inside(q, window)]
    if len(rows) < 2:
        return None
    wall = (rows[-1][0] - rows[0][0]) / qpc_freq()
    if wall <= 1:
        return None
    return round((rows[-1][1] - rows[0][1]) / wall, 3)


def _inside(q, window):
    return window is None or (q is not None and window[0] <= q <= window[1])


def _f(row, *names):
    for n in names:
        v = row.get(n)
        if v not in (None, "", "NA"):
            try:
                return float(v)
            except ValueError:
                pass
    return None


def worst_mean(values, frac):
    """Mean of the largest `frac` share of values (at least one): the same idea as the app's 1% lows."""
    worst = sorted(values, reverse=True)
    return statistics.mean(worst[: max(1, int(len(worst) * frac))])


def summarise(path, target=45.0, window=None):
    """Frame stats over the frames presented inside `window` (QPC ticks, see play_window), or all of them."""
    frames, gpu, cpu = [], [], []
    with open(path, newline="", encoding="utf-8-sig") as f:
        for row in csv.DictReader(f):
            if "iracingsim" not in (row.get("Application") or "").lower():
                continue
            if not _inside(_f(row, "TimeInQPC"), window):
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
    work = [max(a, b) for a, b in zip(cpu, gpu) if a is not None and b is not None]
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
        "work_p99_ms": round(worst_mean(work, 0.01), 2) if work else None,
    }


def from_sim(path, window=None):
    """fps from iRacing's own FrameRate counter (sampled 10 times a second), for VR runs where PresentMon
    may only see the desktop mirror window. The lows are the worst samples, so coarser than PresentMon's."""
    vals = []
    with open(path, newline="", encoding="utf-8") as f:
        for row in csv.DictReader(f):
            if not _inside(_f(row, "qpc"), window):
                continue
            try:
                v = float(row.get("FrameRate") or 0)
            except ValueError:
                continue
            if v > 0:
                vals.append(v)
    if len(vals) < 20:
        return None
    worst = sorted(vals)
    low = lambda frac: statistics.mean(worst[: max(1, int(len(vals) * frac))])
    return {"seconds": round(len(vals) / 10, 1), "frames": None, "avg_fps": round(statistics.mean(vals), 2),
            "low1_fps": round(low(0.01), 2), "low01_fps": round(worst[0], 2), "cpu_ms": None, "gpu_ms": None,
            "fps_source": "iracing"}


def longest_stall_s(path, floor=25.0, share=0.5):
    """Seconds of the longest stretch where iRacing's own frame rate (10 samples a second) fell below `floor`
    fps and below `share` of the pass's median: the headset asleep, or something else holding the frames.
    0.0 when there's no such stretch or no file."""
    try:
        with open(path, newline="", encoding="utf-8") as f:
            vals = []
            for row in csv.DictReader(f):
                try:
                    vals.append(float(row.get("FrameRate") or 0))
                except ValueError:
                    continue
    except OSError:
        return 0.0
    vals = [v for v in vals if v > 0]
    if not vals:
        return 0.0
    limit = min(floor, share * statistics.median(vals))
    longest = run = 0
    for v in vals:
        run = run + 1 if v < limit else 0
        longest = max(longest, run)
    return round(longest / 10, 1)


def work_from_sim(path, window=None):
    """CPU and GPU work per frame from iRacing's own counters (sampled 10 times a second). They are the share
    of the frame each one is busy, so they still show a setting's cost when the VR headset caps the frame rate.
    Returns {cpu_ms, gpu_ms, work_ms, work_p99_ms, samples}, or None with fewer than 20 usable samples."""
    cpu, gpu = [], []
    with open(path, newline="", encoding="utf-8") as f:
        for row in csv.DictReader(f):
            if not _inside(_f(row, "qpc"), window):
                continue
            try:
                fps = float(row.get("FrameRate") or 0)
                c, g = float(row.get("CpuUsageFG") or 0), float(row.get("GpuUsage") or 0)
            except ValueError:
                continue
            if fps <= 0 or (c <= 0 and g <= 0):
                continue
            ft = 1000 / fps
            cpu.append(c * ft)
            gpu.append(g * ft)
    if len(cpu) < 20:
        return None
    work = [max(a, b) for a, b in zip(cpu, gpu)]
    return {"cpu_ms": round(statistics.mean(cpu), 3), "gpu_ms": round(statistics.mean(gpu), 3),
            "work_ms": round(statistics.mean(work), 3), "work_p99_ms": round(worst_mean(work, 0.01), 3),
            "samples": len(cpu)}
