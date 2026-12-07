"""A run's fps and load over time, for the Results chart.

Built from one measured pass (the one with the median average fps): PresentMon's frames, and iRacing's own
counters sampled 10 times a second (CPU main thread load, GPU load, track position). Binned to half a second."""
import csv
import ctypes
import io
import statistics
import zipfile
from pathlib import Path

DT = 0.5


def _qpc_freq():
    f = ctypes.c_longlong()
    ctypes.windll.kernel32.QueryPerformanceFrequency(ctypes.byref(f))
    return f.value or 10_000_000


def _reader(source):
    """read(name) -> text or None, for a run folder or a result's analysis zip."""
    source = Path(source)
    if source.suffix.lower() == ".zip":
        z = zipfile.ZipFile(source)
        names = set(z.namelist())
        return lambda n: z.read(n).decode("utf-8-sig", errors="replace") if n in names else None
    return lambda n: (source / n).read_text(encoding="utf-8-sig", errors="replace") if (source / n).exists() else None


def _num(v):
    try:
        return float(v)
    except (TypeError, ValueError):
        return None


def build(source, passes=None):
    """The timeline of the median pass, or None if the files aren't there."""
    read = _reader(source)
    order = [1, 2, 3]
    if passes:
        avg = [p.get("avg_fps") or 0 for p in passes]
        mid = sorted(range(len(avg)), key=lambda i: avg[i])[len(avg) // 2]
        order = [mid + 1] + [i + 1 for i in range(len(avg)) if i != mid]
    for n in order:
        sim = read(f"pass{n}_sim.csv")
        if sim:
            return _one(sim, read(f"pass{n}.csv"), read(f"pass{n}_perf.csv"), read(f"pass{n}_gpu.csv"))
    return None


LEAD = 2.0      # the PC logs start this long before the replay plays (see Run.measured_pass)


def _stamp(text, fmt):
    from datetime import datetime
    try:
        return datetime.strptime(text.strip(), fmt).timestamp()
    except ValueError:
        return None


def _main_thread(perf_text):
    """[(seconds from the log's start, iRacing's busiest thread % of one core)] from the Windows counters."""
    rows = list(csv.reader(io.StringIO(perf_text)))
    if len(rows) < 3:
        return []
    cols = [i for i, h in enumerate(rows[0]) if "Thread(iRacingSim" in h and h.endswith("% Processor Time")]
    out, t0 = [], None
    for r in rows[1:]:
        t = _stamp(r[0], "%m/%d/%Y %H:%M:%S.%f") if r else None
        vals = [_num(r[i]) for i in cols if i < len(r)]
        vals = [v for v in vals if v is not None]
        if t is None or not vals:
            continue
        t0 = t0 if t0 is not None else t
        out.append((t - t0, min(100.0, max(vals))))
    return out


def _gpu_load(gpu_text):
    out, t0 = [], None
    for r in csv.reader(io.StringIO(gpu_text)):
        if len(r) < 5:
            continue
        t, v = _stamp(r[0], "%Y/%m/%d %H:%M:%S.%f"), _num(r[4])
        if t is None or v is None:
            continue
        t0 = t0 if t0 is not None else t
        out.append((t - t0, v))
    return out


def _one(sim_text, pm_text, perf_text=None, gpu_text=None):
    freq = _qpc_freq()
    rows = [r for r in csv.DictReader(io.StringIO(sim_text)) if _num(r.get("qpc"))]
    if len(rows) < 20:
        return None
    t0 = _num(rows[0]["qpc"])
    t_end = (_num(rows[-1]["qpc"]) - t0) / freq
    nb = int(t_end / DT)
    if nb < 10:
        return None
    acc = {k: [[] for _ in range(nb)] for k in ("cpu", "gpu", "pos", "ir")}
    for r in rows:
        b = int((_num(r["qpc"]) - t0) / freq / DT)
        if 0 <= b < nb:
            for k, col, scale in (("cpu", "CpuUsageFG", 100), ("gpu", "GpuUsage", 100), ("pos", "LapDistPct", 1),
                                  ("ir", "FrameRate", 1)):
                v = _num(r.get(col))
                if v is not None:
                    acc[k][b].append(v * scale)
    frames = [0] * nb
    have_pm = False
    if pm_text:
        for r in csv.DictReader(io.StringIO(pm_text)):
            if "iracingsim" not in (r.get("Application") or "").lower():
                continue
            q = _num(r.get("TimeInQPC"))
            if q is None:
                continue
            b = int((q - t0) / freq / DT)
            if 0 <= b < nb:
                frames[b] += 1
                have_pm = True
    mean = lambda xs: round(statistics.mean(xs), 1) if xs else None
    ir = [mean(x) for x in acc["ir"]]
    fps = [round(f / DT, 1) for f in frames] if have_pm else ir
    # iRacing's counter is the fallback where PresentMon saw nothing (e.g. VR) or disagrees badly
    if have_pm and statistics.mean([f for f in fps if f] or [0]) < 0.5 * statistics.mean([x for x in ir if x] or [1]):
        fps = ir
    def spread(samples, step):
        """Put (t, value) samples, which start LEAD seconds before the replay, into the bins."""
        out = [None] * nb
        for t, v in samples:
            t -= LEAD
            for b in range(int(t / DT), int((t + step) / DT)):
                if 0 <= b < nb:
                    out[b] = round(v, 1)
        last = None                     # the logs don't always keep their pace: carry the last value on
        for b in range(nb):
            out[b] = last = out[b] if out[b] is not None else last
        return out
    cpu = spread(_main_thread(perf_text), 1.0) if perf_text else [None] * nb
    gpu = spread(_gpu_load(gpu_text), 0.5) if gpu_text else [None] * nb
    return {"dt": DT, "fps": fps, "cpu": cpu, "gpu": gpu,
            "pos": [round(statistics.mean(x), 4) if x else None for x in acc["pos"]]}


def for_result(r):
    """A saved result's timeline: stored in it (new runs), else rebuilt from its analysis zip."""
    if r.get("timeline"):
        return r["timeline"]
    f = r.get("_file")
    if not f:
        return None
    z = Path(f).with_suffix(".zip")
    if not z.exists():
        return None
    try:
        return build(z, r.get("passes"))
    except (OSError, zipfile.BadZipFile, KeyError, ValueError):
        return None
