from irbench import sweep_levels as sl

NIGHT = {"time": "Night", "weather": "Dry"}


def test_levels_switch():
    assert sl.levels("SSAO") == ["0", "1"]


def test_levels_choice_crowd():
    assert sl.levels("CrowdDetail") == ["0", "1", "2", "3"]


def test_levels_slider_extremes():
    assert sl.levels("MaxCarsToDraw") == ["10", "64"]
    assert sl.is_slider("MaxCarsToDraw") and sl.slider_range("MaxCarsToDraw") == (10, 64)
    assert not sl.is_slider("SSAO")


def test_night_skips_dynamic_shadows():
    assert sl.applicable("DynamicShadowMaps", NIGHT) is False
    assert sl.applicable("DNSMEnable", NIGHT) is True
    assert sl.applicable("DNSMEnable", {"time": "Day"}) is False


def test_msaa_samples_only_with_msaa():
    assert sl.applicable("MSAASamples", NIGHT, {"AntiAliasMethod": "1"}) is True
    assert sl.applicable("MSAASamples", NIGHT, {"AntiAliasMethod": "3"}) is False


def test_full_sweep_excludes_pacing_and_image():
    keys = sl.full_sweep_keys(NIGHT)
    assert not set(keys) & sl.EXCLUDED
    assert not set(keys) & set(sl.NEUTRAL)
    assert "CrowdDetail" in keys and "DynamicShadowMaps" not in keys


def test_expected_cost_orders_night_shadows_above_crowd():
    assert sl.expected_cost("DNSMEnable") > sl.expected_cost("CrowdDetail") > 0
    assert sl.expected_cost("MaxCarsToDraw") > 0


def test_calibration_and_neutral_values():
    assert sl.CALIBRATION[0] == "MaxCarsToDraw" and "FoliageDetail" in sl.CALIBRATION
    assert sl.NEUTRAL == {"LODMinFPSTarget": "0", "LimitFrameRate": "0", "VerticalSync": "0"}
