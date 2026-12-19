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
from contextlib import contextmanager
from datetime import datetime, timezone
from pathlib import Path

from . import account, bundle, frames, irsdk, presets, scenes, sysinfo, sysmon, timeline
from .inifile import DRIVE, REPLAY, Ini, copy_whole, default_path

__version__ = "0.6.8"
SIM = "iRacingSim64DX11.exe"
HERE = Path(getattr(sys, "_MEIPASS", Path(__file__).resolve().parent.parent)) / "irbench"
PRESENTMON = HERE / "PresentMon-2.6.1-x64.exe"
APPDATA = Path(os.environ.get("LOCALAPPDATA", Path.home())) / "irbench"
BACKUPS, RESULTS = APPDATA / "backups", APPDATA / "results"
MARKER = APPDATA / "restore_pending.json"
SLOW_REPLAY = 0.97      # a pass whose replay played slower than this was eased by iRacing
# A setting key "core.ini:Task/disable_worker_boost" is written to core.ini (backed up and put back like the
# graphics file); "User Options/maxParticleThreads" to that section of the graphics file. Plain keys go to the
# graphics file's driving and replay sections.
CORE = "core.ini:"


def split_settings(settings):
    """(graphics {key: v}, {(section, key): v} for the graphics file, {(section, key): v} for core.ini)."""
    plain, qualified, core = {}, {}, {}
    for k, v in settings.items():
        if k.startswith(CORE):
            sec, _, key = k[len(CORE):].partition("/")
            core[(sec, key)] = v
        elif "/" in k:
            sec, _, key = k.partition("/")
            qualified[(sec, key)] = v
        else:
            plain[k] = v
    return plain, qualified, core


def backup_pairs(m):
    """[(backup, live)] of every file a run (marker or remembered run) changed."""
    pairs = [(m["backup"], m["ini"])]
    for b, live in (("app_backup", "app_ini"), ("core_backup", "core_ini")):
        if m.get(b) and m.get(live):
            pairs.append((m[b], m[live]))
    return pairs
NO_WINDOW = 0x08000000



SIMVARS = ["FrameRate", "CpuUsageFG", "CpuUsageBG", "GpuUsage"]


# Standard screen tests: the same window size, screen count and view angle on every PC, so results compare.
# key: (label, width, height, screens, field of view in degrees)
STANDARDS = {
    "1080p": ("1080p", 1920, 1080, 1, 90),
    "1440p": ("1440p", 2560, 1440, 1, 90),
    "1440p-21x9": ("Ultrawide 1440p", 3440, 1440, 1, 110),
    "1440p-32x9": ("Super ultrawide 1440p", 5120, 1440, 1, 130),
    "triples-1080p": ("Triples 1080p", 5760, 1080, 3, 150),
    "triples-1440p": ("Triples 1440p", 7680, 1440, 3, 150),
}
# triples geometry used by the standard triples tests (flat 27-32" screens angled 45 degrees)
TRIPLES_GEOMETRY = {"MonitorType": 0, "ScreenAngles": 45, "ViewingDist": 600, "MonitorWidth": 700,
                    "ScreenWidth": 690, "RenderViewPerMonitor": 1}


def _screens():
    """(primary rect, whole desktop rect) in real pixels, as (left, top, width, height)."""
    u = ctypes.windll.user32
    old = None
    try:
        old = u.SetThreadDpiAwarenessContext(ctypes.c_void_p(-4))     # per-monitor aware: real pixels
    except (AttributeError, OSError):
        pass
    try:
        prim = (0, 0, u.GetSystemMetrics(0), u.GetSystemMetrics(1))
        desk = (u.GetSystemMetrics(76), u.GetSystemMetrics(77), u.GetSystemMetrics(78), u.GetSystemMetrics(79))
    finally:
        if old:
            u.SetThreadDpiAwarenessContext(ctypes.c_void_p(old))
    return prim, desk


def _monitors():
    """Each screen's rect in real pixels, as (left, top, width, height)."""
    u = ctypes.windll.user32
    rects = []

    class RECT(ctypes.Structure):
        _fields_ = [("l", ctypes.c_long), ("t", ctypes.c_long), ("r", ctypes.c_long), ("b", ctypes.c_long)]
    proc = ctypes.WINFUNCTYPE(ctypes.c_int, ctypes.c_void_p, ctypes.c_void_p, ctypes.POINTER(RECT), ctypes.c_void_p)

    def cb(_m, _dc, r, _d):
        rects.append((r.contents.l, r.contents.t, r.contents.r - r.contents.l, r.contents.b - r.contents.t))
        return 1
    old = None
    try:
        old = u.SetThreadDpiAwarenessContext(ctypes.c_void_p(-4))
    except (AttributeError, OSError):
        pass
    try:
        u.EnumDisplayMonitors(None, None, proc(cb), None)
    except (AttributeError, OSError):
        return []
    finally:
        if old:
            u.SetThreadDpiAwarenessContext(ctypes.c_void_p(old))
    return rects


def span_origin(w, h, n, monitors):
    """Top-left of a row of n side-by-side screens that together are exactly w x h, or None.
    Prefers the row holding the primary screen (the one at 0,0), so an extra desk or dash screen is skipped."""
    rows = []
    for first in monitors:
        row, (x, y, mw, mh) = [first], first
        while len(row) < n:
            nxt = next((m for m in monitors if m[0] == x + mw and m[1] == y and m[3] == mh), None)
            if not nxt:
                break
            row.append(nxt)
            x, mw = nxt[0], nxt[2]
        if len(row) == n and sum(m[2] for m in row) == w and first[3] == h:
            rows.append(row)
    if not rows:
        return None
    best = next((r for r in rows if any(m[0] <= 0 < m[0] + m[2] and m[1] <= 0 < m[1] + m[3] for m in r)), rows[0])
    return best[0][0], best[0][1]


def standard_fits(key):
    """True when the standard window fits on this PC's screens."""
    _, w, h, _, _ = STANDARDS[key]
    _, desk = _screens()
    return desk[2] >= w and desk[3] >= h


def standard_display(ini, app, key):
    """Set a standard test: a fixed-size window centred on the primary screen (kept on the desktop), or for
    triples laid exactly over three side-by-side screens, the screen count, and a fixed view angle."""
    label, w, h, n, fov = STANDARDS[key]
    prim, desk = _screens()
    x = prim[0] + (prim[2] - w) // 2
    y = prim[1] + (prim[3] - h) // 2
    x = min(max(x, desk[0]), desk[0] + desk[2] - w)
    y = min(max(y, desk[1]), desk[1] + desk[3] - h)
    if n > 1:      # triples without Surround: line the window up with the three screens, not the primary one
        x, y = span_origin(w, h, n, _monitors()) or (x, y)
    # put(), not set(): a key the user's ini lacks is added, so 3 screens can't be skipped silently
    keys = [("Display", k, v) for k, v in {"fullScreen": 0, "windowedWidth": w, "windowedHeight": h,
                                            "windowedXPos": x, "windowedYPos": y, "windowedMaximized": 0,
                                            "windowedAlignment": 0}.items()]
    keys.append(("MonitorSetup", "NumMonitors", n))
    if n == 3:
        keys += [("MonitorSetup", k, v) for k, v in TRIPLES_GEOMETRY.items()]
    missing = [f"{sec}.{k}" for sec, k, v in keys if ini.put(sec, k, v)]
    if app is not None:
        app.set("View", "drivingCamFOV", f"{fov:.6f}")
    return {"fullscreen": False, "width": w, "height": h, "monitors": n, "fov": fov, "standard": key,
            "label": label, "window_pos": [x, y], "keys_added": missing}


class Cancelled(Exception):
    pass


class BenchError(Exception):
    pass


def sim_running():
    out = subprocess.run(["tasklist", "/FI", f"IMAGENAME eq {SIM}"], capture_output=True, text=True,
                         creationflags=NO_WINDOW).stdout
    return SIM.lower() in out.lower()


def _pid(name):
    out = subprocess.run(["tasklist", "/FI", f"IMAGENAME eq {name}", "/FO", "CSV", "/NH"], capture_output=True,
                         text=True, creationflags=NO_WINDOW).stdout
    for line in out.splitlines():
        parts = [x.strip('"') for x in line.split('","')]
        if len(parts) > 1 and parts[0].lower() == name.lower():
            try:
                return int(parts[1])
            except ValueError:
                pass
    return None


def _modules(pid):
    """Lower-case file names of the DLLs a process has loaded (needs this program's admin rights)."""
    from ctypes import wintypes
    k32, psapi = ctypes.windll.kernel32, ctypes.windll.psapi
    h = k32.OpenProcess(0x0400 | 0x0010, False, pid)        # QUERY_INFORMATION | VM_READ
    if not h:
        return set()
    try:
        mods = (wintypes.HMODULE * 1024)()
        need = wintypes.DWORD()
        if not psapi.EnumProcessModulesEx(h, ctypes.byref(mods), ctypes.sizeof(mods), ctypes.byref(need), 3):
            return set()
        out, name = set(), ctypes.create_unicode_buffer(260)
        for m in mods[: min(1024, need.value // ctypes.sizeof(wintypes.HMODULE))]:
            if m and psapi.GetModuleBaseNameW(h, wintypes.HMODULE(m), name, 260):
                out.add(name.value.lower())
        return out
    finally:
        k32.CloseHandle(h)


def _vr_runtime_dll():
    try:
        import winreg
        with winreg.OpenKey(winreg.HKEY_LOCAL_MACHINE, r"SOFTWARE\Khronos\OpenXR\1") as k:
            path = winreg.QueryValueEx(k, "ActiveRuntime")[0]
        lib = json.loads(Path(path).read_text(encoding="utf-8")).get("runtime", {}).get("library_path", "")
        return Path(lib).name.lower()
    except (OSError, ValueError):
        return ""


def sim_in_vr():
    """True if the running sim has started VR (OpenXR or SteamVR loaded), False if it's running without,
    None if it can't tell (not running, or its DLLs can't be read)."""
    pid = _pid(SIM)
    if not pid:
        return None
    mods = _modules(pid)
    if not mods:
        return None
    rt = _vr_runtime_dll()
    return any(m.startswith(("openxr_loader", "libovrrt", "vrclient")) or (rt and m == rt) for m in mods)


def open_ui():
    """Start the iRacing app if it isn't running. Started through Explorer so it runs as the normal user,
    not as administrator like this program. Returns True if it was started."""
    out = subprocess.run(["tasklist", "/FI", "IMAGENAME eq iRacingUI.exe"], capture_output=True, text=True,
                         creationflags=NO_WINDOW).stdout
    if "iracingui.exe" in out.lower():
        return False
    from . import launcher
    exe = launcher.find_iracing_ui()        # iRacing can be installed on any drive
    if exe and exe.exists():
        subprocess.Popen(["explorer.exe", str(exe)], creationflags=NO_WINDOW)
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


def _same(a, b):
    try:
        return Path(a).read_bytes() == Path(b).read_bytes()
    except OSError:
        return False


def put_back(pairs, say=None):
    """Copy each backup over its live file and check the bytes match. iRacing can write its files a moment
    after it closes, so this checks again a few seconds later and copies again if anything changed.
    pairs: [(backup, live)]. Raises BenchError if a file still differs."""
    for attempt in range(4):
        for b, live in pairs:
            if not _same(b, live):
                copy_whole(b, live)
        time.sleep(3 if attempt < 3 else 0)
        bad = [live for b, live in pairs if not _same(b, live)]
        if not bad:
            return
    raise BenchError("Couldn't put back " + ", ".join(str(x) for x in bad) + ". Your own copy is safe in "
                     + str(BACKUPS) + ". Copy it back by hand with iRacing closed.")


# ---------- crash check: are the user's files still on a test's settings? ----------
LAST_RUN = APPDATA / "last_run_settings.json"
SIG_SECTIONS = ("Display", "MonitorSetup", "Graphics Options")


def _values(ini_path, app_path, core_path=None):
    """{'section/key': value} for the parts of the user's files a run changes."""
    out = {}
    try:
        if core_path and Path(core_path).exists():
            for k, (v, _c) in Ini(core_path).section("Task").items():
                out[f"core/Task/{k}"] = v
    except OSError:
        pass
    try:
        ini = Ini(ini_path)
        for sec in SIG_SECTIONS:
            for k, (v, _c) in ini.section(sec).items():
                out[f"{sec}/{k}"] = v
    except OSError:
        pass
    try:
        if app_path and Path(app_path).exists():
            v = Ini(app_path).section("View").get("drivingCamFOV")
            if v:
                out["View/drivingCamFOV"] = v[0]
    except OSError:
        pass
    return out


def remember_run(ini_path, backup, app_path, app_backup, user_values, core_path=None, core_backup=None):
    """Note what a run changed (the test's values where they differ from the user's), so a later start can
    tell if the user's files were left on the test's settings."""
    test = _values(ini_path, app_path, core_path)
    diff = {k: (user_values.get(k), v) for k, v in test.items() if user_values.get(k) != v}
    LAST_RUN.write_text(json.dumps({"ini": str(ini_path), "backup": str(backup), "app_ini": str(app_path or ""),
                                    "app_backup": str(app_backup or ""), "core_ini": str(core_path or ""),
                                    "core_backup": str(core_backup or ""),
                                    "time": datetime.now().isoformat(timespec="seconds"), "changed": diff}, indent=1))


def unrestored():
    """If the user's iRacing files still hold the last run's test settings (a crash, or iRacing writing them
    back after the run), what that run changed: {"time", "changed": {key: (yours, test)}, ...}. Else None."""
    try:
        m = json.loads(LAST_RUN.read_text())
    except (OSError, ValueError):
        return None
    changed = m.get("changed") or {}
    if not changed or not Path(m.get("backup", "")).exists():
        return None
    now = _values(m["ini"], m.get("app_ini") or None, m.get("core_ini") or None)
    still = {k: tv for k, tv in changed.items() if now.get(k) == tv[1]}
    # the screen layout and view angle are what matter most; any of them on the test's value counts
    key_hit = [k for k in still if k.startswith(("Display/", "MonitorSetup/", "View/", "core/"))]
    if key_hit or len(still) >= max(3, len(changed) // 2):
        return {**m, "still": still}
    return None


def restore_unrestored(m):
    """Put the user's files back from the run's backups (keeping a copy of what's there now)."""
    if sim_running():
        raise BenchError("Close iRacing's sim first, then try again.")
    ts = f"{datetime.now():%Y-%m-%d_%H%M%S}"
    pairs = [(b, live) for b, live in backup_pairs(m) if Path(b).exists()]
    for _b, live in pairs:
        if Path(live).exists():
            shutil.copy2(live, BACKUPS / f"before_crash_restore_{Path(live).stem}_{ts}.ini")
    put_back(pairs)
    LAST_RUN.unlink(missing_ok=True)


def keep_originals(ini_path):
    """The first time the benchmark runs on a PC, keep a copy of the user's own iRacing files that is never
    overwritten, so the settings they had before ever using the benchmark can always be found."""
    BACKUPS.mkdir(parents=True, exist_ok=True)
    for f in (Path(ini_path), Path(ini_path).parent / "app.ini", Path(ini_path).parent / "core.ini"):
        dst = BACKUPS / f"ORIGINAL_{f.name}"
        if f.exists() and not dst.exists():
            shutil.copy2(f, dst)


VR_INI = "rendererDX11OpenXR.ini"


def vr_ini_path():
    """iRacing's VR settings file (it only exists once iRacing has been run in VR)."""
    from .inifile import iracing_folder
    return iracing_folder() / VR_INI


def vr_runtime():
    """Name of the active OpenXR runtime (SteamVR, Oculus, Virtual Desktop, Pimax...), or ''."""
    try:
        import winreg
        with winreg.OpenKey(winreg.HKEY_LOCAL_MACHINE, r"SOFTWARE\Khronos\OpenXR\1") as k:
            path = winreg.QueryValueEx(k, "ActiveRuntime")[0]
        try:
            name = json.loads(Path(path).read_text(encoding="utf-8")).get("runtime", {}).get("name", "")
        except (OSError, ValueError):
            name = ""
        return name or Path(path).stem
    except OSError:
        return ""


def screen_setup(ini_path=None):
    """The standard test that matches the user's own screens (size and screen count), or None."""
    try:
        d = Ini(Path(ini_path or default_path())).display()
    except OSError:
        return None
    for key, (_, w, h, n, _) in STANDARDS.items():
        if (d["width"], d["height"], d["monitors"]) == (w, h, n):
            return key
    return None


def restore_pending():
    """If a previous run didn't finish, put the user's ini back. Returns a message or None."""
    if not MARKER.exists():
        return None
    m = json.loads(MARKER.read_text())
    if m.get("pid") and m["pid"] != os.getpid() and _alive(m["pid"]):
        return "Another benchmark window is running a test right now. Let it finish before starting one here."
    if sim_running():
        return "A previous benchmark didn't finish. Close iRacing's sim and restart this program to restore your settings."
    with own_files():
        put_back(backup_pairs(m))
        MARKER.unlink()
    return f"Restored your iRacing settings from {m['backup']}"


class Run:
    def __init__(self, settings, passes=3, seconds=45, warmup=30, nickname="", ini_path=None, status=print,
                 test_mode="standard", scene=None, scene_list=None, base=None, launcher=None, sampler=None,
                 tags=None, more_if=None):
        self.launcher = launcher    # launcher(replay_file) -> True once it pressed Launch in the iRacing app
        self.sampler = sampler      # per-app sampler: start(stem) -> handle, stop(handle)
        self.tags = dict(tags or {})        # extra keys saved in the result (a sweep's id and variant)
        self.more_if = more_if      # more_if(pass_result) -> True to measure one more pass in the same launch
        self.max_passes = max(passes, 2)
        self.settings = {k: str(v) for k, v in settings.items()}
        self.base = base            # {"key", "name", "changed"}: the preset or own settings the run started from
        # "mine" or one of STANDARDS (plain "standard" = the 1080p standard)
        test_mode = "1080p" if test_mode == "standard" else test_mode
        self.standard = test_mode if test_mode in STANDARDS else None
        self.vr = test_mode == "vr"
        self.test_mode = "standard" if self.standard else "vr" if self.vr else "mine"
        self.scene_list = scene_list or scenes.load(refresh=False)
        self.scene = scene or self.scene_list[0]
        self.passes, self.seconds, self.warmup = passes, seconds, warmup
        self.nickname = nickname.strip()[:32]
        self.ini_path = Path(ini_path or (vr_ini_path() if self.vr else default_path()))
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
        with own_files():
            self._backup_and_apply()

    def _backup_and_apply(self):
        if self.vr and not self.ini_path.exists():
            raise BenchError("Couldn't find iRacing's VR settings. Run iRacing in VR once (pick OpenXR when it asks), "
                             "close it, then try again.")
        if not self.ini_path.exists():
            raise BenchError(f"Couldn't find iRacing's graphics settings at {self.ini_path}. "
                             "Press Run benchmark again to pick your iRacing folder.")
        if self.standard and not standard_fits(self.standard):
            raise BenchError(f"The {STANDARDS[self.standard][0]} test doesn't fit on your screens. "
                             "Pick a smaller standard or My own screens.")
        if MARKER.exists():
            # an earlier run never put the user's settings back: do that first, or this run's backup would
            # copy that run's test settings and the user's own would be lost
            msg = restore_pending()
            if MARKER.exists():
                raise BenchError(msg or "An earlier test's settings still need putting back. Close iRacing's sim "
                                 "and restart this program.")
            self.say(msg)
        left = unrestored()
        if left:
            raise BenchError("Your iRacing settings still look like an earlier test's (from "
                             f"{left['time'].replace('T', ' ')}). Put your own back first: restart this program and "
                             "choose Restore, or close iRacing and press Run again.")
        keep_originals(self.ini_path)
        self.backup = BACKUPS / f"{self.ini_path.stem}_{datetime.now():%Y-%m-%d_%H%M%S}.ini"
        shutil.copy2(self.ini_path, self.backup)
        marker = {"ini": str(self.ini_path), "backup": str(self.backup), "pid": os.getpid()}
        self.app_ini, self.app_backup = self.ini_path.parent / "app.ini", None
        if self.app_ini.exists():      # the view angle lives in app.ini: always kept, even for My own screens
            self.app_backup = BACKUPS / f"app_{datetime.now():%Y-%m-%d_%H%M%S}.ini"
            shutil.copy2(self.app_ini, self.app_backup)
            marker.update(app_ini=str(self.app_ini), app_backup=str(self.app_backup))
        plain, qualified, core = split_settings(self.settings)
        self.core_ini, self.core_backup = self.ini_path.parent / "core.ini", None
        if core:                       # only tests that change iRacing's core.ini (worker threads) touch it
            if not self.core_ini.exists():
                raise BenchError(f"Couldn't find iRacing's core.ini at {self.core_ini}.")
            self.core_backup = BACKUPS / f"core_{datetime.now():%Y-%m-%d_%H%M%S}.ini"
            shutil.copy2(self.core_ini, self.core_backup)
            marker.update(core_ini=str(self.core_ini), core_backup=str(self.core_backup))
        MARKER.write_text(json.dumps(marker))
        core_path = self.core_ini if self.core_backup else None
        user_values = _values(self.ini_path, self.app_ini if self.app_backup else None, core_path)
        ini = Ini(self.ini_path)
        self.user_display = ini.display()
        self.user_hw = {k: ini.section("Graphics Options").get(k, ("", ""))[0]
                        for k in ("VidMemToUseMB", "SysMemToUseMB", "NumMultiGPUs", "VRMode")}
        missing = ini.apply(plain)
        for (sec, key), v in qualified.items():
            ini.put(sec, key, v)
        if core:
            cini = Ini(self.core_ini)
            for (sec, key), v in core.items():
                cini.put(sec, key, v)
            cini.save()
        self.test_display = self.user_display
        if self.vr:
            xr = ini.section("OpenXR")
            g = lambda k: xr.get(k, ("", ""))[0]
            self.user_display = self.test_display = {
                "vr": True, "runtime": vr_runtime(), "resolution_scale_pct": g("ResolutionScalePct"),
                "vr_mode": self.user_hw.get("VRMode"), "foveated_outer_pct": g("FoveatedOuterPctRes"),
                "foveated_inset_pct": g("FoveatedInsetWidthPct"), "eye_tracking": g("AllowEyeTracking"),
                "label": "VR headset"}
        if self.standard:
            app = Ini(self.app_ini) if self.app_backup else None     # only standard tests change the view angle
            self.test_display = standard_display(ini, app, self.standard)
            if app is not None:
                app.save()
        ini.save()
        remember_run(self.ini_path, self.backup, self.app_ini if self.app_backup else None, self.app_backup,
                     user_values, core_path, self.core_backup)
        self.applied_ini = self.work / f"{self.ini_path.stem}_benchmark.ini"
        shutil.copy2(self.ini_path, self.applied_ini)
        self.unknown_keys = missing

    def restore(self):
        if MARKER.exists():
            if sim_running():
                self.say("Closing the iRacing sim to put your settings back...")
                close_sim()
            pairs = [(self.backup, self.ini_path)] + ([(self.app_backup, self.app_ini)] if self.app_backup else [])
            if getattr(self, "core_backup", None):
                pairs.append((self.core_backup, self.core_ini))
            with own_files():
                put_back(pairs)
                MARKER.unlink()
            self.say("Your own iRacing settings are back.")

    def wait_for_replay(self):
        name = f"'{self.scene['title']}'"
        try:
            if open_ui():
                self.say("Starting the iRacing app for you...")
        except OSError:
            pass
        def prompt():
            if self.vr:
                self.say(f"Open iRacing, go to Replays and click Launch on {name}, then pick VR (OpenXR) if it asks. "
                         "Put your headset on; I'll take over once it has loaded.", waiting=True,
                         scene=self.scene["title"], vr=True)
            else:
                self.say(f"Open iRacing, go to Replays and click Launch on {name}. Check iRacing's display mode (top "
                         "right of the iRacing app) is on Monitor, not VR. I'll take over once it has loaded.",
                         waiting=True, scene=self.scene["title"])

        def launch():
            try:
                try:
                    return bool(self.launcher(self.scene["file"], say=lambda m: self.say(m)))
                except TypeError:       # a launcher that takes only the file
                    return bool(self.launcher(self.scene["file"]))
            except Exception as e:      # anything wrong with UI Automation: the person clicks instead
                self.say(f"Couldn't press Launch for you ({e}).")
                return False

        def wait_for_update():
            """iRacing's updater is running: wait (Stop still works) until it's done. True if it ran."""
            from . import launcher as launcher_mod
            title, said, t_up = launcher_mod.updating(), None, time.time()
            if not title:
                return False
            while title:
                self.check()
                text = launcher_mod.update_text(title)
                if text != said:
                    self.say(f"{text} The test carries on by itself when it's done.", waiting=True,
                             scene=self.scene["title"])
                    said = text
                if time.time() - t_up > 90 * 60:
                    raise BenchError("iRacing's update didn't finish within 90 minutes.")
                time.sleep(3)
                title = launcher_mod.updating()
            self.say("iRacing finished updating.")
            time.sleep(5)       # the updater may start the iRacing app again
            return True

        if self.launcher is not None:
            wait_for_update()
        auto, tries = self.launcher is not None, 0
        if auto:
            self.say(f"Launching {name} in the iRacing app for you...", waiting=True, scene=self.scene["title"],
                     vr=self.vr)
            tries, t_launch = 1, time.time()
            auto = launch()
            while not auto and wait_for_update():       # an update started while it looked for Launch
                t_launch = time.time()
                auto = launch()
        if not auto:
            prompt()
        t0 = time.time()
        loading = False
        while True:
            self.check()
            if time.time() - t0 > 20 * 60:
                raise BenchError("The replay wasn't opened within 20 minutes.")
            if not loading and wait_for_update():
                # Launch asked iRacing to update first: the wait doesn't count, and Launch is pressed again
                t0 = time.time()
                if self.launcher is not None:
                    t_launch, auto = time.time(), launch()
                    if not auto:
                        prompt()
                continue
            if auto and not loading and not sim_running() and time.time() - t_launch > 45:
                # Launch was pressed but the sim never started: press it once more, then hand over to the person
                auto = False
                if tries < 2:
                    self.say("The sim didn't start; pressing Launch again...")
                    tries, t_launch = 2, time.time()
                    auto = launch()
                if not auto:
                    prompt()
            if not loading and sim_running():          # the sim starts as soon as Launch is clicked
                loading, t_load, t_diag = True, time.time(), time.time()
                self.say("Replay is loading in iRacing. Hands off from here.", loading=True)
            if loading and time.time() - t_diag > 30:
                t_diag = time.time()
                why = self.replay_wait_reason()
                self.say(f"Still waiting for the replay ({round(time.time() - t_load)} s): {why}")
                if time.time() - t_load > 120 and why.startswith("can't read"):
                    raise BenchError("iRacing is running, but the benchmark can't read its data (" + why + "), so it "
                                     "can't control the replay. Close iRacing, make sure neither iRacing nor this app "
                                     "is set to 'Run as administrator' differently from the other (right-click > "
                                     "Properties > Compatibility), then try again. Report a problem sends us the details.")
            if loading and not self.vr and sim_in_vr():
                # iRacing set to VR reads rendererDX11OpenXR.ini, not the monitor settings this test wrote
                raise BenchError("iRacing started in VR, so it ignores this screen test's settings. In the iRacing "
                                 "app, set the display mode (top right) to Monitor, then run the test again.")
            v, info = irsdk.snapshot(())
            if info and irsdk.player(info)[1] is not None and irsdk.cockpit_group(info) is not None                     and sim_running() and irsdk.live():          # ignore leftover data from a closed sim
                break
            time.sleep(1)
        if self.vr and sim_in_vr() is False:
            # iRacing set to Monitor reads rendererDX11Monitor.ini, not the VR settings this test wrote
            raise BenchError("iRacing started without VR, so it ignores the VR settings this test wrote. In the "
                             "iRacing app, set the display mode (top right) to VR (OpenXR), then run the test again.")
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

    @staticmethod
    def replay_wait_reason():
        """What the app sees while it waits for the replay, in a few words (for the log and the status line)."""
        if not sim_running():
            return "the sim isn't running"
        v, info = irsdk.snapshot(("ReplayFrameNum",))
        if v is None:
            code = irsdk.LAST_ERROR["code"]
            return f"can't read iRacing's data (Windows error {code})" if code not in (0, 2) else \
                "iRacing's data isn't there yet"
        if not info:
            return "iRacing's data has no session info yet"
        if irsdk.player(info)[1] is None:
            return "no car to follow in the session yet"
        if irsdk.cockpit_group(info) is None:
            return "no cockpit camera in the session yet"
        if not irsdk.live():
            return "iRacing isn't updating its data (still loading?)"
        return "nearly there"

    def to_start(self):
        irsdk.set_speed(0)
        for attempt in range(3):
            irsdk.seek(self.replay["start_frame"])
            self.wait(3)
            v, _ = irsdk.snapshot(("ReplayFrameNum",), want_info=False)
            frame = (v or {}).get("ReplayFrameNum")
            if frame is None or abs(frame - self.replay["start_frame"]) < 600:
                break
            self.say(f"The replay didn't jump back to the start (at frame {frame}); trying again...")
        else:
            raise BenchError("iRacing didn't follow the app's replay controls (it wouldn't jump back to the start). "
                             "Close iRacing and run the test again. If it keeps happening, use Report a problem.")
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
        apps = self.sampler.start(stem) if self.sampler else None
        pm = subprocess.Popen([str(PRESENTMON), "--process_name", SIM, "--output_file", f"{stem}.csv",
                               "--qpc_time", "--no_console_stats", "--stop_existing_session", "--timed", "600",
                               "--terminate_after_timed"],
                              stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL, creationflags=NO_WINDOW)
        before = sysinfo.process_cpu()
        before_full = sysinfo.process_snapshot()
        self.wait(2)
        try:
            sim = self.play(self.seconds + frames.SETTLE_S, f"{stem}_sim.csv")   # its first seconds don't count
        finally:
            subprocess.run(["taskkill", "/PID", str(pm.pid)], capture_output=True, creationflags=NO_WINDOW)
            try:
                pm.wait(timeout=10)
            except subprocess.TimeoutExpired:
                pm.kill()
            sysmon.stop(mon)
            if self.sampler:
                self.sampler.stop(apps)
        after = sysinfo.process_cpu()
        sysinfo.write_process_table(before_full, sysinfo.process_snapshot(), self.seconds + frames.SETTLE_S + 2,
                                    os.cpu_count() or 1, f"{stem}_processes.csv")
        window = frames.play_window(f"{stem}_sim.csv")     # only the replay playing, past its first seconds
        res = frames.summarise(f"{stem}.csv", window=window)
        if self.vr:
            # In VR the frames go to the headset; PresentMon may only see the desktop mirror window. Trust it
            # only when it agrees with iRacing's own counter, else score from that counter.
            ir = (sim or {}).get("FrameRate")
            if not res or not ir or abs(res["avg_fps"] - ir) > 0.1 * ir:
                pm_res, res = res, frames.from_sim(f"{stem}_sim.csv", window)
                if not res:
                    raise BenchError("Couldn't read the frame rate from iRacing during the VR test.")
                if pm_res:
                    res["presentmon_avg_fps"] = pm_res["avg_fps"]
                # the headset caps fps, so frame work (share of each frame the CPU / GPU are busy) is what
                # shows a setting's cost; it comes from iRacing's own counters here
                work = frames.work_from_sim(f"{stem}_sim.csv", window)
                if work:
                    res.update(cpu_ms=work["cpu_ms"], gpu_ms=work["gpu_ms"], work_p99_ms=work["work_p99_ms"])
                    res["work_source"] = "iracing_counters"
            else:
                res["fps_source"] = "presentmon"
                res["work_source"] = "presentmon"
        elif not res:
            raise BenchError("PresentMon recorded no frames. Try running this program as administrator.")
        else:
            res["work_source"] = "presentmon"
            ir = (sim or {}).get("FrameRate")
            if ir and res["avg_fps"] < 0.5 * ir:
                # PresentMon lost most of the frames (seen on 8 Dec: 6 fps recorded while iRacing drew 45):
                # score from iRacing's own counter. Its CPU time per frame then spans the lost frames too, so
                # the CPU and GPU times are left out rather than shown wrong
                ir_res = frames.from_sim(f"{stem}_sim.csv", window)
                if not ir_res:
                    raise BenchError("PresentMon missed most frames and iRacing's own frame rate couldn't be read.")
                ir_res.update(presentmon_avg_fps=res["avg_fps"], frametime_sd_ms=None, pct_below_target=None,
                              gpu_bound_pct=None, work_p99_ms=None, work_source=None)
                res = {**res, **ir_res}
                self.say(f"PresentMon missed frames, so this pass is scored from iRacing's own frame rate "
                         f"({res['avg_fps']:.1f} fps).")
        speed = frames.replay_speed(f"{stem}_sim.csv", window)
        if speed is not None:
            res["replay_speed"] = speed
            if speed < SLOW_REPLAY:
                self.say(f"The replay played at {speed:.0%} speed in this pass: iRacing slows replays when its main "
                         "thread is too busy, which makes the pass easier than real driving.")
        res.update(pc=sysmon.summarise(stem), iracing_counters=sim,
                   background=sysinfo.background(before, after, self.seconds + frames.SETTLE_S + 2, os.cpu_count() or 1))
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
            while self.more_if and len(passes) < self.max_passes and self.more_if(passes[-1]):
                i = len(passes) + 1
                self.say(f"Extra pass {i} ({self.seconds} s), as the last one was noisy...", step=f"pass{i}")
                passes.append(self.measured_pass(i))
        finally:
            self.restore()
        def med(k):
            vals = [p[k] for p in passes if p.get(k) is not None]
            return round(statistics.median(vals), 2) if vals else None
        result = {
            "app_version": __version__,
            "replay": self.replay_id,
            "scene": {k: self.scene.get(k) for k in ("id", "title", "track", "time", "weather", "cars")},
            "time_utc": datetime.now(timezone.utc).isoformat(timespec="seconds"),
            "nickname": self.nickname,
            "preset": presets.classify(self.settings),
            "base": self.base,
            "score": {k: med(k) for k in ("avg_fps", "low1_fps", "low01_fps", "cpu_ms", "gpu_ms")},
            "passes": passes,
            "settings": self.settings,
            "hardware_settings": self.user_hw,
            "display": self.user_display,
            "test_mode": self.test_mode,
            "test_standard": self.standard,
            "test_display": self.test_display,
            "fps_source": passes[0].get("fps_source", "presentmon"),
            "pc_name": account.pc_name(),
            "system": system,
            "iracing": {"version": system.get("iracing_version"), "cars_in_replay": self.cars},
            "run": {"passes": self.passes, "seconds": self.seconds, "warmup": self.warmup},
        }
        result.update(self.tags)
        try:
            result["timeline"] = timeline.build(self.work, passes)
        except Exception as e:      # the chart is extra; never lose the result over it
            self.say(f"Couldn't make the fps timeline: {e}")
        RESULTS.mkdir(parents=True, exist_ok=True)
        out = RESULTS / f"{started:%Y-%m-%d_%H%M%S}_{self.replay_id}_{result['preset']}.json"
        out.write_text(json.dumps(result, indent=1))
        result["_file"] = str(out)        # not saved in it: where it is, for the app
        try:
            result_bundle = bundle.write(out.with_suffix(".zip"), result, self.work, self.backup, self.ini_path,
                                         self.applied_ini)
            self.say(f"Analysis bundle saved: {result_bundle}")
        except Exception as e:      # the bundle is extra; never lose the result over it
            self.say(f"Couldn't write the analysis bundle: {e}")
        self.say(f"Done: {result['score']['avg_fps']} fps avg, {result['score']['low1_fps']} 1% low.",
                 done=True, result_file=str(out))
        return result


# ---------- changing the user's own iRacing settings (only when they confirm it) ----------
LAST_CHANGE = APPDATA / "last_settings_change.json"


# One writer at a time: a test putting its settings in (or the user's back), and the app changing the user's
# own settings, never read and write the same file at once (that would lose one of the two writes).
FILES = threading.RLock()
LOCK_WAIT_S = 15


@contextmanager
def own_files():
    if not FILES.acquire(timeout=LOCK_WAIT_S):
        raise BenchError("Your iRacing settings are busy: a test is using them right now. Nothing was changed. "
                         "Try again when it's done.")
    try:
        yield
    finally:
        FILES.release()


def _own_change_ok():
    if sim_running():
        raise BenchError("Close the iRacing sim first. It saves its own settings when it closes and would undo this.")
    if MARKER.exists() or unrestored():
        raise BenchError("A benchmark test hasn't finished putting your settings back yet.")


def _record_change(undo, backup, ini, extra):
    """Remember what a change did, value by value ({file: {"Section/key": [before, after]}}), so Undo can take
    back exactly that and nothing the person changed since."""
    LAST_CHANGE.write_text(json.dumps({"ini": str(ini), "backup": str(backup), "undo": undo,
                                       "time": f"{datetime.now():%Y-%m-%d %H:%M}", **extra}))


def change_own(changes, ini_path=None, expect=None):
    """Write {key: new value} to the user's own [Graphics Options], and to [Replay Graphics] for the keys that
    has, so replays look and run like driving; no display, screen, view angle or other section is touched.
    expect: {key: value the change was worked out from}; if the file no longer has those (changed in iRacing
    since), nothing is written. Backs the file up first; undo_own() takes the change back."""
    ini_path = Path(ini_path or default_path())
    with own_files():
        return _change_own(changes, ini_path, expect or {})


def _change_own(changes, ini_path, expect):
    _own_change_ok()
    now0 = Ini(ini_path).section(DRIVE)
    moved = [k for k, v in expect.items() if k in now0 and now0[k][0] != str(v)]
    if moved:
        raise BenchError("Your iRacing settings changed since these were worked out (" + ", ".join(moved[:5])
                         + (" and more" if len(moved) > 5 else "") + "). Nothing was changed: press Find "
                         "settings again.")
    keep_originals(ini_path)
    backup = BACKUPS / f"before_change_{datetime.now():%Y-%m-%d_%H%M%S}.ini"
    shutil.copy2(ini_path, backup)
    ini = Ini(ini_path)
    replay, drive = ini.section(REPLAY), ini.section(DRIVE)
    undo = {}
    for k, v in changes.items():
        for sec, have in ((DRIVE, drive), (REPLAY, replay)):
            if k in have and have[k][0] != str(v):
                undo[f"{sec}/{k}"] = [have[k][0], str(v)]
    for k, v in changes.items():
        if not ini.set(DRIVE, k, v):
            raise BenchError(f"{k} isn't in your iRacing settings file. Nothing was changed.")
        if k in replay:
            ini.set(REPLAY, k, v)
    ini.save()
    after = Ini(ini_path)
    now, now_r = after.section(DRIVE), after.section(REPLAY)
    bad = [k for k, v in changes.items()
           if now.get(k, ("",))[0] != str(v) or (k in replay and now_r.get(k, ("",))[0] != str(v))]
    if bad:
        copy_whole(backup, ini_path)
        raise BenchError("Couldn't write " + ", ".join(bad) + ". Nothing was changed.")
    _record_change({str(ini_path): undo}, backup, ini_path, {"changes": {k: str(v) for k, v in changes.items()}})
    # these are now the person's own choice, even where they match the last test's settings
    LAST_RUN.unlink(missing_ok=True)
    return backup


def replay_differences(ini_path):
    """{key: (replay value, in-car value)} for the replay settings that differ from in-car."""
    ini = Ini(ini_path)
    drive, replay = ini.section(DRIVE), ini.section(REPLAY)
    return {k: (v[0], drive[k][0]) for k, v in replay.items() if k in drive and drive[k][0] != v[0]}


def sync_replay(ini_paths):
    """Copy the in-car value of every replay setting into [Replay Graphics], in each file given that exists,
    so replays match driving 1-1. Backs each changed file up; undo_own() puts them all back.
    Returns {file: {key: (old replay value, new)}} for the files that changed."""
    with own_files():
        return _sync_replay(ini_paths)


def _sync_replay(ini_paths):
    _own_change_ok()
    ts = f"{datetime.now():%Y-%m-%d_%H%M%S}"
    changed, pairs = {}, []
    for path in (Path(p) for p in ini_paths):
        if not path.exists():
            continue
        diff = replay_differences(path)
        if not diff:
            continue
        keep_originals(path)
        backup = BACKUPS / f"before_sync_{path.stem}_{ts}.ini"
        shutil.copy2(path, backup)
        ini = Ini(path)
        for k, (_old, new) in diff.items():
            ini.set(REPLAY, k, new)
        ini.save()
        if replay_differences(path):
            copy_whole(backup, path)
            for b, live in pairs:
                copy_whole(b, live)
            raise BenchError(f"Couldn't write the replay settings in {path.name}. Nothing was changed.")
        pairs.append((str(backup), str(path)))
        changed[str(path)] = diff
    if pairs:
        undo = {f: {f"{REPLAY}/{k}": [o, n] for k, (o, n) in d.items()} for f, d in changed.items()}
        _record_change(undo, pairs[0][0], pairs[0][1], {"pairs": pairs})
    return changed


def _undo_plan(m):
    """{file: {"Section/key": [before, after]}} for a change record, old-style records included (those kept
    only the new values: the before values come from the backup taken just before the change)."""
    if "undo" in m:
        return m["undo"]
    plan = {}
    if m.get("pairs"):                                              # an old replay sync
        for b, live in m["pairs"]:
            before = Ini(b).section(REPLAY)
            plan[live] = {f"{REPLAY}/{k}": [before[k][0], n] for k, n in (m.get("changes") or {}).get(live, {}).items()
                          if k in before}
        return plan
    before = Ini(m["backup"])
    secs = {s: before.section(s) for s in (DRIVE, REPLAY)}
    plan[m["ini"]] = {f"{s}/{k}": [secs[s][k][0], str(n)] for k, n in (m.get("changes") or {}).items()
                      for s in (DRIVE, REPLAY) if k in secs[s]}
    return plan


def undo_own():
    """Take back the last change_own() or sync_replay(): each setting it changed goes back to what it was,
    unless the person has changed that setting again since (then theirs stays). Settings it didn't change are
    never touched. Returns the record, with "kept": {"Section/key": value now} for the ones left alone."""
    if not LAST_CHANGE.exists():
        raise BenchError("There's no settings change to undo.")
    with own_files():
        _own_change_ok()
        m = json.loads(LAST_CHANGE.read_text())
        plan = _undo_plan(m)
        kept = {}
        for path, keys in plan.items():
            if not Path(path).exists():
                continue
            ini = Ini(path)
            secs = {s: ini.section(s) for s in (DRIVE, REPLAY)}
            ts = f"{datetime.now():%Y-%m-%d_%H%M%S}"
            shutil.copy2(path, BACKUPS / f"before_undo_{Path(path).stem}_{ts}.ini")
            for sk, (old, new) in keys.items():
                sec, k = sk.split("/", 1)
                now = secs.get(sec, {}).get(k, (None,))[0]
                if now == new:
                    ini.set(sec, k, old)
                elif now is not None and now != old:
                    kept[sk if len(plan) == 1 else f"{Path(path).name}: {sk}"] = now
            ini.save()
        LAST_CHANGE.unlink()
        return {**m, "kept": kept}


def standard_for(width, height, monitors=1):
    """The standard screen test with this window size and number of screens, or None. Own screens of
    7680x1440 over 3 screens are Triples 1440p, whatever the view angle."""
    for key, (_label, w, h, n, _fov) in STANDARDS.items():
        if (width, height, monitors or 1) == (w, h, n):
            return key
    return None


def own_standard(ini_path=None):
    """The standard screen test the user's own screens match, or None."""
    try:
        d = Ini(Path(ini_path or default_path())).display()
    except OSError:
        return None
    return standard_for(d["width"], d["height"], d["monitors"])


def own_screens(ini_path=None):
    """(short label, longer note) describing the user's own screen setup, e.g. ('7680x1440, 3 screens', ...)."""
    ini_path = Path(ini_path or default_path())
    try:
        d = Ini(ini_path).display()
    except OSError:
        return "", ""
    fov = ""
    try:
        v = Ini(ini_path.parent / "app.ini").section("View").get("drivingCamFOV", ("",))[0]
        fov = f"{float(v):.0f}° view" if v else ""
    except (OSError, ValueError):
        pass
    n = d["monitors"]
    short = f"{d['width']}x{d['height']}" + (f", {n} screens" if n > 1 else "")
    long = ", ".join(x for x in (short, "fullscreen" if d["fullscreen"] else "windowed", fov) if x)
    return short, long
