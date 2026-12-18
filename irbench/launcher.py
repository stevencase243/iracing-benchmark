"""Press Launch on a replay in the iRacing app, so a sweep can restart the sim between settings without
anyone clicking.

It goes through Windows UI Automation, the accessibility interface screen readers use: it finds the app's
window, the replay's row by its file name and the row's Launch link, and invokes it. The iRacing app does
everything else (sign-in, anti-cheat, starting the sim). Nothing here touches the sim itself."""
import ctypes
import os
import re
import subprocess
import time
import winreg
from pathlib import Path

UI_EXE = "iRacingUI.exe"
WINDOW_NAME = "iRacing"
NO_WINDOW = 0x08000000

# UI Automation control type ids -> the names Windows gives them
CONTROL_TYPES = {50000: "Button", 50002: "CheckBox", 50003: "ComboBox", 50004: "Edit", 50005: "Hyperlink",
                 50006: "Image", 50007: "ListItem", 50008: "List", 50010: "MenuBar", 50011: "MenuItem",
                 50018: "Tab", 50019: "TabItem", 50020: "Text", 50025: "Custom", 50026: "Group",
                 50028: "DataGrid", 50029: "DataItem", 50030: "Document", 50032: "Window", 50033: "Pane",
                 50036: "Table"}
INVOKE_PATTERN = 10000
SCOPE_CHILDREN, SCOPE_DESCENDANTS = 2, 4


def find_launch_index(nodes, replay_file):
    """Index of the Launch link in the row of `replay_file`, or None. `nodes` is the app's accessibility
    tree in document order as (name, control type) pairs. The link's name carries a hidden icon character,
    so only its letters are compared; the search stops at the next replay row."""
    start = next((i for i, (name, _t) in enumerate(nodes) if name == replay_file), None)
    if start is None:
        return None
    for i in range(start + 1, len(nodes)):
        name, ctype = nodes[i]
        if name.endswith(".rpy") and name != replay_file:
            return None
        if ctype.endswith("Hyperlink") and re.sub("[^A-Za-z]", "", name) == "Launch":
            return i
    return None


def find_iracing_ui():
    """Path of iRacingUI.exe: from the iracing:// link handler iRacing registers (it can live on any drive),
    else the Program Files folders."""
    try:
        cmd = winreg.QueryValue(winreg.HKEY_CLASSES_ROOT, r"iracing\shell\open\command")
        m = re.match(r'\s*"([^"]+\.exe)"', cmd) or re.match(r"\s*(\S+\.exe)", cmd, re.I)
        if m:
            return Path(m.group(1))
    except OSError:
        pass
    for base in (os.environ.get("ProgramFiles(x86)", r"C:\Program Files (x86)"), os.environ.get("ProgramFiles", "")):
        exe = Path(base) / "iRacing" / "ui" / UI_EXE
        if exe.exists():
            return exe
    return None


def _ui_running():
    out = subprocess.run(["tasklist", "/FI", f"IMAGENAME eq {UI_EXE}"], capture_output=True, text=True,
                         creationflags=NO_WINDOW).stdout
    return UI_EXE.lower() in out.lower()


UPDATER_EXE = "iRacingUpdater.exe"


def updating():
    """While iRacing's updater runs: its window title ("40% Installed - iRacing.com Updater"), else None."""
    try:
        out = subprocess.run(["tasklist", "/v", "/fo", "csv", "/nh", "/fi", f"IMAGENAME eq {UPDATER_EXE}"],
                             capture_output=True, text=True, creationflags=NO_WINDOW).stdout
    except OSError:
        return None
    for line in out.splitlines():
        cols = [c.strip('"') for c in line.split('","')]
        if cols and cols[0].lower() == UPDATER_EXE.lower():
            title = cols[-1].strip('"')
            return title if title and title != "N/A" else "iRacing.com Updater"
    return None


def update_text(title):
    """'iRacing is updating (52% installed).' from the updater's window title."""
    m = re.search(r"(\d+%\s*\w+)", title or "")
    return f"iRacing is updating ({m.group(1).lower()})." if m else "iRacing is updating."


COLD_START_S = 240.0     # starting the iRacing app and signing in can take minutes


def press_launch(replay_file, timeout=60.0, say=print):
    """Invoke Launch on `replay_file`'s row in the iRacing app, starting the app and opening its Replays page
    if needed. Returns True once Launch was invoked; otherwise says why and returns False."""
    try:
        uia, U = _uia()
    except (OSError, ImportError) as e:
        say(f"Couldn't press Launch for you: Windows UI Automation isn't available ({e}).")
        return False
    if not _ui_running():
        exe = find_iracing_ui()
        if not exe:
            say("Couldn't press Launch for you: the iRacing app isn't installed where Windows says it is.")
            return False
        say("Starting the iRacing app...")
        subprocess.Popen(["explorer.exe", str(exe)], creationflags=NO_WINDOW)   # as the normal user
        timeout = max(timeout, COLD_START_S)
    t0 = time.time()
    replays_at, seen_window, seen_page, restored = None, False, False, False
    while time.time() - t0 < timeout:
        if updating():          # iRacing closed its app to update: the caller waits, then asks again
            say("Couldn't press Launch for you yet: " + update_text(updating()))
            return False
        w = _window(uia)
        if w is not None:
            seen_window = True
            if not restored:
                restored = _restore(w)       # a minimized app shows no page to find Launch on
            els, nodes = _elements(uia, w)
            if len(nodes) > 20:          # the app's page content shows once accessibility has woken up
                seen_page = True
                i = find_launch_index(nodes, replay_file)
                if i is not None:
                    _scroll_into_view(els[i])
                    pat = els[i].GetCurrentPattern(INVOKE_PATTERN)
                    if pat:
                        pat.QueryInterface(U.IUIAutomationInvokePattern).Invoke()
                        return True
                elif replays_at is None or time.time() - replays_at > 15:
                    # open (or reopen: the app may have been on another page or a dialog) the Replays page
                    link = next((k for k, (n, t) in enumerate(nodes) if n == "Replays" and t.endswith("Hyperlink")),
                                None)
                    if link is not None:
                        pat = els[link].GetCurrentPattern(INVOKE_PATTERN)
                        if pat:
                            pat.QueryInterface(U.IUIAutomationInvokePattern).Invoke()
                            replays_at = time.time()
        time.sleep(2)
    if not seen_window:
        say("Couldn't press Launch for you: the iRacing app's window didn't appear (is it signed in?).")
    elif not seen_page:
        say("Couldn't press Launch for you: the iRacing app showed no page to work with (a sign-in or update "
            "screen, or it's still starting).")
    elif replays_at is None:
        say("Couldn't press Launch for you: the iRacing app's Replays page couldn't be opened.")
    else:
        say(f"Couldn't press Launch for you: {replay_file} isn't in the iRacing app's Replays list.")
    return False


WINDOW_PATTERN, SCROLL_ITEM_PATTERN = 10009, 10017


def _restore(w):
    """Un-minimize the app's window. True once done or not needed."""
    try:
        from comtypes.gen import UIAutomationClient as U
        pat = w.GetCurrentPattern(WINDOW_PATTERN)
        if not pat:
            return True
        wp = pat.QueryInterface(U.IUIAutomationWindowPattern)
        if wp.CurrentWindowVisualState == 2:            # minimized
            wp.SetWindowVisualState(0)                   # normal
            time.sleep(1.5)
        return True
    except Exception:
        return True


def _scroll_into_view(el):
    try:
        from comtypes.gen import UIAutomationClient as U
        pat = el.GetCurrentPattern(SCROLL_ITEM_PATTERN)
        if pat:
            pat.QueryInterface(U.IUIAutomationScrollItemPattern).ScrollIntoView()
    except Exception:
        pass


# ---------- UI Automation (Windows only) ----------
def _uia():
    import comtypes.client
    comtypes.client.GetModule("UIAutomationCore.dll")
    from comtypes.gen import UIAutomationClient as U
    return comtypes.client.CreateObject(U.CUIAutomation, interface=U.IUIAutomation), U


def _exe_of(pid):
    k = ctypes.windll.kernel32
    h = k.OpenProcess(0x1000, False, pid)        # PROCESS_QUERY_LIMITED_INFORMATION
    if not h:
        return ""
    try:
        buf = ctypes.create_unicode_buffer(1024)
        size = ctypes.c_ulong(len(buf))
        if k.QueryFullProcessImageNameW(h, 0, buf, ctypes.byref(size)):
            return os.path.basename(buf.value)
        return ""
    finally:
        k.CloseHandle(h)


def _window(uia):
    kids = uia.GetRootElement().FindAll(SCOPE_CHILDREN, uia.CreateTrueCondition())
    for i in range(kids.Length):
        el = kids.GetElement(i)
        if el.CurrentName == WINDOW_NAME and _exe_of(el.CurrentProcessId).lower() == UI_EXE.lower():
            return el
    return None


def _elements(uia, window):
    found = window.FindAll(SCOPE_DESCENDANTS, uia.CreateTrueCondition())
    els = [found.GetElement(i) for i in range(found.Length)]
    nodes = [(e.CurrentName or "", "ControlType." + CONTROL_TYPES.get(e.CurrentControlType, str(e.CurrentControlType)))
             for e in els]
    return els, nodes


def snapshot_tree():
    """The iRacing app's accessibility tree as [(name, control type)] (used to record test fixtures)."""
    uia, _U = _uia()
    w = _window(uia)
    return _elements(uia, w)[1] if w else []
