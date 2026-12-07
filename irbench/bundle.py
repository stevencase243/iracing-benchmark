"""Analysis bundle: one zip per run with every raw log, the full PC description and a guide, so an AI
(or a person) can find what's holding the PC back. It stays on the user's PC; nothing here is uploaded."""
import json
import zipfile
from pathlib import Path

from . import sysinfo

GUIDE = r"""# iRacing Benchmark: analysis bundle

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
8. **Windows checks that helped little on the reference PC:** Memory Integrity, Game Mode, core pinning
   and priority changed fps by under 1. Still worth checking: power plan, background recording (Game
   DVR), Defender scanning iRacing's folders, startup apps.

## Prompt to use
> Attached is an iRacing benchmark analysis bundle. Read ANALYSIS_GUIDE.md first. Then tell me: is my PC
> CPU or GPU bound in this test; what is limiting fps, with the numbers that show it; any problems
> (throttling, video memory, stutter and where on track, driver latency, background apps, Windows
> settings); and a ranked list of changes to try, each with the fps you'd expect and how to undo it.
"""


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
