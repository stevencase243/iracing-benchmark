"""One score for a run, 3DMark-style: frame times averaged, times a constant, so bigger is better.

score = 100 x the frame rate you get by averaging the frame times of the average fps (weight 3/4) and the
1% low fps (weight 1/4): a smooth run beats a spiky one with the same average.
CPU score = 100,000 / CPU ms per frame, GPU score = 100,000 / GPU ms per frame: the lower one is what holds
the PC back. Scores compare only within one test (same scene, screen test and preset).
The leaderboard works out the same score (leaderboard/gas/Code.js score_ and Index.html score): keep them in step."""

AVG_WEIGHT, LOW_WEIGHT = 0.75, 0.25


def scores(sc):
    """{'score', 'cpu_score', 'gpu_score'} (whole numbers, None where a number is missing) from a run's score
    block (avg_fps, low1_fps, cpu_ms, gpu_ms)."""
    avg, low = sc.get("avg_fps"), sc.get("low1_fps")
    out = {"score": None, "cpu_score": None, "gpu_score": None}
    if avg and avg > 0:
        low = low if low and low > 0 else avg
        out["score"] = round(100 / (AVG_WEIGHT / avg + LOW_WEIGHT / low))
    for k, ms in (("cpu_score", sc.get("cpu_ms")), ("gpu_score", sc.get("gpu_ms"))):
        if ms and ms > 0:
            out[k] = round(100_000 / ms)
    return out


def fmt(n):
    return f"{n:,}" if n is not None else "–"
