# iRacing Benchmark

Plays a standard iRacing replay (a "scene", like the tests in 3DMark) on your PC and measures fps, so results can be compared between PCs on a public leaderboard. Two Daytona night scenes (rain and dry, 60 cars) come with it; new scenes appear in the app as they're added.

## Using it
1. Unzip the package anywhere, keeping the `_internal` folder next to `iRacingBenchmark.exe`. The two Daytona replays are inside, and the app copies them into `Documents\iRacing\replay` the first time you use them. Replays for newer scenes are downloaded when you first run them.
2. Start `iRacingBenchmark.exe` and click Yes when Windows asks for administrator rights (needed to measure frame times). Pick a scene, a preset (Low, Medium, High or Highest; Medium is the tuned race setup) and a screen mode. The **standard** screen tests (1080p 16:9, 1440p 16:9, 1440p 21:9, 1440p 32:9, triples 1080p and triples 1440p) use the same window size, number of screens and view angle on every PC, which is the fair way to compare PCs; each has its own leaderboard. Pick the one that matches your setup (it has to fit on your screens). **My own screens** uses your own setup and view angle and is listed separately. Either way your own display settings are put back afterwards. You can also change any graphics option: changed options are highlighted, and the run is listed as Custom.
3. Click **Run benchmark**. A small overlay stays on top of iRacing with what to do next, the test's progress and live fps, CPU, GPU, memory and temperatures (CPU temperature needs PawnIO, the free signed driver that FanControl and LibreHardwareMonitor install from https://pawnio.eu, or HWiNFO with Shared Memory Support on). The app opens iRacing for you if it isn't running; go to **Replays** and click **Launch** on the scene's replay (the overlay tells you which). Each scene has its own leaderboard. The program takes over from there: a 30 s warm-up, then 3 measured passes of 45 s. That's about 5 minutes including loading.
4. When it's done, click **Submit to leaderboard** if you want to share the result.

Your own iRacing settings are copied to `%LOCALAPPDATA%\irbench\backups` before each run and put back afterwards, including when you press Stop. If the program ever closes mid-run, they're restored the next time it starts.

## What it measures and sends
- Average fps, 1% and 0.1% lows, and CPU and GPU time per frame (via PresentMon), for each pass. The score is the middle of the 3 passes.
- During the run: CPU clocks and load, iRacing's main-thread load, GPU clock, power, load, temperature and video memory.
- PC: CPU, GPU and driver, RAM, motherboard and BIOS, Windows version, power plan, Game Mode, hardware GPU scheduling, Memory Integrity, resolution and number of screens, iRacing version.
- The names of apps using CPU during the run (for example SimHub or Discord) and their share of the CPU.
- Every graphics option used, and the nickname you type.

It never sends your Windows user name, PC name, file paths or serial numbers. Results are also saved on your PC in `%LOCALAPPDATA%\irbench\results`.

## Command line (for testing)
`python -m irbench --preset race|low|high [--scene ID] [--screen 1080p|1440p|1440p-21x9|1440p-32x9|triples-1080p|triples-1440p|mine] [--set Key=Value ...] [--passes 3] [--seconds 45] [--warmup 30] [--nick NAME]`

## Building
`bash build.sh` (PyInstaller, one-file, asks for administrator rights; see the script for the exact options).

## Adding a scene (leaderboard owner)
Launch the replay in iRacing, pick the camera car and pause at the start point, then run
`python -m irbench.addscene --map <track map picture>`. It reads everything it can from the replay, copies the replay under its benchmark name, draws the scene's icon, and gives you the row to paste into the **Scenes** tab of the leaderboard Sheet after you've uploaded the replay and icon to the shared Drive folder. Set `active` to `no` in that tab to hide a scene.

## Analysis bundle (for finding PC problems)
Every run also saves a zip next to its result in `%LOCALAPPDATA%\irbench\results` (button: **Results and analysis files**). It holds every raw log (each frame's timing, iRacing's own telemetry, per-core CPU, GPU clocks/power/temperature, every process's CPU and memory), a fuller PC description (services, startup apps, USB devices, monitors, disks and more), both settings files, and `ANALYSIS_GUIDE.md`. That guide explains every file and what to look for, and ends with a prompt to paste. Give the zip to an AI assistant and it can work out what's limiting your fps. The zip stays on your PC; only `result.json`'s summary goes to the leaderboard.

## Working on the code
- Python 3.12+ on Windows: `pip install customtkinter pillow pyinstaller`, then `python -m irbench` opens the window from source.
- The benchmark replays aren't in this repository (they're 200-300 MB each). Put the `.rpy` files in `replays/` from the shared Drive folder or a release package before running `build.sh`.
- `leaderboard/` is the Google Apps Script web app (Code.gs, Index.html). See `leaderboard/SETUP.md`. Deploying needs access to the leaderboard's Apps Script project.
- Third-party parts: PresentMon (MIT, Intel/GameTechDev), PawnIO.Modules (LGPL, see `irbench/assets/PawnIO.Modules-COPYING.txt`), the Daytona track map from Wikimedia Commons (public domain).
