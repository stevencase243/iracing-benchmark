"""Every benchmark run presses Launch on the replay in the iRacing app, like the sweep, unless turned off."""
from irbench import __main__ as cli
from irbench import gui, launcher


def test_command_line_presses_launch_by_default():
    assert cli.pick_launcher([]) is launcher.press_launch
    assert cli.pick_launcher(["--autolaunch"]) is launcher.press_launch     # the old flag still works
    assert cli.pick_launcher(["--preset", "low", "--no-autolaunch"]) is None   # None: ask the person to click


def test_app_runs_press_launch_by_default():
    assert gui.run_kwargs({}) == {"launcher": launcher.press_launch}
    assert gui.run_kwargs({"passes": 1}) == {"passes": 1, "launcher": launcher.press_launch}
    other = object()
    assert gui.run_kwargs({"launcher": other})["launcher"] is other
