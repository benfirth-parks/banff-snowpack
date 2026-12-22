"""Tak Falls on the public site (ADR-353): its recipe, Bosworth's temperatures as measured, and its daily fetch."""

from pathlib import Path

import numpy as np
import pandas as pd
import pytest
import yaml

REPO = Path(__file__).resolve().parents[2]
T = lambda s: pd.Timestamp(s, tz="UTC")  # noqa: E731


def test_tak_falls_is_a_site_plot_with_a_recipe_file_of_its_own(monkeypatch):
    from snowagent.ops.site_agents import PLOT_CODES
    from snowagent.web import build

    monkeypatch.chdir(REPO)
    cfg = build._plot_cfg("tak_falls")
    p, dirs = cfg["plots"]["tak_falls"], build._dirs(cfg)
    assert cfg["site"]["plots"] == {"tak_falls": build.SITES["tak_falls"]}
    assert dirs == {"stations": Path("data/raw/fts360"), "era5": Path("data/interim/era5"),
                    "gfs": Path("archive/forecasts/tak_falls/gfs"), "hrdps": Path("archive/forecasts/tak_falls/hrdps")}
    assert build.STATION_SEASONS["tak_falls"].start == p["station_seasons_from"] == 2016
    assert build._cfg()["plots"]["tak_falls"]["elevation_m"] == 1790 and PLOT_CODES["tak_falls"] == "TAK"
    for name in ("plot_forcing.yaml", "new_sites.yaml"):  # the files the labs hash do not change
        assert "tak_falls" not in yaml.safe_load((REPO / "config" / name).read_text())["plots"]
    scored = yaml.safe_load((REPO / "config" / "tak_falls_asis.yaml").read_text())  # the setup ADR-307 scored
    for k in ("lat", "lon", "elevation_m", "ta", "rh", "psum", "hs_check", "psum_factor", "era5_psum_factor"):
        assert p[k] == scored["plots"]["tak_falls"][k]
    assert cfg["stations_as_measured"] is True and scored["lab_move_to_plot_height"] is False


def _station(idx):
    return pd.DataFrame({"time_utc": idx, "ta_k": 263.15, "ta_k_qc": "ok", "rh_frac": 0.8, "rh_frac_qc": "ok"})


@pytest.mark.parametrize("as_measured, ta_c", [(True, -10.0), (False, -7.27)])
def test_station_values_move_to_the_plot_only_without_the_switch(tmp_path, monkeypatch, as_measured, ta_c):
    from snowagent.baseline import assemble as asm

    cfg = yaml.safe_load((REPO / "config" / "site_tak_falls.yaml").read_text())
    if not as_measured:
        del cfg["stations_as_measured"]
    (tmp_path / "c.yaml").write_text(yaml.safe_dump(cfg))
    idx = pd.date_range(T("2026-12-01"), T("2026-12-20"), freq="h")
    e5 = pd.DataFrame({"ta": 260.0, "rh": 0.7, "vw": 1.0, "dw": 0.0, "iswr": 0.0, "ilwr": 200.0, "psum": 0.0}, index=idx)
    monkeypatch.setattr(asm, "load_station", lambda key, raw: _station(idx))
    monkeypatch.setattr(asm, "era5_cell_series", lambda lat, lon, i, d: (e5.reindex(i), 2000.0))
    pf = asm.assemble("tak_falls", "2026-12-01", "2026-12-20", cfg_path=tmp_path / "c.yaml")
    assert np.allclose(pf.data["ta"] - 273.15, ta_c) and (pf.sources["ta"] == "bosworth_lower").all()
    assert bool(np.allclose(pf.data["rh"], 0.8)) is as_measured
    assert any("as measured" in n for n in pf.notes) is as_measured
    assert (pf.sources["psum"] == "era5").all()  # no gauge at Bosworth


def test_the_forecast_check_compares_with_the_station_as_measured():
    from snowagent.ops.forecast_check import station_temperature

    cfg = yaml.safe_load((REPO / "config" / "site_tak_falls.yaml").read_text())
    load = lambda key: _station(pd.date_range(T("2026-12-01"), periods=3, freq="h"))  # noqa: E731
    assert np.allclose(station_temperature(cfg, "tak_falls", load), -10.0)
    del cfg["stations_as_measured"]
    assert np.allclose(station_temperature(cfg, "tak_falls", load), -7.27)


def test_the_daily_fetch_keeps_tak_falls_forecasts_in_their_own_folder(monkeypatch):
    from snowagent.newsites import jasper
    from snowagent.ops import update

    monkeypatch.chdir(REPO)
    got: dict = {"gfs": [], "hrdps": [], "era5": []}
    monkeypatch.setattr(jasper, "update_stations", lambda *a: {"errors": {}})
    monkeypatch.setattr(update, "fetch_gfs", lambda start, now, **k: got["gfs"].append(k) or {"warnings": ["g"]})
    monkeypatch.setattr(update, "fetch_hrdps", lambda start, now, **k: got["hrdps"].append(k) or {"warnings": []})
    monkeypatch.setattr(update, "fetch_era5", lambda y, now, d: got["era5"].append(d) or {"warnings": []})
    monkeypatch.setattr(update, "era5_months_missing", lambda y, d=None: [])
    res = update.fetch_new_sites(T("2026-12-22T13:00"))
    for model in ("gfs", "hrdps"):
        parker, tak = got[model]
        assert set(parker["points"]) == {"parker_ridge_plot"}  # its archived runs stay complete
        assert tak["points"] == {"tak_falls_plot": (51.4983, -116.4961)} and tak["sync_args"] == ("tak_falls",)
        assert tak["archive"] == Path(f"archive/forecasts/tak_falls/{model}")
        assert tak["interim"] == Path(f"data/interim/forecasts/tak_falls/{model}")
    assert [d.name for d in got["era5"]] == ["era5_north_west"]  # the Banff box comes with the Banff fetch
    assert res["warnings"] == ["g", "g"] and res["failed_steps"] == []


def test_public_reports_are_looked_for_near_tak_falls(monkeypatch):
    from snowagent.ingest.min import bbox, plot_elevations, plot_points

    monkeypatch.chdir(REPO)
    pts = plot_points()
    assert pts["tak_falls"] == (51.4983, -116.4961) and plot_elevations()["tak_falls"] == 1790
    assert bbox(pts) == bbox({k: v for k, v in pts.items() if k != "tak_falls"})  # the listing asked for is the same


def test_a_stuck_summer_reading_does_not_silence_the_sensor_for_the_next_winter():
    """Bosworth Lower, 2026: the despike rule's last kept value stayed high in June, and every later reading failed it."""
    from snowagent.baseline.snow_depth import snow_depth_plan

    old = pd.Series(np.linspace(0.0, 2.0, 2000), index=pd.date_range(T("2025-11-01"), periods=2000, freq="h"))
    start, end = T("2026-09-15"), T("2026-12-22T13:00")
    idx = pd.date_range(start, end, freq="h")
    new = pd.Series(np.linspace(0.0, 0.9, len(idx)), index=idx)
    hs, switch = snow_depth_plan(pd.concat([old, new]), idx, start, end)
    assert switch == T("2026-12-22") and hs[T("2026-12-21")] == pytest.approx(new[T("2026-12-21")], abs=0.01)
    assert snow_depth_plan(old, idx, start, end) == (None, None)  # no readings this season: precipitation, as before
