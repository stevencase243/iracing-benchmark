"""Command line: python -m irbench [--preset low|medium|high|highest] [--set Key=Value ...] [--passes 3]
[--seconds 45] [--warmup 30] [--nick NAME] [--scene ID] [--screen 1080p|1440p|1440p-21x9|1440p-32x9|triples-1080p|triples-1440p|mine|vr] [--no-autolaunch]   (no arguments: open the window)

Sweep:      python -m irbench --sweep calibration|remaining|full [--screen vr|mine|1080p|...] [--goal 90] [--scene ID] [--no-autolaunch]
            (a sweep runs in VR unless --screen names another display mode)
            python -m irbench --resume SWEEP_ID [--no-autolaunch]
Every run presses Launch on the replay in the iRacing app for you (UI Automation); --no-autolaunch leaves it
to you. (--autolaunch, from before this was the default, is still accepted.)"""
import json
import sys


def pick_launcher(a):
    """What presses Launch on the replay: the iRacing app's Launch link, unless --no-autolaunch (None: the run
    asks the person to click it)."""
    if "--no-autolaunch" in a:
        return None
    from . import launcher
    return launcher.press_launch

from . import engine, presets, scenes


def main(argv):
    if not argv or argv == ["--new-user"]:
        from . import gui
        gui.PREVIEW_NEW = bool(argv)      # see the app as a new user would (nothing saved is changed)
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
    scene_id, screen_given = opt("--scene"), opt("--screen")
    screen = screen_given or "1080p"
    scene_list = scenes.load()
    scene = next((x for x in scene_list if x["id"] == scene_id), scene_list[0])
    say = lambda s: print(f"[{s['time']}] {s['msg']}", flush=True)
    sweep_kind, resume_id, goal = opt("--sweep"), opt("--resume"), float(opt("--goal", 90))
    if sweep_kind or resume_id:
        from . import launcher, sweep
        press = pick_launcher(a)

        def ask(msg):
            try:
                return input(msg + " [y/N] ").strip().lower().startswith("y")
            except EOFError:
                return False
        msg = engine.restore_pending()
        if msg:
            print(msg)
        try:
            if resume_id:
                s = sweep.Sweep.resume(resume_id, status=say, launcher=press, confirm=ask)
            else:
                s = sweep.Sweep(sweep_kind, scene, goal, mode=screen_given or "vr", status=say, launcher=press,
                                confirm=ask)
            print(f"Sweep {s.id}")
            print(s.run())
        except (sweep.SweepError, ValueError) as e:
            print(e)
            return 1
        except engine.Cancelled:
            print(f"Stopped. Your own settings are back; carry on with: python -m irbench --resume {s.id}")
            return 1
        return 0
    settings = presets.load(preset)["settings"]
    while "--set" in a:
        k, v = opt("--set").split("=", 1)
        settings[k] = v
    msg = engine.restore_pending()
    if msg:
        print(msg)
    press = pick_launcher(a)
    run = engine.Run(settings, passes, seconds, warmup, nick, status=say, test_mode=screen, scene=scene,
                     scene_list=scene_list, launcher=press)
    res = run.run()
    print(json.dumps(res["score"]))


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
