"""Who is running the benchmark, kept on this PC: nickname, this PC's name, and the Discord sign-in."""
import json
import os
from pathlib import Path

FILE = Path(os.environ.get("LOCALAPPDATA", Path.home())) / "irbench" / "account.json"


def load():
    try:
        d = json.loads(FILE.read_text(encoding="utf-8"))
        return d if isinstance(d, dict) else {}
    except (OSError, ValueError):
        return {}


def save(**changes):
    d = load()
    d.update(changes)
    FILE.parent.mkdir(parents=True, exist_ok=True)
    FILE.write_text(json.dumps(d, indent=1), encoding="utf-8")
    return d


def pc_name():
    return (load().get("pc_name") or os.environ.get("COMPUTERNAME") or "This PC").strip()[:32]


def nickname():
    return (load().get("nickname") or "").strip()[:32]


def discord():
    """{"id", "name", "avatar_url", "token"} once signed in, else None."""
    d = load().get("discord")
    return d if isinstance(d, dict) and d.get("token") else None


def for_submit():
    """What a submission carries about the account."""
    out = {"pc_name": pc_name()}
    dc = discord()
    if dc:
        out["token"] = dc["token"]
    return out
