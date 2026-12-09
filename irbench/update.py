"""Updates the app from its GitHub releases.

On start the app asks GitHub for the latest release. If it's newer, the header shows an Update button. Clicking it
downloads the app-only zip, unpacks it next to the app's data, then a small PowerShell helper waits for the app to
close, swaps the program files (keeping the old ones until the copy has worked) and starts the new version.
Only the app's own folder changes: results, settings, sign-in and replays live elsewhere (or are not in the zip).
"""
import json
import os
import re
import shutil
import subprocess
import sys
import urllib.request
import zipfile
from pathlib import Path

REPO = "stevencase243/iracing-benchmark"
API = f"https://api.github.com/repos/{REPO}/releases/latest"
ASSET = "iRacingBenchmark-app-only.zip"
EXE = "iRacingBenchmark.exe"
HEADERS = {"User-Agent": "iRacingBenchmark-updater", "Accept": "application/vnd.github+json"}
WORK = Path(os.environ.get("LOCALAPPDATA", Path.home())) / "irbench" / "update"


def version_tuple(v):
    """'v0.6.2' -> (0, 6, 2); anything unreadable sorts lowest."""
    nums = re.findall(r"\d+", str(v or ""))
    return tuple(int(n) for n in nums[:4]) or (0,)


def newer(latest, current):
    return version_tuple(latest) > version_tuple(current)


def app_dir():
    """The folder the running exe lives in, or None when running from source (nothing to update then)."""
    return Path(sys.executable).resolve().parent if getattr(sys, "frozen", False) else None


def summary(body, limit=6):
    """The newest release's own bullet points from its notes ('## Recent changes', first version block)."""
    text = (body or "").split("## Recent changes", 1)[-1]
    lines, started = [], False
    for ln in text.splitlines():
        s = ln.strip()
        if s.startswith("**v"):
            if started:
                break
            started = True
            continue
        if started and s.startswith("- "):
            lines.append(re.sub(r"\*\*(.*?)\*\*", r"\1", s[2:]))
    return lines[:limit]


SEEN = WORK.parent / "last_version.txt"
RELEASES = f"https://api.github.com/repos/{REPO}/releases?per_page=50"


def just_updated(current):
    """The version the user had before, if this is the first start after updating; else None.
    Remembers `current` for next time. Copies from before 0.6.5 never wrote the file, so then the helper's
    log saying it just updated to this version is the sign (the old version itself isn't known)."""
    prev = None
    try:
        prev = SEEN.read_text().strip() or None
    except OSError:
        log = WORK / "update.log"
        try:
            last = [ln for ln in log.read_text(errors="replace").splitlines() if ln.strip()][-1]
            if last.endswith(f"Updated to {current}"):
                prev = "?"
        except (OSError, IndexError):
            pass
    try:
        SEEN.parent.mkdir(parents=True, exist_ok=True)
        SEEN.write_text(current)
    except OSError:
        pass
    if prev == "?" or (prev and newer(current, prev)):
        return prev
    return None


def changes_since(prev, current, releases):
    """[(version, [bullets], page)] for every release after `prev` up to `current`, newest first. With prev '?'
    (not known), only `current` itself."""
    out = []
    for rel in releases:
        tag = rel.get("tag_name", "")
        if rel.get("draft") or rel.get("prerelease") or newer(tag, current):
            continue
        if prev == "?" and version_tuple(tag) != version_tuple(current):
            continue
        if prev != "?" and not newer(tag, prev):
            continue
        out.append((tag.lstrip("v"), summary(rel.get("body"), limit=20), rel.get("html_url")))
    out.sort(key=lambda x: version_tuple(x[0]), reverse=True)
    return out


def fetch_changes(prev, current, timeout=10):
    req = urllib.request.Request(RELEASES, headers=HEADERS)
    with urllib.request.urlopen(req, timeout=timeout) as r:
        return changes_since(prev, current, json.loads(r.read().decode()))


def check(current, timeout=10):
    """The latest release if it's newer than `current`: {'version','url','size','notes'}; else None."""
    req = urllib.request.Request(API, headers=HEADERS)
    with urllib.request.urlopen(req, timeout=timeout) as r:
        rel = json.loads(r.read().decode())
    if rel.get("draft") or rel.get("prerelease"):
        return None
    tag = rel.get("tag_name", "")
    asset = next((a for a in rel.get("assets", []) if a.get("name") == ASSET), None)
    if not asset or not newer(tag, current):
        return None
    return {"version": tag.lstrip("v"), "url": asset["browser_download_url"], "size": asset.get("size") or 0,
            "notes": summary(rel.get("body")), "page": rel.get("html_url")}


def download(info, progress=None):
    """Download and unpack the release; returns the unpacked app folder (holding iRacingBenchmark.exe)."""
    WORK.mkdir(parents=True, exist_ok=True)
    zpath = WORK / f"{info['version']}.zip"
    req = urllib.request.Request(info["url"], headers={"User-Agent": HEADERS["User-Agent"]})
    with urllib.request.urlopen(req, timeout=60) as r, open(zpath, "wb") as f:
        total = int(r.headers.get("Content-Length") or info.get("size") or 0)
        done = 0
        while True:
            chunk = r.read(1 << 16)
            if not chunk:
                break
            f.write(chunk)
            done += len(chunk)
            if progress and total:
                progress(done / total)
    if info.get("size") and zpath.stat().st_size != info["size"]:
        raise OSError("The download was incomplete. Try again.")
    out = WORK / info["version"]
    shutil.rmtree(out, ignore_errors=True)
    with zipfile.ZipFile(zpath) as z:
        z.extractall(out)              # extractall drops '..' and absolute parts of names
    zpath.unlink(missing_ok=True)
    found = next(iter(out.rglob(EXE)), None)
    if not found or not (found.parent / "_internal").is_dir():
        raise OSError("The download doesn't look like the app. Nothing was changed.")
    return found.parent


HELPER = r"""
$ErrorActionPreference = 'Stop'
$log = Join-Path '{work}' 'update.log'
function Note($t) {{ Add-Content -Path $log -Value ("[" + (Get-Date -Format s) + "] " + $t) }}
try {{ Wait-Process -Id {pid} -Timeout 60 -ErrorAction SilentlyContinue }} catch {{}}
Start-Sleep -Milliseconds 500
$app = '{app}'; $new = '{new}'
$old = Join-Path $app '_internal.old'
try {{
    if (Test-Path $old) {{ Remove-Item $old -Recurse -Force }}
    Rename-Item (Join-Path $app '_internal') '_internal.old'
    Copy-Item (Join-Path $app '{exe}') (Join-Path $app '{exe}.old') -Force
    Copy-Item (Join-Path $new '*') $app -Recurse -Force
    Remove-Item $old -Recurse -Force
    Remove-Item (Join-Path $app '{exe}.old') -Force
    Remove-Item (Split-Path $new -Parent) -Recurse -Force -ErrorAction SilentlyContinue
    Note 'Updated to {ver}'
}} catch {{
    Note ('Update failed, putting the old version back: ' + $_)
    if (Test-Path $old) {{
        if (Test-Path (Join-Path $app '_internal')) {{ Remove-Item (Join-Path $app '_internal') -Recurse -Force }}
        Rename-Item $old '_internal'
    }}
    if (Test-Path (Join-Path $app '{exe}.old')) {{ Move-Item (Join-Path $app '{exe}.old') (Join-Path $app '{exe}') -Force }}
}}
Start-Process -FilePath (Join-Path $app '{exe}') -WorkingDirectory $app
"""


def apply_and_restart(new_dir, version):
    """Start the helper that swaps the files once this process has exited. The caller then closes the app."""
    app = app_dir()
    if not app:
        raise OSError("Updating only works in the packaged app.")
    q = lambda p: str(p).replace("'", "''")
    script = WORK / "apply_update.ps1"
    script.write_text(HELPER.format(work=q(WORK), pid=os.getpid(), app=q(app), new=q(new_dir), exe=EXE,
                                    ver=version), encoding="utf-8")
    cmd = ["powershell", "-NoProfile", "-ExecutionPolicy", "Bypass", "-WindowStyle", "Hidden", "-File", str(script)]
    flags = subprocess.CREATE_NEW_PROCESS_GROUP | subprocess.CREATE_NO_WINDOW   # PowerShell won't run detached
    try:        # outlive this process even when it was started inside a job that closes its children with it
        subprocess.Popen(cmd, creationflags=flags | subprocess.CREATE_BREAKAWAY_FROM_JOB, close_fds=True)
    except OSError:
        subprocess.Popen(cmd, creationflags=flags, close_fds=True)
