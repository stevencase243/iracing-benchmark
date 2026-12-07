# VR settings sweep — design

Date: 2026-12-07 · Branch: `feature/vr-settings-sweep` · Architecture page: https://claude.ai/artifact/LLJPSNAqU9ZrZbokqWj3Zw

## 1. Intent

Find the best iRacing **VR** graphics settings for one specific PC and headset by measuring, on that PC,
what every graphics setting costs, including in the hardest scenario (a 60-car Daytona night pack). The user
should not have to set anything up or click anything during the runs. The result answers "what do I need to
turn down (or can turn up) to hold my target frame rate?".

The work extends the existing iRacing Benchmark app (`irbench`, Steven Case) so it can be offered upstream as a
pull request. It reuses the app's run engine, settings backup/restore, replay scenes, PresentMon capture,
VR test mode, estimator and "Recommend settings" test-and-refine loop.

Reference hardware for this design (the user's PC): Ryzen 7 7800X3D, RTX 5080, Windows 11, VR through
Virtual Desktop / OpenXR.

## 2. Goals, non-goals, anti-goals

**Goals**
- Scenarios that run unattended from start to finish: Baseline, Calibration, Full sweep (opt-in), Target finder.
- Each setting's cost measured on this PC in VR, as CPU and GPU milliseconds per frame and as fps.
- Per-app resource usage (CPU %, GPU %, VRAM, RAM) sampled every second during each run, summarised at the end
  of a scenario, so the user can see what else is competing for resources.
- Fast: Calibration about 40 min, Full sweep about 2 h (1.5–3 h depending on what it finds).
- Stop at any time and resume later without losing finished measurements.
- The user's own iRacing settings always come back exactly as they were, including after Stop or a crash.

**Non-goals**
- Changing VR-only settings (`[OpenXR]` section: resolution scale, foveated rendering). Left as the user has them.
- An overlay inside the headset. Progress shows on the desktop monitor; results at the end.
- Testing every combination of settings.
- Monitor/triples sweeps. The design does not prevent them later, but only VR mode is built and tested.
- Leaderboard submission of sweep results.

**Anti-goals** (would make this a failure even if it works)
- Anything that touches iRacing's anti-cheat, the sim process, or the user's login credentials. The sim is only
  ever started by the iRacing app itself.
- Leaving the user's iRacing settings changed.
- A sweep that silently produces wrong numbers (for example every run reading the headset's 90 fps cap).

## 3. Constraints and findings (from the investigation on 2026-12-07)

1. **iRacing reads graphics settings only when the sim starts**, and overwrites its ini files when it exits.
   There is no supported way to change graphics settings in a running sim (the iRacing SDK broadcast messages
   cover cameras, replay, pit and chat only). So **every variant needs a sim restart**.
2. **Launching a replay directly is not viable.** The iRacing app starts the sim as
   `start_protected_game.exe "-ui_port=N" "-display_mode=…"` (Easy Anti-Cheat launcher) and answers the sim's
   JSON-RPC `getTask` with `{"task":"legacyPlayReplay","parameters":"file=<name>&keysrv=…&credentials=…&customerid=…&sess_cred_srv=…&sess_cred=…"}`.
   Replays need the live session credentials, which only the logged-in app has. Not used.
3. **The iRacing app blocks Chromium remote debugging**: started with `--remote-debugging-port` it exits with code 1.
   Not used, and not to be worked around.
4. **Windows UI Automation works on the iRacing app.** Its Chromium accessibility tree exposes the navigation
   (`Hyperlink "Replays"`), each replay row (`DataItem` named with the `.rpy` filename) and a `Hyperlink`
   "Launch" in that row. Invoking it (InvokePattern) launched the Daytona Night Dry replay hands-free; the replay
   was live in telemetry ~80 s later. Notes for the builder:
   - The Launch link's name is "Launch" plus a hidden icon character (length 7): match on letters only.
   - `FindAll` with a Name `PropertyCondition` did not match; iterate descendants and compare in code.
   - The first accessibility query after the app starts may return only window chrome; query again.
   - There is also a `Button "Display"` (display mode picker) next to the cart.
   Proof-of-concept script (throwaway): `spike/press_launch.ps1` in the session scratch folder.
5. **The VR runtime caps the frame rate** at the headset refresh rate, so fps alone cannot show the cost of a
   setting on a PC that has headroom. iRacing's telemetry exposes `CpuUsageFG`, `CpuUsageBG`, `GpuUsage`
   (share of the frame budget used) and `FrameRate`; the engine already logs these 10× a second. PresentMon in VR
   may only see the desktop mirror window (the engine already handles this by falling back to `FrameRate`).
6. A run's fixed cost is the launch (~80 s). Each variant is therefore ~2 min at best.

## 4. Approaches considered (for launching each variant)

| Approach | Trade-off | Decision |
|---|---|---|
| A. Answer the sim's `getTask` ourselves (act as the iRacing app) | Needs the user's live session credentials scraped from logs; fragile and handles secrets | Rejected |
| B. Drive the iRacing app through Chromium remote debugging | Blocked by iRacing (app exits) | Rejected |
| **C. Press Launch through Windows UI Automation** | Login stays in the iRacing app, no anti-cheat contact, independent of window position/size; depends on the app's accessible names ("Replays", row filename, "Launch") | **Chosen** (user approved after the spike) |
| D. Click Launch by screen coordinates (Steven's private helper) | Breaks with layout, window size, DPI | Fallback only via the human prompt, not built |
| E. Ask the user to click Launch each time | Always works, not hands-free | Built as the fallback when C fails |

For measuring, the user chose **one setting (or one screening group) at a time on top of their own baseline**
over testing combinations, plus all five speed-ups in §7.

## 5. What the user sees

A new **Sweep** page in the app (or a section on the Settings page, builder's call), with:

- Scenario: **Calibration** (default) and a **Full sweep** checkbox (runs everything, overnight-friendly).
- fps goal (defaults to the headset refresh rate if known, else 90) and "aim for average / 1% low" as in the
  existing recommender.
- Start / Stop / Resume. Resume appears when an unfinished sweep exists.
- Checklist before start: iRacing app open and signed in; display mode set to VR (OpenXR); headset on and its
  sleep/proximity timeout off; the replay present (the app already copies scenes into `Documents\iRacing\replay`).
- Progress: current variant ("Shadows: night shadows On"), n of N, time left estimate, live fps/CPU/GPU from the
  existing overlay, and a log.
- Results (also reachable later from History):
  - Cost table: each setting × level → Δ CPU ms, Δ GPU ms, Δ fps, Δ VRAM, with "measured" / "screened: no cost".
  - fps-by-level chart per setting.
  - Per-app summary: top apps by CPU %, GPU %, VRAM and RAM averaged over the scenario, with peak values.
  - Baseline drift: the baseline's repeats over time (heat soak, background load).
  - **Target finder** button: opens the existing "Recommended settings" window, driven by the measured costs.

Progress text uses the app's existing friendly setting names from `options.py`.

## 6. Architecture

```
GUI Sweep page ──start──▶ sweep.Sweep (planner + queue, saved after every variant)
                               │ next variant (baseline + change or group)
                               ▼
                         engine.Run(settings, test_mode="vr", passes=1, seconds=40, warmup=15,
                                    launcher=launcher.press_launch, sampler=procmon)
                           1 back up + write rendererDX11OpenXR.ini       (existing)
                           2 launcher: UIA → Replays → row → Launch       (new; fallback: ask user)
                           3 wait for telemetry: replay + right scene     (existing)
                           4 warm-up, measured pass; PresentMon + iRacing counters (existing)
                             + procmon 1 s per-app sampler                (new)
                           5 close sim, restore + byte check              (existing)
                               │ result
                               ▼
                         sweep.Sweep decides next (split group / middle level / move on)
                               │ plan done
                               ▼
                         profile JSON (measured costs) ──▶ estimate.Estimator (measured mode)
                                                       ──▶ existing Recommend / test-and-refine loop
```

### 6.1 New: `irbench/launcher.py`
- `press_launch(replay_filename, timeout=60) -> bool`: find the top-level window of `iRacingUI.exe` named
  "iRacing"; if none, start the app via the existing `engine.open_ui()` and wait for it. Invoke the "Replays"
  link if the replay row isn't visible; find the row whose name equals the replay filename; take the first
  following `Hyperlink` whose letters-only name is "Launch"; InvokePattern. Retry the tree read a few times
  (lazy accessibility). Returns False if anything isn't found.
- `display_mode()`: best effort read of the app's display mode (the "Display" button or the sim's
  `sim_in_vr()` after launch). The engine already raises if the sim didn't start in the expected mode; the
  sweep treats that as a stop-and-tell-the-user error.
- Implementation: UI Automation from Python. Preferred: `comtypes` with `UIAutomationCore` (add to
  requirements, PyInstaller-friendly). Acceptable alternative: run a bundled PowerShell script (as the spike
  did) to avoid a new dependency. Builder's call; must work in the packaged exe.
- Never touches the sim, its process, or credentials.

### 6.2 Changed: `irbench/engine.py`
- `Run(..., launcher=None, sampler=None)`. In `wait_for_replay`, after the "Open iRacing…" message, if a
  launcher is given call it once; on False, fall back to the existing human prompt (the overlay already shows
  "click Launch on …"). If the sim hasn't started within 45 s of a successful invoke, try once more, then prompt.
- Short-pass support already exists through `passes/seconds/warmup`; sweeps use 1 × 40 s, 15 s warm-up.
- Add a frame-work measure for VR that is valid under the refresh cap (see §7.3): per pass, store
  `cpu_ms` and `gpu_ms` derived from iRacing counters when PresentMon can't see the headset frames.
- `sampler`: start/stop the per-app sampler alongside `sysmon` in `measured_pass`.
- Settings backup/restore, the marker file and crash recovery are unchanged and must be reused, not copied.

### 6.3 New: `irbench/procmon.py`
- Samples once a second during measured passes: per process name (summed over instances) CPU % of the whole
  machine, working set MB, GPU % (Windows `\GPU Engine(*engtype_3D)\Utilization Percentage`, summed per PID,
  mapped to process names), dedicated VRAM MB (`\GPU Process Memory(*)\Dedicated Usage`), plus total GPU temp
  (nvidia-smi already logged by `sysmon`) and CPU temp (existing `cputemp`).
- Writes `<stem>_apps.csv` (time, process, cpu_pct, ram_mb, gpu_pct, vram_mb).
- `summarise(paths) -> [{process, cpu_avg, cpu_peak, gpu_avg, gpu_peak, vram_avg, vram_peak, ram_avg}]`, top 10
  by each resource, iRacing listed first.
- Cost budget: under 1% CPU. One `typeperf` process for the counters (as `sysmon` does) is acceptable.

### 6.4 New: `irbench/sweep.py`
- `Sweep(scenario, baseline_settings, scene, goal, status, stop_flag)` with `run()`; persists state to
  `%LOCALAPPDATA%\irbench\sweeps\<id>\state.json` after every variant: plan, finished results (summaries +
  path to each run's JSON), current position. `Sweep.resume(id)` continues from it.
- Each variant = `engine.Run(baseline + changes, test_mode="vr", …)`. Run JSONs are saved as normal results
  (tagged `"sweep": id`, `"variant": {...}`) so History and the analysis bundle keep working.
- Planner rules in §7. Baseline re-run every 10 variants and at the end.
- A variant that fails (launch timeout, replay stopped, headset asleep, lost telemetry) is retried once; a second
  failure is recorded as failed and the sweep moves on. Three failures in a row stop the sweep with a message.
- Output: `profile.json` in the sweep folder: baseline score and, per setting and level, Δ cpu_ms, Δ gpu_ms,
  Δ fps, Δ low1, Δ VRAM, plus how it was measured (single / screened group / interpolated).

### 6.5 Changed: `irbench/estimate.py`
- `Estimator` gains a measured mode built from a `profile.json`: costs come from the profile (this PC, VR,
  absolute ms, no scaling to the reference PC); settings the profile lacks fall back to the current table.
- **VR goal as a frame-time budget** (decision, see §13): in measured VR mode the goal means
  `max(cpu_ms, gpu_ms) × 1.08 ≤ 1000 / goal`, and predicted fps is capped at the headset refresh rate.
  "Aim for 1% low" in VR means the 99th percentile of the per-sample frame work (from the 10 Hz counters)
  stays within the budget. The profile stores both the mean and the 99th percentile per variant.
- `recommend()`'s search (the TUNE list, weights and greedy steps) is reused unchanged on top of it.
  The recommendation window marks values as "measured on your PC" vs "estimate".
- **The existing recommend / verify / apply flow is made VR-aware** (decision, see §13). Today it reads and
  writes only `rendererDX11Monitor.ini` and verifies in monitor ("mine") mode. Change, minimally and upstream-
  friendly: `engine.change_own(changes, ini_path=None)` and `undo_own()` already accept or record a path; make
  the GUI pass the VR file when the recommendation came from a VR profile; `test_reco()` takes the test mode
  and pass lengths from the source (VR + sweep-length passes for a VR profile). These are small parameter
  changes in `gui.py`/`engine.py`, accepted as an exception to the "keep gui.py contained" rule.

### 6.6 Changed: `irbench/gui.py`
- Sweep page/section (§5), results view, Resume, and a link from results to the recommendation window.
- Keep `gui.py` changes contained: put the sweep views in a new module (`sweep_gui.py`) that `gui.py` mounts.

### 6.7 CLI
`python -m irbench --sweep calibration|full [--goal 90] [--resume ID]` for testing without the window.
The `--autolaunch` developer helper can switch to `launcher.press_launch`.

## 7. Speed-ups (all five approved)

### 7.1 Group screening (Full sweep)
- Settings are split into "known costly" (calibration list, §8) and "probably cheap" (everything else in
  `options.OPTIONS` that has a performance effect; image-only adjustments like brightness/gamma are skipped).
- Cheap settings are tested in groups of 4–6: all moved to their most demanding level together. If the group's
  Δ frame work is below the noise threshold, every member is recorded "screened: no measurable cost". If not,
  the group is split in halves and retested until the costly members are isolated (binary splitting).
- Groups are formed from settings that act on the same subsystem where possible (so a cost is likely to sit in
  one half).

### 7.2 Extremes first (Calibration and Full sweep)
- For each setting, test the lowest and highest level first (the baseline value is one of the known points).
- A middle level is tested only if the gap between its neighbours is over 2% of baseline frame time (and over
  the noise threshold). Sliders (`MaxCarsToDraw`, `MaxCarsToDrawInMirrors`, `MaxPitObjsToDraw`) are narrowed by
  halving between the extremes until the gap is under the threshold or 3 points are measured; the rest is
  interpolated and marked so.

### 7.3 Frame work, not just fps
- Primary measure per run: **CPU ms and GPU ms per frame**, from PresentMon when it sees the sim's frames,
  otherwise derived from iRacing's counters: `gpu_ms ≈ GpuUsage × frame_time`, `cpu_ms ≈ CpuUsageFG × frame_time`
  (frame_time from `FrameRate`). fps and 1% low are still recorded and shown.
- **Must be verified in the first implementation step**: in VR, at the cap, `GpuUsage`/`CpuUsageFG` move when a
  heavy setting changes (e.g. SSAO, MSAA 8x) while `FrameRate` stays at the cap. If they don't, fall back to
  PresentMon's `MsGPUActive`/`MsGPUBusy` for the sim process, and if neither works, **fps only, with the
  headset at its highest refresh rate** (user decision 2026-12-07: Virtual Desktop offers 72–120 Hz and no
  uncapped mode; sweeps run at 120 Hz so the ceiling sits as high as possible, and costs that stay under the
  120 fps cap are reported as "no measurable cost at 120 Hz").
- Sweep checklist (all modes): headset refresh rate set to 120 Hz in Virtual Desktop for the sweep, and
  Virtual Desktop's Synchronous Spacewarp (SSW / motion smoothing) **off**, otherwise any drop below the cap
  locks the sim to half rate (60 fps) and hides the real cost. The fps goal used by the target finder stays
  the user's racing refresh rate (e.g. 90), independent of the 120 Hz used to measure. The builder reports
  which source was used in each run's JSON (`work_source`).
- Noise threshold: from the baseline's repeated runs (first sweep step runs the baseline twice); default
  max(0.15 ms, 2 × the measured spread).

### 7.4 Lean warm-up and drift checks
- Warm-up 15 s (shaders compile during load), one 40 s measured pass; a second pass only if the first pass's
  per-second frame work varies by more than the noise threshold.
- Baseline repeated every 10 variants; if it has drifted more than the threshold, later deltas are measured
  against the nearest baseline in time.

### 7.5 Costly settings first
- Order the plan by the expected cost from `estimate.TABLE`/`LINEAR` (Steven's reference measurements),
  largest first, so a stopped sweep still has the most useful answers.

## 8. Scenarios

| Scenario | Content | Est. variants | Est. time |
|---|---|---|---|
| Baseline | User's current VR settings (`rendererDX11OpenXR.ini`), run twice for noise | 2 | ~5 min |
| Calibration | `MaxCarsToDraw`, `MaxCarsToDrawInMirrors`, `MaxCockpitMirrors`, `DNSMEnable`, `DynamicShadowMaps`, `ShadowDetail`, `CarDetail`, `ObjectDetail`, `GrandstandDetail`, `ShaderQuality`, `SSAO`, `SSRLevel`, `AntiAliasMethod`/`MSAASamples`, `ParticleDetail`, `FoliageDetail` with §7.2 | ~18 | ~40 min |
| Full sweep (checkbox) | Calibration + every other performance setting with §7.1 + §7.2 | ~50 | ~2 h (1.5–3 h) |
| Target finder | Measured-mode estimator → existing recommender → one verify run, refine loop as today | 1+ | ~2 min per verify |

Day-only and night-only settings follow the scene (night scene: `DynamicShadowMaps` costs nothing and is skipped,
as `estimate.NIGHT_OFF` already says). Scene: Daytona Night Dry by default; Rain selectable (reflections and
spray only cost in the wet).

## 8a. Settings held neutral during a sweep (decision, see §13)
Settings that would hide every cost are forced to neutral values in every variant, including the baseline,
and the results page says so: `LODMinFPSTarget=0` (dynamic detail off), `LimitFrameRate=0`, `VerticalSync=0`.
Everything else in the baseline is the user's own value. Full-sweep screening leaves out the Performance-group
settings that change pacing or latency rather than rendering work (`LimitFrameRate`, `DesiredFPSLimit`,
`VerticalSync`, `NvReflexMode`, `MaxPreRenderedFrames`, `LODMinFPSTarget`) and image adjustments
(`BrightnessAdj`, `ContrastAdj`, `GammaAdj`, sharpening amount/clamp). A recommendation applied afterwards
never changes the user's own values of these neutralised settings.

## 9. Safety of the user's settings
- Reuse `engine.Run.backup_and_apply` / `restore` / `remember_run` / `restore_pending` for every variant, so the
  existing byte-for-byte restore and crash recovery apply.
- On Stop: finish restoring before the GUI says stopped.
- Only `rendererDX11OpenXR.ini` graphics keys are changed. Never `[OpenXR]`, display, view angle, controls.
- The sweep never writes the user's settings permanently; applying a recommendation stays the existing
  "Change my iRacing settings" flow with backup and Undo.

## 10. Testing
- Unit tests (pure Python, no iRacing): planner (group splitting, extremes-first, slider halving, ordering,
  resume from state), noise/drift maths, measured-mode estimator, procmon CSV parsing and summary.
- Launcher: a test against a recorded accessibility tree snapshot (names/types/order) so matching logic is
  covered without the app; plus a manual check on the real app.
- Manual end-to-end on the user's PC: Calibration in VR from Start to results, a Stop mid-variant (settings
  restored, Resume works), and one forced launcher failure (human prompt appears).

## 11. Risks
| Risk | Mitigation |
|---|---|
| iRacing renames "Launch"/"Replays" or restructures the page | Matching in one small function with clear error; human prompt fallback |
| Headset sleeps mid-sweep | Checklist before start; detect stalled telemetry; retry once; stop after 3 failures |
| iRacing counters don't reflect cost under the VR cap | Verified first (§7.3) with fallbacks |
| App display mode left on Monitor | Engine already detects the wrong mode after launch; sweep stops with a message |
| Sim crash mid-variant | Existing restore on next start; variant retried |
| Thermal drift over 2 h | Baseline every 10 variants; nearest-baseline deltas |

## 12. Left to the builder
- Whether the Sweep UI is its own nav page or a section of Settings.
- UI Automation via `comtypes` or a bundled PowerShell script (must work in the PyInstaller build).
- Exact group composition for screening, beyond "same subsystem where possible".
- Chart styling, consistent with `charts.py`.
- Wording of progress messages, following the app's plain style.

## 13. Decisions after the builder check
Answered by the designer (Claude), as calls the user can override:
- **Who runs the real-PC steps:** the builder works on the user's PC (this machine) in the same session, with
  the user present at the gate steps: the §7.3 measurement check (headset on), recording the accessibility tree
  snapshot for the launcher test (iRacing app open, no headset needed), and the manual end-to-end checks.
  The plan is phased with a go/no-go after the §7.3 check, and frame-work-dependent parts (noise threshold,
  screening, measured estimator) are built after it.
- **Target finder in VR:** in scope, including applying a recommendation to the VR settings file (§6.5).
- **VR goal maths:** frame-time budget, refresh-capped prediction, 1% low as 99th percentile frame work (§6.5).
- **Neutralised settings:** dynamic detail, frame limiter and V-Sync forced off in every variant; pacing and
  image-adjustment settings excluded from screening (§8a).
