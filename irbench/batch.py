"""A batch of benchmark runs from the person's own settings, a few changes at a time, in rounds, so each change
is measured more than once and next to its own baseline. Meant to run as a job:

    python -m irbench.jobs start-module irbench.batch '<spec json>'

spec: {"name", "rounds", "screen" ("mine" or a standard key), "scene" (default scene id),
       "passes", "seconds", "warmup",
       "variants": [{"name", "changes": {key: value}, "scene": optional scene id}]}
Keys as in a sweep: plain = graphics, "User Options/key", "core.ini:Task/key". The frame limiter and V-Sync
are held off (as in a research sweep); everything else is the person's own. Each run puts the settings back.
Results: %LOCALAPPDATA%\\irbench\\batches\\<name>.json, written after every run (a rerun skips what's done)."""
import json
import sys
import time

from . import engine, launcher, presets, procmon, scenes
from .sweep_levels import NEUTRAL, RESEARCH_NEUTRAL

BATCHES = engine.APPDATA / "batches"


def main(argv):
    spec = json.loads(argv[0])
    BATCHES.mkdir(parents=True, exist_ok=True)
    out = BATCHES / f"{spec['name']}.json"
    results = json.loads(out.read_text()) if out.exists() else []
    scene_list = scenes.load()
    msg = engine.restore_pending()
    if msg:
        print(msg, flush=True)
    own = {k: v for k, v in presets.mine(engine.default_path())["settings"].items() if k not in NEUTRAL}
    lod = presets.mine(engine.default_path())["settings"].get("LODMinFPSTarget")
    if lod is not None:
        own["LODMinFPSTarget"] = lod                # the person's own dynamic-detail target stays
    fails = 0
    for rnd in range(1, spec.get("rounds", 3) + 1):
        for v in spec["variants"]:
            if any(r["round"] == rnd and r["name"] == v["name"] for r in results):
                continue
            sid = v.get("scene") or spec.get("scene")
            scene = next((s for s in scene_list if s["id"] == sid), scene_list[0])
            print(f"=== round {rnd}: {v['name']} ({scene['id']}) {time.strftime('%H:%M:%S')}", flush=True)
            settings = {**own, **RESEARCH_NEUTRAL, **v.get("changes", {})}
            run = engine.Run(settings, passes=spec.get("passes", 1), seconds=spec.get("seconds", 40),
                             warmup=spec.get("warmup", 15), nickname=f"{spec['name']} {v['name']}"[:32],
                             test_mode=spec.get("screen", "mine"), scene=scene, scene_list=scene_list,
                             status=lambda s: print(f"[{s['time']}] {s['msg']}", flush=True),
                             launcher=launcher.press_launch, sampler=procmon.sampler)
            try:
                res = run.run()
                fails = 0
            except engine.BenchError as e:
                print(f"=== FAILED {v['name']}: {e}", flush=True)
                fails += 1
                if fails >= 3:
                    print("=== stopping after three failures in a row", flush=True)
                    return 1
                continue
            s = res["score"]
            results.append({"round": rnd, "name": v["name"], "scene": scene["id"], "changes": v.get("changes", {}),
                            "avg_fps": s["avg_fps"], "low1_fps": s.get("low1_fps"), "cpu_ms": s.get("cpu_ms"),
                            "gpu_ms": s.get("gpu_ms"),
                            "replay_speed": min((p["replay_speed"] for p in res["passes"] if p.get("replay_speed")),
                                                default=None),
                            "passes": [p["avg_fps"] for p in res["passes"]]})
            out.write_text(json.dumps(results, indent=1))
    print(f"=== done {time.strftime('%H:%M:%S')}: {out}", flush=True)
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
