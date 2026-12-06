"""Send a result to the leaderboard (a Google Apps Script web app)."""
import json
import urllib.error
import urllib.request

# Filled in once the Apps Script web app is deployed.
SUBMIT_URL = "https://script.google.com/macros/s/AKfycbxX83Roub5AEzdaUwTOd0lYsK1m1giKzUCViKhPf4UFwCi1FR4w_EOtkbaSRqiD81_Eaw/exec"
PAGE_URL = SUBMIT_URL or "https://script.google.com/"


def submit(result):
    if not SUBMIT_URL:
        return False, "The leaderboard isn't set up yet; your result is saved on this PC."
    data = json.dumps(result).encode()
    req = urllib.request.Request(SUBMIT_URL, data=data, headers={"Content-Type": "text/plain"})
    try:
        with urllib.request.urlopen(req, timeout=30) as r:
            body = json.loads(r.read().decode() or "{}")
    except (urllib.error.URLError, json.JSONDecodeError) as e:
        return False, f"Couldn't reach the leaderboard ({e}). Your result is saved on this PC."
    if body.get("ok"):
        return True, f"Submitted. You're #{body.get('rank', '?')} in {result['preset']}."
    return False, f"The leaderboard didn't accept it: {body.get('error', 'unknown reason')}"
