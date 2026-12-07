# VR Settings Sweep Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** Add a hands-free VR settings sweep to `irbench` that measures each iRacing graphics setting's cost on the user's PC and feeds a VR-aware target finder.

**Architecture:** A pure planner (`sweep_plan.py`) decides variants; a runner (`sweep.py`) executes each as an existing `engine.Run` in VR mode, with a UI Automation launcher (`launcher.py`) pressing Launch in the iRacing app and a per-app sampler (`procmon.py`) running beside PresentMon. Results become a `profile.json` that a measured-mode estimator turns into recommendations through the app's existing recommend / test / apply flow.

**Tech Stack:** Python 3.12+, customtkinter (existing), comtypes (new, UI Automation), pytest (new, dev only), Windows typeperf, PresentMon 2.6.1 (bundled), iRacing SDK shared memory (existing `irsdk.py`).

**Spec:** `docs/superpowers/specs/2026-12-07-vr-settings-sweep-design.md`

## Global Constraints

- Never start, signal or answer the sim directly, never read or store iRacing credentials, never use the iRacing app's remote debugging. Replays launch only by invoking the app's own Launch link (spec §3, §4).
- Only `[Graphics Options]` keys of `rendererDX11OpenXR.ini` change; never `[OpenXR]`, display, view angle or controls (spec §9).
- Every variant reuses `engine.Run.backup_and_apply` / `restore` / `restore_pending`; no copied backup logic (spec §6.2, §9).
- Sweep pass shape: warm-up 15 s, one measured pass of 40 s, a second pass only if the first is noisy (spec §7.4).
- Neutral in every sweep variant including the baseline: `LODMinFPSTarget=0`, `LimitFrameRate=0`, `VerticalSync=0` (spec §8a).
- Excluded from screening: `LimitFrameRate`, `DesiredFPSLimit`, `VerticalSync`, `NvReflexMode`, `MaxPreRenderedFrames`, `LODMinFPSTarget`, `BrightnessAdj`, `ContrastAdj`, `GammaAdj`, `SharpeningAmount`, `SharpeningClamp` (spec §8a).
- Noise threshold = max(0.15 ms, 2 × spread of the two baseline runs' frame work); middle level tested only if neighbour gap > 2% of baseline frame work and > noise; sliders at most 3 measured points; groups of 4–6 (spec §7.1–7.3).
- Baseline re-run every 10 variants and at the end (spec §7.4). Retry a failed variant once; stop after 3 consecutive failures (spec §6.4).
- VR goal: `max(cpu_ms, gpu_ms) × 1.08 ≤ 1000 / goal`; "1% low" = 99th percentile frame work (spec §6.5).
- Sweep files: `%LOCALAPPDATA%\irbench\sweeps\<id>\state.json` and `profile.json`; run JSONs saved as normal results tagged `"sweep": <id>`, `"variant": {...}` (spec §6.4).
- Per-app CSV `<stem>_apps.csv` columns: `time,process,cpu_pct,ram_mb,gpu_pct,vram_mb` (spec §6.3).
- Copy follows the app's plain style and uses friendly names from `options.info()`.
- Work stays on branch `feature/vr-settings-sweep`; never push without the user's go-ahead.

## Review Focus

1. **iRacing app closed, signed out, or on another page when a variant starts** → the launcher opens the app (finding it via registry, since it lives on `Z:\iRacing`), navigates to Replays, and if it still can't find Launch the user is asked to click it; never a crash. Test: Task 3 `test_find_launch_returns_none_when_row_absent`, `test_find_iracing_ui_from_registry`.
2. **User presses Stop in the middle of a variant** → settings restored before "Stopped" shows; Resume re-runs that variant once and does not count it twice. Test: Task 6 `test_stop_mid_variant_restores_and_resume_reruns_it`.
3. **Sim starts in Monitor mode during a VR sweep** → sweep stops with "set iRacing's display mode to VR" and settings restored, not retried into a loop. Test: Task 6 `test_wrong_display_mode_stops_sweep`.
4. **User changes their own VR settings between Stop and Resume** → Resume notices the baseline differs and asks to start a fresh sweep rather than mixing results. Test: Task 6 `test_resume_with_changed_baseline_refuses`.
5. **Headset asleep / replay stalls** (telemetry stops advancing) → variant fails, is retried once, and three in a row stop the sweep with a headset hint. Test: Task 6 `test_three_failures_stop_with_headset_hint`.

---

### Task 0: Dev environment and test scaffold

**Files:**
- Create: `tests/__init__.py`, `tests/conftest.py`, `requirements-dev.txt`
- Modify: `README.md` ("Working on the code" section)

**Interfaces:**
- Produces: `pytest` runnable from repo root; `conftest.py` fixture `tmp_appdata(monkeypatch, tmp_path)` that points `LOCALAPPDATA` at `tmp_path` and reloads nothing else (modules read `APPDATA` at import, so tests patch `engine.APPDATA`, `engine.BACKUPS`, `engine.RESULTS` and `sweep.SWEEPS` directly through this fixture).

- [ ] **Step 1:** Ask the user before installing Python 3.12 (python.org installer or `winget install Python.Python.3.12`); only Python 3.7 is on this PC today.
- [ ] **Step 2:** `py -3.12 -m pip install customtkinter pillow pyinstaller comtypes pytest`; write `requirements-dev.txt` with `customtkinter`, `pillow`, `pyinstaller`, `comtypes`, `pytest`.
- [ ] **Step 3:** Add `tests/conftest.py` with `tmp_appdata`, and `tests/test_smoke.py::test_irbench_imports` asserting `import irbench.engine, irbench.estimate, irbench.options` succeeds.
- [ ] **Step 4:** Run `py -3.12 -m pytest -q`. Expected: `1 passed`.
- [ ] **Step 5:** README: add `comtypes` to the pip line and `py -3.12 -m pytest` as the test command. Commit `"Test scaffold and dev requirements"`.

### Task 1: Frame work from iRacing's counters, and the go/no-go gate

**Files:**
- Modify: `irbench/frames.py` (add `work_from_sim`; extend `summarise` with `work_p99_ms`)
- Modify: `irbench/engine.py:618-659` (`measured_pass`: fill `cpu_ms`, `gpu_ms`, `work_p99_ms`, `work_source`)
- Test: `tests/test_frames.py`

**Interfaces:**
- Produces: `frames.work_from_sim(path: str) -> dict | None` returning `{"cpu_ms": float, "gpu_ms": float, "work_ms": float, "work_p99_ms": float, "samples": int}` where per sample `frame_ms = 1000 / FrameRate`, `cpu = CpuUsageFG × frame_ms`, `gpu = GpuUsage × frame_ms`, `work = max(cpu, gpu)`; means for cpu/gpu/work, 99th percentile for `work_p99_ms`; None under 20 valid samples.
- Produces: every pass result carries `cpu_ms`, `gpu_ms`, `work_p99_ms` and `work_source` ∈ `{"presentmon", "iracing_counters"}`.

- [ ] **Step 1: Failing tests** in `tests/test_frames.py`:
  - `test_work_from_sim_uses_usage_times_frame_time`: CSV with 30 rows `FrameRate=120, CpuUsageFG=0.5, GpuUsage=0.75` → `cpu_ms == approx(4.167, abs=0.01)`, `gpu_ms == approx(6.25, abs=0.01)`, `work_ms == approx(6.25, abs=0.01)`.
  - `test_work_p99_picks_worst_samples`: 99 rows at GpuUsage 0.5 and 1 row at 1.0, FrameRate 100 → `work_p99_ms == approx(10.0, abs=0.01)` and `work_ms < 5.1`.
  - `test_work_from_sim_too_few_samples_returns_none`: 10 rows → `None`.
- [ ] **Step 2:** `py -3.12 -m pytest tests/test_frames.py -v` → FAIL (`work_from_sim` not defined).
- [ ] **Step 3:** Implement `work_from_sim`; in `summarise` add `work_p99_ms` = 99th percentile of `max(MsCPUBusy, MsGPUBusy)` per frame (None if either column is missing). In `measured_pass`: when the PresentMon result is used set `work_source="presentmon"` and keep its values; when falling back to the sim counters (the existing VR branch), merge `work_from_sim(f"{stem}_sim.csv")` into `res` and set `work_source="iracing_counters"`.
- [ ] **Step 4:** Run tests → PASS. Commit `"Frame work per pass from iRacing counters in VR"`.
- [ ] **Step 5: Gate (manual, user present, headset on at 120 Hz, SSW off).** Run twice from the CLI and click Launch when asked:
  `py -3.12 -m irbench --screen vr --scene daytona-night-dry-v1 --passes 1 --seconds 40 --warmup 15 --set SSAO=0 --set AntiAliasMethod=0`
  then the same with `--set SSAO=1 --set AntiAliasMethod=1 --set MSAASamples=8`.
  **Go** if the second run's `score`/pass `gpu_ms` is higher by more than 0.3 ms with either `work_source`. **No-go fallback** (spec §7.3): sweeps rank by fps only; record the decision in the spec's §13 and tell the user before continuing. Write the two numbers into the PR description notes.

### Task 2: Setting levels and the calibration list

**Files:**
- Create: `irbench/sweep_levels.py`
- Test: `tests/test_sweep_levels.py`

**Interfaces:**
- Consumes: `options.OPTIONS`, `options.info(key)`, `estimate.TABLE`, `estimate.LINEAR`, `estimate.NIGHT_OFF`, `estimate.DAY_OFF`.
- Produces:
  - `CALIBRATION: list[str]` = `["MaxCarsToDraw", "MaxCarsToDrawInMirrors", "MaxCockpitMirrors", "DNSMEnable", "DynamicShadowMaps", "ShadowDetail", "CarDetail", "ObjectDetail", "GrandstandDetail", "ShaderQuality", "SSAO", "SSRLevel", "AntiAliasMethod", "MSAASamples", "ParticleDetail", "FoliageDetail"]`
  - `NEUTRAL: dict[str, str]` = `{"LODMinFPSTarget": "0", "LimitFrameRate": "0", "VerticalSync": "0"}`
  - `EXCLUDED: set[str]` (the Global Constraints list)
  - `levels(key: str) -> list[str]` low→high: switch `["0","1"]`; choice = its values; slider = `[str(min), str(max)]` plus any value the planner adds later.
  - `is_slider(key) -> bool`; `slider_range(key) -> tuple[int, int]`
  - `applicable(key, scene) -> bool`: False for `NIGHT_OFF` keys at night, `DAY_OFF` by day, `MSAASamples` unless `AntiAliasMethod` is part of the variant or baseline equals `"1"`.
  - `full_sweep_keys(scene) -> list[str]`: every `OPTIONS` key not in `EXCLUDED`, not `"Advanced"` group, applicable.
  - `expected_cost(key) -> float`: max over `TABLE[key]` of `max(cpu, gpu)`, or `LINEAR[key]` × slider span, else 0.0. Used for ordering (spec §7.5).

- [ ] **Step 1: Failing tests:** `test_levels_switch`, `test_levels_choice_crowd` (`levels("CrowdDetail") == ["0","1","2","3"]`), `test_levels_slider_extremes` (`levels("MaxCarsToDraw") == ["10","64"]`), `test_night_skips_dynamic_shadows` (`applicable("DynamicShadowMaps", {"time": "Night"}) is False`), `test_full_sweep_excludes_pacing_and_image` (none of `EXCLUDED` in `full_sweep_keys({"time":"Night"})`), `test_expected_cost_orders_night_shadows_above_crowd`.
- [ ] **Step 2:** Run → FAIL. **Step 3:** Implement. **Step 4:** Run → PASS. **Step 5:** Commit `"Sweep setting levels, calibration list and neutral settings"`.

### Task 3: UI Automation launcher

**Files:**
- Create: `irbench/launcher.py`
- Create: `tests/fixtures/replays_tree.json` (recorded accessibility snapshot)
- Test: `tests/test_launcher.py`

**Interfaces:**
- Produces:
  - `Node = tuple[str, str]` (name, control type programmatic name, e.g. `"ControlType.Hyperlink"`).
  - `find_launch_index(nodes: list[Node], replay_file: str) -> int | None`: index of the first node after the first node named exactly `replay_file` whose control type ends with `Hyperlink` and whose letters-only name (`re.sub("[^A-Za-z]", "", name)`) equals `"Launch"`; stops searching at the next node whose name ends in `.rpy` (the next row).
  - `find_iracing_ui() -> Path | None`: read `HKCR\iracing\shell\open\command`, extract the quoted exe path; fall back to the `Program Files` paths `engine.open_ui` already checks.
  - `press_launch(replay_file: str, timeout: float = 60.0, say=print) -> bool`: start the app if needed via `find_iracing_ui()` (through `explorer.exe`, as `open_ui` does, so it runs unelevated), wait for the top-level window named `"iRacing"` owned by an `iRacingUI.exe` process, read the descendant tree up to 3 times 2 s apart until it has more than 20 nodes, invoke the `"Replays"` Hyperlink if `find_launch_index` returns None, re-read, then `InvokePattern.Invoke()` on the found node. Returns False on any miss. UIA through `comtypes.client.GetModule("UIAutomationCore.dll")`.
  - `snapshot_tree() -> list[Node]` (used to record the fixture).
- Change in `engine.open_ui()`: use `launcher.find_iracing_ui()` when the Program Files paths don't exist.

- [ ] **Step 1: Record the fixture (manual, user present, iRacing app open on Replays):** `py -3.12 -c "import json, irbench.launcher as l; json.dump(l.snapshot_tree(), open('tests/fixtures/replays_tree.json','w'), indent=0)"`. Check it contains both Daytona rows and two Launch hyperlinks whose names have length 7. (Write `snapshot_tree` first, untested, for this step.)
- [ ] **Step 2: Failing tests:**
  - `test_find_launch_dry_row`: on the fixture, the index for `"iRacing Benchmark - Daytona Night Dry.rpy"` points at a Hyperlink and is smaller than the index for the Rain row.
  - `test_find_launch_ignores_icon_character`: synthetic nodes with name `"\ue000Launch"` → found.
  - `test_find_launch_returns_none_when_row_absent`: `find_launch_index(fixture, "Nope.rpy") is None`.
  - `test_find_launch_does_not_cross_into_next_row`: synthetic row A with no Launch followed by row B with Launch → None for A.
  - `test_find_iracing_ui_from_registry` (monkeypatch `winreg.QueryValue` to return `'"Z:\\iRacing\\ui\\iRacingUI.exe" "%1"'`) → `Path("Z:/iRacing/ui/iRacingUI.exe")`.
- [ ] **Step 3:** Run → FAIL. **Step 4:** Implement. **Step 5:** Run → PASS.
- [ ] **Step 6: Manual check (iRacing app open, sim closed):** `py -3.12 -c "import irbench.launcher as l; print(l.press_launch('iRacing Benchmark - Daytona Night Dry.rpy'))"` → prints `True` and the replay starts loading. Close the sim.
- [ ] **Step 7:** Commit `"Launch replays through the iRacing app with UI Automation"`.

### Task 4: Per-app sampler

**Files:**
- Create: `irbench/procmon.py`
- Test: `tests/test_procmon.py`, `tests/fixtures/typeperf_apps.csv` (hand-written, 3 samples, 3 processes)

**Interfaces:**
- Produces:
  - `COUNTERS = [r"\Process(*)\% Processor Time", r"\Process(*)\Working Set - Private", r"\Process(*)\ID Process", r"\GPU Engine(*engtype_3D)\Utilization Percentage", r"\GPU Process Memory(*)\Dedicated Usage"]`
  - `start(stem: str | Path) -> list[subprocess.Popen]` (one `typeperf … -si 1 -f CSV -y -o <stem>_apps_raw.csv`, `creationflags=0x08000000`, like `sysmon.start`)
  - `stop(handle) -> None` and then `convert(raw_csv: Path, out_csv: Path, cores: int) -> None` writing `<stem>_apps.csv` with the Global Constraints columns. Process instances `name#2` fold into `name`; `_Total` and `Idle` dropped; GPU instances `pid_<pid>_luid_…` map to names via `ID Process`; `cpu_pct` divided by `cores`; bytes → MB.
  - `summarise(csv_paths: list[Path]) -> list[dict]` with keys `process, cpu_avg, cpu_peak, gpu_avg, gpu_peak, vram_avg, vram_peak, ram_avg`, sorted with `iRacingSim64DX11` first then by `max(cpu_avg, gpu_avg)` descending, top 10.
  - `sampler = types.SimpleNamespace(start=start, stop=stop_and_convert)` where `stop_and_convert(handle)` calls both (the shape `engine.Run(sampler=…)` expects).
- Note: typeperf fixes the instance set when it starts; starting it at the measured pass (sim already running) is enough.

- [ ] **Step 1: Failing tests:** `test_convert_folds_instances_and_maps_gpu_pids` (fixture → rows for `chrome` summed over `chrome` and `chrome#1`, GPU % attributed by PID), `test_convert_normalises_cpu_by_cores` (200% raw with 8 cores → 25.0), `test_summary_puts_iracing_first_and_keeps_top_10`.
- [ ] **Step 2:** Run → FAIL. **Step 3:** Implement. **Step 4:** Run → PASS. **Step 5:** Commit `"Per-app CPU, GPU, VRAM and RAM sampler"`.

### Task 5: Engine hooks for launcher, sampler and neutral settings

**Files:**
- Modify: `irbench/engine.py` (`Run.__init__` at 415, `wait_for_replay` at 518, `measured_pass` at 618, `run` at 661)
- Test: `tests/test_engine_hooks.py`

**Interfaces:**
- Consumes: `launcher.press_launch`, `procmon.sampler`.
- Produces: `Run(..., launcher: Callable[[str], bool] | None = None, sampler=None, tags: dict | None = None)`.
  - `wait_for_replay`: after the existing "Open iRacing…" message, if `launcher` call `launcher(self.scene["file"])` once; if it returns True and `sim_running()` is still False 45 s later, call it once more; if it returns False, keep the existing human prompt (unchanged loop).
  - `measured_pass`: `sampler.start(stem)` beside `sysmon.start`, `sampler.stop(handle)` in the same `finally`.
  - `run`: `result.update(tags or {})` before saving, so sweep runs carry `"sweep"` and `"variant"`.
  - `wait_for_replay`, VR test: once the sim is loading and telemetry is live, if `self.vr and not sim_in_vr()` raise `BenchError("iRacing started without VR, so it ignores the VR settings this test wrote. In the iRacing app, set the display mode (top right) to VR (OpenXR), then run the test again.")` (today only the opposite case is checked).
  - Sweeps read VRAM per variant from the pass's existing `res["pc"]["vram_max_mb"]` (sysmon); Task 6 maps it to `Measurement["vram_mb"]`.

- [ ] **Step 1: Failing tests** (monkeypatch `sim_running`, `irsdk.snapshot`, `scenes.match`, `open_ui`, `time.sleep`, and drive `wait_for_replay` only):
  - `test_launcher_called_with_scene_file`: fake launcher records its arg → `["iRacing Benchmark - Daytona Night Dry.rpy"]`.
  - `test_launcher_false_falls_back_to_prompt`: launcher returns False → a status message containing `"click Launch"` is emitted and the loop keeps waiting until the fake sim appears.
  - `test_launcher_retried_once_when_sim_does_not_start`: True but sim never starts for 45 s (fake clock) → called exactly twice, then prompt.
  - `test_tags_saved_in_result_json`: run with stubbed steps writes `"sweep": "s1"` into the result file.
  - `test_vr_test_started_without_vr_raises_display_mode_error`: `vr=True`, `sim_in_vr` → False → `BenchError` whose message contains `"display mode"`.
- [ ] **Step 2:** Run → FAIL. **Step 3:** Implement. **Step 4:** Run → PASS plus `test_frames.py` still PASS. **Step 5:** Commit `"Run accepts a launcher, a sampler and result tags"`.

### Task 6: Planner and sweep runner

**Files:**
- Create: `irbench/sweep_plan.py`, `irbench/sweep.py`
- Test: `tests/test_sweep_plan.py`, `tests/test_sweep.py`

**Interfaces:**
- Consumes: `sweep_levels.*`, `engine.Run`, `engine.vr_ini_path`, `engine.restore_pending`, `presets.mine(ini_path)`, `launcher.press_launch`, `procmon.sampler`.
- Produces (`sweep_plan.py`, pure, no I/O):
  - `Variant = dict` with keys `id: str`, `kind: "baseline" | "single" | "group"`, `changes: dict[str, str]`, `label: str`.
  - `Measurement = dict` with keys `cpu_ms, gpu_ms, work_ms, work_p99_ms, avg_fps, low1_fps, vram_mb (float | None), work_source`.
  - `class Planner(scenario: "calibration" | "full", baseline: dict[str, str], scene: dict)`:
    - `next_variant() -> Variant | None`, `record(variant_id: str, m: Measurement | None) -> None`
    - `noise_ms: float`, `costs() -> dict[str, dict[str, dict]]` (entries `d_cpu_ms, d_gpu_ms, d_work_ms, d_work_p99_ms, d_fps, d_low1, d_vram_mb, how ∈ {"measured","screened","interpolated"}`)
    - `to_state() -> dict`, `Planner.from_state(d: dict) -> Planner`
  - Algorithm (the part the signatures don't fix):
    1. Queue starts with two baselines. `noise_ms = max(0.15, 2 × |work_a − work_b|)` once both are recorded.
    2. Keys = `CALIBRATION` (calibration) or `CALIBRATION + full_sweep_keys` (full), filtered by `applicable`, sorted by `expected_cost` descending.
    3. Calibration keys: enqueue `single` variants for each level in `levels(key)` that differs from the baseline value (extremes for sliders). After a key's extremes are recorded: for choices, enqueue a middle level only when the work gap between its two measured neighbours > max(noise, 0.02 × baseline work); for sliders, enqueue the midpoint (rounded to int) under the same rule, until 3 points are measured; unmeasured levels are filled by linear interpolation, `how="interpolated"`.
    4. Full-sweep extra keys: chunk into groups of up to 6 (min 4 where possible, adjacent in `options.GROUPS` order) as one `group` variant with every member at its highest level. Group Δwork ≤ noise → every member `how="screened"`, cost 0 at that level. Otherwise split in halves (each half a new `group`, or `single` when one key remains) and recurse; a key isolated with Δwork > noise then gets the step-3 treatment.
    5. Every 10 non-baseline variants, enqueue a baseline; deltas use the baseline recorded closest in time (by record order).
    6. `record(id, None)` → re-enqueue once at the front; second None → mark failed, move on.
    7. When the queue is empty, enqueue a final baseline, then `next_variant()` returns None.
- Produces (`sweep.py`):
  - `SWEEPS = engine.APPDATA / "sweeps"`
  - `class Sweep(scenario, scene, goal: float, status=print, stop_flag: threading.Event | None = None, run_factory=engine.Run, launcher=launcher.press_launch, sampler=procmon.sampler)` with `run() -> Path` (returns `profile.json`), `Sweep.resume(sweep_id, **same) -> Sweep`, `Sweep.unfinished() -> list[str]`.
  - Each variant: `settings = {**baseline, **NEUTRAL, **variant["changes"]}`, `run_factory(settings, passes=1, seconds=40, warmup=15, test_mode="vr", scene=scene, launcher=…, sampler=…, tags={"sweep": id, "variant": variant}).run()`; a second 40 s pass when the pass's per-second work (from `*_sim.csv`) spread > `noise_ms` (only once noise is known).
  - `state.json` written after every `record`: `{"id", "scenario", "scene", "goal", "baseline", "baseline_sha256", "planner": Planner.to_state(), "consecutive_failures"}`.
  - `engine.BenchError` whose message mentions VR / display mode (raised by `wait_for_replay`) → stop the sweep immediately with `"Set iRacing's display mode (top right of the iRacing app) to VR (OpenXR), then press Resume."`; other `BenchError` → `record(id, None)`; 3 consecutive → stop with `"Three tests in a row failed. Check the headset is awake (sleep timer off) and the iRacing app is signed in, then press Resume."`
  - On `stop_flag`: `engine.Cancelled` propagates out of the run (which restores settings in its own `finally`); the in-flight variant is not recorded, so Resume re-runs it.
  - Resume: if `sha256` of the current VR ini's `[Graphics Options]` (minus `NEUTRAL` keys) ≠ `baseline_sha256` → raise `SweepError("Your iRacing VR settings changed since this sweep started. Start a new sweep to measure from your current settings.")`.
  - `profile.json`: `{"version": 1, "sweep": id, "scene": scene_id, "refresh_hz": 120, "neutral": NEUTRAL, "baseline": {"settings", "cpu_ms", "gpu_ms", "work_ms", "work_p99_ms", "avg_fps", "low1_fps"}, "costs": Planner.costs(), "work_source": <most common>, "apps": procmon.summarise(<all apps CSVs>)}`.

- [ ] **Step 1: Failing planner tests** (`tests/test_sweep_plan.py`, feed fake measurements from a cost table):
  - `test_two_baselines_first_and_noise_floor` (works 10.00 and 10.02 → `noise_ms == 0.15`)
  - `test_calibration_orders_costly_first` (first single variant key is `DNSMEnable`)
  - `test_middle_level_only_when_gap_matters` (ObjectDetail 0→2 gap 0.1 ms → no level-1 variant; gap 1.0 ms → level-1 variant queued)
  - `test_slider_halving_stops_at_three_points`
  - `test_group_without_cost_is_screened_in_one_run`
  - `test_group_with_cost_is_split_until_isolated` (6 keys, one costly → isolated in ≤ 4 extra variants)
  - `test_baseline_every_ten_variants`
  - `test_failed_variant_retried_once_then_marked_failed`
  - `test_state_round_trip_continues_identically`
  - `test_neutral_and_excluded_keys_never_varied`
- [ ] **Step 2:** Run → FAIL. **Step 3:** Implement `sweep_plan.py`. **Step 4:** Run → PASS. Commit `"Adaptive sweep planner"`.
- [ ] **Step 5: Failing runner tests** (`tests/test_sweep.py`, `run_factory` = fake Run class returning canned results or raising; `tmp_appdata` fixture; VR ini written to `tmp_path`):
  - `test_calibration_writes_profile_with_costs_and_apps`
  - `test_every_variant_gets_neutral_settings`
  - `test_stop_mid_variant_restores_and_resume_reruns_it` (fake run raises `Cancelled` on variant 3; the fake records that its restore ran; resumed sweep's first run is variant 3; variant 3 appears once in `costs`)
  - `test_wrong_display_mode_stops_sweep` (BenchError "iRacing started in VR…"/"display mode" → stops, no retry)
  - `test_resume_with_changed_baseline_refuses`
  - `test_three_failures_stop_with_headset_hint`
  - `test_second_pass_only_when_noisy`
- [ ] **Step 6:** Run → FAIL. **Step 7:** Implement `sweep.py`. **Step 8:** Run all tests → PASS. **Step 9:** Commit `"Sweep runner with resume, retries and profile output"`.

### Task 7: Measured-mode estimator

**Files:**
- Modify: `irbench/estimate.py` (add `MeasuredEstimator`, `latest_profile`)
- Test: `tests/test_estimate_measured.py`

**Interfaces:**
- Consumes: `profile.json` (Task 6 shape).
- Produces:
  - `class MeasuredEstimator(profile: dict, scene: dict | None = None)` with the attributes `recommend()` and the GUI use: `scene`, `fps0`, `low_ratio`, `base`, and methods `fps(settings) -> float`, `delta(settings, key) -> float`, plus `work_ms(settings, p99: bool = False) -> float`, `shown_fps(settings) -> float` (capped at `profile["refresh_hz"]`), `measured(key) -> bool`.
  - `work_ms`: baseline `work_ms` (or `work_p99_ms`) + Σ over keys whose value differs from baseline of `d_work_ms` (or `d_work_p99_ms`) at that value, using the costs table; keys or values missing from the profile fall back to `Estimator`-style table cost (`_cost` delta of `max(cpu, gpu)` at reference scale 1.0) and `measured(key)` is False.
  - `fps(settings) = 1000 / work_ms(settings)` uncapped (the recommender's `goal × HEADROOM` comparison needs headroom above the cap; the window shows `shown_fps`).
  - `low_ratio = baseline work_ms / baseline work_p99_ms` (so the GUI's existing `goal / est.low_ratio` turns a 1%-low goal into the p99 budget).
  - `latest_profile(scene_id: str | None = None) -> dict | None`: newest `SWEEPS/*/profile.json`.

- [ ] **Step 1: Failing tests:** `test_baseline_fps_from_work` (work 8.0 → `fps == 125.0`, `shown_fps == 120.0`), `test_measured_cost_adds_work` (SSAO 0→1 `d_work_ms 1.2` → work 9.2), `test_unmeasured_key_falls_back_and_is_flagged`, `test_low_ratio_from_p99`, `test_recommend_reaches_90_budget` (profile where baseline work 12.5 ms and three costly keys; `estimate.recommend(est, baseline, 90)` returns changes with `est.work_ms(after) * 1.08 <= 1000/90`).
- [ ] **Step 2:** Run → FAIL. **Step 3:** Implement. **Step 4:** Run → PASS. **Step 5:** Commit `"Estimator built from a measured sweep profile"`.

### Task 8: VR-aware recommend, verify and apply

**Files:**
- Modify: `irbench/gui.py:1595-1700` (`recommend`, `test_reco`, `reco_tested`, `apply_changes`, `RecoWindow` labels)
- Test: `tests/test_reco_source.py`

**Interfaces:**
- Consumes: `estimate.MeasuredEstimator`, `estimate.latest_profile`, `engine.vr_ini_path`, `engine.change_own(changes, ini_path)`, `engine.undo_own()` (already records the path).
- Produces: `gui.reco_source(profile: dict | None) -> dict` (module-level, pure) returning `{"ini_path": Path, "test_mode": "vr" | "mine", "passes": int, "seconds": int, "warmup": int, "measured": bool}`: with a profile → VR file, `"vr"`, `1, 40, 15`, True; without → `engine.default_path()`, `"mine"`, the current defaults, False. `recommend()` uses a `MeasuredEstimator` when `latest_profile()` exists for the selected scene, reads "own" settings from `reco_source(...)["ini_path"]`, and drops `NEUTRAL` keys from changes; `test_reco()` selects the matching screen mode and pass lengths; `apply_changes()` passes `ini_path`. `RecoWindow` shows "measured on your PC" next to measured keys and `shown_fps` for estimates.

- [ ] **Step 1: Failing tests:** `test_reco_source_vr_profile`, `test_reco_source_without_profile_is_monitor`, `test_recommend_never_changes_neutral_keys` (pure helper `drop_neutral(changes)`).
- [ ] **Step 2:** Run → FAIL. **Step 3:** Implement. **Step 4:** Run → PASS.
- [ ] **Step 5: Manual check:** with a fake `profile.json` from the Task 7 tests copied into `%LOCALAPPDATA%\irbench\sweeps\test\`, open the app (`py -3.12 -m irbench`), Settings → Recommend settings for goal 90: window shows VR file values and "measured on your PC" labels; Apply writes `rendererDX11OpenXR.ini` (check one key), Undo restores it. Delete the fake profile.
- [ ] **Step 6:** Commit `"Recommend, test and apply work on VR settings from a sweep profile"`.

### Task 9: Sweep page, results view and CLI

**Files:**
- Create: `irbench/sweep_gui.py`
- Modify: `irbench/gui.py:344-354` (mount a "Sweep" view and nav entry), `irbench/__main__.py` (`--sweep calibration|full`, `--goal N`, `--resume ID`, `--no-autolaunch` (passes `launcher=lambda f: False`, for testing the human fallback); `--autolaunch` uses `launcher.press_launch`)
- Test: `tests/test_sweep_gui_model.py`

**Interfaces:**
- Consumes: `sweep.Sweep`, `sweep.Sweep.unfinished`, `estimate.latest_profile`, `procmon.summarise` output inside the profile, `options.info`.
- Produces: `SweepPage(master, app)` (customtkinter frame) and pure helpers `cost_rows(profile) -> list[dict]` (`setting, level, d_cpu_ms, d_gpu_ms, d_fps, d_vram_mb, how` with friendly names via `options.info` and level labels via the option's choice labels) and `eta_seconds(planner_state, done_durations) -> int`.
- Page content per spec §5: Calibration / Full sweep checkbox, goal (default 90), scene picker (Daytona Night Dry default), checklist text including "headset at 120 Hz", "Synchronous Spacewarp off", "headset sleep off", "iRacing display mode VR"; Start / Stop / Resume; progress (`label`, n of N, time left); results: cost table, fps-by-level chart (reuse `charts.py` style), per-app table, baseline drift line, the neutral-settings note, "Find settings for my goal" opening the existing recommendation flow.
- Runs the sweep on a worker thread; status messages via the app's existing `after()` queue pattern (as `start()` does for runs).

- [ ] **Step 1: Failing tests:** `test_cost_rows_use_friendly_names_and_labels` (`CrowdDetail` `"3"` → `("Crowd", "High")`), `test_cost_rows_mark_screened`, `test_eta_uses_mean_variant_time`.
- [ ] **Step 2:** Run → FAIL. **Step 3:** Implement helpers, then the page and CLI. **Step 4:** Run → PASS.
- [ ] **Step 5: Manual check:** `py -3.12 -m irbench` → Sweep page renders at 1280×800 and 1920×1080, Resume hidden with no unfinished sweep, Start disabled while a normal benchmark runs.
- [ ] **Step 6:** Commit `"Sweep page, results view and command line"`.

### Task 10: Packaging and README

**Files:**
- Modify: `build.sh` (add `--collect-submodules comtypes` and `--hidden-import comtypes.stream`), `README.md` (new "VR settings sweep" section: what it does, checklist, times, what is held neutral, where results are saved)

- [ ] **Step 1:** `bash build.sh`; run `package/iRacingBenchmark/iRacingBenchmark.exe`; Sweep page opens and `launcher.press_launch` works from the packaged exe (manual, iRacing app open).
- [ ] **Step 2:** Commit `"Package comtypes; document the VR settings sweep"`.

### Task 11: End-to-end on the user's PC

- [ ] **Step 1 (user present, headset on at 120 Hz, SSW off, sleep off):** Start **Calibration** from the Sweep page. Expected: no clicks needed; finishes in about 40 min (record the actual time); results show a cost table, per-app summary and drift line; `rendererDX11OpenXR.ini` byte-identical to before (`fc /b` against the `ORIGINAL_` backup in `%LOCALAPPDATA%\irbench\backups`).
- [ ] **Step 2:** Start again, press **Stop** during a variant's measured pass. Expected: "Stopped" only after settings restored; **Resume** continues with that variant.
- [ ] **Step 3:** `py -3.12 -m irbench --sweep calibration --no-autolaunch`: the overlay asks to click Launch; clicking it runs the variant; press Ctrl+C after one variant and check settings are restored.
- [ ] **Step 4:** Find settings for my goal (90): recommendation shows measured values; Test these settings runs one VR verify pass; Apply then Undo leave the VR file as before.
- [ ] **Step 5:** Optional overnight: **Full sweep**; record the time and number of variants for the PR description.
- [ ] **Step 6:** Commit any fixes; write PR notes (gate numbers from Task 1, calibration time, full sweep time) into `docs/superpowers/plans/2026-12-07-vr-settings-sweep-results.md`; commit.
