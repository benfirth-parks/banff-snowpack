"""Goat's Eye humidity stand-ins while the Lookout sensor is stuck (ADR-371)."""

from pathlib import Path

import numpy as np
import pandas as pd
import pytest
import yaml

import snowagent.baseline.assemble as asm
from snowagent.baseline.assemble import G, _to_elevation, assemble

ROOT = Path(__file__).resolve().parents[2]
CFG = ROOT / "config" / "plot_forcing.yaml"
IDX = pd.date_range("2027-01-01", periods=48, freq="h", tz="UTC")


def _station(rh: float, ta_c: float, rh_qc: str = "ok") -> pd.DataFrame:
    return pd.DataFrame({"time_utc": IDX, "ta_k": 273.15 + ta_c, "ta_k_qc": "ok", "rh_frac": rh, "rh_frac_qc": rh_qc})


@pytest.fixture()
def run(tmp_path, monkeypatch):
    """assemble() for Goat's Eye over two days on given station tables, without a reanalysis month."""
    np.savez(tmp_path / "era5_box_z.npz", lat=np.array([51.0]), lon=np.array([-115.75]), z=np.array([[2000.0 * G]]))

    def go(tables: dict[str, pd.DataFrame]):
        monkeypatch.setattr(asm, "load_station", lambda key, raw: tables.get(key, pd.DataFrame()))
        return assemble("goats_eye", str(IDX[0].tz_localize(None)), str(IDX[-1].tz_localize(None)), cfg_path=CFG,
                        era5_dir=tmp_path)
    return go


def test_simpson_lower_stands_in_for_a_stuck_lookout_at_plot_height(run):
    pf = run({"lookout": _station(1.0, -10.0, "suspect"), "simpson_lower": _station(0.8, -9.0),
              "stanley_lower": _station(0.7, -10.0)})
    assert (pf.sources["rh"] == "simpson_lower").all()
    ta = pd.Series(273.15 - 9.0, index=IDX)
    want = _to_elevation(ta, pd.Series(0.8, index=IDX), 2280 - 2115, -0.0065)[1]
    assert pf.data["rh"].to_numpy() == pytest.approx(want.to_numpy()) and want.iloc[0] > 0.8


def test_a_working_lookout_is_used_first_and_the_next_station_fills_an_outage(run):
    low = _station(0.8, -9.0)
    low.loc[low.index[24:], "rh_frac_qc"] = "suspect"
    look = _station(0.6, -10.0)
    look.loc[look.index[12:], "rh_frac_qc"] = "suspect"
    pf = run({"lookout": look, "simpson_lower": low, "stanley_lower": _station(0.7, -10.0)})
    assert list(pf.sources["rh"].iloc[[0, 11, 12, 23, 24, 47]]) == ["lookout", "lookout", "simpson_lower", "simpson_lower",
                                                                    "stanley_lower", "stanley_lower"]


def test_every_humidity_station_has_a_height_and_is_downloaded():
    cfg = yaml.safe_load(CFG.read_text())
    fetched = yaml.safe_load((ROOT / "config" / "external_sources.yaml").read_text())["fts360"]["stations"]
    rh = cfg["plots"]["goats_eye"]["rh"]
    assert rh[0] == "lookout" and set(rh) <= set(cfg["station_elevation_m"]) and set(rh) <= set(fetched)


def _goat_rh_in_lab(tables: dict[str, pd.DataFrame]) -> pd.DataFrame:
    from snowagent.lab.ingest.weather import site_weather
    from snowagent.lab.settings import load_lab_config

    site = load_lab_config(ROOT / "config" / "lab.yaml").sites["GOAT"]
    plot = yaml.safe_load(CFG.read_text())["plots"]["goats_eye"]
    df, _ = site_weather(site, plot, lambda key: tables.get(key, pd.DataFrame()), "test")
    return df.set_index("observed_at")


def test_the_lab_uses_the_stand_in_instead_of_the_stuck_reading_this_winter():
    w = _goat_rh_in_lab({"lookout": _station(1.0, -10.0, "suspect"), "simpson_lower": _station(0.8, -9.0)})
    assert (w["relative_humidity_frac_source"] == "simpson_lower").all() and (w["relative_humidity_frac"] == 0.8).all()


def test_past_winters_keep_their_humidity_sources(run, monkeypatch):
    shift = pd.Timestamp("2026-01-01", tz="UTC") - IDX[0]
    old = {k: _station(v, -9.0, q).assign(time_utc=IDX + shift)
           for k, v, q in [("lookout", 1.0, "suspect"), ("simpson_lower", 0.8, "ok")]}
    w = _goat_rh_in_lab(old)
    assert (w["relative_humidity_frac_source"] == "lookout").all()
    monkeypatch.setitem(globals(), "IDX", IDX + shift)
    pf = run(old)
    assert (pf.sources["rh"] == "missing").all() and pf.data["rh"].isna().all()
