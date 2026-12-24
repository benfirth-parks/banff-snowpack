"""The daily sensor check (ADR-521): each fault is found on made-up stations, and sound sensors stay quiet."""

import numpy as np
import pandas as pd
import pytest

from snowagent.ops import sensor_health as sh

NOW = pd.Timestamp("2026-01-20 13:00", tz="UTC")
HOURS = pd.date_range(NOW - pd.Timedelta(days=60), NOW, freq="h")


def station(seed: int, hours: pd.DatetimeIndex = HOURS, **over) -> pd.DataFrame:
    """A sound station: weather shared by all stations (by the clock) plus a little noise of its own."""
    rng = np.random.default_rng(seed)
    x = (hours - pd.Timestamp("2015-01-01", tz="UTC")) / pd.Timedelta(days=1)
    cols = {"ta_k": 262 + 5 * np.sin(x / 3) + 2 * np.sin(2 * np.pi * x) + rng.normal(0, 0.3, len(hours)),
            "rh_frac": 0.70 + 0.08 * np.sin(x / 2) + rng.normal(0, 0.01, len(hours)),
            "hs_m": 1.0 + 0.1 * np.sin(x / 5) + rng.normal(0, 0.01, len(hours)),
            "psum_1h_mm": np.where(np.arange(len(hours)) % 50 == 0, 1.0, 0.0)}
    d = pd.DataFrame({"time_utc": hours, **cols, **over})
    for c in cols:
        d[c + "_qc"] = np.where(d[c].isna(), "missing", "ok")
    return d


def frames(**bad) -> dict[str, pd.DataFrame]:
    return {f"s{i}": station(i) for i in range(4)} | {"x": station(9, **bad)}


def found(fr: dict, col: str, now: pd.Timestamp = NOW) -> list[str]:
    return [f["kind"] for f in sh.check(fr, [("x", col)], now)]


@pytest.mark.parametrize("col", ["ta_k", "rh_frac", "hs_m", "psum_1h_mm"])
def test_sound_sensors_are_quiet(col):
    assert found(frames(), col) == []


def last(col: str, value, hours: int) -> dict:
    v = station(9)[col].to_numpy().copy()
    v[-hours:] = value
    return {col: v}


def test_silent_channel_of_a_reporting_station():
    assert found(frames(**last("ta_k", np.nan, 60)), "ta_k") == ["silent"]
    assert found(frames(**last("ta_k", np.nan, 20)), "ta_k") == []


def test_bare_ground_below_zero_is_not_silent():
    d = station(9, **last("hs_m", -0.06, len(HOURS)))
    d["hs_m_qc"] = "bad"
    assert found(frames() | {"x": d}, "hs_m") == []


def test_stuck_reading_and_its_start():
    fr = frames(**last("ta_k", 265.0, 30))
    f = sh.check(fr, [("x", "ta_k")], NOW)[0]
    assert f["kind"] == "stuck" and f["since"] == HOURS[-30]
    assert found(frames(**last("ta_k", 265.0, 12)), "ta_k") == []


def test_full_humidity_is_stuck_only_when_the_others_dried_out():
    stuck = last("rh_frac", 1.0, 100)
    assert found(frames(**stuck), "rh_frac") == ["stuck"]
    cloud = {f"s{i}": station(i, rh_frac=0.95 + np.random.default_rng(i).normal(0, 0.01, len(HOURS)))
             for i in range(4)}
    assert "stuck" not in found(cloud | {"x": station(9, **stuck)}, "rh_frac")


def test_depth_jump_unless_another_sensor_shares_it():
    up = last("hs_m", 2.21, 14)
    assert found(frames(**up), "hs_m") == ["jump"]
    storm = {f"s{i}": station(i, hs_m=station(i)["hs_m"].to_numpy() + np.r_[np.zeros(len(HOURS) - 14), np.full(14, 0.6)])
             for i in range(4)}
    assert "jump" not in found(storm | {"x": station(9, **up)}, "hs_m")  # the flat 2.21 m itself is own_height's


def test_depth_sensor_reading_its_own_height_on_a_deep_pack():
    lost = station(9)["hs_m"].to_numpy() + 1.4
    lost[-9:-3] = 2.77  # too small a step for a jump, and the snow reading is back since
    fr = frames(hs_m=lost)
    f = sh.check(fr, [("x", "hs_m")], NOW)
    assert [x["kind"] for x in f] == ["own_height"] and f[0]["since"] == HOURS[-9] and "277 cm" in f[0]["text"]
    lost[-9:-4] = 2.45  # only one hour left at the top
    assert found(frames(hs_m=lost), "hs_m") == []


def test_storm_that_settles_is_not_a_lost_echo():
    snow = station(9)["hs_m"].to_numpy().copy()
    snow[-30:] += np.r_[np.linspace(0, 0.35, 12), np.full(18, 0.35)]
    snow[-18:] = np.round(snow[-18:].max() - np.linspace(0, 0.06, 18), 2)
    assert found(frames(hs_m=snow), "hs_m") == []


def test_depth_jump_over_days_ago_is_not_reported():
    v = station(9)["hs_m"].to_numpy().copy()
    v[-120:-90] = 2.21
    assert found(frames(hs_m=v), "hs_m") == []


def test_depth_jump_during_the_last_day_is_noted():
    v = station(9)["hs_m"].to_numpy().copy()
    v[-32:-16] = 2.21
    assert found(frames(hs_m=v), "hs_m") == ["jump_over"]


def test_gauge_stuck_and_runaway_also_when_station_qc_already_marked_them():
    rise = np.r_[np.ones(len(HOURS) - 72), np.linspace(1.0, 1.4, 72)]
    dead = np.where(np.arange(len(HOURS)) < len(HOURS) - 72, 0.1, 0.0)
    assert found(frames(psum_1h_mm=dead, hs_m=rise), "psum_1h_mm") == ["gauge_stuck"]
    d = station(9, psum_1h_mm=np.r_[np.zeros(len(HOURS) - 72), np.full(72, 2.0)], hs_m=np.ones(len(HOURS)))
    d["psum_1h_mm_qc"] = "bad"
    assert found(frames() | {"x": d}, "psum_1h_mm") == ["gauge_runaway"]


def test_humidity_above_ice_saturation_in_the_cold():
    assert found(frames(rh_frac=station(9)["rh_frac"].to_numpy() + 0.35), "rh_frac") == ["too_wet"]


def test_temperature_offset_against_earlier_winters():
    hours = pd.date_range(NOW - pd.Timedelta(days=4 * 365 + 40), NOW, freq="h")
    fr = {f"s{i}": station(i, hours) for i in range(4)}
    warm = station(9, hours)
    warm.loc[warm["time_utc"] > NOW - pd.Timedelta(days=21), "ta_k"] += 5
    assert found(fr | {"x": station(9, hours)}, "ta_k") == []
    assert found(fr | {"x": warm}, "ta_k") == ["offset"]


def test_later_hours_do_not_matter_and_a_stale_station_is_left_to_the_staleness_check():
    fr = frames(**last("ta_k", 265.0, 30))
    assert found(fr, "ta_k", NOW - pd.Timedelta(hours=20)) == []
    old = {**fr, "x": fr["x"][fr["x"]["time_utc"] < NOW - pd.Timedelta(hours=30)]}
    assert found(old, "ta_k") == []


def test_warning_levels_and_words():
    plots = {"bow_summit": {"ta": ["bow_summit"], "rh": ["bow_summit"]}, "simpson": {"ta": ["s0", "bow_summit"]}}
    fr = {"bow_summit": station(1), "s0": station(2)}
    f = {"station": "bow_summit", "column": "ta_k", "kind": "stuck", "since": HOURS[-30], "text": "exactly -8 °C"}
    w = sh.finding_warning(f, fr, plots, NOW)
    assert w["level"] == "warning" and w["source"] == "sensor:bow_summit:ta_k"
    assert "Supplies temperature at Bow Summit. Backs up temperature at Simpson." in w["message"]
    fr["bow_summit"]["ta_k_qc"] = "suspect"
    w = sh.finding_warning(f, fr, plots, NOW)
    assert w["level"] == "info" and w["message"].endswith("already left out.")
    slow = sh.finding_warning({**f, "column": "rh_frac", "kind": "too_wet"}, fr, plots, NOW)
    assert slow["level"] == "info"


def test_plot_sensors_lists_each_once_and_summer_is_off():
    plots = {"a": {"ta": ["p"], "psum": ["q"]}, "b": {"ta": ["p", "r"]}}
    assert sh.plot_sensors(plots) == [("p", "ta_k"), ("q", "psum_1h_mm"), ("r", "ta_k")]
    assert sh.check_sensors(pd.Timestamp("2026-07-01", tz="UTC"))["checked"] == 0
