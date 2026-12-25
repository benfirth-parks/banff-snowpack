"""Side D: doubled and shifted dates tidied before a training (ADR-871). Invented layers only."""

import datetime as dt

from snowagent.infoex import sides
from snowagent.infoex.fair import fair_record_score
from snowagent.infoex.tidy import best_shift, join_doubles, tidy
from snowagent.infoex.train import Observed

D = dt.date(2015, 1, 10)


def day(n: int, d: dt.date = D) -> dt.date:
    return d + dt.timedelta(days=n)


def _winters(by: int) -> tuple[dict, Observed]:
    runs, layers = {}, {}
    for y in range(2012, 2018):
        k = ("bow_summit", f"{y}-{y + 1}")
        own = [day(n + 3 * (y % 4), dt.date(y, 12, 1)) for n in (0, 23, 60)]
        runs[k] = {"layers": [(d, "FC") for d in own], "hs": {}}
        layers[k] = [(day(by, d), "FC") for d in own]
    return runs, Observed(layers, {})


def test_doubles_join_only_when_close_and_alike():
    assert join_doubles([(D, "SH"), (day(2), "SH"), (day(1), None)]) == [(day(1), "SH")]
    assert join_doubles([(D, "SH"), (day(2), "FC")]) == [(D, "SH"), (day(2), "FC")]
    assert join_doubles([(D, "SH"), (day(4), "SH")]) == [(D, "SH"), (day(4), "SH")]
    assert join_doubles([]) == []


def test_one_shift_is_found_and_undone():
    for by in (-6, 0, 4):
        runs, obs = _winters(by)
        assert best_shift(obs.layers, runs) == -by
        assert tidy(obs, runs).layers == {k: v["layers"] for k, v in runs.items()}
    runs, obs = _winters(-6)
    every = {s for _, s in runs}
    assert fair_record_score(runs, tidy(obs, runs), every) == 100.0 > 70.0 > fair_record_score(runs, obs, every)


def test_nothing_to_line_up_means_no_shift():
    runs, obs = _winters(-6)
    assert best_shift(obs.layers, {}) == 0
    assert best_shift({}, runs) == 0


def test_control_is_tidied_too():
    assert sides.side("Dx").prepare == sides.side("D").prepare and sides.load("tidy:tidy") is tidy
