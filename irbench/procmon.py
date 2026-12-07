"""Per-app resource use, sampled once a second during measured passes (read only).

One typeperf process logs every process's CPU time, private memory and PID plus Windows' per-process GPU
counters. After the pass the raw log becomes <stem>_apps.csv with one row per app per second:
time, process, cpu_pct (share of the whole machine), ram_mb, gpu_pct (3D engine), vram_mb (dedicated).
typeperf fixes its list of processes when it starts, which is fine: the sim is already running by then."""
import csv
import os
import re
import statistics
import subprocess
import types
from collections import defaultdict
from pathlib import Path

SIM = "iRacingSim64DX11"
COUNTERS = [r"\Process(*)\% Processor Time", r"\Process(*)\Working Set - Private", r"\Process(*)\ID Process",
            r"\GPU Engine(*engtype_3D)\Utilization Percentage", r"\GPU Process Memory(*)\Dedicated Usage"]
COLUMNS = ["time", "process", "cpu_pct", "ram_mb", "gpu_pct", "vram_mb"]
_COL = re.compile(r"\\([^\\(]+)\((.*)\)\\(.+)$")      # \\PC\Object(instance)\Counter
_PID = re.compile(r"pid_(\d+)_")


def start(stem):
    stem = Path(stem)
    try:
        return [subprocess.Popen(["typeperf", *COUNTERS, "-si", "1", "-f", "CSV", "-y",
                                  "-o", f"{stem}_apps_raw.csv"],
                                 stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL, creationflags=0x08000000)]
    except OSError:
        return []


def stop(procs):
    for p in procs:
        p.terminate()
        try:
            p.wait(timeout=5)
        except subprocess.TimeoutExpired:
            p.kill()


def _num(v):
    try:
        return float(v)
    except (TypeError, ValueError):
        return None


def convert(raw_csv, out_csv, cores):
    """Turn typeperf's wide log into one row per app per sample (see the module notes)."""
    with open(raw_csv, newline="", encoding="utf-8-sig", errors="replace") as f:
        rows = list(csv.reader(f))
    if not rows:
        return
    cols = []
    for h in rows[0][1:]:
        m = _COL.search(h)
        cols.append((m.group(1), m.group(2), m.group(3)) if m else (None, None, None))
    with open(out_csv, "w", newline="", encoding="utf-8") as f:
        w = csv.writer(f)
        w.writerow(COLUMNS)
        for r in rows[1:]:
            t, vals = r[0], r[1:]
            cpu, ram, pid_of = defaultdict(float), defaultdict(float), {}
            gpu_pid, vram_pid = defaultdict(float), defaultdict(float)
            for (obj, inst, counter), v in zip(cols, vals):
                x = _num(v)
                if obj is None or x is None:
                    continue
                if obj == "Process":
                    if inst in ("_Total", "Idle"):
                        continue
                    if counter == "ID Process":
                        pid_of[int(x)] = inst.split("#")[0]
                    elif counter == "% Processor Time":
                        cpu[inst.split("#")[0]] += x
                    elif counter == "Working Set - Private":
                        ram[inst.split("#")[0]] += x / 2**20
                else:
                    m = _PID.search(inst)
                    if not m:
                        continue
                    if obj == "GPU Engine":
                        gpu_pid[int(m.group(1))] += x
                    elif obj == "GPU Process Memory":
                        vram_pid[int(m.group(1))] += x / 2**20
            gpu, vram = defaultdict(float), defaultdict(float)
            for pid, x in gpu_pid.items():
                if pid in pid_of:
                    gpu[pid_of[pid]] += x
            for pid, x in vram_pid.items():
                if pid in pid_of:
                    vram[pid_of[pid]] += x
            for name in sorted(set(cpu) | set(ram)):
                w.writerow([t, name, round(cpu[name] / max(1, cores), 2), round(ram[name], 1),
                            round(gpu[name], 2), round(vram[name], 1)])


def stop_and_convert(procs, stem=None):
    stop(procs)
    if stem:
        raw = Path(f"{stem}_apps_raw.csv")
        if raw.exists():
            convert(raw, Path(f"{stem}_apps.csv"), os.cpu_count() or 1)


def summarise(csv_paths):
    """Top 10 apps over all the given *_apps.csv files: iRacing first, then by the larger of CPU and GPU use."""
    vals = defaultdict(lambda: defaultdict(list))
    for p in csv_paths:
        try:
            with open(p, newline="", encoding="utf-8") as f:
                for r in csv.DictReader(f):
                    for k in ("cpu_pct", "ram_mb", "gpu_pct", "vram_mb"):
                        x = _num(r.get(k))
                        if x is not None:
                            vals[r["process"]][k].append(x)
        except OSError:
            continue
    out = []
    for name, v in vals.items():
        avg = lambda k: round(statistics.mean(v[k]), 2) if v[k] else 0.0
        peak = lambda k: round(max(v[k]), 2) if v[k] else 0.0
        out.append({"process": name, "cpu_avg": avg("cpu_pct"), "cpu_peak": peak("cpu_pct"),
                    "gpu_avg": avg("gpu_pct"), "gpu_peak": peak("gpu_pct"), "vram_avg": avg("vram_mb"),
                    "vram_peak": peak("vram_mb"), "ram_avg": avg("ram_mb")})
    out.sort(key=lambda e: (e["process"] != SIM, -max(e["cpu_avg"], e["gpu_avg"])))
    return out[:10]


class _Sampler:
    """What engine.Run(sampler=...) expects: start(stem) -> handle, stop(handle)."""

    def start(self, stem):
        return (start(stem), stem)

    def stop(self, handle):
        procs, stem = handle
        stop_and_convert(procs, stem)


sampler = _Sampler()
