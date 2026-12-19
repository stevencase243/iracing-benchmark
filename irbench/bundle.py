"""Analysis bundle: one zip per run with every raw log, the full PC description and a guide, so an AI
(or a person) can find what's holding the PC back. It stays on the user's PC; nothing here is uploaded."""
import json
import zipfile
from pathlib import Path

from . import sysinfo

GUIDE_TEXT = r"""# iRacing Benchmark: analysis bundle

This zip holds everything recorded during one benchmark run. Give the whole zip to an AI assistant with a
prompt like the one at the end, or read it yourself.

## The test
- A standard iRacing replay (Daytona, midnight, 60 cars; rain or dry, see `result.json` > `replay`) is played
  at 1x from the green flag, with the cockpit camera on car #64.
- A 30 s warm-up pass, then 3 measured passes of 45 s over the same stretch of track. The score is the
  median of the 3 passes.
- The graphics settings used are in `result.json` > `settings` and in `ini_benchmark.ini`. The user's own
  settings are in `ini_user_original.ini` (put back after the run).

## Files
| File | What it is |
|---|---|
| `result.json` | Summary: score, per-pass results, settings, hardware, display, Windows settings, top background apps |
| `system_deep.json` | More PC detail: running services, startup apps, Game DVR, Defender, USB/HID devices, audio, network, monitors, disks, page file, uptime |
| `passN.csv` | PresentMon, one row per frame of iRacing |
| `passN_sim.csv` | iRacing's own telemetry, about 10 samples per second |
| `passN_perf.csv` | Windows performance counters, once a second |
| `passN_gpu.csv` | nvidia-smi, twice a second (NVIDIA cards only) |
| `passN_processes.csv` | Every process during the pass: CPU share, memory, instance count |
| `ini_benchmark.ini` / `ini_user_original.ini` | iRacing's rendererDX11Monitor.ini as used for the run, and the user's own |

### Key columns
- **passN.csv (PresentMon 2.x):** `MsBetweenPresents` = frame time (ms). `MsCPUBusy` = CPU time the frame
  took. `MsGPUBusy` = GPU time. `TimeInQPC`/`CPUStartQPC` = timestamps that line up with `qpc` in
  `passN_sim.csv`.
- **passN_sim.csv:** `LapDistPct` = position around the lap (0-1), to find where on track fps drops.
  `FrameRate` = iRacing's own fps. `CpuUsageFG` = iRacing's main (render) thread load as a share of the frame
  budget; above 1.0, that thread is the limit. `CpuUsageBG` = its background (physics/replay) thread.
  `GpuUsage` = iRacing's GPU load estimate.
- **passN_perf.csv:** per logical CPU `% Processor Time` (load) and `% Processor Performance`. Multiply the
  latter by the CPU's base clock (`result.json` > `system.cpu.base_mhz`) / 100 to get the effective clock.
  `% DPC Time` and `% Interrupt Time` show driver overhead. Per-thread CPU of iRacingSim64DX11 is included;
  its busiest thread is the main thread.
- **passN_gpu.csv:** timestamp, graphics clock MHz, memory clock MHz, power W, load %, video memory used MiB,
  temperature C, clock-limit reasons (bitmask: 0x4 power cap, 0x8 hardware slowdown, 0x20 software
  thermal, 0x40 hardware thermal, 0x80 power brake; 0x1 = idle, ignore).

## How to read it (lessons from tuning a Ryzen 7 5700X3D + RTX 5070 on this replay)
1. **CPU or GPU bound?** Compare median `MsCPUBusy` with median `MsGPUBusy`. iRacing with 60 cars at night
   is usually CPU bound: on the reference PC, CPU ~23 ms vs GPU ~17-18 ms per frame, main thread ~92% of
   one core, `CpuUsageFG` ~1.4. If GPU busy is within ~5% of frame time on most frames, it's GPU bound.
2. **CPU bound:** single-thread speed is what matters. Check the effective clock reaches the CPU's normal
   boost (no throttling, power plan not limiting). Settings that load the main thread: cars drawn
   (`MaxCarsToDraw`, mirrors `MaxCarsToDrawInMirrors`), night shadow maps (`DNSMEnable`), object, event,
   grandstand and car detail. Background apps share the CPU: anything over ~1% of the whole CPU in
   `passN_processes.csv` deserves a look (on the reference PC a SimHub USB dash cost ~4 fps).
3. **GPU bound:** resolution and screens, MSAA, shadows, SSR, shader quality, headlight quality. Check the
   clock-limit reasons for power or thermal limits, and the temperature.
4. **Video memory:** if used memory is near the card's total, iRacing stutters badly and fps can halve.
   `VidMemToUseMB` must leave room for other apps (12 GB card: 10000 overflowed, ~6400 was safe).
5. **Stutter:** compare 1% / 0.1% lows with the average, and look for big single frame times. Line them
   up with `LapDistPct` (track position), DPC/interrupt spikes, and background CPU.
6. **Consistency:** passes more than ~3 fps apart mean something else was competing (updates, scans,
   background apps). About 1 run in 10 dropped ~3 fps on the reference PC for no known reason.
7. **Measured setting costs on the reference PC (fps change from ~44 fps, night rain):** night shadow maps
   -6.8; 30 cars drawn instead of 20 -2.4; objects High -2.0, Medium -0.5; grandstands High -1.2; car
   detail High -1.2; event detail Medium -0.9; crowd High, HQ trees, shader High, SSAO, headlights: ~0.
   Each mirror car costs too (8 mirror cars ~-1.7 vs fewer). Later sweep (~53 fps, night dry): 3 cockpit
   mirrors instead of 1 -8.5; 16 mirror cars instead of 8 -3.0; particles High -2.6; reflections High vs
   Low -1.9; depth of field -1.5; shadow detail -1.3; heat haze -1.0; mirror detail -0.8; HDR, tyre marks,
   virtual mirror, headlights in mirrors, MSAA 4x vs 2x: under 1.
8. **Windows settings, read carefully** (`system_deep.json`, `result.json` > `system`):
   - `power_plan` is the classic plan (Control Panel > Power Options, often "Balanced"). `power_mode` /
     `power_mode_plugged_in` is the Windows 11 power mode on top of it (Settings > System > Power). "Balanced"
     plan with "Best performance" mode is a normal, fast setup: don't tell the user to change the plan.
   - `game_dvr_background_recording` is "Record what happened" (HistoricalCaptureEnabled), the only one that
     records all the time and costs fps. `game_capture_allowed` (AppCaptureEnabled) and `game_dvr_enabled` only
     mean recording is possible when the user asks for it: they cost nothing on their own.
   - "not set (Windows default: ...)" means the setting was never changed, so Windows uses that default.
9. **Windows checks that helped little on the reference PC:** Memory Integrity, Game Mode, core pinning
   and priority changed fps by under 1. Still worth checking: power plan, background recording (Game
   DVR), Defender scanning iRacing's folders, startup apps.

## Prompt to use
{prompt}
"""


PROMPT = ("Attached is my iRacing benchmark result (a zip). Read ANALYSIS_GUIDE.md in it first. Then tell me: is "
          "my PC held back by the CPU or the graphics card in this test, and what shows it; any problems you see "
          "(throttling, video memory, stutter and where on track, background apps, Windows settings); and a short "
          "ranked list of changes to try, each with the fps you'd expect. I'm not very technical: explain it "
          "simply, and for each change say exactly where to find it (the name in iRacing's Options > Graphics, "
          "or in Windows) and how to undo it.")

GUIDE = GUIDE_TEXT.replace("{prompt}", "> " + PROMPT)

SWEEP_PROMPT = ("Attached is my iRacing benchmark sweep (a zip): the app tested my graphics settings one at a time. "
                "Read SWEEP_GUIDE.md in it first. Then tell me: what holds my PC back (CPU or graphics card); which "
                "settings cost me the most fps and which are nearly free; and the best settings for me in three "
                "versions (most fps, a balance, best looks), each with the fps you'd expect. I'm not very "
                "technical: explain it simply, and give each change with its name in iRacing's Options > Graphics.")

SWEEP_GUIDE = r"""# iRacing Benchmark: sweep bundle

A sweep runs the benchmark replay many times. Each test changes one graphics setting from the user's own
settings (the baseline), so the difference shows what that setting costs on this PC. The baseline is run again
every few tests to measure how much the result moves by itself (noise).

## Files
| File | What it is |
|---|---|
| `profile.json` | The sweep's answer. `baseline` = the user's own settings and their fps, CPU and GPU time per frame. `costs` = for each setting and value tested: `d_fps` (fps change), `d_low1` (1% low change), `d_cpu_ms` / `d_gpu_ms` / `d_work_ms` (change in time per frame, ms; negative is faster), `d_vram_mb`. `noise_ms` = how much a repeated baseline moved. `apps` = background apps during the sweep. |
| `tests/NN_*.json` | Every test's own result: the settings used (`settings`), `variant` (what was changed), score, per-pass numbers, PC and Windows details. |
| `baseline/` | The full raw logs of the first baseline test (PresentMon frames, iRacing telemetry, Windows counters, processes, GPU). Its own `ANALYSIS_GUIDE.md` explains each file. |

## How to read it
- Changes smaller than about 2 x `noise_ms` (or about 1 fps) are within noise: treat them as free.
- The PC is CPU bound when baseline `cpu_ms` is above `gpu_ms`; then settings with a big `d_cpu_ms` matter
  and graphics-card settings (resolution, anti-aliasing) barely do. The other way round when GPU bound.
- Costs are measured one at a time from the baseline. Several changes together add up roughly but not exactly,
  and the frame time is set by the slower of CPU and GPU.
- Screen space reflections show puddles in the rain: keep them on (Low is fine) for rain races.

## Prompt to use
> """ + SWEEP_PROMPT + "\n"


def for_ai_folder():
    """Where files for an AI go: a plain folder in Documents, easy to find from a browser's upload dialog."""
    from .inifile import _known_documents
    d = (_known_documents() or Path.home() / "Documents") / "iRacing Benchmark"
    d.mkdir(parents=True, exist_ok=True)
    return d


def run_for_ai(result):
    """The run's analysis zip, copied to the easy folder. Returns the copy's path, or None if there is no zip."""
    import shutil
    if not result.get("_file"):
        return None
    src = Path(result["_file"]).with_suffix(".zip")
    if not src.exists():
        return None
    out = for_ai_folder() / f"iRacing benchmark {src.stem}.zip"
    shutil.copyfile(src, out)
    return out


def sweep_runs(sweep_id, results_dir):
    """[(result, json path)] of every saved test of one sweep, oldest first."""
    out = []
    for f in sorted(Path(results_dir).glob("*.json")):
        try:
            r = json.loads(f.read_text())
        except (OSError, ValueError):
            continue
        if isinstance(r, dict) and r.get("sweep") == sweep_id:
            out.append((r, f))
    return out


def _safe(text):
    return "".join(c if c.isalnum() or c in "-_" else "_" for c in str(text))[:50].strip("_")


def write_sweep(path, sweep_dir, results_dir):
    """One zip for a whole sweep: its profile, every test's result and the first baseline's raw logs."""
    sweep_dir = Path(sweep_dir)
    runs = sweep_runs(sweep_dir.name, results_dir)
    path = Path(path)
    with zipfile.ZipFile(path, "w", zipfile.ZIP_DEFLATED) as z:
        z.writestr("SWEEP_GUIDE.md", SWEEP_GUIDE)
        for name in ("profile.json", "state.json"):
            if (sweep_dir / name).exists():
                z.write(sweep_dir / name, name)
        base = None
        for i, (r, f) in enumerate(runs, 1):
            v = r.get("variant") or {}
            z.writestr(f"tests/{i:02d}_{_safe(v.get('label') or v.get('id') or 'test')}.json", json.dumps(r, indent=1))
            if base is None and v.get("kind") == "baseline" and f.with_suffix(".zip").exists():
                base = f.with_suffix(".zip")
        if base is not None:
            with zipfile.ZipFile(base) as b:
                for n in b.namelist():
                    z.writestr("baseline/" + n, b.read(n))
    return path


def sweep_for_ai(sweep_id, sweeps_dir, results_dir):
    return write_sweep(for_ai_folder() / f"iRacing benchmark sweep {sweep_id}.zip", Path(sweeps_dir) / sweep_id,
                       results_dir)


def write(path, result, work, user_ini, ini_path, applied_ini):
    path = Path(path)
    with zipfile.ZipFile(path, "w", zipfile.ZIP_DEFLATED) as z:
        z.writestr("ANALYSIS_GUIDE.md", GUIDE)
        z.writestr("result.json", json.dumps(result, indent=1))
        z.writestr("system_deep.json", json.dumps(sysinfo.deep(), indent=1))
        for f in sorted(Path(work).glob("pass*")):
            z.write(f, f.name)
        z.write(user_ini, "ini_user_original.ini")
        if applied_ini and Path(applied_ini).exists():
            z.write(applied_ini, "ini_benchmark.ini")
    return path
