# iRacing Benchmark

Plays a standard iRacing replay (a "scene", like the tests in 3DMark) on your PC and measures fps, so results can be compared between PCs on a public leaderboard. Two Daytona night scenes (rain and dry, 60 cars) come with it; new scenes appear in the app as they're added.

**Download:** from the [latest release](../../releases/latest), get `iRacingBenchmark.zip` the first time: it holds the app and both replays (about 270 MB). To update, get the small `iRacingBenchmark-app-only.zip` instead: the app copied the replays into `Documents\iRacing\replay` the first time, so it doesn't need them again. The replays aren't in the code itself because they are 225 MB and 317 MB, over GitHub's 100 MB limit for files in a repository, so they ship in the release instead.

**Leaderboard:** [iRacing Benchmark leaderboard](https://script.google.com/macros/s/AKfycbxX83Roub5AEzdaUwTOd0lYsK1m1giKzUCViKhPf4UFwCi1FR4w_EOtkbaSRqiD81_Eaw/exec). The headline tests are Triples 1440p and Ultrawide 1440p.

## Using it

The window has four tabs. **Home** shows the scene, your PC name and Discord sign-in, and the Run panel: pick the screen test, then a preset (each shows your latest run on that scene and screen). **Results** shows your score against the league, your presets' fps over a measured pass with CPU and GPU load, and a summary table. **Leaderboard** opens the leaderboard. **Settings** has every graphics setting, the fps-goal recommendations and the log. Signing in with Discord ties your runs from every PC to you; each result also carries the PC's name.
**Before you start:** in the iRacing app, check the display mode in the top-right corner. Pick **Monitor** for every screen test, or **OpenXR** for the VR test. In any other mode iRacing reads its VR settings file and ignores the screen settings the test sets, so a triples test shows on one screen.

1. Unzip `iRacingBenchmark.zip` anywhere, keeping the `_internal` folder next to `iRacingBenchmark.exe`. The two Daytona replays are inside, and the app copies them into `Documents\iRacing\replay` the first time you use them. Replays for newer scenes are downloaded when you first run them.
2. Start `iRacingBenchmark.exe` and click Yes when Windows asks for administrator rights (needed to measure frame times). It opens on your last result and its settings, with the screen test that matches your own setup already picked. Pick a scene, a preset and a screen test. The presets are Low, Medium, High and Highest (Medium is the tuned race setup), plus **My settings**, which starts from your own iRacing graphics settings as they are now (your file is only read, never changed), so you can benchmark your own setup and change single settings from there to see what helps. The **standard** screen tests (1080p, 1440p, Ultrawide 1440p (21:9), Super ultrawide 1440p (32:9), Triples 1080p and Triples 1440p) use the same window size, number of screens and view angle on every PC, which is the fair way to compare PCs; each has its own leaderboard. Pick the one that matches your setup (it has to fit on your screens). **My own screens** uses your own setup and view angle and is listed separately. **VR headset** runs in your headset with your own VR resolution: launch the replay in VR (OpenXR) when asked. It uses iRacing's VR settings file, which only exists once iRacing has run in VR, and is listed under VR. In VR the fps comes from iRacing's own counter when the frame-time tool can only see the desktop mirror window. Either way your own display settings are put back afterwards. The main page shows the settings that change fps the most; **Advanced** has all the others. You can change any of them: changed options are highlighted, and the run is listed as Custom. After a run, each changed setting shows its estimated fps gain or loss.
3. Click **Run benchmark**. A small overlay stays on top of iRacing with what to do next, the test's progress and live fps, CPU, GPU, memory and temperatures (CPU temperature needs PawnIO, the free signed driver that FanControl and LibreHardwareMonitor install from https://pawnio.eu, or HWiNFO with Shared Memory Support on). The app opens iRacing for you if it isn't running and presses **Launch** on the scene's replay in the iRacing app for you (if it can't find the button, the overlay tells you which replay to launch). Each scene has its own leaderboard. The program takes over from there: a 30 s warm-up, then 3 measured passes of 45 s. That's about 5 minutes including loading.
4. When it's done, click **Submit to leaderboard** if you want to share the result. **History** lists all your runs.
5. Optional: type an fps goal and click **Recommend settings** for the changes that should reach it. **Change my iRacing settings** applies them to your own iRacing after showing every change (before → after). It only touches graphics detail (never your screens, resolution, view angle, wheel or mirrors), backs the file up first, and **Undo** takes back only the settings it changed (any you've changed again since stay yours). If you change a setting in iRacing after the recommendation, nothing is written: it asks you to find settings again. *My settings* follows your iRacing file while the app is open (edits you made in the app are kept), and never reads it while a test is using it. Every save is all-or-nothing, and only one thing writes your settings at a time.

Your own iRacing settings (`rendererDX11Monitor.ini`, and `app.ini`, which holds your view angle) are copied to `%LOCALAPPDATA%\irbench\backups` before each run and put back afterwards, including when you press Stop, and the app checks they match the backup byte for byte. If the program ever closes mid-run, they're restored the next time it starts. The first time it runs it also keeps `ORIGINAL_` copies there that are never overwritten.

The app finds your iRacing folder wherever Windows keeps Documents, including when OneDrive has moved it (for example `C:\Users\you\OneDrive\Documents\iRacing`). If it still can't find it, it asks you to pick the folder once and remembers it.

## What it measures and sends
- Average fps, 1% and 0.1% lows, and CPU and GPU time per frame (via PresentMon), for each pass. The score is the middle of the 3 passes.
- During the run: CPU clocks and load, iRacing's main-thread load, GPU clock, power, load, temperature and video memory.
- PC: CPU, GPU and driver, RAM, motherboard and BIOS, Windows version, power plan, Game Mode, hardware GPU scheduling, Memory Integrity, resolution and number of screens, iRacing version.
- The names of apps using CPU during the run (for example SimHub or Discord) and their share of the CPU.
- Every graphics option used, and the nickname you type.

It never sends your Windows user name, PC name, file paths or serial numbers. Results are also saved on your PC in `%LOCALAPPDATA%\irbench\results`.

## VR settings sweep
The **Sweep** page finds out what each graphics setting costs on your own PC in VR, so you can pick settings for an fps goal from measurements instead of guesses. It runs the benchmark replay over and over, changing one setting (or a small group) each time, and presses **Launch** on the replay in the iRacing app for you, so you can leave it running.

- Pick which settings in the dropdown. **Common settings** (`calibration`, about 1.5 hours) measures the 16 settings that cost the most: cars drawn, mirrors, shadows, detail levels, shaders, SSAO, reflections, anti-aliasing, particles and foliage. **Remaining settings** (`remaining`, about 1–2 hours) measures every other setting, clearing the ones that cost nothing in groups; run it after a common sweep and its results are combined with that sweep's, as long as your settings haven't changed in between. **Full sweep** (`full`, about 3 hours) does both in one go. The Sweep page lists which settings each one tests, with their options. If iRacing's frame rate collapses during a test (below 25 fps, and below half its usual rate, for a second or more, as when the headset goes to sleep), that test isn't counted and the sweep asks before running it again. While a sweep runs, the always-on-top overlay (the Home page's overlay switch) shows which test of how many, time left, the test now and the next one, with live PC stats.
- It starts with two runs of your own settings to measure the noise, repeats your settings every 10 tests to catch drift, and measures a middle level only where the cost jumps. **Stop** puts your settings back; **Resume** carries on from the test that was running.
- The headset caps fps at its refresh rate, so cost is measured as CPU and GPU work per frame (milliseconds). Your goal counts as reached when the slower of the two × 1.08 fits in 1000 / goal ms.
- Every test runs with dynamic detail (LOD fps target), the frame-rate limit and V-Sync off, so nothing hides a setting's cost. Recommendations never change those three, and no VR-only setting (resolution scale, foveation) is ever changed.
- Before you start: headset at 120 Hz, Synchronous Spacewarp off, headset sleep off, iRacing's display mode set to VR (OpenXR), and the iRacing app open and signed in.
- Results: `%LOCALAPPDATA%\irbench\sweeps\<sweep>\profile.json` (costs per setting and level, your baseline, what else was running) and `state.json` (progress, for Resume). Each test's result and analysis bundle are saved in `results` as usual. **Find settings for my goal** uses the profile, and Apply writes only `rendererDX11OpenXR.ini`'s graphics settings (with Undo).

## Command line (for testing)
`python -m irbench --preset low|medium|high|highest [--scene ID] [--screen 1080p|1440p|1440p-21x9|1440p-32x9|triples-1080p|triples-1440p|mine|vr] [--set Key=Value ...] [--passes 3] [--seconds 45] [--warmup 30] [--nick NAME] [--no-autolaunch]`

Sweep: `python -m irbench --sweep calibration|remaining|full [--goal 90] [--scene ID] [--no-autolaunch]`, or `python -m irbench --resume SWEEP_ID`. Every run, sweep or not, presses Launch on the replay in the iRacing app for you; `--no-autolaunch` leaves it to you.

## Building
`bash build.sh` (PyInstaller, one folder: the exe plus `_internal`, asks for administrator rights; see the script for the exact options). It puts the app, README and replays in `package/iRacingBenchmark/` and zips it. Publish the zip as a GitHub release: `gh release create vX.Y.Z package/iRacingBenchmark.zip`.

## Adding a scene (leaderboard owner)
Launch the replay in iRacing, pick the camera car and pause at the start point, then run
`python -m irbench.addscene --map <track map picture>`. It reads everything it can from the replay, copies the replay under its benchmark name, draws the scene's icon, and gives you the row to paste into the **Scenes** tab of the leaderboard Sheet after you've uploaded the replay and icon to the shared Drive folder. Set `active` to `no` in that tab to hide a scene.

## Analysis bundle (for finding PC problems)
Every run also saves a zip next to its result in `%LOCALAPPDATA%\irbench\results` (button: **Results and analysis files**). It holds every raw log (each frame's timing, iRacing's own telemetry, per-core CPU, GPU clocks/power/temperature, every process's CPU and memory), a fuller PC description (services, startup apps, USB devices, monitors, disks and more), both settings files, and `ANALYSIS_GUIDE.md`. That guide explains every file and what to look for, and ends with a prompt to paste. Give the zip to an AI assistant and it can work out what's limiting your fps. The zip stays on your PC; only `result.json`'s summary goes to the leaderboard.

## Working on the code
- Python 3.12+ on Windows: `pip install -r requirements-dev.txt` (customtkinter, pillow, pyinstaller, comtypes, pytest), then `python -m irbench` opens the window from source.
- Tests: `python -m pytest` from the repository folder (no iRacing needed).
- The benchmark replays aren't in this repository (they're 200-300 MB each). Put the `.rpy` files in `replays/` from the shared Drive folder or a release package before running `build.sh`.
- `leaderboard/` is the Google Apps Script web app (Code.gs, Index.html). See `leaderboard/SETUP.md`. Deploying needs access to the leaderboard's Apps Script project.
- Third-party parts: PresentMon (MIT, Intel/GameTechDev), PawnIO.Modules (LGPL, see `irbench/assets/PawnIO.Modules-COPYING.txt`), the Daytona track map from Wikimedia Commons (public domain).
