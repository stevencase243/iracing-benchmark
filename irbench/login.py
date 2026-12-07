"""Sign in with Discord, through the leaderboard's web app (it holds the Discord app's secret, not this PC).

The app opens the browser at the leaderboard's login page with a random state, the person approves on
Discord, and the app asks the leaderboard for the result of that state every couple of seconds."""
import json
import secrets
import time
import urllib.error
import urllib.parse
import urllib.request
import webbrowser

from . import account, upload


class NotReady(Exception):
    """The leaderboard doesn't offer Discord sign-in (yet)."""


def start():
    state = secrets.token_urlsafe(24)
    webbrowser.open(f"{upload.SUBMIT_URL}?{urllib.parse.urlencode({'login': 1, 'state': state})}")
    return state


def check(state):
    """The signed-in account for this state, or None while waiting. Raises NotReady if sign-in is off."""
    url = f"{upload.SUBMIT_URL}?{urllib.parse.urlencode({'login_status': 1, 'state': state})}"
    try:
        with urllib.request.urlopen(url, timeout=15) as r:
            text = r.read().decode()
    except (urllib.error.URLError, OSError):
        return None
    try:
        body = json.loads(text)
    except ValueError:
        raise NotReady()            # an HTML page back: the leaderboard has no sign-in yet
    if body.get("ok") and body.get("token"):
        dc = {"id": body.get("discord_id"), "name": body.get("name") or "Discord user",
              "avatar_url": body.get("avatar_url", ""), "token": body["token"]}
        account.save(discord=dc)
        return dc
    if body.get("error") and body.get("error") != "pending":
        raise NotReady(body["error"])
    return None


def wait(state, timeout=300, stop=lambda: False):
    end = time.time() + timeout
    while time.time() < end and not stop():
        dc = check(state)
        if dc:
            return dc
        time.sleep(2)
    return None


def sign_out():
    account.save(discord=None)
