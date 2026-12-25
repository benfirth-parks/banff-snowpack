"""InfoEx tools: layer lifetimes and the storm-total report (twelfth list 28 to 32, ADR-862). Invented data only."""

import datetime as dt
import json
import shutil

import numpy as np
import pandas as pd
import pytest
from typer.testing import CliRunner

from snowagent.infoex import checks, formats, guard, lifetimes, queue, settings, sides, storms
from snowagent.infoex.cli import app
from tests.unit.test_infoex import ROOT, _graded_vault, _Here, _run_all, _run_vault

W0 = dt.date(2014, 10, 1)
N = 200


def day(k: int, year: int = 2014) -> dt.date:
    return dt.date(year, 10, 1) + dt.timedelta(days=k)


def _run(tracks: list[tuple], year: int = 2014, rate: float = 1.0) -> dict:
    """(burial, grain, first day, last day) in days from 1 October; every old surface goes down ``rate`` cm a day."""
    k = np.arange(N)
    cm = np.where(k[:, None] >= k[None], rate * (k[:, None] - k[None]), np.nan)
    return {"layers": [(day(b, year), g) for b, g, _, _ in tracks], "hs": {day(i, year): 20.0 + rate * i for i in range(N)},
            "tracks": [{"buried": day(b, year), "kind": g, "basal": False, "weak": True,
                        "days": {day(d, year): (rate * (d - b), 2.0, 2.0, 1.0) for d in range(a, z + 1)}} for b, g, a, z in tracks],
            "marks": {"days": [day(i, year) for i in range(N)], "cm": cm}}


def test_states_take_active_over_dormant_and_skip_blank():
    h = [(day(1), "dormant", 1.0, None), (day(1), "active", None, None), (day(2), None, None, None), (day(3), "dormant", None, None)]
    assert lifetimes.states(h) == ((day(1), "active"), (day(3), "dormant"))


def test_parts_of_a_layers_life():
    b = day(50)
    seen = tuple((day(50 + k), s) for k, s in [(5, "active"), (25, "active"), (40, "dormant"), (70, "active"), (80, "dormant")])
    p = lifetimes.parts(b, seen)
    assert p["young"] == [day(55)] and p["middle"] == [day(75)]
    assert p["woken"] == [day(55), day(75), day(90), day(120)]  # the dormant spell counts, what follows the last active day doesn't
    assert "woken" not in lifetimes.parts(b, seen[:3])


@pytest.mark.parametrize("by", ["date", "surface"])
def test_credit_fades_with_the_date_and_ends_with_the_layer(by):
    c = lifetimes.credit(_run([(60, "FC", 60, 90)]), "FC", by)
    assert c[80, 60] == 1 and c[91, 60] > 0 and c[100, 60] == 0 and c[57].max() == 0
    assert c[80, 67] == pytest.approx(0.5 if by == "date" else 0.5 ** (4 / 7), abs=0.12) and c[80, 30] == 0
    assert lifetimes.credit(_run([(60, "FC", 60, 90)]), "SH", by)[80, 60] == 0.5


def _lives(n: int = 12, last: int = 45) -> tuple[dict, lifetimes.Lives]:
    runs, life = {}, {}
    for i in range(n):
        y = 2008 + i
        k = ("bow_summit", f"{y}-{y + 1}")
        runs[k] = _run([(80, "FC", 80, 80 + last)], y)
        life[k] = [(day(80, y), "FC", tuple((day(80 + a, y), "active") for a in range(2, 46, 4)))]
    return runs, lifetimes.Lives({k: [(b, f) for b, f, _ in v] for k, v in life.items()}, {}, life)


def test_held_rewards_layers_that_last_and_not_weak_snow_everywhere():
    runs, obs = _lives()
    every = {s for _, s in runs}
    good = lifetimes.held_parts(runs, obs, every)
    assert set(good) == {"young", "middle"} and min(good.values()) > 0.95
    short = lifetimes.held_parts(_lives(last=12)[0], obs, every)
    assert short["young"] > 0.8 and short["middle"] < 0.05
    flood = {k: _run([(b, "FC", b, N - 1) for b in range(10, 190, 7)], int(k[1][:4])) for k in runs}
    assert abs(lifetimes.held(flood, obs, every)) < 0.1
    assert lifetimes.held(runs, obs, set(sorted(every)[:9])) is None  # under 10 layers
    moved = sides.wrong_winter(obs, list(runs), 1)
    assert isinstance(moved, lifetimes.Lives) and all(b.year == int(k[1][:4]) for k, v in moved.life.items() for b, *_ in v)


def test_survival_counts_an_open_end_as_at_least_this_long():
    s = lifetimes.surviving([10, 20, 20, 40], [True, False, True, False])
    assert s[0] == 1 and s[10 - 5] == 0.75 and s[-1] == pytest.approx(0.5)


def test_healing_prefers_the_right_order_of_grains():
    runs, life = {}, {}
    for i in range(12):
        y, k = 2008 + i, ("bow_summit", f"{2008 + i}-{2009 + i}")
        runs[k] = _run([(40, "FC", 40, 100), (110, "SH", 110, 130)], y)
        life[k] = [(day(b, y), g, ((day(b + 1, y), "active"), (day(b + n, y), "active"), (day(b + n + 2, y), "dormant")))
                   for b, g, n in ((40, "FC", 50), (110, "SH", 15))]
    obs, every = lifetimes.Lives({}, {}, life), {s for _, s in runs}
    right = lifetimes.healing(runs, obs, every)
    swapped = {k: _run([(40, "FC", 40, 60), (110, "SH", 110, 170)], int(k[1][:4])) for k in runs}
    assert right > 0.9 and lifetimes.healing(swapped, obs, every) < right - 0.2


def test_too_few_layers_stop_the_side(tmp_path):
    v = _graded_vault(tmp_path, years=range(2013, 2015))
    with pytest.raises(guard.VaultError, match="Too few dated"):
        lifetimes.observed(formats.combine(formats.read_folder(v / "incoming", fake=True)), settings.load(v / "settings.yaml"))


def test_observed_takes_dated_layers_of_open_winters_with_a_status(tmp_path):
    st = settings.load(_graded_vault(tmp_path) / "settings.yaml")
    rows = [{"date_local": day(70 + a, y), "layer_name": n, "layer_id": f"{y}{n}", "status": s, "depth_min_cm": 10.0, "depth_max_cm": None}
            for y in range(2014, 2024) for n in ("Dec 1 FC", "Dec 5 SH", "Dec 3 crust", "basal DH Nov 1") for a, s in ((0, "Active"), (9, "Dormant"))]
    obs = lifetimes.observed({"pwl": pd.DataFrame(rows)}, st)
    assert {s for _, s in obs.life} == {f"{y}-{y + 1}" for y in range(2014, 2023)}  # 2023-24 is locked
    assert obs.life[("bow_summit", "2014-2015")] == [
        (dt.date(2014, 12, 1), "FC", ((day(70), "active"), (day(79), "dormant"))), (dt.date(2014, 12, 5), "SH", ((day(70), "active"), (day(79), "dormant")))]
    assert set(obs.layers[("bow_summit", "2014-2015")]) == {(dt.date(2014, 12, 1), "FC"), (dt.date(2014, 12, 5), "SH")}


# ------------------------------------------------------------------------------------------------------------ the report

def _storm_world(new: float, settle: float, site: float = 1.0) -> tuple[dict, pd.DataFrame, pd.DataFrame]:
    """Recorded snow and layers for a model whose new snow is ``new`` times and whose later settling ``settle`` times the truth."""
    rng = np.random.default_rng(1)
    runs, wx, pwl = {}, [], []
    for y in range(2012, 2021):
        runs[("bow_summit", f"{y}-{y + 1}")] = _run([], y, 3.0)
        wx += [{"date_local": day(k, y), "location": "Plot A", "hn24_cm": max(0.0, 3 / new + rng.normal(0, 0.1))} for k in range(40, 190)]
        for b in (60, 100):
            for a in range(4, 60, 7):
                z = 3 * a * site / new / (settle if a > 20 else 1.0)
                pwl.append({"date_local": day(b + a, y), "location": "Plot A", "layer_name": "x", "burial_date": day(b, y), "grain": "FC",
                            "status": "Active", "depth_min_cm": z * 0.9, "depth_max_cm": z * 1.1, "layer_id": f"{y}{b}"})
    return runs, pd.DataFrame(wx), pd.DataFrame(pwl)


@pytest.mark.parametrize("new,settle,site,wrong,text", [
    (1.0, 1.0, 1.0, set(), "No part is clearly wrong"), (0.7, 1.0, 1.0, {"snow", "week"}, "too shallow"),
    (1.0, 0.75, 1.0, {"later"}, "settles too much"), (1.0, 1.0, 1.5, {"week"}, "where it snows more or less")])
def test_report_names_the_planted_cause(tmp_path, new, settle, site, wrong, text):
    v = _graded_vault(tmp_path)
    st = settings.load(v / "settings.yaml")
    st = st.model_copy(update={"locations": {"Plot A": "bow_summit"}, "first_season": "2012-2013"})
    runs, wx, pwl = _storm_world(new, settle, site)
    res = storms.read(storms.new_snow(wx, runs, st), *storms.layer_gaps(pwl, runs, st))
    assert all(res.values()) and {k for k, r in res.items() if r["wrong"]} == wrong, res
    assert text in storms.words(res)


def test_report_says_when_there_is_too_little():
    assert storms.words(storms.read([], [], [])).count("too few records") == 3


def test_report_runs_in_the_vault_and_shows_nothing(tmp_path, monkeypatch):
    v, pack, files = _run_vault(tmp_path, monkeypatch, [{"test": "storms", "model": "main.json"}])
    monkeypatch.setattr(storms, "ProcessPoolExecutor", _Here)
    r = _run_all(v, pack, files, "--only-check")
    assert r.exit_code != 0 and "No stored model" in r.output
    shutil.copy(ROOT / "config" / "site_main_model.json", files / "main.json")
    r = _run_all(v, pack, files)
    assert "1 of 1 tests finished" in r.output and "too few" not in r.output and not (files / "out.json").exists(), r.output
    assert "too few records" in (v / "run-all" / "storms" / "answer.md").read_text()
    assert "too few records" in CliRunner().invoke(app, ["answers", str(v)]).output
    assert json.loads((v / "run-all" / "last.json").read_text())["tests"][0]["leaves"] == queue.TESTS["storms"].leaves == "nothing"


def test_layer_rows_carry_their_history():
    pwl = pd.DataFrame([{"date_local": day(70 + k), "layer_name": "Dec 9 FC", "layer_id": "a", "status": s, "depth_min_cm": 10.0, "depth_max_cm": None}
                        for k, s in ((20, "Dormant"), (0, "Active"), (30, None))])
    assert checks.infoex_layers(pwl)["history"][0] == [
        (day(70), "active", 10.0, None), (day(90), "dormant", 10.0, None), (day(100), None, 10.0, None)]
