"""InfoEx tools: a weak layer where avalanches broke (twelfth list 46, ADR-884). Invented data only."""

import datetime as dt

import numpy as np
import pandas as pd
import pytest

from snowagent.infoex import breaks, exclude, guard, settings, sides, train
from tests.unit.test_infoex import _graded_vault

RNG = np.random.default_rng(4)


def _world(n: int = 6, per: int = 8):
    """Winters with one weak layer that goes down 1 cm a day from 1 December, and avalanches that break on it."""
    runs, br = {}, {}
    for y in range(2013, 2013 + n):
        k, d0 = ("bow_summit", f"{y}-{y + 1}"), dt.date(y, 12, 1)
        days = {d0 + dt.timedelta(days=i): (float(i), 2.0, 2.0, 1.0) for i in range(120)}
        runs[k] = {"layers": [(d0, "FC")], "hs": {d: 150.0 for d in days}, "tracks": [{"buried": d0, "kind": "FC", "basal": False, "weak": True, "days": days}]}
        br[k] = [(d0 + dt.timedelta(days=int(i)), float(i)) for i in RNG.choice(np.arange(15, 115), per, replace=False)]
    return runs, breaks.Breaks({k: [(r["layers"][0])] for k, r in runs.items()}, {}, br)


def _flood(runs):
    """Weak layers every 10 cm all winter."""
    return {k: {**r, "tracks": [{"buried": min(r["hs"]), "kind": "FC", "basal": False, "weak": True, "days": {d: (z, 2.0, 2.0, 1.0) for d in r["hs"]}}
                                for z in range(10, 150, 10)]} for k, r in runs.items()}


def test_credit_halves_at_forty_percent_off():
    c = breaks.depth_credit([50.0], np.array([50.0, 70.0, 50 / 1.4, 98.0]))
    assert c == pytest.approx([1, 0.5, 0.5, 0.25])
    assert breaks.depth_credit([], np.array([50.0])).tolist() == [0.0]


def test_right_depth_earns_and_weak_snow_everywhere_does_not():
    runs, obs = _world()
    every = {s for _, s in runs}
    assert breaks.break_skill(runs, obs, every) == pytest.approx(1.0)
    assert breaks.break_skill(_flood(runs), obs, every) < 0.1
    assert breaks.break_skill({k: {**r, "tracks": []} for k, r in runs.items()}, obs, every) == 0.0
    assert breaks.break_skill(runs, obs, {"1999-2000"}) is None
    assert breaks.score(runs, obs, every) == pytest.approx(100.0)


def test_control_moves_the_avalanches_with_their_winter():
    runs, obs = _world()
    moved = sides.wrong_winter(obs, list(runs), 1)
    assert isinstance(moved, breaks.Breaks) and moved.breaks != obs.breaks
    assert all(k[1] == train_season(d) for k, v in moved.breaks.items() for d, _ in v)
    assert sides.side("Bx").control


def train_season(d: dt.date) -> str:
    y = d.year if d.month >= 9 else d.year - 1
    return f"{y}-{y + 1}"


def _records(years=range(2013, 2024)) -> pd.DataFrame:
    rows = []
    for y in years:
        for i in range(8):
            base = {"date_local": dt.date(y + 1, 1, 2 + i), "date_occurred": None, "location": "Plot A", "rec": f"{y}-{i}", "character": "Persistent Slab",
                    "slab_cm": 40.0 + i, "layer_grain": None, "layer_name": None}
            rows.append(base)
        rows += [{**base, "rec": f"{y}-s", "character": "Storm Slab", "layer_grain": "SH"}, {**base, "rec": f"{y}-n", "slab_cm": None},
                 {**base, "rec": f"{y}-g", "character": None, "layer_grain": "FC", "date_occurred": dt.date(y, 12, 30), "slab_cm": 90.0},
                 {**base, "rec": f"{y}-x", "slab_cm": 900.0}, {**base, "rec": f"{y}-e", "location": "Elsewhere"}]
    return pd.DataFrame(rows)


def _settings(tmp_path, **more):
    st = settings.load(_graded_vault(tmp_path) / "settings.yaml")
    return st.model_copy(update={"locations": {"Plot A": "bow_summit"}, "first_season": "2012-2013", **more})


def test_only_persistent_avalanches_at_the_plots_in_open_winters(tmp_path):
    obs = breaks.observed({"avalanche": _records()}, _settings(tmp_path))
    assert {s for _, s in obs.breaks} == {f"{y}-{y + 1}" for y in range(2013, 2023)} and max(s for _, s in obs.breaks) == train.LAST_OPEN
    got = obs.breaks[("bow_summit", "2013-2014")]
    assert len(got) == 9 and (dt.date(2013, 12, 30), 90.0) in got  # the day it ran, not the day it was reported


def test_listed_days_never_reach_the_side(tmp_path):
    st = _settings(tmp_path)
    ex = [settings.FatalityExclusion.model_validate({"date": d}) for d in ("2014-01-03", "2014-12-30")]  # reported on, and ran on
    st = st.model_copy(update={"fatality_exclusions": ex})
    kept, _, _ = exclude.apply({"avalanche": _records()}, st)
    obs = breaks.observed(kept, st)
    assert dt.date(2014, 1, 3) not in {d for d, _ in obs.breaks[("bow_summit", "2013-2014")]}
    assert dt.date(2014, 12, 30) not in {d for d, _ in obs.breaks[("bow_summit", "2014-2015")]}


def test_too_few_avalanches_stop_the_side(tmp_path):
    st = _settings(tmp_path)
    for data in ({}, {"avalanche": _records(range(2013, 2016))}):
        with pytest.raises(guard.VaultError, match="Too few persistent avalanches"):
            breaks.observed(data, st)
