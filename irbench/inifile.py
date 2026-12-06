"""Read and change iRacing's rendererDX11Monitor.ini while keeping its layout and comments.

iRacing uses [Graphics Options] when driving and [Replay Graphics] when watching a replay, so
benchmark settings are written to both. Only keys that already exist are changed.
"""
import re
from pathlib import Path

LINE = re.compile(r"^(\s*)([A-Za-z0-9_]+)(\s*=\s*)([^;\r\n]*?)(\s*;.*)?$")
DRIVE, REPLAY, USER = "Graphics Options", "Replay Graphics", "User Options"
# Options the benchmark controls. Display, monitor layout and UI keys stay as the user has them.
CONTROLLED = (DRIVE, REPLAY)
SKIP_KEYS = {"UIScale", "Version", "AutoCfgCompleted"}
# Forced for every run so results are comparable (and so focus changes can't lower fps).
FORCED = {USER: {"reduceFramerate_WhenFocusLost": "0"}}


def default_path():
    return Path.home() / "Documents" / "iRacing" / "rendererDX11Monitor.ini"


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
        Path(path or self.path).write_bytes("".join(self.lines).encode("utf-8", errors="surrogateescape"))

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
