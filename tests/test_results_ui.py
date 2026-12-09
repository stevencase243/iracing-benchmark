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


def test_scene_traits_rain_night():
    t = gui.scene_traits({"cars": 60, "time": "Night", "weather": "Rain"})
    assert len(t) == 3 and t[0].startswith("60-car") and "Night" in t[1] and "Rain" in t[2]


def test_scene_bests_keeps_the_fastest_per_screen():
    def r(fps, std, when, scene="s1"):
        return {"replay": scene, "test_mode": "standard", "test_standard": std, "preset": "Medium",
                "time_utc": when, "score": {"avg_fps": fps}}
    runs = [r(50, "1440p", "3"), r(60, "1440p", "2"), r(40, "triples-1440p", "1"), r(99, "1440p", "0", "s2")]
    best, count, last = gui.scene_bests(runs, "s1")
    assert [b[1]["score"]["avg_fps"] for b in best] == [60, 40]
    assert count == 3 and last["time_utc"] == "3"


def test_own_triples_1440p_count_as_triples_1440p():
    own = {"test_mode": "mine", "test_display": {"width": 7680, "height": 1440, "monitors": 3}}
    assert gui.run_screen_key(own) == "triples-1440p"
    assert gui.run_screen(own) == "Triples 1440p"
    odd = {"test_mode": "mine", "test_display": {"width": 3840, "height": 2160, "monitors": 1}}
    assert gui.run_screen_key(odd) == "mine"
    assert gui.run_screen(odd).startswith("Own screens 3840x2160")
