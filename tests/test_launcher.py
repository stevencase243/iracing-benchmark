import json
from pathlib import Path

import pytest

from irbench import launcher

FIXTURE = Path(__file__).parent / "fixtures" / "replays_tree.json"
DRY = "iRacing Benchmark - Daytona Night Dry.rpy"
RAIN = "iRacing Benchmark - Daytona Night Rain.rpy"


@pytest.fixture
def tree():
    return [tuple(n) for n in json.loads(FIXTURE.read_text(encoding="utf-8"))]


def test_find_launch_dry_row(tree):
    i = launcher.find_launch_index(tree, DRY)
    j = launcher.find_launch_index(tree, RAIN)
    assert tree[i][1] == "ControlType.Hyperlink" and tree[j][1] == "ControlType.Hyperlink"
    assert i < j


def test_find_launch_ignores_icon_character():
    nodes = [(DRY, "ControlType.DataItem"), ("\ue000Launch", "ControlType.Hyperlink")]
    assert launcher.find_launch_index(nodes, DRY) == 1


def test_find_launch_returns_none_when_row_absent(tree):
    assert launcher.find_launch_index(tree, "Nope.rpy") is None


def test_find_launch_does_not_cross_into_next_row():
    nodes = [("A.rpy", "ControlType.DataItem"), ("Race", "ControlType.Text"),
             ("B.rpy", "ControlType.DataItem"), ("Launch", "ControlType.Hyperlink")]
    assert launcher.find_launch_index(nodes, "A.rpy") is None
    assert launcher.find_launch_index(nodes, "B.rpy") == 3


def test_find_iracing_ui_from_registry(monkeypatch):
    monkeypatch.setattr(launcher.winreg, "QueryValue", lambda root, sub: '"Z:\\iRacing\\ui\\iRacingUI.exe" "%1"')
    assert launcher.find_iracing_ui() == Path("Z:/iRacing/ui/iRacingUI.exe")
