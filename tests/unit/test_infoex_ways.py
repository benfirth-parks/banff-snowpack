"""Other ways for the records to steer a training (twelfth list 55 to 61, 64; ADR-880). Invented data only."""

import datetime as dt
import json

import numpy as np
import pytest

from snowagent.infoex import sides, train, ways
from snowagent.infoex.fair import fair_record_score
from tests.unit.test_infoex import _run_all, _run_vault

W = ("a", "b", "c", "d")


def row(pit, rec, spread=(0, 0, 0, 0)):
    return {"pit": pit, "rec": rec, "pit_w": {w: [5 * (pit + s), 5] for w, s in zip(W, spread, strict=True)}}


def names(rows, out):
    return [rows.index(x) for x in out]


def test_plain_rule_is_the_first_trainings_objective():
    rng = np.random.default_rng(1)
    rows = [row(float(p), float(r)) for p, r in zip(rng.normal(60, 1, 12), rng.uniform(20, 60, 12), strict=True)]
    want = sorted(rows, key=lambda x: -train.objective("F", x["pit"], x["rec"], 60.0, 0.25))
    assert ways.order("sum", rows, 60.0, 4, 8, 0.25) == want


def test_records_count_only_when_they_agree():
    with_pits = [row(60, 10), row(61, 20), row(62, 30), row(61.5, 60)]
    assert names(with_pits, ways.order("agree", with_pits, 60, 1, 8, 0.25))[0] == 3
    against = [row(60, 60), row(61, 30), row(62, 20)]
    assert names(against, ways.order("agree", against, 60, 1, 8, 0.25)) == [2, 1, 0]


def test_records_break_ties_only():
    # 1 is within the winter-to-winter error of 0 and the records like it; 2 is clearly worse on pits, whatever they say
    rows = [row(62, 10), row(61.8, 50, (2, -2, 2, -2)), row(61, 99, (0.1, -0.1, 0.1, -0.1))]
    assert names(rows, ways.order("ties", rows, 60, 1, 8, 0.25)) == [1, 0, 2]
    assert ways.paired_error(rows[0]["pit_w"], rows[0]["pit_w"]) == 0.0


def test_paired_error_is_that_of_the_mean_difference():
    d = np.array([1.0, -2.0, 0.5, 3.0])
    a, b = {w: [10.0, 1] for w in W}, {w: [10.0 - x, 1] for w, x in zip(W, d, strict=True)}
    assert ways.paired_error(a, b) == pytest.approx(d.std(ddof=1) / 2)


def test_records_choose_first_and_pits_last():
    rows = [row(62, 10), row(59, 50), row(57, 99)]  # the last is more than 2 points below the start
    assert ways.first_rounds(8) == 3
    assert names(rows, ways.order("first", rows, 60, 3, 8, 0.25)) == [1, 0, 2]
    assert names(rows, ways.order("first", rows, 60, 4, 8, 0.25)) == [0, 1, 2]


def test_two_kinds_of_survivors_and_the_pits_best_on_top():
    rows = [row(62, 10), row(61.9, 20), row(61.8, 30), row(59, 80), row(57, 99)]
    assert names(rows, ways.survivors("two", rows, 60, 8, 8, 0.25, 3)) == [0, 1, 3]
    none = [row(62, None), row(63, None)]
    assert names(none, ways.survivors("two", none, 60, 8, 8, 0.25, 1)) == [1]


def test_half_of_the_winters_changes_each_round_and_ends_with_all():
    w = [f"{y}-{y + 1}" for y in range(2012, 2023)]
    sets = [ways.half(w, 5, r, 8) for r in range(1, 9)]
    assert sets[-1] == set(w) and {len(s) for s in sets[:-1]} == {6} and len({frozenset(s) for s in sets}) > 4
    assert sets == [ways.half(w, 5, r, 8) for r in range(1, 9)]


def test_records_weigh_less_where_pits_are_many():
    cases = [{"id": f"BOW_{i}", "season": "2014-2015"} for i in range(3)] + [{"id": "GOAT_1", "season": "2015-2016"}]
    k = [("bow_summit", "2014-2015"), ("goats_eye", "2015-2016"), ("simpson", "2014-2015")]
    assert ways.pit_weights(cases, k, {"2015-2016"}) == {k[0]: 0.25, k[1]: 1.0, k[2]: 1.0}
    d = dt.date(2015, 1, 10)
    runs = {k[0]: {"layers": [(d, "FC")], "hs": {d: 100.0}}, k[2]: {"layers": [], "hs": {d: 100.0}}}
    obs = train.Observed({k[0]: [(d, "FC")], k[2]: [(d, "FC")]}, {})
    even, less = (fair_record_score(runs, obs, {"2014-2015"}, s) for s in (None, {k[0]: 0.25, k[2]: 1.0}))
    assert even == pytest.approx(fair_record_score(runs, obs, {"2014-2015"}, {k[0]: 0.3, k[2]: 0.3}))
    assert even > less > 0


def test_every_way_trains_in_the_vault_and_only_settings_come_out(tmp_path, monkeypatch):
    keys = [k for k in sides.SIDES if sides.SIDES[k].way]
    assert len(keys) == 8 and {sides.SIDES[k].way for k in keys} == set(ways.WAYS)
    v, pack, files = _run_vault(tmp_path, monkeypatch, [{"test": "train", "sides": [*keys, "F55x"]}])
    r = _run_all(v, pack, files)
    assert r.exit_code == 0 and "unexpected" not in r.output, r.output
    runs = json.loads((files / "out.json").read_text())["runs"]
    assert set(runs) == {f"A-h-{k}" for k in [*keys, "F55x"]}
    assert all(set(x) == {"schema_version", "family", "genes"} for x in runs.values())
    start = json.loads((pack / "starts" / "A.json").read_text())["genes"]["snow_mult_bow"]
    assert runs["A-h-F57"]["genes"]["snow_mult_bow"] == runs["A-h-P57"]["genes"]["snow_mult_bow"] == pytest.approx(start, rel=0.005)
    states = {f.stem: json.loads(f.read_text()) for f in (v / "training").glob("*/*.json")}
    assert states["A-h-P57"]["pool"][0]["rec"] is None and len(states["A-h-F61"]["pool"][0]["by_round"]) == 2
    assert _run_all(v, pack, files).output.count("already finished") == 9


def test_a_second_random_start_comes_after_every_side_had_its_first(tmp_path, monkeypatch):
    v, pack, files = _run_vault(tmp_path, monkeypatch, [{"test": "train", "sides": ["P", "P57"], "starts": 2}])
    order, real = [], train.train_one
    monkeypatch.setattr(train, "train_one", lambda pool, f, pk, g, s, arm, *a, **k: order.append((s, arm)) or real(pool, f, pk, g, s, arm, *a, **k))
    assert _run_all(v, pack, files).exit_code == 0
    first = int((v / "training" / "hidden-start").read_text())
    assert order == [(first, "P"), (first, "P57"), (first + 1, "P"), (first + 1, "P57")]
    assert set(json.loads((files / "out.json").read_text())["runs"]) == {"A-h-P", "A-h-P57", "A-h2-P", "A-h2-P57"}
