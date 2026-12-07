"""Command line: python -m irbench [--preset low|medium|high|highest|vr] [--set Key=Value ...] [--passes 3]
[--seconds 45] [--warmup 30] [--nick NAME] [--scene ID] [--screen 1080p|1440p|1440p-21x9|1440p-32x9|triples-1080p|triples-1440p|mine] [--autolaunch]   (no arguments: open the window)"""
import json
import sys

from . import engine, presets, scenes


def main(argv):
    if not argv:
        from . import gui
        return gui.main()
    a = list(argv)

    def opt(name, default=None):
        if name in a:
            i = a.index(name)
            v = a[i + 1]
            del a[i:i + 2]
            return v
        return default
    preset = opt("--preset", "medium")
    passes, seconds, warmup = int(opt("--passes", 3)), int(opt("--seconds", 45)), int(opt("--warmup", 30))
    nick = opt("--nick", "")
    scene_id, screen = opt("--scene"), opt("--screen", "1080p")
    scene_list = scenes.load()
    scene = next((x for x in scene_list if x["id"] == scene_id), scene_list[0])
    settings = presets.load(preset)["settings"]
    while "--set" in a:
        k, v = opt("--set").split("=", 1)
        settings[k] = v
    msg = engine.restore_pending()
    if msg:
        print(msg)
    run = engine.Run(settings, passes, seconds, warmup, nick, status=lambda s: print(f"[{s['time']}] {s['msg']}", flush=True),
                     test_mode=screen, scene=scene, scene_list=scene_list)
    dry = "--dry" in a
    if "--autolaunch" in a:       # developer helper for Steven's PC only: clicks Launch on the replay list
        import threading
        import os
        sys.path.insert(0, os.environ.get("IRBENCH_TOOLS", ""))     # folder holding the sweep.py helper

        def go():
            import time
            while engine.MARKER.exists() is False:
                time.sleep(0.5)
            import sweep
            time.sleep(5)
            h = sweep.find_ui_window()
            if h:
                sweep.user32.ShowWindow(h, 3)
                sweep.user32.SetForegroundWindow(h)
                time.sleep(1.5)
            sweep.click(2263, 468 if dry else 525)    # Launch buttons of the dry / rain rows
        threading.Thread(target=go, daemon=True).start()
    res = run.run()
    print(json.dumps(res["score"]))


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
