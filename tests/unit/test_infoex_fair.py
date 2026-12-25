"""The fairer weak-layer score (ADR-812), on invented layers only."""

import datetime as dt

import pytest

from snowagent.infoex.fair import fair_record_score, layer_skill
from snowagent.infoex.train import Observed

W = "2014-2015"
D = dt.date(2015, 1, 10)


def day(n: int) -> dt.date:
    return D + dt.timedelta(days=n)


def test_credit_fades_with_days_and_stops():
    s = [layer_skill([(W, [(D, "FC")], [(day(n), "FC")])]) for n in (0, 3, 4, 7, 14, 22)]
    assert s[0] == 1.0 and s == sorted(s, reverse=True)
    assert s[1] - s[2] < 0.1  # no cliff after day 3
    assert 0.4 < s[3] < 0.5 and s[4] > 0 and s[5] == 0.0


def test_a_layer_the_records_do_not_name_is_not_an_error():
    alone = layer_skill([(W, [(D, "FC")], [(D, "FC")])])
    assert layer_skill([(W, [(D, "FC")], [(D, "FC"), (day(50), "DH")])]) == alone == 1.0
    # but filling the winter with layers earns little when the recorded dates are missed by a few days
    many = [(day(n), "FC") for n in range(-70, 90, 8)]
    assert layer_skill([(W, [(day(4), "FC")], many)]) < 0.1 < layer_skill([(W, [(day(4), "FC")], [(D, "FC")])])


def test_grain_and_empty_winters():
    assert layer_skill([(W, [(D, "SH")], [(D, "FC")])]) < 0.5
    assert layer_skill([(W, [(D, None)], [(D, "SH")])]) == 1.0
    assert layer_skill([]) is None and layer_skill([(W, [], [(D, "FC")])]) is None
    assert layer_skill([(W, [(D, "FC")], [])]) == 0.0


def test_score_keeps_depth_and_the_winters_asked_for():
    k, other = ("bow_summit", W), ("bow_summit", "2015-2016")
    runs = {k: {"layers": [(D, "FC")], "hs": {D: 50.0, day(1): 100.0}},
            other: {"layers": [], "hs": {}}}
    obs = Observed({k: [(D, "FC")], other: [(dt.date(2016, 1, 5), "FC")]}, {k: {D: 100.0, day(1): 200.0}})
    assert fair_record_score(runs, obs, {W}) == pytest.approx(100.0)
    assert fair_record_score(runs, obs, {W, "2015-2016"}) < 80.0
    assert fair_record_score(runs, Observed({}, obs.depth), {W}) == pytest.approx(100.0)
    assert fair_record_score(runs, Observed({}, {}), {W}) is None
