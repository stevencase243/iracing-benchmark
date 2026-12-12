"""The steps a new user is guided through (Home's step row) and the one next step each page suggests.

Pure: the GUI gathers the state, these decide what to show."""

# state keys: signed_in, screen_set, runs (saved runs), mine_runs (runs with the user's own settings),
# improved (applied a recommendation or measured the PC), retest_due (own settings changed since their last
# run), submitted (any run on the leaderboard), who ("CPU", "GPU" or "–" on the latest run)

STEPS = [
    # key, title, what it is when not done, optional
    ("signin", "Sign in", "with Discord", False),
    ("screen", "Your screens", "what you race on", False),
    ("bench", "Benchmark", "your settings, 5 min", False),
    ("improve", "Improve", "a balance on Tune", False),
    ("share", "Share", "optional", True),
]


def done(state):
    """{step key: done?}"""
    return {
        "signin": bool(state.get("signed_in")),
        "screen": bool(state.get("screen_set") or state.get("runs")),
        "bench": bool(state.get("mine_runs")),
        "improve": bool(state.get("improved")),
        "share": bool(state.get("submitted")),
    }


def current(state):
    """The step to highlight: the first one not done (the optional one last), or None when all the needed ones are."""
    d = done(state)
    for key, _t, _s, optional in STEPS:
        if not d[key] and not optional:
            return key
    return None


def finished(state):
    return current(state) is None


def next_step(state):
    """(text, action) for the page-level Next step, or None. Actions: bench, retest, improve, share."""
    if not state.get("runs"):
        return "Run your first benchmark: your own settings on your own screens.", "bench"
    if state.get("retest_due"):
        return "Your settings changed. Benchmark them to see what you gained.", "retest"
    if not state.get("improved"):
        who = state.get("who")
        lead = {"CPU": "Your CPU limits you. ", "GPU": "Your graphics card limits you. "}.get(who, "")
        return lead + "See what to change for more fps.", "improve"
    if not state.get("submitted") and state.get("signed_in"):
        return "Share your run on the leaderboard to compare with others.", "share"
    return None
