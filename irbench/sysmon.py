"""PC metrics logged alongside a benchmark run (read only).

start(stem) launches the loggers and returns a handle; stop(handle) ends them.
Files written next to the PresentMon capture:
  <stem>_perf.csv   Windows counters, 1 s: per-core load and effective clock, DPC/interrupt time,
                    iRacing process + per-thread CPU, page faults, free RAM
  <stem>_gpu.csv    nvidia-smi, 0.5 s: clocks, power, load, VRAM, temperature, clock-limit reasons
summarise(stem) returns one dict of the interesting numbers.
"""
import csv
import statistics
import subprocess
from pathlib import Path

SIM = "iRacingSim64DX11"
COUNTERS = [
    r"\Processor Information(*)\% Processor Time",
    r"\Processor Information(*)\% Processor Performance",   # x base clock (3.0 GHz) = effective clock
    r"\Processor(_Total)\% DPC Time",
    r"\Processor(_Total)\% Interrupt Time",
    rf"\Process({SIM})\% Processor Time",
    rf"\Process({SIM})\Page Faults/sec",
    rf"\Thread({SIM}/*)\% Processor Time",
    r"\Memory\Available MBytes",
]
GPU_FIELDS = "timestamp,clocks.gr,clocks.mem,power.draw,utilization.gpu,memory.used,temperature.gpu,clocks_event_reasons.active"


_BASE = None


def base_mhz():
    """CPU base clock: '% Processor Performance' is relative to it."""
    global _BASE
    if _BASE is None:
        r = subprocess.run(["powershell", "-NoProfile", "-Command",
                            "(Get-CimInstance Win32_Processor | Select -First 1).MaxClockSpeed"],
                           capture_output=True, text=True, creationflags=0x08000000)
        try:
            _BASE = int(r.stdout.strip())
        except ValueError:
            _BASE = 0
    return _BASE


def start(stem):
    """Start the loggers; any that aren't available (e.g. nvidia-smi on an AMD card) are skipped."""
    stem = Path(stem)
    cmds = [
        ["typeperf", *COUNTERS, "-si", "1", "-f", "CSV", "-y", "-o", f"{stem}_perf.csv"],
        ["nvidia-smi", f"--query-gpu={GPU_FIELDS}", "--format=csv,noheader,nounits", "-lms", "500",
         "-f", f"{stem}_gpu.csv"],
    ]
    procs = []
    for c in cmds:
        try:
            procs.append(subprocess.Popen(c, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL,
                                          creationflags=0x08000000))
        except OSError:
            pass
    return procs


def stop(procs):
    for p in procs:
        p.terminate()
    for p in procs:
        try:
            p.wait(timeout=10)
        except subprocess.TimeoutExpired:
            p.kill()


def _num(v):
    try:
        return float(v)
    except (TypeError, ValueError):
        return None


def summarise(stem):
    stem = Path(stem)
    out = {}
    perf = Path(f"{stem}_perf.csv")
    if perf.exists():
        with open(perf, newline="", encoding="utf-8-sig", errors="replace") as f:
            rows = list(csv.reader(f))
        if len(rows) > 3:
            head, data = rows[0], rows[2:-1]          # first sample of rate counters is empty
            cols = {i: h.split("\\", 3)[-1] for i, h in enumerate(head)}

            def series(i):
                return [x for x in (_num(r[i]) for r in data if i < len(r)) if x is not None]

            core_load, core_clk, threads = {}, {}, {}
            for i, name in cols.items():
                s = series(i)
                if not s:
                    continue
                if name.startswith("Processor Information(") and "_Total" not in name:
                    core = name.split("(")[1].split(")")[0]
                    if name.endswith("% Processor Time"):
                        core_load[core] = statistics.mean(s)
                    elif name.endswith("% Processor Performance"):
                        core_clk[core] = statistics.mean(s) * base_mhz() / 100
                elif name.startswith(f"Thread({SIM}") and name.endswith("% Processor Time"):
                    # Windows reuses a thread's counter slot when threads come and go, which shows up as
                    # samples of 1000% or more; one thread can't use more than one core, so drop those
                    s = [x for x in s if x <= 100.5]
                    if s:
                        threads[name] = statistics.mean(s)
                elif name.endswith("% DPC Time"):
                    out["dpc_pct"], out["dpc_max"] = statistics.mean(s), max(s)
                elif name.endswith("% Interrupt Time"):
                    out["int_pct"], out["int_max"] = statistics.mean(s), max(s)
                elif name.startswith(f"Process({SIM})") and name.endswith("% Processor Time"):
                    out["sim_cpu_cores"] = statistics.mean(s) / 100
                elif name.endswith("Page Faults/sec"):
                    out["sim_pagefaults_s"] = statistics.mean(s)
                elif name.endswith("Available MBytes"):
                    out["ram_free_mb"] = min(s)
            if core_load:
                busiest = max(core_load, key=core_load.get)
                out["busiest_core"], out["busiest_core_load"] = busiest, core_load[busiest]
                out["avg_core_load"] = statistics.mean(core_load.values())
            if core_clk:
                out["eff_clock_mhz"] = statistics.mean(core_clk.values())
                if core_load:
                    out["busiest_core_clock_mhz"] = core_clk.get(out["busiest_core"])
            if threads:
                top = sorted(threads.values(), reverse=True)
                out["main_thread_pct"] = min(100.0, top[0])
                out["thread2_pct"] = top[1] if len(top) > 1 else None
                out["threads_over_10pct"] = sum(1 for t in top if t > 10)
    gpu = Path(f"{stem}_gpu.csv")
    if gpu.exists():
        rows = [r for r in csv.reader(open(gpu, newline="", errors="replace")) if len(r) >= 8]
        if rows:
            def g(i):
                return [x for x in (_num(r[i].strip()) for r in rows) if x is not None]
            out["gpu_clock_mhz"] = statistics.mean(g(1))
            out["gpu_power_w"] = statistics.mean(g(3))
            out["gpu_util_pct"] = statistics.mean(g(4))
            out["vram_max_mb"] = max(g(5))
            out["gpu_temp_max"] = max(g(6))
            reasons = 0
            for r in rows:
                try:
                    reasons |= int(r[7].strip(), 16) & ~0x1     # ignore "idle"
                except ValueError:
                    pass
            out["gpu_limit_reasons"] = hex(reasons)
    return out

