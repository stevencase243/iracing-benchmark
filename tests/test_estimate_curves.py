import pytest

from irbench import estimate


def test_curve_reads_between_points_and_stays_flat_past_the_ends():
    c, g = estimate.curve("MaxCarsToDraw", "25")
    assert c == pytest.approx((5.44 + 6.65) / 2)
    assert estimate.curve("MaxCarsToDraw", "200") == estimate.curve("MaxCarsToDraw", "64")
    assert estimate.curve("MaxCockpitMirrors", "0") == (0, 0)


def test_curves_never_get_cheaper_with_more():
    for key, pts in estimate.CURVES.items():
        for a, b in zip(pts, pts[1:]):
            assert b[0] > a[0] and b[1] >= a[1] and b[2] >= a[2], key


def test_fewer_mirrors_and_cars_estimate_more_fps():
    base = {"MaxCockpitMirrors": "3", "MaxCarsToDraw": "20", "MaxCarsToDrawInMirrors": "8"}
    est = estimate.Estimator({"score": {"avg_fps": 41.0, "cpu_ms": 24.0, "gpu_ms": 18.5}, "settings": base})
    assert est.fps(dict(base, MaxCockpitMirrors="1")) > est.fps(dict(base, MaxCockpitMirrors="2")) > 41.0
    assert est.fps(dict(base, MaxCarsToDraw="64")) == pytest.approx(est.fps(dict(base, MaxCarsToDraw="40")), abs=0.4)


def test_cars_past_measured_range_flagged():
    from irbench import estimate
    assert estimate.beyond_measured("MaxCarsToDraw", "40", "65")
    assert not estimate.beyond_measured("MaxCarsToDraw", "40", "64")
    assert 0.1 < estimate.curve("MaxCarsToDraw", 64)[0] - estimate.curve("MaxCarsToDraw", 40)[0] < 0.3
    assert not estimate.beyond_measured("MaxCockpitMirrors", "4")
