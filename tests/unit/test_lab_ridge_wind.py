"""ADR-410: the lab's ridge wind stations at Goat's Eye and Simpson count only from the 2026-27 winter on."""

from pathlib import Path

import pandas as pd
import pytest
import yaml

from snowagent.lab.ingest.weather import site_weather
from snowagent.lab.settings import load_lab_config

ROOT = Path(__file__).resolve().parents[2]
CFG = load_lab_config(ROOT / "config" / "lab.yaml")
PLOTS = yaml.safe_load((ROOT / "config" / "plot_forcing.yaml").read_text())["plots"]


def _wind(start: str, speed: float) -> pd.DataFrame:
    idx = pd.date_range(start, periods=48, freq="h", tz="UTC")
    return pd.DataFrame({"time_utc": idx, "vw_ms": speed, "vw_ms_qc": "ok", "dw_deg": 270.0, "dw_deg_qc": "ok",
                         "ta_k": 263.15, "ta_k_qc": "ok"})


def _lab(code: str, tables: dict, fill_speed: float | None = None) -> pd.DataFrame:
    site = CFG.sites[code]
    fill = None
    if fill_speed is not None:
        def fill(idx):
            return pd.DataFrame({"wind_speed_ms": fill_speed, "wind_direction_deg": 180.0}, index=idx), "era5_cell_2000m"
    df, _ = site_weather(site, PLOTS[site.plot_id], lambda k: tables.get(k, pd.DataFrame()), "test", fill)
    return df.set_index("observed_at")


@pytest.mark.parametrize("code,station", [("GOAT", "lookout"), ("SIMP", "simpson_upper")])
def test_past_winters_take_the_fill_wind_not_the_ridge_station(code, station):
    w = _lab(code, {station: _wind("2020-01-10", 6.0)}, fill_speed=1.2)
    assert (w["wind_speed_ms"] == 1.2).all() and (w["wind_speed_ms_qc"] == "filled").all()
    assert (w["wind_direction_deg"] == 180.0).all() and set(w["wind_speed_ms_source"]) == {"era5_cell_2000m"}


@pytest.mark.parametrize("code,station", [("GOAT", "lookout"), ("SIMP", "simpson_upper")])
def test_the_blind_test_winter_keeps_the_station_wind_it_was_frozen_with(code, station):
    w = _lab(code, {station: _wind("2026-12-01", 6.0)}, fill_speed=1.2)
    assert (w["wind_speed_ms"] == 6.0).all() and set(w["wind_speed_ms_source"]) == {station}


def test_the_switch_date_is_the_start_of_the_blind_test_winter():
    w = _lab("GOAT", {"lookout": _wind("2026-09-14", 6.0)}, fill_speed=1.2)
    before = w.index < pd.Timestamp("2026-09-15", tz="UTC")
    assert (w.loc[before, "wind_speed_ms"] == 1.2).all() and (w.loc[~before, "wind_speed_ms"] == 6.0).all()


def test_bow_summit_keeps_its_own_sensor_which_stands_at_the_plot():
    assert CFG.sites["BOW"].wind_stations == ["bow_summit"] and CFG.sites["BOW"].wind_from == {}
    w = _lab("BOW", {"bow_summit": _wind("2016-01-10", 0.5)}, fill_speed=1.2)
    assert (w["wind_speed_ms"] == 0.5).all()


def test_the_date_never_reaches_a_case_file():
    assert "wind_from" not in CFG.sites["GOAT"].model_dump() and "2026" not in CFG.sites["GOAT"].model_dump_json()
