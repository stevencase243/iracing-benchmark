import json

from irbench import gui


def run(cpu, gpu, gpu_bound):
    return {"score": {"avg_fps": 50, "cpu_ms": cpu, "gpu_ms": gpu},
            "passes": [{"gpu_bound_pct": p} for p in gpu_bound]}


def test_held_back_cpu():
    head, why = gui.held_back(run(19.3, 17.7, [20, 23, 25]))
    assert head == "CPU limited"
    assert "processor" in why and "77%" in why and "19.3 ms CPU" in why


def test_held_back_gpu():
    head, why = gui.held_back(run(12.0, 16.0, [70, 80, 90]))
    assert head == "GPU limited"
    assert "graphics card" in why and "80%" in why


def test_held_back_unknown():
    assert gui.held_back({"score": {"avg_fps": 50}, "passes": []}) == ("", "")


def test_mark_submitted_is_saved_and_never_sent(tmp_path):
    f = tmp_path / "run.json"
    f.write_text(json.dumps({"score": {"avg_fps": 50}}))
    r = {"score": {"avg_fps": 50}, "_file": str(f)}
    gui.mark_submitted(r)
    saved = json.loads(f.read_text())
    assert saved["_submitted"] == r["_submitted"]
    assert "_file" not in saved
    assert all(k.startswith("_") for k in set(saved) - {"score"})    # local-only keys aren't sent (upload strips _)
