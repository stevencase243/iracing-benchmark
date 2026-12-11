# iRacing Benchmark

A fair, repeatable fps test for iRacing, made for our league. It plays the same iRacing replay on every PC (Daytona at night, 60 cars, rain or dry), with the same settings and screen size, and measures fps. That lets you:

- **Compare your PC with everyone else's** on the [league leaderboard](https://script.google.com/macros/s/AKfycbxX83Roub5AEzdaUwTOd0lYsK1m1giKzUCViKhPf4UFwCi1FR4w_EOtkbaSRqiD81_Eaw/exec).
- **Find the iRacing settings that reach your fps goal** on your own PC, from measurements instead of forum guesses.
- **See what is holding your PC back** (CPU or GPU, throttling, video memory, stutter, background apps), and hand the full logs to an AI to dig in.

Your own iRacing settings are always put back afterwards, checked byte for byte.

![Home](docs/screenshots/home.png)

## Download

From the [latest release](../../releases/latest):

- **First time:** `iRacingBenchmark.zip`, the app plus both benchmark replays (about 270 MB).
- **Updating:** from 0.6.3 on, the app updates itself: when a new version is out, an **Update to x.y.z** button appears in the top bar. It shows what's new, downloads the update, restarts the app on the new version, and leaves your results, settings and sign-in as they are. To update by hand, use `iRacingBenchmark-app-only.zip`; the app already copied the replays into `Documents\iRacing\replay` the first time.

Unzip it anywhere, keeping the `_internal` folder next to `iRacingBenchmark.exe`, and start `iRacingBenchmark.exe`. Click **Yes** when Windows asks for administrator rights; they are needed to measure frame times.

## How to use it

**Before you start:** in the iRacing app, set the display mode (top right) to **Monitor** for every screen test, or **OpenXR** for VR. In any other mode iRacing ignores the screen settings the test sets.

1. **Sign in with Discord** on Home. You need it to submit to the leaderboard, and it ties your runs from every PC to you.
2. **Pick a screen test.** The tiles show the shape of each one.
   - **Standard tests** (1080p, 1440p, Ultrawide 1440p, Super ultrawide 1440p, Triples 1080p, Triples 1440p) use the same window size, number of screens and view angle on every PC. This is the fair way to compare PCs, and each has its own leaderboard. The headline tests are **Triples 1440p**, **Ultrawide 1440p** and **Super ultrawide 1440p**. Pick one that fits on your screens.
   - **My own screens** uses your setup and view angle as they are. It is listed separately on the leaderboard.
   - **VR headset** runs in your headset at your own VR resolution.
3. **Pick a preset:** Low, Medium (the tuned race setup), High, Highest, or **My settings**, which starts from your own iRacing graphics settings as they are now. You can change any single setting on top; changed settings are highlighted and the run is listed as Custom.
4. **Click Run benchmark.** The app opens iRacing if needed and presses **Launch** on the replay for you. Then hands off: a 30 s warm-up and 3 measured passes of 45 s, about 5 minutes with loading. A small overlay on top of iRacing shows progress and live fps, CPU, GPU, memory and temperatures. **Stop test** (or Ctrl+Shift+Q) stops it at any time and puts your settings back.
5. **Read your result.** The Results page shows your score next to the league's, fps over the pass with CPU and GPU load, and switchers to flip between your runs on each preset and screen.

**The score**, like 3DMark's: 100 × the frame rate you get by averaging the frame times of your average fps (¾) and your 1% low (¼), so a smooth run beats a spiky one with the same average. 45 fps average with a 40 fps 1% low scores 4,364. The **CPU score** (100,000 ÷ CPU ms per frame) and **GPU score** (100,000 ÷ GPU ms per frame) show which part holds your PC back: the lower one is coloured. Scores compare only within one test (same scene, screen test and preset), and the leaderboard ranks each board by score.
6. **Submit to leaderboard** if you want to share it. **History** lists every run you've done.

![Results](docs/screenshots/results.png)

## Find settings for your fps goal

This is the main reason the app exists, and it all lives on the **Tune** page: your goal at the top, a quick recommendation, and a full measurement of your PC under it.

![Tune](docs/screenshots/tune.png)

**Quick: Recommend settings.** Type your fps goal, choose whether it's for the average or the 1% lows, and click **Recommend settings**. You get a list of changes from your own settings with the fps each should give. Untick any you want to keep, then **Test these settings** runs the benchmark with them, and the list is corrected from what was measured (up to 3 rounds). Until your PC has been measured, the costs are estimates from a reference PC scaled to yours; **rough** marks the few that haven't been measured anywhere yet. When you're happy, **Change my iRacing settings** shows every change (before and after), backs your file up and applies it. **Undo** takes back only the settings it changed.

**Thorough: Measure my PC.** Measures what each graphics setting costs on *your* PC, in the screen test you pick (a standard one, your own screens, or VR). It runs the replay over and over, changing one setting at a time, and launches each run for you, so you can leave it running. It shows when it will be done before you start.

- **Full sweep** (about 3 hours) measures every setting.
- **Common settings** (about 1.5 hours) measures the 16 that cost the most: cars drawn, mirrors, shadows, detail levels, shaders, SSAO, reflections, anti-aliasing, particles and foliage. **Remaining settings** measures the rest later; the results are combined as long as your settings haven't changed in between.
- It measures your own settings twice first to see the noise, repeats them every 10 tests to catch drift, and runs with dynamic detail, the frame-rate limit and V-Sync off so nothing hides a setting's cost. **Stop** puts your settings back; **Resume** carries on.
- For VR: headset at 120 Hz, Synchronous Spacewarp off, headset sleep off. In VR, cost is measured as CPU and GPU milliseconds per frame, because the headset caps fps.
- The results show each setting's fps cost on your PC, most expensive first (CPU and GPU milliseconds under **Show details**), and **Recommend settings** uses them from then on. Apply writes only the graphics settings of that screen test's file, with Undo.

Results are in `%LOCALAPPDATA%\irbench\sweeps\<sweep>\profile.json`.

## Use your own AI to analyze a run

Every run saves an **analysis bundle**: a zip with every raw log the test recorded and a guide that tells an AI how to read them. You can give it to Claude, ChatGPT, Gemini or any assistant that accepts file uploads, and it can tell you what's limiting your fps and what to try.

1. On Results, click **Analysis files**. The results folder (`%LOCALAPPDATA%\irbench\results`) opens with that run's zip selected.
2. Start a new chat with your AI and attach the zip.
3. Paste this prompt:

   > Attached is an iRacing benchmark analysis bundle. Read ANALYSIS_GUIDE.md first. Then tell me: is my PC CPU or GPU bound in this test; what is limiting fps, with the numbers that show it; any problems (throttling, video memory, stutter and where on track, driver latency, background apps, Windows settings); and a ranked list of changes to try, each with the fps you'd expect and how to undo it.

4. Ask follow-up questions, for example "why are my 1% lows so far below my average?" or "which background app costs the most?". Test anything it suggests with another benchmark run, so you know it helped.

What's in the zip:

| File | What it is |
|---|---|
| `ANALYSIS_GUIDE.md` | How the test works, what every file and column means, and what to look for, with lessons from tuning a reference PC |
| `result.json` | Score, each pass, settings, hardware, display, Windows settings, top background apps |
| `system_deep.json` | Services, startup apps, Game DVR, Defender, USB devices, audio, network, monitors, disks, page file |
| `passN.csv` | Every frame's timing, with CPU and GPU time (PresentMon) |
| `passN_sim.csv` | iRacing's own telemetry: track position, fps, main-thread load |
| `passN_perf.csv`, `passN_gpu.csv` | Per-core CPU load and clocks, driver overhead; GPU clock, power, load, temperature, video memory |
| `passN_processes.csv` | Every process's CPU and memory during the pass |
| `ini_benchmark.ini`, `ini_user_original.ini` | The settings used for the run, and your own |

If your AI can't open zip files, unzip it and attach `ANALYSIS_GUIDE.md`, `result.json` and `pass1.csv` to `pass3.csv` instead. The zip stays on your PC: it holds your PC's details, so only share it with an assistant you trust. Only the summary goes to the leaderboard, and only when you submit.

## Your settings are safe

- Before every run your `rendererDX11Monitor.ini` and `app.ini` (which holds your view angle) are copied to `%LOCALAPPDATA%\irbench\backups`. They're put back afterwards, including when you press Stop, and checked byte for byte against the backup.
- If the app ever closes mid-run, they're put back the next time it starts. The first run also keeps `ORIGINAL_` copies there that are never overwritten.
- The app finds your iRacing folder wherever Windows keeps Documents, including OneDrive. If it can't, it asks once and remembers.

## What it sends when you submit

- Average fps, 1% and 0.1% lows, CPU and GPU time per frame for each pass. The numbers are the middle of the 3 passes, and the score is worked out from them.
- CPU and GPU clocks, load, temperature and video memory during the run.
- Your PC's parts: CPU, GPU and driver, RAM, motherboard and BIOS, Windows version and settings that affect fps, screens, iRacing version.
- The names of apps using CPU during the run (for example SimHub or Discord) and their share.
- Every graphics option used, your Discord name and picture, and your PC's name.

It never sends your Windows user name, file paths or serial numbers.

## For developers

**Command line:** `python -m irbench --preset low|medium|high|highest|mine [--scene ID] [--screen 1080p|1440p|1440p-21x9|1440p-32x9|triples-1080p|triples-1440p|mine|vr] [--set Key=Value ...] [--passes 3] [--seconds 45] [--warmup 30] [--no-autolaunch]`

**Sweeps:** `python -m irbench --sweep calibration|remaining|full [--screen ...] [--goal 90] [--scene ID] [--no-autolaunch]`, or `python -m irbench --resume SWEEP_ID`.

**Working on the code:** Python 3.12+ on Windows. `pip install -r requirements-dev.txt`, then `python -m irbench` opens the window from source, and `python -m pytest` runs the tests (no iRacing needed). The replays aren't in the repository (200 to 300 MB each, over GitHub's file limit); put the `.rpy` files in `replays/` from a release before building.

**Updating the estimate figures:** the costs the app uses to estimate fps live in `data/estimates.json`. Edit it (one line per setting) and push it to `main`: every copy of the app downloads it at its next start, no release needed. A malformed file, or one with a newer `format` than an app understands, is ignored and that app keeps its last good figures. Run `python -m pytest tests/test_estimate_data.py` before pushing.

**Long runs from the command line:** `python -m irbench.jobs start <the usual irbench arguments>` runs a benchmark or sweep as its own process, so it finishes, puts your settings back and saves its results even if the window or remote session that started it goes away. `python -m irbench.jobs list` and `show <id>` say how it went. `scripts/keep_simrig_online.ps1` (run as administrator, `-Undo` to reverse) stops Windows turning off the network adapter or sleeping during unattended runs.

**Building:** `bash build.sh` (PyInstaller, one folder with the exe and `_internal`). Each release has two zips: `iRacingBenchmark.zip` with the replays and `iRacingBenchmark-app-only.zip` without.

**Adding a scene (leaderboard owner):** launch the replay in iRacing, pick the camera car and pause at the start, then run `python -m irbench.addscene --map <track map picture>`. It gives you the row to paste into the **Scenes** tab of the leaderboard Sheet.

**Leaderboard:** `leaderboard/` is the Google Apps Script web app; see `leaderboard/SETUP.md`.

**Third-party parts:** PresentMon (MIT, Intel/GameTechDev), PawnIO.Modules (LGPL, see `irbench/assets/PawnIO.Modules-COPYING.txt`), the Daytona track map from Wikimedia Commons (public domain).
