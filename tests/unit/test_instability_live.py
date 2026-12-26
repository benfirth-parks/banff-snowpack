"""The instability tab's daily reading (ADR-883) is the past-winter check's reading, not a look-alike."""
import importlib
import json
import sys
from pathlib import Path
from types import SimpleNamespace

import numpy as np
import pytest

from snowagent.ops import instability as inst

ROOT = Path(__file__).resolve().parents[2]
LOCKED, TAB = json.loads((ROOT / inst.LOCKED).read_text()), json.loads((ROOT / inst.TAB).read_text())


@pytest.fixture(scope="module")
def past():
    here = str(ROOT / "scripts" / "instability_measure")
    names = ("features", "measure", "swiss")
    sys.path.insert(0, here)
    saved = {n: sys.modules.pop(n, None) for n in names}
    try:
        yield SimpleNamespace(**{n: importlib.import_module(n) for n in names})
    finally:
        sys.path.remove(here)
        for n in names:
            sys.modules.pop(n, None)
            if saved[n] is not None:
                sys.modules[n] = saved[n]


def _column(rng, day):
    """A made-up column, surface first, in the past-winter check's file layout."""
    n = 60
    dz = rng.uniform(0.01, 0.05, n)
    rho = np.sort(rng.uniform(60, 380, n))
    cls = rng.choice([1, 2, 2, 2, 3, 4, 5, 6, 8], n)
    top, load = np.concatenate([[0], np.cumsum(dz)[:-1]]), np.concatenate([[0], np.cumsum(rho * dz)[:-1]])
    age = np.sort(rng.uniform(1, 2000, n))
    return np.column_stack([np.full(n, day), top, dz, rho, rng.uniform(1, 5, n), load, age, np.full(n, -5.0), np.zeros(n), cls,
                            rng.uniform(0.1, 5, n), rng.uniform(0.2, 3, n), rng.uniform(0.1, 2, n), np.zeros(n), rng.choice([0, 0, 0, 5], n)])


def test_reading_matches_the_past_winter_code(past, tmp_path):
    rng = np.random.default_rng(3)
    hours, days = 24 * 90, [60, 70, 80]
    el = np.concatenate([_column(rng, d) for d in days])
    wx = SimpleNamespace(t=np.arange(hours, dtype=float), ta=rng.normal(-6, 6, hours), vw=rng.gamma(2, 2, hours), sw=rng.uniform(0, 400, hours),
                         psum=rng.exponential(0.3, hours))
    f = tmp_path / "made-up-0_2015.npz"
    np.savez(f, el=el, rh=np.full(hours, 0.8), hs=np.ones(hours), **vars(wx))
    S, L = past.features.one((f, 0))
    layer, spot = past.features.LAYER.index, past.features.SPOT.index
    score = np.mean([past.swiss.structure(g, L[:, [layer(c) for c in past.swiss.COLS]]) for g in LOCKED["genes"]], 0)
    assert list(past.swiss.COLS) == LOCKED["signs"]
    for r, d in enumerate(days):
        e = el[el[:, 0] == d]
        e = dict(zip(("top", "dz", "rho", "hard", "load", "age"), e[:, 1:7].T, strict=True)) | {
            "cls": e[:, 9].astype(int), "tau": e[:, 10], "sk": e[:, 11], "rc": e[:, 12], "wet": e[:, 14]}
        got = inst.spot_day(e, wx, d * 24 + 18, LOCKED)
        want = S[r, [spot(k) for k in inst.WEATHER]]
        assert np.allclose(got["x"], want, rtol=1e-4, atol=2e-3)
        for p, (lo, hi) in inst.BAND_M.items():
            k = (L[:, 0] == r) & (L[:, layer("depth")] >= lo) & (L[:, layer("depth")] <= hi) & (L[:, layer("wet")] < 1)
            assert k.any() and got[p][0] == pytest.approx(score[k].max(), abs=1e-3)


def _spot(**kw):
    mid = [(a + b) / 2 for a, b in zip(TAB["low"], TAB["high"], strict=True)]
    return {"x": mid, "persistent": [0.5, 40, "FC"], "deep": None} | kw


def test_region_row_needs_enough_spots_and_marks_held_weather():
    assert inst.region_row("2026-12-20", [_spot()] * 19, LOCKED, TAB, False, 30)["parts"] is None
    assert inst.region_row("2026-12-20", [_spot()] * 40, LOCKED, TAB, False, 88)["parts"] is None
    r = inst.region_row("2026-12-20", [_spot()] * 50, LOCKED, TAB, False, 88)
    assert r["held"] == [] and set(r["parts"]) == {"storm", "persistent", "deep"}
    assert all(0 <= p["rank"] <= 100 and p["step"] in (0, 1, 2) for p in r["parts"].values())
    assert "with_layer" not in r["parts"]["storm"] and r["parts"]["deep"]["with_layer"] == 0
    assert "size" in r["parts"]["deep"] and "size" not in r["parts"]["persistent"]
    x = _spot()["x"]
    top = x[:6] + [TAB["high"][6]] + x[7:]
    windy = inst.region_row("2026-12-20", [_spot(x=x[:6] + [90.0] + x[7:])] * 50, LOCKED, TAB, False, 88)
    assert windy["held"] == ["vmax24"]  # beyond the ten winters: read as the windiest of them, and said so
    assert windy["parts"] == inst.region_row("2026-12-20", [_spot(x=top)] * 50, LOCKED, TAB, False, 88)["parts"]


def test_a_weaker_layer_never_lowers_the_rank():
    ranks = [inst.region_row("2027-01-20", [_spot(persistent=[v, 40, "FC"], deep=[v, 90, "DH"])] * 50, LOCKED, TAB, False, 50)["parts"]
             for v in (0.2, 0.5, 0.8)]
    for p in ("persistent", "deep"):
        assert ranks[0][p]["rank"] <= ranks[1][p]["rank"] <= ranks[2][p]["rank"]
    assert len({r["storm"]["rank"] for r in ranks}) == 1  # storm is plain weather


def test_summary_is_labelled_and_keeps_days_and_forecast_apart():
    recs = [{"id": f"s{i}", "name": "x", "park": "Banff", "aspect": "N", "elev_m": 2300.0,
             "instability": {"days": {"2026-12-20": _spot()}, "forecast": {"2026-12-21": _spot()}}} for i in range(30)]
    s = inst.summary(recs, {"run_id": "r"}, LOCKED, TAB)
    assert "not an avalanche forecast" in s["label"] and s["latest"] == "2026-12-20" and len(s["spots"]) == 30
    assert [d["forecast"] for d in s["days"]] == [False, True]
    assert inst.summary([], {"run_id": "r"}, LOCKED, TAB)["latest"] is None


def test_the_tab_uses_past_winters_only():
    assert max(TAB["winters"]) == 2021 and [c for c in TAB["weather"]] == list(inst.WEATHER)


def test_forecast_wind_is_put_on_the_past_scale():
    v = inst.past_wind(np.array([0.0, 1.76, 6.74, 13.48, np.nan]), TAB)
    assert np.allclose(v[:4], [0, 1.77, 4.48, 8.96]) and np.isnan(v[4])
    x = np.linspace(0, 20, 200)
    assert (np.diff(inst.past_wind(x, TAB)) > 0).all()
