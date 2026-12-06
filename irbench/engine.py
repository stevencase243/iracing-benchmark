"""The benchmark run.

1. Back up the user's rendererDX11Monitor.ini (and leave a marker so a crash can be undone at next start).
2. Write the chosen settings into it.
3. Wait for the user to launch the benchmark replay in iRacing, then check it's the right one.
4. Jump to the start, cockpit camera on the benchmark car, one warm-up pass, then N measured passes.
5. Close the sim and put the user's own ini back, byte for byte.
"""
import ctypes
import json
import os
import shutil
import statistics
import subprocess
import sys
import tempfile
import threading
import time
from datetime import datetime, timezone
from pathlib import Path

from . import bundle, frames, irsdk, presets, scenes, sysinfo, sysmon
from .inifile import Ini, default_path

__version__ = "0.2.0"
SIM = "iRacingSim64DX11.exe"
HERE = Path(getattr(sys, "_MEIPASS", Path(__file__).resolve().parent.parent)) / "irbench"
PRESENTMON = HERE / "PresentMon-2.6.1-x64.exe"
APPDATA = Path(os.environ.get("LOCALAPPDATA", Path.home())) / "irbench"
BACKUPS, RESULTS = APPDATA / "backups", APPDATA / "results"
MARKER = APPDATA / "restore_pending.json"
NO_WINDOW = 0x08000000



SIMVARS = ["FrameRate", "CpuUsageFG", "CpuUsageBG", "GpuUsage"]


STANDARD_W, STANDARD_H = 1920, 1080
STANDARD_FOV = 90           # degrees: a normal one-screen view (a triples FOV on one screen draws far more)


def _primary_size():
    """The primary screen's real pixel size (not DPI-scaled)."""
    u, g = ctypes.windll.user32, ctypes.windll.gdi32
    dc = u.GetDC(0)
    try:
        return g.GetDeviceCaps(dc, 118), g.GetDeviceCaps(dc, 117)     # DESKTOPHORZRES, DESKTOPVERTRES
    finally:
        u.ReleaseDC(0, dc)


def standard_display(ini):
    """The standard test: a 1920x1080 window on one screen, centred on the primary screen,
    so every PC draws the same picture whatever screens it has."""
    sw, sh = _primary_size()
    for k, v in {"fullScreen": 0, "windowedWidth": STANDARD_W, "windowedHeight": STANDARD_H,
                 "windowedXPos": max(0, (sw - STANDARD_W) // 2), "windowedYPos": max(0, (sh - STANDARD_H) // 2),
                 "windowedMaximized": 0, "windowedAlignment": 0}.items():
        ini.set("Display", k, v)
    ini.set("MonitorSetup", "NumMonitors", 1)
    return {"fullscreen": False, "width": STANDARD_W, "height": STANDARD_H, "monitors": 1}


class Cancelled(Exception):
    pass


class BenchError(Exception):
    pass


def sim_running():
    out = subprocess.run(["tasklist", "/FI", f"IMAGENAME eq {SIM}"], capture_output=True, text=True,
                         creationflags=NO_WINDOW).stdout
    return SIM.lower() in out.lower()


def open_ui():
    """Start the iRacing app if it isn't running. Started through Explorer so it runs as the normal user,
    not as administrator like this program. Returns True if it was started."""
    out = subprocess.run(["tasklist", "/FI", "IMAGENAME eq iRacingUI.exe"], capture_output=True, text=True,
                         creationflags=NO_WINDOW).stdout
    if "iracingui.exe" in out.lower():
        return False
    for base in (os.environ.get("ProgramFiles(x86)", r"C:\Program Files (x86)"), os.environ.get("ProgramFiles", "")):
        exe = os.path.join(base, "iRacing", "ui", "iRacingUI.exe")
        if os.path.exists(exe):
            subprocess.Popen(["explorer.exe", exe], creationflags=NO_WINDOW)
            return True
    return False


def close_sim(timeout=60):
    subprocess.run(["taskkill", "/IM", SIM], capture_output=True, creationflags=NO_WINDOW)
    t0 = time.time()
    while sim_running():
        if time.time() - t0 > timeout:
            subprocess.run(["taskkill", "/F", "/IM", SIM], capture_output=True, creationflags=NO_WINDOW)
            time.sleep(3)
            break
        time.sleep(1)
    time.sleep(2)      # let the sim finish writing its ini before we put ours back


def _alive(pid):
    """True if a process with this id is still running."""
    import ctypes
    h = ctypes.windll.kernel32.OpenProcess(0x1000, False, pid)      # PROCESS_QUERY_LIMITED_INFORMATION
    if not h:
        return False
    code = ctypes.c_ulong()
    ctypes.windll.kernel32.GetExitCodeProcess(h, ctypes.byref(code))
    ctypes.windll.kernel32.CloseHandle(h)
    return code.value == 259                                           # STILL_ACTIVE


def restore_pending():
    """If a previous run didn't finish, put the user's ini back. Returns a message or None."""
    if not MARKER.exists():
        return None
    m = json.loads(MARKER.read_text())
    if m.get("pid") and m["pid"] != os.getpid() and _alive(m["pid"]):
        return "Another benchmark window is running a test right now. Let it finish before starting one here."
    if sim_running():
        return "A previous benchmark didn't finish. Close iRacing's sim and restart this program to restore your settings."
    shutil.copy2(m["backup"], m["ini"])
    if m.get("app_backup"):
        shutil.copy2(m["app_backup"], m["app_ini"])
    MARKER.unlink()
    return f"Restored your iRacing settings from {m['backup']}"


class Run:
    def __init__(self, settings, passes=3, seconds=45, warmup=30, nickname="", ini_path=None, status=print,
                 test_mode="standard", scene=None, scene_list=None):
        self.settings = {k: str(v) for k, v in settings.items()}
        self.test_mode = test_mode if test_mode in ("standard", "mine") else "standard"
        self.scene_list = scene_list or scenes.load(refresh=False)
        self.scene = scene or self.scene_list[0]
        self.passes, self.seconds, self.warmup = passes, seconds, warmup
        self.nickname = nickname.strip()[:32]
        self.ini_path = Path(ini_path or default_path())
        self.status = status
        self.stop_flag = threading.Event()
        self.work = Path(tempfile.mkdtemp(prefix="irbench_"))

    # ---------- helpers ----------
    def say(self, msg, **kw):
        self.status({"time": datetime.now().strftime("%H:%M:%S"), "msg": msg, **kw})

    def check(self):
        if self.stop_flag.is_set():
            raise Cancelled()

    def wait(self, secs):
        end = time.time() + secs
        while time.time() < end:
            self.check()
            time.sleep(0.2)

    # ---------- steps ----------
    def backup_and_apply(self):
        if not self.ini_path.exists():
            raise BenchError(f"Couldn't find iRacing's graphics settings at {self.ini_path}")
        BACKUPS.mkdir(parents=True, exist_ok=True)
        self.backup = BACKUPS / f"rendererDX11Monitor_{datetime.now():%Y-%m-%d_%H%M%S}.ini"
        shutil.copy2(self.ini_path, self.backup)
        marker = {"ini": str(self.ini_path), "backup": str(self.backup), "pid": os.getpid()}
        self.app_ini, self.app_backup = self.ini_path.parent / "app.ini", None
        if self.test_mode == "standard" and self.app_ini.exists():      # the view angle lives in app.ini
            self.app_backup = BACKUPS / f"app_{datetime.now():%Y-%m-%d_%H%M%S}.ini"
            shutil.copy2(self.app_ini, self.app_backup)
            marker.update(app_ini=str(self.app_ini), app_backup=str(self.app_backup))
        MARKER.write_text(json.dumps(marker))
        ini = Ini(self.ini_path)
        self.user_display = ini.display()
        self.user_hw = {k: ini.section("Graphics Options").get(k, ("", ""))[0]
                        for k in ("VidMemToUseMB", "SysMemToUseMB", "NumMultiGPUs", "VRMode")}
        missing = ini.apply(self.settings)
        self.test_display = self.user_display
        if self.test_mode == "standard":
            self.test_display = standard_display(ini)
            if self.app_backup:
                app = Ini(self.app_ini)
                self.user_fov = app.section("View").get("drivingCamFOV", ("", ""))[0]
                app.set("View", "drivingCamFOV", f"{STANDARD_FOV:.6f}")
                app.save()
                self.test_display["fov"] = STANDARD_FOV
        ini.save()
        self.applied_ini = self.work / "rendererDX11Monitor_benchmark.ini"
        shutil.copy2(self.ini_path, self.applied_ini)
        self.unknown_keys = missing

    def restore(self):
        if MARKER.exists():
            if sim_running():
                self.say("Closing the iRacing sim to put your settings back...")
                close_sim()
            shutil.copy2(self.backup, self.ini_path)
            if self.app_backup:
                shutil.copy2(self.app_backup, self.app_ini)
            MARKER.unlink()
            self.say("Your own iRacing settings are back.")

    def wait_for_replay(self):
        name = f"'{self.scene['title']}'"
        try:
            if open_ui():
                self.say("Starting the iRacing app for you...")
        except OSError:
            pass
        self.say(f"Open iRacing, go to Replays and click Launch on {name}. "
                 "I'll take over once it has loaded.", waiting=True, scene=self.scene["title"])
        t0 = time.time()
        while True:
            self.check()
            if time.time() - t0 > 20 * 60:
                raise BenchError("The replay wasn't opened within 20 minutes.")
            v, info = irsdk.snapshot(())
            if info and irsdk.player(info)[1] is not None and irsdk.cockpit_group(info) is not None                     and sim_running() and irsdk.live():          # ignore leftover data from a closed sim
                break
            time.sleep(1)
        got = {"track": irsdk.info_value(info, "TrackDisplayName"), "time_of_day": irsdk.info_value(info, "TimeOfDay"),
               "precipitation": irsdk.info_value(info, "TrackPrecipitation"), "car_number": irsdk.player(info)[1]}
        hit = scenes.match([self.scene], got) or scenes.match(self.scene_list, got)
        if not hit:
            raise BenchError(f"That isn't a benchmark replay ({got['track']}, {got['time_of_day']}, "
                             f"rain {got['precipitation']}). Please launch {name}.")
        if hit["id"] != self.scene["id"]:
            self.say(f"You launched '{hit['short']}' instead of '{self.scene['short']}': testing that one.")
        self.scene = hit
        self.replay_id = hit["id"]
        self.replay = hit
        self.info = info
        self.car_idx, self.car_num = irsdk.player(info)
        self.cam_group = irsdk.cockpit_group(info)
        self.cars = irsdk.car_count(info)
        self.say(f"Benchmark replay loaded: {self.replay['short']}.")
        self.wait(5)

    def to_start(self):
        irsdk.set_speed(0)
        irsdk.seek(self.replay["start_frame"])
        self.wait(3)
        for _ in range(10):
            irsdk.broadcast(irsdk.CAM_SWITCH_NUM, self.car_num, self.cam_group, 0)
            self.wait(1)
            v, _ = irsdk.snapshot(("CamGroupNumber", "CamCarIdx"), want_info=False)
            if v and v.get("CamGroupNumber") == self.cam_group and v.get("CamCarIdx") == self.car_idx:
                return
        raise BenchError("Couldn't switch to the cockpit camera.")

    def play(self, secs, log_path=None):
        """Play at 1x for secs, keeping the cockpit camera. Returns iRacing's own counters averaged."""
        sums, n, last, stall = {k: 0.0 for k in SIMVARS}, 0, -1, 0.0
        cols = ["qpc", "ReplayFrameNum", "SessionTime", "LapDistPct", "CamGroupNumber", *SIMVARS]
        log = open(log_path, "w", newline="") if log_path else None
        if log:
            log.write(",".join(cols) + "\n")
        irsdk.set_speed(1)
        t0 = time.time()
        while time.time() - t0 < secs:
            self.check()
            v, _ = irsdk.snapshot(("ReplayFrameNum", "CamGroupNumber", "SessionTime",
                                   ("CarIdxLapDistPct", self.car_idx), *SIMVARS), want_info=False)
            if v and log:
                v["LapDistPct"] = v.get(f"CarIdxLapDistPct[{self.car_idx}]")
                log.write(",".join(str(irsdk.qpc()) if c == "qpc" else str(v.get(c, "")) for c in cols) + "\n")
            if not v:
                raise BenchError("Lost the connection to the iRacing sim.")
            if v.get("CamGroupNumber") != self.cam_group:
                irsdk.broadcast(irsdk.CAM_SWITCH_NUM, self.car_num, self.cam_group, 0)
            if v["ReplayFrameNum"] == last:
                stall += 0.1
                if stall > 5:
                    if not irsdk.live(0.3):
                        raise BenchError("iRacing stopped responding or was closed.")
                    raise BenchError("The replay stopped playing. Don't pause it or click in iRacing during the test.")
            else:
                stall, last = 0.0, v["ReplayFrameNum"]
            for k in SIMVARS:
                if v.get(k) is not None:
                    sums[k] += v[k]
            n += 1
            time.sleep(0.1)
        irsdk.set_speed(0)
        if log:
            log.close()
        return {k: round(s / n, 3) for k, s in sums.items()} if n else {}

    def measured_pass(self, i):
        self.to_start()
        stem = self.work / f"pass{i}"
        mon = sysmon.start(stem)
        pm = subprocess.Popen([str(PRESENTMON), "--process_name", SIM, "--output_file", f"{stem}.csv",
                               "--qpc_time", "--no_console_stats", "--stop_existing_session", "--timed", "600",
                               "--terminate_after_timed"],
                              stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL, creationflags=NO_WINDOW)
        before = sysinfo.process_cpu()
        before_full = sysinfo.process_snapshot()
        self.wait(2)
        try:
            sim = self.play(self.seconds, f"{stem}_sim.csv")
        finally:
            subprocess.run(["taskkill", "/PID", str(pm.pid)], capture_output=True, creationflags=NO_WINDOW)
            try:
                pm.wait(timeout=10)
            except subprocess.TimeoutExpired:
                pm.kill()
            sysmon.stop(mon)
        after = sysinfo.process_cpu()
        sysinfo.write_process_table(before_full, sysinfo.process_snapshot(), self.seconds + 2,
                                    os.cpu_count() or 1, f"{stem}_processes.csv")
        res = frames.summarise(f"{stem}.csv")
        if not res:
            raise BenchError("PresentMon recorded no frames. Try running this program as administrator.")
        res.update(pc=sysmon.summarise(stem), iracing_counters=sim,
                   background=sysinfo.background(before, after, self.seconds + 2, os.cpu_count() or 1))
        return res

    # ---------- main ----------
    def run(self):
        started = datetime.now()
        if sim_running():
            self.say("Please close the iRacing sim first (the iRacing app can stay open).", waiting=True)
            while sim_running():
                self.check()
                time.sleep(1)
        if not scenes.present(self.scene):
            if not scenes.ensure(self.scene, lambda m, **kw: self.say(m, **kw), self.stop_flag.is_set):
                self.check()
                raise BenchError(f"Couldn't put the '{self.scene['short']}' replay in your iRacing replay folder.")
        self.say("Collecting PC info...")
        system = sysinfo.collect()
        self.backup_and_apply()
        self.say(f"Benchmark settings applied (your own are backed up to {self.backup.name}).")
        try:
            self.wait_for_replay()
            self.to_start()
            self.say(f"Warm-up pass ({self.warmup} s)...", step="warmup")
            self.play(self.warmup)
            passes = []
            for i in range(1, self.passes + 1):
                self.say(f"Measured pass {i} of {self.passes} ({self.seconds} s)...", step=f"pass{i}")
                passes.append(self.measured_pass(i))
                self.say(f"Pass {i}: {passes[-1]['avg_fps']:.1f} fps avg, {passes[-1]['low1_fps']:.1f} 1% low")
        finally:
            self.restore()
        med = lambda k: round(statistics.median(p[k] for p in passes), 2)
        result = {
            "app_version": __version__,
            "replay": self.replay_id,
            "scene": {k: self.scene.get(k) for k in ("id", "title", "track", "time", "weather", "cars")},
            "time_utc": datetime.now(timezone.utc).isoformat(timespec="seconds"),
            "nickname": self.nickname,
            "preset": presets.classify(self.settings),
            "score": {k: med(k) for k in ("avg_fps", "low1_fps", "low01_fps", "cpu_ms", "gpu_ms")},
            "passes": passes,
            "settings": self.settings,
            "hardware_settings": self.user_hw,
            "display": self.user_display,
            "test_mode": self.test_mode,
            "test_display": self.test_display,
            "system": system,
            "iracing": {"version": system.get("iracing_version"), "cars_in_replay": self.cars},
            "run": {"passes": self.passes, "seconds": self.seconds, "warmup": self.warmup},
        }
        RESULTS.mkdir(parents=True, exist_ok=True)
        out = RESULTS / f"{started:%Y-%m-%d_%H%M%S}_{self.replay_id}_{result['preset']}.json"
        out.write_text(json.dumps(result, indent=1))
        try:
            result_bundle = bundle.write(out.with_suffix(".zip"), result, self.work, self.backup, self.ini_path,
                                         self.applied_ini)
            self.say(f"Analysis bundle saved: {result_bundle}")
        except Exception as e:      # the bundle is extra; never lose the result over it
            self.say(f"Couldn't write the analysis bundle: {e}")
        self.say(f"Done: {result['score']['avg_fps']} fps avg, {result['score']['low1_fps']} 1% low.",
                 done=True, result_file=str(out))
        return result
