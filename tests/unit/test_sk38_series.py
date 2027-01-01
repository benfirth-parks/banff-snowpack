"""SK38-CCL by day and layer for its research page (ADR-1025): the map's own number, kept per day, nothing recalculated."""

from __future__ import annotations

import json

import numpy as np
import pandas as pd

from snowagent.lab.services.sk38_ccl import column_sk38_ccl, weakest
from snowagent.ops import main_model as mm
from snowagent.web import sk38_series as sk
from tests.unit.test_main_model import _model, _pit, _wx


def _season(sk38_days):
    times = pd.date_range("2027-01-01", periods=96, freq="h", tz="UTC")
    g, new_ext, _v = mm.model_parts(_model().checked_genome())
    rec = {"profile_id": "P1", "obs_time_utc": "2027-01-03T00:00:00+00:00"}
    return mm.step_season(_wx(psum=0.5), times, [(rec, _pit(48.0, hs=1.5))], g, new_ext, "GOAT",
                          lambda ts: ts.hour % 6 == 0, sk38_days)


def test_a_season_keeps_one_day_per_18_utc_profile_and_changes_nothing_else():
    days: dict = {}
    nowcast, hs, used = _season(days)
    plain = _season(None)
    assert nowcast == plain[0] and hs.equals(plain[1]) and used == plain[2]  # the run itself is untouched
    assert sorted(days) == ["2027-01-01", "2027-01-02", "2027-01-03", "2027-01-04"]
    by_t = {p["t"]: p for p in nowcast}
    for d, (date, hs_cm, layers, fc) in days.items():
        assert date == d and fc == 0 and hs_cm == by_t[d + "T18"]["hs"]
        assert abs(sum(x[0] for x in layers) - hs_cm) < 0.1 * len(layers) + 0.1  # the whole column, bottom to top
        assert layers[-1][2] is None  # no reading at the surface
    assert days["2027-01-04"][1] >= 149 and any(x[1] == "FC" for x in days["2027-01-04"][2])  # the pit's facets


def test_layers_are_the_columns_own_reading_and_lowest_matches_the_maps():
    from snowagent.lab.agents.column import run_hours

    g, new_ext, _v = mm.model_parts(_model().checked_genome())
    col = None
    for c, _n, _i in run_hours(_wx(psum=0.5), _pit(0.0, hs=1.5), g, new_ext(), "GOAT", 60.0):
        col = c
    layers = sk.column_layers(col)
    v = column_sk38_ccl(col)
    vals = [x[2] for x in layers if x[2] is not None]
    assert vals and min(vals) == round(float(np.nanmin(v)), 2)  # merging equal neighbours never changes the lowest
    low, ref = sk.lowest(layers), weakest(v, np.asarray(col.dz, dtype=float)[::-1])
    assert low[0] == round(ref[0], 2) and abs(low[1] - ref[1] * 100) < 0.1 * len(layers) + 0.1
    assert all(a[1] != b[1] or a[2] != b[2] for a, b in zip(layers, layers[1:], strict=False))  # neighbours differ
    assert sk.lowest([[10.0, "RG", None]]) is None


def test_plot_files_and_index(tmp_path):
    run = {"run_id": "main-x", "genome_hash": "g", "forcing_hash": "f", "engine": {"version": "lab"}, "name": "Carver Daniels",
           "restarts": {"pits": [{"id": "P1", "t": "2026-12-09T19:23"}], "profile_ids": ["P1"]}}
    days = [sk.day("2026-12-09", 61.04, [[40.0, "FC", 1.2], [21.0, "RG", None]])]
    name = sk.write_plot(tmp_path, "bow_summit", "2026-2027", run, days)
    f = json.loads((tmp_path / name).read_text())
    assert f["run_id"] == "main-x" and f["profile_ids"] == ["P1"] and f["restarts"] == ["2026-12-09"]
    assert f["mode"] is None
    assert f["days"] == [["2026-12-09", 61.0, [[40.0, "FC", 1.2], [21.0, "RG", None]], 0]]
    idx = sk.write_index(tmp_path, {"bow_summit": "Bow Summit"})
    assert idx["files"] == {"bow_summit": {"2026-2027": name}} and idx["sites"] == {"bow_summit": "Bow Summit"}
    assert "not an avalanche forecast" in idx["label"].lower() and "stable" not in idx["label"].lower()


def test_map_files_one_per_spot_and_old_ones_go(tmp_path):
    (tmp_path / "gone.json").write_text("{}")
    recs = [{"id": "named-a-0", "name": "A", "kind": "tour", "elev_m": 2301.6, "aspect": "N", "forcing_hash": "h"},
            {"id": "station-x", "name": "X", "kind": "station"}]
    d = [sk.day("2026-12-31", 80, [[80.0, "RG", None]]), sk.day("2027-01-02", 90, [[90.0, "RG", None]], True)]
    idx = sk.write_map(tmp_path, recs, {"named-a-0": d, "station-x": None},
                       {"run_id": "region-live-x", "season": "2026-2027", "model": {"name": "Carver Daniels"}})
    assert [s["id"] for s in idx["spots"]] == ["named-a-0"] and idx["spots"][0]["elev"] == 2302
    assert sorted(p.name for p in tmp_path.glob("*.json")) == ["index.json", "named-a-0.json"]
    f = json.loads((tmp_path / "named-a-0.json").read_text())
    assert f["run_id"] == "region-live-x" and [x[3] for x in f["days"]] == [0, 1] and f["profile_ids"] == []


def test_the_past_winters_kept_in_git_are_whole():
    """ADR-1025 addendum: one file per plot and finished winter, each a run of the named model with its days in order."""
    from pathlib import Path

    from snowagent.web.build import SITES

    files = sorted((Path(__file__).parents[2] / "web" / "research-data" / "sk38").glob("*_*-*.json"))
    past = [f for f in files if f.stem.rsplit("_", 1)[1] <= "2025-2026"]
    assert len(past) >= 118
    for f in past:
        plot, season = f.stem.rsplit("_", 1)
        d = json.loads(f.read_text())
        assert plot in SITES and d["site"] == plot and d["season"] == season and d["version"] == sk.VERSION
        assert d["run_id"] and d["genome_hash"] and d["forcing_hash"] and d["mode"] in ("era5", "station")
        dates = [x[0] for x in d["days"]]
        assert len(dates) > 120 and dates == sorted(set(dates)) and not any(x[3] for x in d["days"])
        assert all(len(layer) == 3 for x in d["days"] for layer in x[2])
