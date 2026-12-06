"""Estimate how fps changes when settings change, starting from a real benchmark run on this PC.

Each setting has a cost in CPU and GPU time per frame, measured on the reference PC (Ryzen 7 5700X3D +
RTX 5070, triples 7680x1440, Daytona night rain, 60 cars: CPU 23.6 ms, GPU 17.3 ms per frame) by changing one
setting at a time. Costs are scaled to this PC by how its own CPU and GPU time compare with the reference
(a slower CPU pays more per car, a bigger screen pays more GPU time per effect). The frame takes as long as
the slower of the two, so a GPU-only setting costs little on a CPU-limited PC and the other way round.

MEASURED settings come from repeated sweep runs. The rest are rough figures from how iRacing usually
behaves; the window marks those estimates as rough."""
import json

from . import engine

REF_CPU, REF_GPU = 23.6, 17.3          # ms per frame on the reference run

# key -> {value: (cpu ms, gpu ms)} at the reference, absolute from the cheapest value
TABLE = {
    "CarDetail": {"0": (0, 0), "1": (0.1, 0.05), "2": (0.73, 0.25)},
    "ObjectDetail": {"0": (0, 0), "1": (0.29, 0.07), "2": (1.0, 0.5)},
    "GrandstandDetail": {"0": (0, 0), "1": (0.66, 0.6), "2": (0.62, 0.59)},
    "WeekendDetail": {"0": (0, 0), "1": (0.46, 0.15), "2": (0.6, 0.3)},
    "CrowdDetail": {"0": (0, 0), "1": (0.02, 0), "2": (0.03, 0), "3": (0.05, 0.02)},
    "PitObjectDetail": {"0": (0, 0), "1": (0.25, 0), "2": (0.5, 0.05), "3": (1.05, 0.1)},
    "FoliageDetail": {"0": (0, 0), "1": (0.1, 0.2), "2": (0.2, 0.5), "3": (0.39, 0.97)},
    "DNSMEnable": {"0": (0, 0), "1": (3.9, 0.7)},
    "HeadlightLevel": {"0": (0, 0), "1": (0, 0), "2": (0, 0)},
    "ShaderQuality": {"0": (0, 0), "1": (0.2, 0.2), "2": (0.22, 0.46), "3": (0.3, 1.0)},
    "SSAO": {"0": (0, 0), "1": (0.13, 0.61)},
    "TwoPassTrees": {"0": (0, 0), "1": (0, 0.02)},
    # rough
    "DynamicShadowMaps": {"0": (0, 0), "1": (1.5, 1.5)},
    "ShadowDetail": {"0": (0, 0), "1": (0.5, 0.5)},
    "SSRLevel": {"0": (0, 0), "1": (0.1, 0.9), "2": (0.1, 2.5)},
    "ParticleDetail": {"0": (0, 0), "1": (0.1, 0.3), "2": (0.2, 0.7)},
    "VirtualMirrors": {"0": (0, 0), "1": (1.0, 0.8)},
    "MirrorDetail": {"0": (0, 0), "1": (0.4, 0.3)},
    "HeadlightsInMirrors": {"0": (0, 0), "1": (0.2, 0.2)},
    "HeatHaze": {"0": (0, 0), "1": (0, 0.4)},
    "EnableHDR": {"0": (0, 0), "1": (0, 0.5)},
    "DepthOfField": {"0": (0, 0), "1": (0, 0.4)},
    "SteeringWheel": {"0": (0, 0), "1": (0.05, 0.05), "2": (0.05, 0.05), "3": (0.05, 0.05)},
    "DriverHands": {"0": (0, 0), "1": (0.1, 0.05)},
    "EnableTireMarks": {"0": (0, 0), "1": (0.1, 0.1)},
}
# per unit (cpu ms, gpu ms) for sliders
LINEAR = {
    "MaxCarsToDraw": (0.12, 0.03),
    "MaxCarsToDrawInMirrors": (0.04, 0.01),
    "MaxCockpitMirrors": (0.8, 0.6),
    "MaxPitObjsToDraw": (0.01, 0.0),
}
MEASURED = {"CarDetail", "ObjectDetail", "GrandstandDetail", "WeekendDetail", "CrowdDetail", "PitObjectDetail",
            "FoliageDetail", "DNSMEnable", "HeadlightLevel", "ShaderQuality", "SSAO", "TwoPassTrees",
            "MaxCarsToDraw"}
# anti-aliasing: share of GPU time
AA = {("0", None): 0, ("2", None): 0.02, ("3", None): 0.04, ("1", "2"): 0.10, ("1", "4"): 0.22, ("1", "8"): 0.45}
NIGHT_OFF = {"DynamicShadowMaps"}       # day-only effects cost nothing at night
DAY_OFF = {"DNSMEnable", "HeadlightsInMirrors"}


def known(key):
    return key in TABLE or key in LINEAR or key in ("AntiAliasMethod", "MSAASamples")


def _cost(settings, scene=None):
    """Total (cpu ms, gpu ms, gpu share) of the settings at the reference."""
    night = (scene or {}).get("time", "Night") == "Night"
    wet = (scene or {}).get("weather", "Rain") == "Rain"
    c = g = 0.0
    for k, t in TABLE.items():
        if (night and k in NIGHT_OFF) or (not night and k in DAY_OFF):
            continue
        if k == "SSRLevel" and not wet and str(settings.get("SSRRainOnly", "1")) == "1":
            continue
        dc, dg = t.get(str(settings.get(k, "")), (0, 0))
        c, g = c + dc, g + dg
    for k, (pc, pg) in LINEAR.items():
        try:
            n = float(settings.get(k, 0))
        except ValueError:
            continue
        c, g = c + pc * n, g + pg * n
    method = str(settings.get("AntiAliasMethod", "0"))
    share = AA.get((method, str(settings.get("MSAASamples")) if method == "1" else None), 0)
    return c, g, share


class Estimator:
    """Built from one result (a run's JSON). fps(settings) estimates the fps with other settings."""

    def __init__(self, result, scene=None):
        self.result, self.scene = result, scene
        sc = result["score"]
        self.fps0 = sc["avg_fps"]
        self.cpu0 = sc.get("cpu_ms") or 1000 / self.fps0
        self.gpu0 = sc.get("gpu_ms") or 0.7 * 1000 / self.fps0
        self.base = {k: str(v) for k, v in result.get("settings", {}).items()}
        self.cost0 = _cost(self.base, scene)

    def fps(self, settings):
        c1, g1, s1 = _cost(settings, self.scene)
        c0, g0, s0 = self.cost0
        cpu = self.cpu0 + (c1 - c0) * self.cpu0 / REF_CPU
        k = self.gpu0 / REF_GPU
        gpu = (self.gpu0 / (1 + s0) - g0 * k + g1 * k) * (1 + s1)
        return self.fps0 * max(self.cpu0, self.gpu0) / max(cpu, gpu, 1)

    def delta(self, settings, key):
        """What this key's change (from the run's value) adds to the estimate, other settings as they are now."""
        if key not in self.base or str(settings.get(key)) == self.base[key]:
            return 0.0
        s = dict(settings)
        s[key] = self.base[key]
        return self.fps(settings) - self.fps(s)


def latest(scene_id=None, test_mode=None, standard=None):
    """The newest saved result, preferring the same scene and screen test."""
    best, fallback = None, None
    if not engine.RESULTS.exists():
        return None, None
    for f in sorted(engine.RESULTS.glob("*.json"), key=lambda p: p.stat().st_mtime, reverse=True):
        try:
            r = json.loads(f.read_text())
        except (ValueError, OSError):
            continue
        if not r.get("score", {}).get("avg_fps"):
            continue
        fallback = fallback or r
        mode = r.get("test_mode", "mine")
        std = r.get("test_standard") or ("1080p" if mode == "standard" else None)
        if (scene_id is None or r.get("replay") == scene_id) and (test_mode is None or (
                mode == test_mode and std == standard)):
            best = r
            break
    return best, fallback
