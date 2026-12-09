from irbench import score


def test_score_weights_lows_by_frame_time():
    s = score.scores({"avg_fps": 41.2, "low1_fps": 37.3, "cpu_ms": 24.2, "gpu_ms": 18.6})
    assert s == {"score": 4015, "cpu_score": 4132, "gpu_score": 5376}


def test_smooth_run_beats_spiky_run_with_same_average():
    assert score.scores({"avg_fps": 50, "low1_fps": 45})["score"] > score.scores({"avg_fps": 50, "low1_fps": 30})["score"]


def test_missing_numbers_give_none():
    assert score.scores({}) == {"score": None, "cpu_score": None, "gpu_score": None}
    assert score.scores({"avg_fps": 40})["score"] == 4000
