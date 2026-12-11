from irbench import estimate, presets

SCENE = {"time": "Night", "weather": "Rain"}


def _est(cpu, gpu, settings):
    r = {"score": {"avg_fps": 1000 / max(cpu, gpu), "low1_fps": 0.8 * 1000 / max(cpu, gpu), "cpu_ms": cpu,
                   "gpu_ms": gpu}, "settings": settings}
    return estimate.Estimator(r, SCENE)


def test_options_order_by_fps():
    s = presets.load("high")["settings"]
    e = _est(36.9, 21.4, s)
    fps = {o: estimate.balance(e, s, o)[2] for o in estimate.OPTIONS}
    f0 = e.fps({k: str(v) for k, v in s.items()})
    assert fps["Most fps"] >= fps["Balanced"] > f0
    assert fps["Best looks"] >= f0 * (1 - estimate.FREE) - 0.01


def test_balanced_is_a_subset_of_cuts_and_keep_is_respected():
    s = presets.load("high")["settings"]
    e = _est(36.9, 21.4, s)
    most, _, _ = estimate.balance(e, s, "Most fps")
    bal, _, _ = estimate.balance(e, s, "Balanced")
    assert len(bal) <= len(most)
    kept, _, _ = estimate.balance(e, s, "Most fps", keep={"MaxCarsToDraw"})
    assert "MaxCarsToDraw" not in kept


def test_advice_follows_the_bottleneck():
    s = presets.load("high")["settings"]
    helps, barely = estimate.advice(s, "CPU", SCENE)
    assert "resolution" in barely and "Cars drawn" in helps
    helps, _ = estimate.advice(s, "GPU", SCENE)
    assert "Cars drawn" not in helps
    assert estimate.advice(s, "–", SCENE) == ([], [])
    assert "barely matter" in estimate.advice_text(s, "CPU", SCENE, short=True)
