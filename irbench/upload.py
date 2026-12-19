"""Send a result to the leaderboard (a Google Apps Script web app)."""
import json
import urllib.error
import urllib.parse
import urllib.request

from . import account

# Filled in once the Apps Script web app is deployed.
SUBMIT_URL = "https://script.google.com/macros/s/AKfycbxX83Roub5AEzdaUwTOd0lYsK1m1giKzUCViKhPf4UFwCi1FR4w_EOtkbaSRqiD81_Eaw/exec"
PAGE_URL = SUBMIT_URL or "https://script.google.com/"


def submit(result):
    if not SUBMIT_URL:
        return False, "The leaderboard isn't set up yet; your result is saved on this PC."
    if not (account.discord() or {}).get("token"):
        return False, "Sign in with Discord to submit (Home, account card). Your result is saved on this PC."
    clean = {k: v for k, v in result.items() if not k.startswith("_")}     # local-only keys, e.g. the file path
    data = json.dumps({**clean, "account": account.for_submit()}).encode()
    req = urllib.request.Request(SUBMIT_URL, data=data, headers={"Content-Type": "text/plain"})
    try:
        with urllib.request.urlopen(req, timeout=30) as r:
            body = json.loads(r.read().decode() or "{}")
    except (urllib.error.URLError, json.JSONDecodeError) as e:
        return False, f"Couldn't reach the leaderboard ({e}). Your result is saved on this PC."
    if body.get("ok"):
        return True, f"Submitted. You're #{body.get('rank', '?')} in {result['preset']}."
    if body.get("signin") or body.get("error") == "sign in again":
        account.save(discord=None)      # the leaderboard doesn't know this sign-in: sign in afresh
        return False, "Your Discord sign-in has expired. Sign in again on Home, then submit."
    return False, f"The leaderboard didn't accept it: {body.get('error', 'unknown reason')}"


def report(text, log="", details=None, app_version="", pc_name=""):
    """Send a problem report to the leaderboard's Reports tab. Signing in is optional (it adds the Discord name).
    Returns (ok, message)."""
    if not SUBMIT_URL:
        return False, "Reports aren't set up."
    payload = {"action": "report", "text": text, "log": log, "details": details or {}, "app_version": app_version,
               "pc_name": pc_name}
    if (account.discord() or {}).get("token"):
        payload["account"] = account.for_submit()
    req = urllib.request.Request(SUBMIT_URL, data=json.dumps(payload).encode(), headers={"Content-Type": "text/plain"})
    try:
        with urllib.request.urlopen(req, timeout=30) as r:
            body = json.loads(r.read().decode() or "{}")
    except (urllib.error.URLError, json.JSONDecodeError, OSError) as e:
        return False, f"Couldn't send it ({e}). Check your internet connection and try again."
    if body.get("ok"):
        return True, f"Sent, thanks. Report {body.get('id', '')}".strip() + "."
    return False, f"It wasn't accepted: {body.get('error', 'unknown reason')}"


def board_mode(r):
    """How the leaderboard names a run's screen test: 'standard:<key>', 'vr' or 'mine'."""
    m = r.get("test_mode", "mine")
    return f"standard:{r.get('test_standard') or '1080p'}" if m == "standard" else m


def league(r):
    """League numbers for a run's scene, preset and screen test:
    {n, avg, best, best_same_cpu, values: [avg fps, ...]}, or None when the leaderboard can't say."""
    if not SUBMIT_URL:
        return None
    d = r.get("test_display") or r.get("display") or {}
    q = {"stats": 1, "replay": r.get("replay", ""), "preset": r.get("preset", ""), "mode": board_mode(r),
         "res": f"{d.get('width', '')}x{d.get('height', '')}", "mon": d.get("monitors", ""),
         "cpu": ((r.get("system") or {}).get("cpu") or {}).get("name", "")}
    try:
        with urllib.request.urlopen(f"{SUBMIT_URL}?{urllib.parse.urlencode(q)}", timeout=15) as resp:
            body = json.loads(resp.read().decode() or "{}")
    except (urllib.error.URLError, ValueError, OSError):
        return None
    return body if isinstance(body, dict) and isinstance(body.get("values"), list) else None
