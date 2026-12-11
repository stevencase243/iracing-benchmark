"""Research leads: hidden settings tested twice each from the person's own values, shown but never recommended."""
import json

import pytest

from irbench import estimate, sweep_gui, sweep_levels as sl
from irbench import sweep as sw
from tests.test_sweep import SCENE, Fake

INI = """[Graphics Options]
MaxCarsToDraw=20
TireFlex=1
LODMinFPSTarget=120
VerticalSync=1
[User Options]
particleThreadPriorityAdjust=0
maxParticleThreads=6
"""


@pytest.fixture
def mon_ini(tmp_path, monkeypatch, tmp_appdata):
    from irbench import engine
    p = tmp_path / "rendererDX11Monitor.ini"
    p.write_text(INI)
    (tmp_path / "core.ini").write_text("[Task]\ndisable_worker_boost=1\n")
    monkeypatch.setattr(engine, "default_path", lambda: p)
    return p


def test_research_own_reads_every_file(mon_ini):
    own = sw.research_own(mon_ini)
    assert own["LODMinFPSTarget"] == "120" and own["TireFlex"] == "1"
    assert own["User Options/maxParticleThreads"] == "6"
    assert own["core.ini:Task/disable_worker_boost"] == "1"
    assert own["core.ini:Task/max_num_default_worker_threads"] == ""


def test_variants_skip_own_values():
    own = {"LODMinFPSTarget": "120", "TireFlex": "1", "User Options/maxParticleThreads": "6",
           "User Options/particleThreadPriorityAdjust": "0", "core.ini:Task/disable_worker_boost": "1"}
    v = sl.research_variants(own)
    assert ("TireFlex", "1") not in v and ("TireFlex", "0") in v
    assert ("User Options/maxParticleThreads", "6") not in v
    assert ("core.ini:Task/max_num_default_worker_threads", "14") in v
    assert len(v) == 8


def test_research_sweep_runs_twice_keeps_own_lod_and_writes_summary(mon_ini):
    fake = Fake()
    s = sw.Sweep("research", SCENE, 90, mode="mine", status=lambda *a, **k: None, run_factory=fake,
                 launcher=None, sampler=None)
    out = s.run()
    prof = json.loads(out.read_text())
    assert prof["scenario"] == "research" and prof["costs"] == {}
    rows = prof["research"]
    assert len(rows) == 8 and all(len(r["runs"]) == 2 for r in rows)
    for c in fake.calls:
        st = c["settings"]
        assert st["VerticalSync"] == "0" and st.get("LimitFrameRate", "0") == "0"
        if c["variant"]["kind"] == "baseline":
            assert st["LODMinFPSTarget"] == "120"          # the person's own target, not switched off
    kinds = [c["variant"]["kind"] for c in fake.calls]
    gaps = [len(x) for x in "".join("B" if k == "baseline" else "x" for k in kinds).split("B") if x]
    assert max(gaps) <= sl.RESEARCH_BASELINE_EVERY
    assert len(prof["baseline_fps_runs"]) >= 3
    # never used for recommendations, but listed for the research table
    assert estimate.saved_profiles() == [] and estimate.latest_profile() is None
    assert estimate.saved_profiles(research=True)[0]["sweep"] == s.id
    table = sweep_gui.research_rows(prof)
    assert table[0][0] == "Dynamic detail fps target" and table[0][1] == "120"


def test_variant_text_for_hidden_keys():
    v = {"kind": "single", "changes": {"core.ini:Task/max_num_default_worker_threads": "14"}}
    assert sweep_gui.variant_text(v) == "Worker thread cap: 14"
