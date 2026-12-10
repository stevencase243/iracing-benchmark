"""Which graphics settings a sweep varies, and at which levels.

Levels come from options.OPTIONS (the controls the window shows): a switch is 0/1, a choice its values, a
slider its two ends (the planner adds points in between when they matter). Settings that change frame pacing
or image tone rather than rendering work are never varied, and three settings that would hide every cost are
held neutral in every sweep run."""
from . import estimate, options

CALIBRATION = ["MaxCarsToDraw", "MaxCarsToDrawInMirrors", "MaxCockpitMirrors", "DNSMEnable", "DynamicShadowMaps",
               "ShadowDetail", "CarDetail", "ObjectDetail", "GrandstandDetail", "ShaderQuality", "SSAO", "SSRLevel",
               "AntiAliasMethod", "MSAASamples", "ParticleDetail", "FoliageDetail"]

# dynamic detail, the frame limiter and V-Sync would flatten every measured cost
NEUTRAL = {"LODMinFPSTarget": "0", "LimitFrameRate": "0", "VerticalSync": "0"}

EXCLUDED = {"LimitFrameRate", "DesiredFPSLimit", "VerticalSync", "NvReflexMode", "MaxPreRenderedFrames",
            "LODMinFPSTarget", "BrightnessAdj", "ContrastAdj", "GammaAdj", "SharpeningAmount", "SharpeningClamp"}


# Research leads (9 Dec 2026): settings iRacing hides from its menus, each tested against the person's own value
# in two rounds so the run-to-run spread shows. Keys: plain = [Graphics Options] (and replay), "Section/key" =
# that section of the graphics file, "core.ini:Section/key" = iRacing's core.ini. Nothing here is ever
# recommended or applied: the results are only shown.
RESEARCH = [
    ("LODMinFPSTarget", ["45", "60"], "Dynamic detail fps target",
     "Dynamic detail lowers detail when fps drops below this. It adapts during a run, so watch the spread."),
    ("TireFlex", ["0", "1"], "Tyre sidewall flex", "Takes effect on restart; every test restarts the sim."),
    ("User Options/maxParticleThreads", ["6", "8", "12"], "Particle worker threads",
     "iRacing's file says 0 to 6; 8 and 12 test whether more are used."),
    ("User Options/particleThreadPriorityAdjust", ["0", "1"], "Particle thread priority", "0 normal, 1 above normal."),
    ("core.ini:Task/disable_worker_boost", ["0", "1"], "Worker thread priority boost off",
     "1 = Windows doesn't boost iRacing's low-priority worker threads."),
    ("core.ini:Task/max_num_default_worker_threads", ["14"], "Worker thread cap",
     "Not in the file by default (iRacing then caps at 10)."),
]
RESEARCH_ROUNDS = 2
RESEARCH_BASELINE_EVERY = 3
# research keeps the person's own dynamic-detail target (it's one of the things tested); only the frame limiter
# and V-Sync are held off so they can't cap a run
RESEARCH_NEUTRAL = {k: v for k, v in NEUTRAL.items() if k != "LODMinFPSTarget"}
RESEARCH_DEFAULTS = {"core.ini:Task/max_num_default_worker_threads": "10 (iRacing's default)"}


def research_label(key):
    return next((label for k, _lv, label, _n in RESEARCH if k == key), key)


def research_variants(own):
    """[(key, level)] for one round: each lead's levels other than the person's own value."""
    out = []
    for key, levels, _label, _note in RESEARCH:
        for lvl in levels:
            if str(own.get(key, "")) != lvl:
                out.append((key, lvl))
    return out


def _kind(key):
    return options.info(key)[2]


def is_slider(key):
    return _kind(key)[0] == "slider"


def slider_range(key):
    k = _kind(key)
    return int(k[1]), int(k[2])


def levels(key):
    """Levels low to high; for sliders only the two ends."""
    k = _kind(key)
    if k[0] == "switch":
        return ["0", "1"]
    if k[0] == "choice":
        return list(k[2])
    if k[0] == "slider":
        lo, hi = slider_range(key)
        return [str(lo), str(hi)]
    return []


def applicable(key, scene, settings=None):
    """False for settings this scene can't show (day shadows at night and the other way round), and for MSAA
    samples when MSAA isn't the anti-aliasing in use."""
    night = (scene or {}).get("time", "Night") == "Night"
    if key in (estimate.NIGHT_OFF if night else estimate.DAY_OFF):
        return False
    if key == "MSAASamples" and str((settings or {}).get("AntiAliasMethod", "1")) != "1":
        return False
    return True


def sweepable(key):
    """A setting with levels that changes rendering work (whatever the scene)."""
    group = options.info(key)[1]
    return key not in EXCLUDED and key not in NEUTRAL and group != "Advanced" and bool(levels(key))


def remaining_keys():
    """The settings a remaining-settings sweep tests: every sweepable one outside the common set."""
    return [k for k in options.OPTIONS if sweepable(k) and k not in CALIBRATION]


def full_sweep_keys(scene, settings=None):
    """Every setting with levels that changes rendering work and this scene can show."""
    return [k for k in options.OPTIONS if sweepable(k) and applicable(k, scene, settings)]


def expected_cost(key):
    """Rough cost at the reference PC (ms of the slower of CPU and GPU), only used to test costly settings
    first."""
    if key in estimate.TABLE:
        return max(max(c, g) for c, g in estimate.TABLE[key].values())
    if key in estimate.CURVES:
        return max(max(c, g) for _v, c, g in estimate.CURVES[key])
    if key in estimate.LINEAR:
        c, g = estimate.LINEAR[key]
        lo, hi = slider_range(key) if is_slider(key) else (0, 1)
        return max(c, g) * (hi - lo)
    return 0.0
