from irbench import journey

NEW = {"signed_in": False, "screen_set": False, "runs": 0, "mine_runs": 0, "improved": False,
       "retest_due": False, "submitted": False, "who": "–"}


def test_steps_go_in_order_and_share_is_optional():
    assert journey.current(NEW) == "signin"
    st = dict(NEW, signed_in=True, screen_set=True)
    assert journey.current(st) == "bench"
    st.update(runs=2, mine_runs=1)
    assert journey.current(st) == "improve"
    st["improved"] = True
    assert journey.current(st) is None and journey.finished(st)      # not shared: still finished


def test_next_step():
    assert journey.next_step(NEW)[1] == "bench"
    st = dict(NEW, runs=1, mine_runs=1, who="CPU")
    text, action = journey.next_step(st)
    assert action == "improve" and text.startswith("Your CPU")
    assert journey.next_step(dict(st, improved=True, retest_due=True))[1] == "retest"
    assert journey.next_step(dict(st, improved=True, signed_in=True))[1] == "share"
    assert journey.next_step(dict(st, improved=True, signed_in=True, submitted=True)) is None
