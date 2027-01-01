"""The site's main model (ADR-137): an evolved lab column model run for the site, its configuration, the season as
runs restarted from each pit, the display layers, and the daily build's files."""

from __future__ import annotations

import json
from pathlib import Path

import numpy as np
import pandas as pd
import pytest

from snowagent.lab.agents import column as cm
from snowagent.lab.genome import default_genome
from snowagent.lab.schemas.benchmark import VisibleLayer, VisiblePit
from snowagent.ops import main_model as mm

REPO = Path(__file__).resolve().parents[2]


def _model(family: str = "process", name: str = "Carver Daniels") -> mm.MainModel:
    g = json.loads(default_genome(family).model_dump_json())
    return mm.MainModel(name=name, genome=g, chosen_utc="2026-11-22T12:27:32+00:00")


def test_the_configured_main_model_is_a_valid_process_genome():
    m = mm.load_main(REPO / "config" / "site_main_model.json")
    g = m.checked_genome()
    assert m.name == "Carver Daniels" and g.family.value == "process_settle"
    # Carver Daniels trained for forecasts with the pits hidden (ADR-173, run nopit-carver-s72; owner 2026-12-02,
    # ADR-174). It keeps every switch of the previous Carver (ADR-141..171).
    assert g.genes["col_old_facets"] == "on" and g.genes["proc_sw_duration"] == "on" and g.genes["col_dh_base"] == "on"
    assert g.genes["proc_sw_meltkeep"] == "refreeze" and g.genes["proc_sw_crustgate"] == "on" and g.genes["proc_sw_phase"] == "on"
    assert g.genes["proc_sw_pitsh"] == "facets" and g.genes["proc_pitsh_min_mm"] == 6.0
    # with the learned hardness fix switched on (ADR-177, owner 2026-12-02) and Parker Ridge's snowfall at 1.3
    # (ADR-178, owner 2026-12-03); 8cd5c6f3b1 without either, dec4af5e83 with the fix only, 991196ba50 with both
    assert g.genes["proc_sw_hardfix"] == "on" and g.genes["snow_mult_park"] == 1.3
    # and snow from the start pit settling more slowly (ADR-180 settings, put on the site by ADR-183, owner 2026-12-03)
    assert g.genes["col_facet_visc_scope"] == "pit" and g.genes["col_facet_visc_mult"] == 2.5
    assert g.genes["col_pit_visc_mult"] == 1.5 and g.genes["col_pit_destructive_mult"] == 0.2
    # and Big Bend's snow depth scaled by 1.3 in runs with no start pit (ADR-184 settings, on the site by ADR-185)
    assert g.genes["sensor_scale_park"] == 1.3 and g.genes["sensor_scale_scope"] == "nopit"
    # and the April rules (ADR-190, owner 2026-12-05): warm-pack facet boosts off, thin melt layers as one zone
    assert g.genes["proc_boost_pack_tmax_c"] == -5.0 and g.genes["col_melt_merge_m"] == 0.04
    assert g.genes["col_facet_persist"] == "on" and g.genes["col_slow_facet_frac"] == 0.5
    assert g.genes["col_slow_facet_mult"] == 10.0 and g.genes["col_slow_facet_where"] == "lower"
    # and crusts break down into facets under a strong gradient (ADR-195 rule, on the site by ADR-196)
    assert g.genes["proc_crust_facet_mult"] == 5.0 and g.genes["proc_crust_facet_where"] == "all"
    # and the faceted base is drawn as one layer in weather-only runs (ADR-199 rule, on the site by ADR-200)
    assert g.genes["col_base_merge_frac"] == 0.15
    # and the retrain with the fragments rule and the 20 cm facet split (ADR-214/216 genes, ADR-217, owner 2026-12-09)
    assert g.genes["col_facet_max_m"] == 0.2 and 0.85 < g.genes["col_df_facet_frac"] < 0.9
    assert 0.8 < g.genes["col_young_facet_prob"] < 0.85
    # and from a pit, layers the weather-only run has faceted are drawn as rounding facets (ADR-278)
    assert g.genes["proc_pit_second"] == "rgdfmf" and g.genes["proc_pit_second_keep"] == "on"
    # and the three rules that no longer helped are off (ADR-450): wind packing, the hoar growth rule, dry-on-wet faceting
    assert g.genes["proc_sw_wind"] == "off" and g.genes["proc_sw_hoar"] == "off" and g.genes["proc_sw_wet"] == "off"
    # and the hardness fix may not flatten the step under facets (ADR-506)
    assert g.genes["proc_hardfix_step"] == "split"
    # and the eight small rules together (ADR-680)
    assert g.genes["col_dh_size_fac"] == 10.0 and g.genes["col_dh_base_m"] == 0.2 and g.genes["col_slow_dh_frac"] == 0.5
    assert g.genes["col_late_merge_cap"] == 8.0 and g.genes["col_late_merge_where"] == "banff"
    assert g.genes["col_mf_facet_mult"] == 4.0 and g.genes["col_deep_visc_mult"] == 0.25
    assert g.genes["col_weak_conf_below"] == "on" and g.genes["proc_crust_base_mult"] == 2.0
    assert g.genes["proc_ground_late_k"] == -0.5
    # and names and layer edges chosen together (ADR-900 option, on the site by ADR-960)
    assert g.genes["col_layer_cuts"] == "on" and g.genes["proc_grain_blend"] == "v1-cuts"
    assert g.genes["col_crust_price_m"] == 0.005  # ADR-961
    assert g.genome_hash.startswith("dab696a510")  # 3972524578 before ADR-961, 4a58533d4e before ADR-960, 1cbb9e3acc before ADR-680, 7152a43151 before ADR-506, 7ab692eacb before ADR-450, ce78241e6f before ADR-278, 2d8cea6ce4 before ADR-217, 783e059fdb before ADR-200, b9317fd1f7 before ADR-196, 84e20e5f96 before ADR-190, 0a7d51d8d3 before ADR-191, de4f448f89 before ADR-185
    assert m.source.genome_name == "Carver Daniels"


def test_the_previous_main_model_is_kept_one_file_away():
    prev = mm.load_main(REPO / "config" / "site_main_model_previous.json")  # the one ADR-961 replaced (ADR-232)
    assert prev.checked_genome().genome_hash.startswith("3972524578")
    old = mm.load_main(REPO / "config" / "site_main_model_with_pits_2026-11-30.json")  # before weather-only training
    g = old.checked_genome()
    assert g.family.value == "process" and g.genome_hash.startswith("1cde34ca4b")


def test_only_column_model_families_can_be_the_main_model():
    with pytest.raises(ValueError, match="must be one of"):
        _model("snowpack").checked_genome()
    assert _model("column").checked_genome().family.value == "column"
    assert _model("process_melt").checked_genome().family.value == "process_melt"  # the next Carver's kind
    g, _ext, _v = mm.model_parts(_model("process_melt").checked_genome())
    assert "col_albedo_fresh" in g and "proc_sw_kinetics" in g
    assert mm.load_main(Path("/nonexistent.json")) is None


def test_precipitation_takes_the_labs_factors_per_source():
    src = pd.Series(["sunshine_village_ab_env", "era5:2004m", "gfs_day1", "gfs025"])
    f = mm.lab_psum_factors(src, {"psum_factor": 0.9, "era5_psum_factor": 1.3})
    assert f.tolist() == [0.9, 1.3, 1.0, 1.0]


def _wx(hours: int = 96, ta: float = -8.0, psum: float = 0.0) -> cm.Forcing:
    t = np.arange(hours, dtype=float)
    n = len(t)
    return cm.Forcing(t=t, ta=np.full(n, ta), rh=np.full(n, 0.8), vw=np.full(n, 2.0), sw=np.zeros(n),
                      lw=np.full(n, 230.0), psum=np.full(n, psum), measured=np.ones(n, dtype=bool), hs=None,
                      dw=np.zeros(n))


def _pit(t_rel_h: float, hs: float = 1.0) -> VisiblePit:
    layers = [VisibleLayer(top_depth_m=0.0, bottom_depth_m=hs / 2, grain_primary="RG", hardness_index=2.0),
              VisibleLayer(top_depth_m=hs / 2, bottom_depth_m=hs, grain_primary="FC", hardness_index=3.0)]
    return VisiblePit(pit_key="pit_01", t_rel_h=t_rel_h, day_of_year=60, season_offset=0, available_rel_h=t_rel_h,
                      availability_assumption="observed_at", snow_depth_m=hs, layers=layers)


def test_the_season_restarts_from_each_pit_and_nothing_before_it_sees_the_pit():
    times = pd.date_range("2027-01-01", periods=96, freq="h", tz="UTC")
    wx = _wx(psum=0.5)  # snowing: the column grows from bare ground until the pit
    m = _model()
    g, new_ext, _v = mm.model_parts(m.checked_genome())
    rec = {"profile_id": "P1", "obs_time_utc": "2027-01-03T00:00:00+00:00"}
    nowcast, hs, used = mm.step_season(wx, times, [(rec, _pit(48.0, hs=1.5))], g, new_ext, "GOAT",
                                       lambda ts: ts.hour % 6 == 0)
    assert used == [{"id": "P1", "t": "2027-01-03T00:00"}]
    by_t = {p["t"]: p for p in nowcast}
    assert by_t["2027-01-02T18"]["hs"] < 100  # before the pit: the snow-free run's own depth
    assert by_t["2027-01-03T00"]["hs"] >= 149  # from the pit's hour: the pit's 1.5 m
    assert hs.iloc[47] < 1.0 and hs.iloc[48] >= 1.49
    grains = {r[2] for r in by_t["2027-01-03T06"]["L"]}
    assert "FC" in grains  # the pit's facets carry on


def test_display_layers_are_heights_above_ground_with_flags():
    m = _model()
    g, new_ext, _v = mm.model_parts(m.checked_genome())
    pit = _pit(0.0, hs=1.0)
    *_, (col, _n, _i) = cm.run_hours(_wx(hours=3), pit, g, new_ext(), "GOAT", 2.0)
    rows = mm.site_rows(col, g, pit)
    assert rows[0][0] == pytest.approx(col.hs * 100, abs=0.2) and rows[-1][1] == 0.0
    assert all(r[0] > r[1] for r in rows) and all(len(r) == 8 for r in rows)
    fc = [r for r in rows if r[2] == "FC"]
    assert fc and all(r[7] & 2 for r in fc) and all(r[5] <= 0.0 for r in rows)


SECOND = {"proc_pit_second": "rgdfmf", "proc_pit_second_frac": 0.5, "proc_pit_second_keep": "on"}


def test_second_opinion_draws_rounding_facets_that_no_site_tool_calls_a_weak_layer():
    """ADR-278: under a pit, rounds the weather-only column has faceted are drawn FCxr with flag bit 4, not bit 2;
    the weak layer tracker and the deep slab check leave them alone. With no weather-only column nothing changes."""
    from snowagent.web import deep_slab, weak_layers

    m = _model()
    g, new_ext, _v = mm.model_parts(m.checked_genome())
    g = {**g, **SECOND}
    pit = _pit(0.0, hs=1.0)
    *_, (col, _n, _i) = cm.run_hours(_wx(hours=3), pit, g, new_ext(), "GOAT", 2.0)
    plain = mm.site_rows(col, g, pit)
    assert [r[2] for r in plain] == [r[2] for r in mm.site_rows(col, {**g, "proc_pit_second": "off"}, pit, None,
                                                                 (np.array([1.0]), ["FC"]))]
    rows = mm.site_rows(col, g, pit, None, (np.array([1.0]), ["FC"]))  # the weather-only column: all facets
    assert len(rows) == len(plain) and [r[:2] for r in rows] == [r[:2] for r in plain]
    changed = [(a, b) for a, b in zip(plain, rows, strict=True) if a[2] != b[2]]
    assert changed and all(a[2][:2] == "RG" and b[2] == "FCxr" and b[7] & 4 and not b[7] & 2 for a, b in changed)
    assert all(a[7] == b[7] for a, b in zip(plain, rows, strict=True) if a[2] == b[2])  # the pit's own facets keep bit 2
    assert weak_layers.Row(60.0, 40.0, "FCxr", 2.0, 250.0, 0.0, 4).kind is None
    assert weak_layers.Row(60.0, 40.0, "FCxr", 2.0, 250.0, 0.0, 2).kind == "FC"
    assert weak_layers.sk38_class("FCxr", 4) == "RG"
    assert len(deep_slab.weak_layers(rows)) == len(deep_slab.weak_layers(plain))


def test_the_snow_free_run_carries_on_as_the_second_opinion_only_when_the_rule_is_on():
    times = pd.date_range("2027-01-01", periods=96, freq="h", tz="UTC")
    wx = _wx(psum=0.5)
    m = _model()
    g, new_ext, _v = mm.model_parts(m.checked_genome())
    rec = {"profile_id": "P1", "obs_time_utc": "2027-01-03T00:00:00+00:00"}
    starts = [(rec, _pit(48.0, hs=1.5))]
    seen = []
    real = mm.site_rows

    def spy(col, g_, pit, fix=None, weather_only=None):
        seen.append((pit is not None, weather_only is not None))
        return real(col, g_, pit, fix, weather_only)

    mp = pytest.MonkeyPatch()
    mp.setattr(mm, "site_rows", spy)
    try:
        off, hs_off, _u = mm.step_season(wx, times, starts, g, new_ext, "GOAT", lambda ts: ts.hour % 6 == 0)
        assert not any(w for _p, w in seen)
        seen.clear()
        on, hs_on, _u = mm.step_season(wx, times, starts, {**g, **SECOND}, new_ext, "GOAT", lambda ts: ts.hour % 6 == 0)
    finally:
        mp.undo()
    assert all(w == p for p, w in seen) and any(p for p, _w in seen)  # every from-a-pit profile has its second opinion
    assert [p["t"] for p in on] == [p["t"] for p in off] and [p["hs"] for p in on] == [p["hs"] for p in off]
    assert hs_on.equals(hs_off)


def test_the_daily_build_writes_the_files_and_keeps_a_plots_last_run_on_failure(tmp_path, monkeypatch):
    cfg = tmp_path / "main.json"
    cfg.write_text(_model().model_dump_json())
    calls = {"n": 0}

    def fake(plot, y, model, now=None, spec=None, observed=None, forecasts=None, spread=False, ten_day=False):
        calls["n"] += 1
        if plot == "simpson" and calls["n"] > 3:
            raise RuntimeError("no forcing")
        return {"id": model.checked_genome().agent_id, "name": model.name, "nowcast": [{"t": "2026-11-21T12"}],
                "_sk38": [["2026-11-21", 50.0, [[50.0, "RG", None]], 0]]}

    monkeypatch.setattr(mm, "run_main_season", fake)
    out = tmp_path / "data"
    res = mm.build_main(2026, out, pd.Timestamp("2026-11-22T13:00Z"), config=cfg)
    assert set(res["plots"]) == {"bow_summit", "goats_eye", "simpson", "parker_ridge", "tak_falls"} and not res["warnings"]
    sk = json.loads((tmp_path / "research-data" / "sk38" / "index.json").read_text())  # ADR-1025: beside the site data
    assert set(sk["files"]) == set(res["plots"]) and "_sk38" not in json.loads((out / "simpson" / "2026-2027_main.json").read_text())["main"]
    index = json.loads((out / "main_model.json").read_text())
    assert index["model"]["name"] == "Carver Daniels" and "not an avalanche forecast" in index["label"]
    f = out / "simpson" / "2026-2027_main.json"
    assert json.loads(f.read_text())["main"]["name"] == "Carver Daniels"
    res = mm.build_main(2026, out, pd.Timestamp("2026-11-23T13:00Z"), config=cfg)  # simpson fails now
    assert any("Simpson" in w["message"] and "keeps its last run" in w["message"] for w in res["warnings"])
    assert f.exists() and "simpson" not in res["plots"]
    res = mm.build_main(2026, out, config=tmp_path / "gone.json")  # no main model: SNOWPACK first again
    assert res["model"] is None and not (out / "main_model.json").exists()


def test_the_site_index_lists_the_main_run_and_skips_side_files(tmp_path, monkeypatch):
    from snowagent.web import build

    monkeypatch.chdir(REPO)
    d = tmp_path / "goats_eye"
    d.mkdir()
    (d / "2026-2027.json").write_text(json.dumps({"season": "2026-2027", "mode": "live", "pits": []}))
    (d / "2026-2027_main.json").write_text(json.dumps({"season": "2026-2027", "main": {}}))
    (d / "2026-2027_agents.json").write_text(json.dumps({"season": "2026-2027", "agents": []}))
    idx = build.write_index(tmp_path, pd.Timestamp("2026-11-22T13:00Z"))
    goat = next(s for s in idx["sites"] if s["id"] == "goats_eye")
    assert [s["season"] for s in goat["seasons"]] == ["2026-2027"]
    assert goat["seasons"][0]["main"] == "data/goats_eye/2026-2027_main.json"


def test_a_forecast_runs_on_measured_weather_to_the_issue_then_on_the_forecast_alone():
    times = pd.date_range("2027-01-01", periods=96, freq="h", tz="UTC")
    wx = cm.Forcing(**{**_wx(psum=0.0).__dict__, "hs": np.full(96, 0.5)})  # sensor everywhere
    issue = times[47]
    fc_idx = pd.date_range(issue + pd.Timedelta(hours=1), periods=mm.FC_HOURS, freq="h")
    fc = pd.DataFrame({"TA": 263.15, "RH": 0.9, "VW": 3.0, "ISWR": 0.0, "ILWR": 240.0, "PSUM": 1.0, "DW": 180.0},
                      index=fc_idx)
    fwx, ft = mm.forecast_forcing(wx, times, times[0], issue, fc)
    assert len(fwx.t) == len(ft) == 48 + mm.FC_HOURS and ft[47] == issue and ft[48] == fc_idx[0]
    assert fwx.measured[:48].all() and not fwx.measured[48:].any()  # forecast hours: raw, no snowfall gene
    assert np.isfinite(fwx.hs[:48]).all() and np.isnan(fwx.hs[48:]).all()  # no sensor in the forecast
    assert fwx.t[48] == 48.0 and fwx.ta[50] == pytest.approx(-10.0) and fwx.psum[60] == 1.0
    m = _model()
    g, new_ext, _v = mm.model_parts(m.checked_genome())
    _p, hs, _u = mm.step_season(fwx, ft, [], g, new_ext, "GOAT", lambda ts: False)
    assert hs.iloc[-1] > hs.iloc[47] + 0.3  # 72 mm of forecast snow, not the sensor's flat 0.5 m


def test_unchanged_forecast_issues_are_reused_and_a_new_model_recomputes(monkeypatch):
    from snowagent.web import build

    times = pd.date_range("2027-01-01", periods=60, freq="h", tz="UTC")
    calls = []

    def weather(issue, point, source, **kw):
        calls.append(issue)
        idx = pd.date_range(issue + pd.Timedelta(hours=1), periods=mm.FC_HOURS, freq="h")
        return (pd.DataFrame({"ta": 263.0, "rh": 0.9, "vw": 2.0, "dw": 0.0, "iswr": 0.0, "ilwr": 240.0, "psum": 0.2},
                             index=idx), 2000.0, {"source": "HRDPS+GFS", "hrdps_hours": 48, "gfs_hours": 24})

    monkeypatch.setattr(build, "_forecast_weather", weather)
    from snowagent.ops import model_blend

    monkeypatch.setattr(model_blend, "ARCHIVE", Path("no-such-archive"))  # no model-average file: GFS water (ADR-405)
    cfg = {"forecast_source": "hrdps", "plots": {"goats_eye": {"gfs_point": "x", "lat": 51.09, "lon": -115.75,
                                                                 "elevation_m": 2280}}}
    from snowagent.baseline.run import plot_unit

    unit = plot_unit("goats_eye", 51.09, -115.75, 2280)
    smet = pd.DataFrame(index=times)
    g, new_ext, _v = mm.model_parts(_model().checked_genome())
    model = {"genome_hash": "abc", "code_version": "c1", "id": "x", "name": "Carver Daniels"}
    first = mm.main_forecasts("goats_eye", cfg, unit, smet, _wx(hours=60), times[0], [], g, new_ext, "GOAT", model)
    assert [r["issue"] for r in first["issues"]] == ["2027-01-02T00", "2027-01-03T00"] and first["reused"] == 0
    assert len(first["issues"][0]["P"]) == mm.FC_HOURS // mm.OUTPUT_EVERY_H and len(first["issues"][0]["wx"]["ta"]) == 72
    calls.clear()
    again = mm.main_forecasts("goats_eye", cfg, unit, smet, _wx(hours=60), times[0], [], g, new_ext, "GOAT", model,
                              first)
    assert again["reused"] == 2 and not calls
    new = mm.main_forecasts("goats_eye", cfg, unit, smet, _wx(hours=60), times[0], [], g, new_ext, "GOAT",
                            {**model, "code_version": "c2"}, first)
    assert new["reused"] == 0 and len(calls) == 2


def test_the_live_season_writes_the_main_forecasts_and_the_index_lists_them(tmp_path, monkeypatch):
    from snowagent.web import build

    cfg = tmp_path / "main.json"
    cfg.write_text(_model().model_dump_json())
    seen = {}

    def fake(plot, y, model, now=None, spec=None, observed=None, forecasts=None, spread=False, ten_day=False):
        seen[(plot, y)] = forecasts
        run = {"id": "x", "name": model.name, "run_id": f"main-{plot}", "nowcast": [{"t": "2026-11-21T12"}]}
        return run | ({"_forecasts": {"label": mm.FC_LABEL, "hours": 72, "forecast_source": "hrdps", "model": {},
                                      "issues": [{"issue": "2026-11-21T00", "P": []}], "reused": 0}}
                      if forecasts else {})

    monkeypatch.setattr(mm, "run_main_season", fake)
    out = tmp_path / "data"
    res = mm.build_main(2026, out, pd.Timestamp("2026-11-22T13:00Z"), config=cfg, seasons=[2025, 2026])
    assert seen[("goats_eye", 2026)] is True and seen[("goats_eye", 2025)] is None  # live season only
    f = out / "goats_eye" / "2026-2027_main_forecasts.json"
    d = json.loads(f.read_text())
    assert d["issues"][0]["issue"] == "2026-11-21T00" and d["initial_state_run_id"] == "main-goats_eye"
    assert "reused" not in d and "_forecasts" not in json.loads((out / "goats_eye" / "2026-2027_main.json").read_text())["main"]
    assert not (out / "goats_eye" / "2025-2026_main_forecasts.json").exists() and len(res["forecasts"]) == 5
    mm.build_main(2026, out, pd.Timestamp("2026-11-23T13:00Z"), config=cfg)
    assert seen[("goats_eye", 2026)]["issues"][0]["issue"] == "2026-11-21T00"  # yesterday's file passed for reuse
    monkeypatch.chdir(REPO)
    (out / "goats_eye" / "2026-2027.json").write_text(json.dumps({"season": "2026-2027", "mode": "live", "pits": []}))
    idx = build.write_index(out, pd.Timestamp("2026-11-23T13:00Z"))
    goat = next(s for s in idx["sites"] if s["id"] == "goats_eye")
    assert [s["season"] for s in goat["seasons"]] == ["2026-2027"]
    assert goat["seasons"][0]["main_forecasts"] == "data/goats_eye/2026-2027_main_forecasts.json"


def test_day_three_takes_the_model_average_when_its_file_is_there(tmp_path, monkeypatch):
    """ADR-405: hours 48-72 of the forecast water come from the scaled model average; the rest is untouched."""
    from snowagent.baseline.run import plot_unit
    from snowagent.ops import model_blend
    from snowagent.web import build

    times = pd.date_range("2027-01-01", periods=30, freq="h", tz="UTC")
    issue = pd.Timestamp("2027-01-02T00:00Z")

    def weather(issue, point, source, **kw):
        idx = pd.date_range(issue + pd.Timedelta(hours=1), periods=mm.FC_HOURS, freq="h")
        return (pd.DataFrame({"ta": 263.0, "rh": 0.9, "vw": 2.0, "dw": 0.0, "iswr": 0.0, "ilwr": 240.0, "psum": 0.2},
                             index=idx), 2280.0, {"source": "HRDPS+GFS", "hrdps_hours": 48, "gfs_hours": 24})

    monkeypatch.setattr(build, "_forecast_weather", weather)
    cfg_blend = model_blend.load_config()
    hours = pd.date_range(issue + pd.Timedelta(hours=1), periods=72, freq="h")
    rows = [{"fetched_utc": "2027-01-02T13:00:00+00:00", "valid_utc": t.isoformat(), "point": "goats_eye", "model": m,
             "precip_mm": 1.0} for m in cfg_blend["models"][:6] for t in hours]
    tmp_path.mkdir(exist_ok=True)
    pd.DataFrame(rows).to_csv(model_blend.day_path(issue, tmp_path), index=False)
    monkeypatch.setattr(model_blend, "ARCHIVE", tmp_path)
    cfg = {"forecast_source": "hrdps", "plots": {"goats_eye": {"gfs_point": "x", "lat": 51.09, "lon": -115.75,
                                                                 "elevation_m": 2280}}}
    unit = plot_unit("goats_eye", 51.09, -115.75, 2280)
    g, new_ext, _v = mm.model_parts(_model().checked_genome())
    model = {"genome_hash": "abc", "code_version": "c1", "id": "x", "name": "Carver Daniels"}
    out = mm.main_forecasts("goats_eye", cfg, unit, pd.DataFrame(index=times), _wx(hours=30), times[0], [], g, new_ext,
                            "GOAT", model)
    rec = out["issues"][0]
    scale = cfg_blend["plots"]["goats_eye"]
    assert rec["issue"] == "2027-01-02T00" and rec["weather"]["day3_snowfall"]["scale"] == scale
    assert len(rec["weather"]["day3_snowfall"]["models"]) == 6 and rec["weather"]["source"] == "HRDPS+GFS"
    assert rec["wx"]["psum"][:48] == [0.2] * 48 and rec["wx"]["psum"][48:] == [round(scale, 2)] * 24


NEW_DRAWING = {**SECOND, "col_layer_cuts": "on", "proc_grain_blend": "v1-cuts"}


def _varied_wx(hours: int) -> cm.Forcing:
    rng, w = np.random.default_rng(3), _wx(hours)
    w.ta = -8.0 + 5.0 * np.sin(np.arange(hours) / 24.0) + rng.normal(0, 1, hours)
    w.psum = np.where(rng.random(hours) < 0.2, 1.0, 0.0)
    return w


def test_the_networks_read_a_site_run_as_they_read_a_lab_case_and_never_ahead():
    """ADR-960: one pass over the season gives, at any hour, what the lab's own reading of the weather up to it gives."""
    from dataclasses import replace

    from snowagent.lab.agents import grain_blend as gb

    wx, pit = _varied_wx(24 * 12 + 7), _pit(100.0)
    cut = 24 * 8 + 5  # everything after it is other weather
    later = replace(wx, ta=np.where(wx.t > cut, 9.0, wx.ta), psum=np.where(wx.t > cut, 7.0, wx.psum))
    for t in (47, 24 * 5, cut):
        for p in (None, pit):
            days = gb.daily_features(wx.ta, wx.rh, wx.vw, wx.sw, wx.lw, wx.psum, None, t, "GOAT", 20.0 + t / 24.0)
            lab = gb.grain_shares(gb.networks("v1"), days, *gb.pit_inputs(p, float(t))).mean(0)
            site = gb.run_shares(wx, float(t), p, "GOAT", 20.0 + t / 24.0, "v1-cuts")
            assert np.abs(site - lab).max() < 1e-4
            assert np.abs(gb.run_shares(later, float(t), p, "GOAT", 20.0 + t / 24.0, "v1-cuts") - lab).max() < 1e-4
    assert gb.run_shares(wx, 10.0, None, "GOAT", 20.0, "v1-cuts") is None  # no full day of weather yet


def test_the_site_draws_names_and_cuts_together_only_with_the_runs_weather():
    m = _model()
    g, new_ext, _v = mm.model_parts(m.checked_genome())
    g = {**g, **NEW_DRAWING}
    wx, pit = _varied_wx(24 * 6), _pit(0.0)
    *_, (col, _n, _i) = cm.run_hours(wx, pit, g, new_ext(), "GOAT", 24.0 * 5)
    with pytest.raises(ValueError, match="weather"):
        mm.site_rows(col, g, pit)
    with pytest.raises(ValueError, match="v1-cuts only"):
        mm.site_rows(col, g | {"proc_grain_blend": "v1"}, pit)
    fix = (wx, 24.0 * 5, "GOAT", 25.0)
    rows = mm.site_rows(col, g, pit, fix, (np.array([0.5, 0.5]), ["FC", "FC"]))
    assert rows[0][0] == pytest.approx(col.hs * 100, abs=0.2) and rows[-1][1] == 0.0
    assert all(a[1] == b[0] for a, b in zip(rows, rows[1:], strict=False))  # no gap, no overlap
    assert any(r[2] == "FCxr" and r[7] & 4 and not r[7] & 2 for r in rows)  # the second opinion, not a weak layer
    times = pd.date_range("2027-01-01", periods=24 * 6, freq="h", tz="UTC")
    nowcast, _hs, _u = mm.step_season(wx, times, [], g, new_ext, "GOAT", lambda ts: ts.hour == 18)
    assert nowcast[-1]["L"]


def test_the_site_passes_the_crust_price_on_only_after_a_pit(monkeypatch):
    """ADR-961: a site run from a pit prices crusts as the lab does, a weather-only one does not."""
    from snowagent.lab.agents import layer_cuts as lc

    m = _model()
    g, new_ext, _v = mm.model_parts(m.checked_genome())
    g, seen, real = {**g, **NEW_DRAWING, "col_crust_price_m": 0.005}, [], lc.best_cuts
    monkeypatch.setattr(lc, "best_cuts", lambda *a: (seen.append(a[-1]), real(*a))[1])
    wx, fix = _varied_wx(24 * 6), lambda plot: (wx, 24.0 * 5, plot, 25.0)
    for pit, plot, want in ((_pit(0.0), "GOAT", 0.005), (_pit(0.0), "PARK", 0.0), (None, "GOAT", 0.0)):
        *_, (col, _n, _i) = cm.run_hours(wx, _pit(0.0), g, new_ext(), plot, 24.0 * 5)
        seen.clear()
        mm.site_rows(col, g, pit, fix(plot))
        assert seen == [want]


def test_the_regional_map_keeps_the_drawing_it_was_checked_with():
    from snowagent.ops import region_live

    genes = region_live.settings(REPO / "config" / "region_live.yaml")["genes"]
    assert genes["col_layer_cuts"] == "off" and genes["proc_grain_blend"] == "off"
