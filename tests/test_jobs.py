import json

from irbench import jobs


def test_list_and_state(tmp_appdata, monkeypatch, capsys):
    monkeypatch.setattr(jobs, "JOBS", tmp_appdata / "jobs")
    jobs._write({"id": "a", "args": ["--sweep", "research"], "started": "t", "log": str(tmp_appdata / "a.log"),
                 "pid": 1, "ended": "t2", "exit_code": 0})
    jobs._write({"id": "b", "args": ["--sweep", "full"], "started": "t", "log": str(tmp_appdata / "b.log"), "pid": 0})
    (tmp_appdata / "a.log").write_text("line1\nSweep finished: x\n")
    assert jobs.state(jobs.load("a")) == "done"
    assert jobs.state(jobs.load("b")) == "stopped without finishing"
    assert jobs.main(["show", "a"]) == 0
    assert "Sweep finished" in capsys.readouterr().out


def test_start_hands_args_on_the_command_line(monkeypatch):
    seen = {}
    monkeypatch.setattr(jobs, "_spawn", lambda cmd: seen.setdefault("cmd", cmd) and 42)
    j = jobs.start(["--sweep", "research", "--screen", "mine"])
    assert j["runner_pid"] == 42
    assert seen["cmd"][-7:] == ["_run", j["id"], "irbench", "--sweep", "research", "--screen", "mine"]
