"""Read and change iRacing's rendererDX11Monitor.ini while keeping its layout and comments.

iRacing uses [Graphics Options] when driving and [Replay Graphics] when watching a replay, so
benchmark settings are written to both. Only keys that already exist are changed.
"""
import os
import re
import shutil
import time
from pathlib import Path

LINE = re.compile(r"^(\s*)([A-Za-z0-9_]+)(\s*=\s*)([^;\r\n]*?)(\s*;.*)?$")
DRIVE, REPLAY, USER = "Graphics Options", "Replay Graphics", "User Options"
# Options the benchmark controls. Display, monitor layout and UI keys stay as the user has them.
CONTROLLED = (DRIVE, REPLAY)
SKIP_KEYS = {"UIScale", "Version", "AutoCfgCompleted"}
# Forced for every run so results are comparable (and so focus changes can't lower fps).
FORCED = {USER: {"reduceFramerate_WhenFocusLost": "0"}}


INI_NAME = "rendererDX11Monitor.ini"
_CHOSEN = Path(os.environ.get("LOCALAPPDATA", Path.home())) / "irbench" / "iracing_folder.txt"


def _swap_in(tmp, dst):
    """Move a finished temp file over dst in one step, so dst is always either the old file or the new one,
    never half-written. Windows refuses for a moment while another program has the file open: retry."""
    try:
        for attempt in range(10):
            try:
                os.replace(tmp, dst)
                return
            except PermissionError:
                if attempt == 9:
                    raise
                time.sleep(0.2)
    finally:
        Path(tmp).unlink(missing_ok=True)


def _tmp_for(dst):
    dst = Path(dst)
    return dst.with_name(f".{dst.name}.irbench-{os.getpid()}.tmp")


def write_whole(path, data):
    """Write bytes to path all-or-nothing (a crash or power cut mid-write leaves the old file)."""
    tmp = _tmp_for(path)
    try:
        tmp.write_bytes(data)
    except OSError:
        tmp.unlink(missing_ok=True)
        raise
    _swap_in(tmp, path)


def copy_whole(src, dst):
    """shutil.copy2, but all-or-nothing like write_whole."""
    tmp = _tmp_for(dst)
    try:
        shutil.copy2(src, tmp)
    except OSError:
        tmp.unlink(missing_ok=True)
        raise
    _swap_in(tmp, dst)


def _known_documents():
    """The Documents folder as Windows (and iRacing) sees it, which follows OneDrive or a moved folder."""
    try:
        import ctypes
        from ctypes import wintypes

        class GUID(ctypes.Structure):
            _fields_ = [("a", wintypes.DWORD), ("b", wintypes.WORD), ("c", wintypes.WORD), ("d", ctypes.c_ubyte * 8)]
        docs = GUID(0xFDD39AD0, 0x238F, 0x46AF, (ctypes.c_ubyte * 8)(0xAD, 0xB4, 0x6C, 0x85, 0x48, 0x03, 0x69, 0xC7))
        out = ctypes.c_wchar_p()
        if ctypes.windll.shell32.SHGetKnownFolderPath(ctypes.byref(docs), 0, None, ctypes.byref(out)) == 0:
            path = out.value
            ctypes.windll.ole32.CoTaskMemFree(out)
            return Path(path)
    except Exception:
        pass
    return None


def _candidates():
    home = Path.home()
    out = [_known_documents(), home / "Documents"]
    for var in ("OneDrive", "OneDriveConsumer", "OneDriveCommercial"):
        if os.environ.get(var):
            out.append(Path(os.environ[var]) / "Documents")
    out += sorted(home.glob("OneDrive*/Documents"))
    seen, uniq = set(), []
    for d in out:
        if d and str(d).lower() not in seen:
            seen.add(str(d).lower())
            uniq.append(d / "iRacing")
    return uniq


def chosen_folder():
    """The iRacing folder the person picked by hand, if any."""
    try:
        d = Path(_CHOSEN.read_text(encoding="utf-8").strip())
        return d if (d / INI_NAME).exists() else None
    except OSError:
        return None


def choose_folder(folder):
    """Remember a hand-picked iRacing folder (the one holding rendererDX11Monitor.ini)."""
    folder = Path(folder)
    if not (folder / INI_NAME).exists():
        raise FileNotFoundError(f"There's no {INI_NAME} in {folder}")
    _CHOSEN.parent.mkdir(parents=True, exist_ok=True)
    _CHOSEN.write_text(str(folder), encoding="utf-8")


def iracing_folder():
    """iRacing's folder in Documents: a hand-picked one first, then wherever Windows says Documents is
    (OneDrive included), then the usual places."""
    picked = chosen_folder()
    if picked:
        return picked
    cands = _candidates()
    for d in cands:
        if (d / INI_NAME).exists():
            return d
    for d in cands:
        if d.is_dir():
            return d
    return cands[0]


def found():
    return (iracing_folder() / INI_NAME).exists()


def default_path():
    return iracing_folder() / INI_NAME


class Ini:
    def __init__(self, path):
        self.path = Path(path)
        self.lines = self.path.read_bytes().decode("utf-8", errors="surrogateescape").splitlines(keepends=True)

    def _iter(self):
        cur = None
        for i, ln in enumerate(self.lines):
            s = ln.strip()
            if s.startswith("[") and s.endswith("]"):
                cur = s[1:-1]
                continue
            m = LINE.match(ln.rstrip("\r\n"))
            if cur and m:
                yield cur, i, m

    def section(self, name):
        """{key: (value, comment)} for one section."""
        return {m.group(2): (m.group(4).strip(), (m.group(5) or "").strip().lstrip(";").strip())
                for sec, _, m in self._iter() if sec == name}

    def options(self):
        """The editable benchmark options: [Graphics Options] keys with value and description."""
        return {k: v for k, v in self.section(DRIVE).items() if k not in SKIP_KEYS}

    def set(self, section, key, value):
        for sec, i, m in self._iter():
            if sec == section and m.group(2) == key:
                end = self.lines[i][len(self.lines[i].rstrip("\r\n")):]
                newval, tail = str(value), m.group(5) or ""
                if newval == m.group(4):
                    return True
                if tail:                                  # keep the comment column (and its tab) where it was
                    comment = tail.lstrip()
                    ws = tail[: len(tail) - len(comment)]
                    tabs = ws[len(ws.rstrip("\t")):]
                    width = len(m.group(4)) + len(ws) - len(tabs)
                    tail = " " * max(1, width - len(newval)) + tabs + comment
                self.lines[i] = f"{m.group(1)}{key}{m.group(3)}{newval}{tail}{end}"
                return True
        return False

    def put(self, section, key, value):
        """Like set, but adds the key (and the section) when the file doesn't have it yet. True if it was added."""
        if self.set(section, key, value):
            return False
        nl = "\r\n" if self.lines and self.lines[0].endswith("\r\n") else "\n"
        last = max((i for sec, i, _ in self._iter() if sec == section), default=None)
        if last is None:
            last = next((i for i, ln in enumerate(self.lines) if ln.strip() == f"[{section}]"), None)
        if last is None:
            if self.lines and not self.lines[-1].endswith(("\n", "\r")):
                self.lines[-1] += nl
            self.lines += [nl, f"[{section}]{nl}"]
            last = len(self.lines) - 1
        self.lines.insert(last + 1, f"{key}={value}{nl}")
        return True

    def apply(self, settings):
        """Write {key: value} to both the driving and replay sections, plus the forced options."""
        missing = []
        for k, v in settings.items():
            hit = [self.set(sec, k, v) for sec in CONTROLLED]
            if not any(hit):
                missing.append(k)
        for sec, kv in FORCED.items():
            for k, v in kv.items():
                self.set(sec, k, v)
        return missing

    def save(self, path=None):
        write_whole(Path(path or self.path), "".join(self.lines).encode("utf-8", errors="surrogateescape"))

    def display(self):
        d, m = self.section("Display"), self.section("MonitorSetup")
        g = lambda s, k: s.get(k, ("", ""))[0]
        full = g(d, "fullScreen") == "1"
        return {
            "fullscreen": full,
            "width": int(float(g(d, "fullScreenWidth" if full else "windowedWidth") or 0)),
            "height": int(float(g(d, "fullScreenHeight" if full else "windowedHeight") or 0)),
            "monitors": int(float(g(m, "NumMonitors") or 1)),
            "render_view_per_monitor": g(m, "RenderViewPerMonitor"),
            "smp_surround": g(m, "EnableSMPSurround"),
            "hdr": g(d, "HDRFormat"),
        }
