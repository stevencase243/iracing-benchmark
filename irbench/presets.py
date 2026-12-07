"""Benchmark presets. Each is a full {option: value} dict for [Graphics Options] / [Replay Graphics].
Hardware-specific options (video/system memory, multi-GPU, VR mode) are never part of a preset:
the user's own values are kept for those."""
import json
from pathlib import Path

DIR = Path(__file__).resolve().parent / "presets"
ORDER = ["low", "medium", "high", "highest"]
OLD = {"race": "medium", "vr": "medium"}        # earlier names


def load(key):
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
