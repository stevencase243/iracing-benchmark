"""Benchmark scenes: one replay each, like 3DMark's tests.

The list comes from the leaderboard ("Scenes" tab of its Google Sheet, served by the Apps Script) so new
scenes can be added without a new app. It's cached on this PC, and the two built-in Daytona scenes are
always there even offline.

A scene's replay is copied from the package's `replays` folder when it's there, otherwise downloaded from
Google Drive (anyone-with-the-link file), and checked by SHA-256 before iRacing gets it."""
import hashlib
import json
import os
import re
import shutil
import sys
import urllib.request
from pathlib import Path

from . import upload

APPDATA = Path(os.environ.get("LOCALAPPDATA", Path.home())) / "irbench"
CACHE = APPDATA / "scenes.json"
ICON_CACHE = APPDATA / "scene_icons"
ASSETS = Path(__file__).resolve().parent / "assets"

# fields a scene has; the Sheet uses the same names as column headers
FIELDS = ("id", "title", "short", "track", "time", "weather", "cars", "file", "size", "sha256", "drive_id",
          "icon_drive_id", "start_frame", "car_number", "time_of_day", "precipitation", "active", "order")

BUILTIN = [
    {"id": "daytona-night-rain-v1", "title": "iRacing Benchmark - Daytona Night Rain", "short": "Daytona night rain",
     "track": "Daytona International Speedway", "time": "Night", "weather": "Rain", "cars": 60,
     "file": "iRacing Benchmark - Daytona Night Rain.rpy", "size": 317437024,
     "sha256": "1847e2c9243426ab603a3d97663c2d82a842f127b6760a5d40a4d8890b93d87d",
     "start_frame": 52, "car_number": 64, "time_of_day": "12:00 am", "precipitation": "34 %", "order": 1},
    {"id": "daytona-night-dry-v1", "title": "iRacing Benchmark - Daytona Night Dry", "short": "Daytona night dry",
     "track": "Daytona International Speedway", "time": "Night", "weather": "Dry", "cars": 60,
     "file": "iRacing Benchmark - Daytona Night Dry.rpy", "size": 225021988,
     "sha256": "dc3ea3902e045cadd71e507194164aadc9cb25565d11a44ec9e51436f522d645",
     "start_frame": 0, "car_number": 64, "time_of_day": "12:00 am", "precipitation": "0 %", "order": 2},
]
MATCH_KEYS = ("track", "time_of_day", "precipitation", "car_number")


def _clean(s):
    s = {k: s.get(k, "") for k in FIELDS if k in s}
    for k in ("cars", "size", "start_frame", "car_number", "order"):
        try:
            s[k] = int(float(str(s.get(k) or 0).replace(",", "")))
        except (TypeError, ValueError):
            s[k] = 0
    for k in ("id", "title", "short", "track", "time", "weather", "file", "sha256", "drive_id", "icon_drive_id",
              "time_of_day", "precipitation"):
        s[k] = str(s.get(k, "") or "").strip()
    a = str(s.get("active", "yes")).strip().lower()
    s["active"] = a not in ("no", "false", "0", "hide", "off")
    s["short"] = s["short"] or s["title"].replace("iRacing Benchmark - ", "")
    return s


def _fetch_remote():
    if not upload.SUBMIT_URL:
        return None
    with urllib.request.urlopen(upload.SUBMIT_URL + "?scenes=1", timeout=8) as r:
        data = json.loads(r.read().decode())
    return data.get("scenes") if isinstance(data, dict) else None


def load(refresh=True):
    """All active scenes, in order. Built-ins first unless the Sheet overrides or hides them."""
    remote = None
    if refresh:
        try:
            remote = _fetch_remote()
            if remote is not None:
                APPDATA.mkdir(parents=True, exist_ok=True)
                CACHE.write_text(json.dumps(remote))
        except Exception:           # offline or the leaderboard is down: use the cached list
            remote = None
    if remote is None and CACHE.exists():
        try:
            remote = json.loads(CACHE.read_text())
        except ValueError:
            remote = None
    scenes = {s["id"]: _clean(s) for s in BUILTIN}
    for s in remote or []:
        sid = str(s.get("id", "")).strip() if isinstance(s, dict) else ""
        if not sid:
            continue
        given = {k: v for k, v in s.items() if v not in ("", None)}     # blank Sheet cells keep the built-in value
        scenes[sid] = _clean({**scenes.get(sid, {}), **given})
    out = [s for s in scenes.values() if s.get("active", True) and s.get("file") and s.get("sha256")]
    return sorted(out, key=lambda s: (s.get("order") or 999, s["title"]))


def _norm(v):
    """Compare loosely: '12:00 am' = '12:00:00 AM', '34 %' = '34%' = '34.00%'."""
    s = re.sub(r"^(\d+:\d\d):\d\d", r"\1", str(v).lower().replace(" ", "").replace("%", ""))
    try:
        return format(float(s), "g")
    except ValueError:
        return s


def match(scenes, got):
    """The scene whose replay is loaded in iRacing, from the session info."""
    for s in scenes:
        if all(_norm(s.get(k)) == _norm(got.get(k)) for k in MATCH_KEYS):
            return s
    return None


# ---------- icons ----------
def icon_path(scene):
    """A local PNG for the scene's tile: bundled, cached, downloaded from Drive, or the plain app icon."""
    p = ASSETS / "scenes" / f"{scene['id']}.png"
    if p.exists():
        return p
    c = ICON_CACHE / f"{scene['id']}.png"
    if c.exists():
        return c
    if scene.get("icon_drive_id"):
        try:
            ICON_CACHE.mkdir(parents=True, exist_ok=True)
            _download(scene["icon_drive_id"], c.with_suffix(".part"))
            os.replace(c.with_suffix(".part"), c)
            return c
        except Exception:
            pass
    return ASSETS / "icon_256.png"


# ---------- replay files ----------
def package_folder():
    """The `replays` folder beside the app (the .exe, or the project folder when run from source)."""
    base = Path(sys.executable).parent if getattr(sys, "frozen", False) else Path(__file__).resolve().parent.parent
    return base / "replays"


def folder():
    from .inifile import iracing_folder
    return iracing_folder() / "replay"


def present(scene):
    f = folder() / scene["file"]
    return f.exists() and f.stat().st_size == scene["size"]


def _sha(path):
    h = hashlib.sha256()
    with open(path, "rb") as f:
        while chunk := f.read(4 << 20):
            h.update(chunk)
    return h.hexdigest()


def _download(drive_id, dest, size=0, say=None, stop=None):
    url = f"https://drive.usercontent.google.com/download?id={drive_id}&export=download&confirm=t"
    req = urllib.request.Request(url, headers={"User-Agent": "iRacingBenchmark"})
    with urllib.request.urlopen(req, timeout=60) as r, open(dest, "wb") as out:
        if "text/html" in (r.headers.get("Content-Type") or ""):
            raise OSError("Google Drive didn't hand out the file (is it shared as 'anyone with the link'?)")
        done, last = 0, -1
        while chunk := r.read(1 << 20):
            if stop and stop():
                raise InterruptedError()
            out.write(chunk)
            done += len(chunk)
            if say and size:
                pct = done * 100 // size
                if pct // 5 != last:
                    last = pct // 5
                    say(f"Downloading the replay: {pct}%", progress=pct / 100)


def ensure(scene, say=print, stop=None):
    """Put the scene's replay in iRacing's replay folder. Returns True when it's there."""
    folder().mkdir(parents=True, exist_ok=True)
    dest = folder() / scene["file"]
    if present(scene):
        return True
    tmp = dest.with_suffix(".part")
    src = package_folder() / scene["file"]
    try:
        if src.exists():
            say(f"Copying '{scene['file']}' into your iRacing replay folder ({scene['size'] / 2**20:.0f} MB)...")
            shutil.copyfile(src, tmp)
        elif scene.get("drive_id"):
            say(f"Downloading the '{scene['short']}' replay ({scene['size'] / 2**20:.0f} MB, only the first time)...")
            _download(scene["drive_id"], tmp, scene["size"], say, stop)
        else:
            say(f"The '{scene['short']}' replay isn't in the package and has no download link.")
            return False
    except InterruptedError:
        tmp.unlink(missing_ok=True)
        return False
    except OSError as e:
        tmp.unlink(missing_ok=True)
        say(f"Couldn't get the '{scene['short']}' replay: {e}")
        return False
    if _sha(tmp) != scene["sha256"]:
        tmp.unlink(missing_ok=True)
        say(f"The '{scene['short']}' replay came out damaged. Please try again.")
        return False
    os.replace(tmp, dest)
    say(f"Saved {dest}")
    return True
