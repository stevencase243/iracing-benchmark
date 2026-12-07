"""Benchmark presets. Each is a full {option: value} dict for [Graphics Options] / [Replay Graphics].
Hardware-specific options (video/system memory, multi-GPU, VR mode) are never part of a preset:
the user's own values are kept for those."""
import json
from pathlib import Path

DIR = Path(__file__).resolve().parent / "presets"
ORDER = ["low", "medium", "high", "highest"]
OLD = {"race": "medium", "vr": "medium"}        # earlier names


MINE = "mine"            # "My settings": the user's own current iRacing graphics settings, read from their file


def mine(ini_path=None):
    """The user's own graphics settings as a starting point. Only reads their settings file; never writes it.
    Options their file doesn't have keep the Medium value."""
    from . import inifile
    settings = dict(load("medium")["settings"])
    try:
        own = inifile.Ini(ini_path or inifile.default_path()).section(inifile.DRIVE)
    except OSError:
        own = {}
    for k in settings:
        if k in own and own[k][0] != "":
            settings[k] = own[k][0]
    return {"key": MINE, "name": "My settings", "settings": settings,
            "description": "Your own iRacing graphics settings as they are now. Change any of them to see what helps; "
                           "your own file is put back after every run."}


def load(key, ini_path=None):
    if key == MINE:
        return mine(ini_path)
    key = OLD.get(key, key)
    p = json.loads((DIR / f"{key}.json").read_text())
    settings = dict(load(p["base"])["settings"]) if p.get("base") else {}
    settings.update(p["settings"])
    return {"key": key, "name": p["name"], "description": p.get("description", ""), "settings": settings}


def all_presets():
    return [load(k) for k in ORDER]


def classify(settings):
    """Name of the preset these settings match exactly, else 'Custom'."""
    for p in all_presets():
        if all(str(settings.get(k)) == str(v) for k, v in p["settings"].items()):
            return p["name"]
    return "Custom"
