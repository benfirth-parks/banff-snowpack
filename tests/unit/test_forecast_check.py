"""Daily check of the main model's 72 h forecasts against the station sensors (ADR-223)."""

from __future__ import annotations

import json
from pathlib import Path

import numpy as np
import pandas as pd

from snowagent.ops import forecast_check as fc

ISSUE = pd.Timestamp("2026-12-01T00:00", tz="UTC")


def _forecast(issue: pd.Timestamp, hs0: float, hs_by_lead: dict[int, float], ta: float = -5.0) -> dict:
    P = [{"t": fc._key(issue + pd.Timedelta(hours=h)), "hs": hs_by_lead.get(h, hs0), "L": []} for h in range(6, 73, 6)]
    return {"issue": fc._key(issue), "weather": {"source": "HRDPS"}, "forcing_hash": "f" * 16, "restart_pit": None,
            "P": P, "wx": {"ta": [ta] * 72, "psum": [0.0] * 72}}


def _web(tmp: Path, issues: list[dict], nowcast: dict[str, float], genome: str = "g1") -> Path:
    d = tmp / "web" / "bow_summit"
    d.mkdir(parents=True)
    (d / "2026-2027_main_forecasts.json").write_text(json.dumps(
        {"forecast_source": "hrdps", "model": {"genome_hash": genome, "code_version": "c1", "id": "m"},
         "issues": issues}))
    (d / "2026-2027_main.json").write_text(json.dumps({"nowcast": [{"t": k, "hs": v} for k, v in nowcast.items()]}))
    return tmp / "web"


def _sensor(start: pd.Timestamp, hours: int, depth_m) -> pd.Series:
    idx = pd.date_range(start, periods=hours, freq="h")
    return pd.Series([depth_m(t) for t in idx], index=idx)


def test_issues_are_kept_as_first_seen_and_never_rewritten(tmp_path):
    base = tmp_path / "check"
    web = _web(tmp_path, [_forecast(ISSUE, 100.0, {24: 110.0})], {fc._key(ISSUE): 100.0})
    now = ISSUE + pd.Timedelta(hours=13)
    assert fc.keep_new_issues("bow_summit", "2026-2027", web, now, base) == 1
    # the model changes and the issue is recomputed with other numbers: the kept copy stays
    (web / "bow_summit" / "2026-2027_main_forecasts.json").write_text(json.dumps(
        {"forecast_source": "hrdps", "model": {"genome_hash": "g2"}, "issues": [_forecast(ISSUE, 100.0, {24: 130.0})]}))
    assert fc.keep_new_issues("bow_summit", "2026-2027", web, now + pd.Timedelta(days=1), base) == 0
    kept = fc.load_kept("2026-2027", "bow_summit", base)[fc._key(ISSUE)]
    assert kept["hs_cm"][fc._key(ISSUE + pd.Timedelta(hours=24))] == 110.0 and kept["genome_hash"] == "g1"
    assert kept["hs0_cm"] == 100.0 and kept["computed_after_issue"] is False


def test_an_issue_first_seen_days_later_is_marked_backfilled(tmp_path):
    web = _web(tmp_path, [_forecast(ISSUE, 100.0, {})], {})
    fc.keep_new_issues("bow_summit", "2026-2027", web, ISSUE + pd.Timedelta(days=5), tmp_path / "c")
    r = fc.load_kept("2026-2027", "bow_summit", tmp_path / "c")[fc._key(ISSUE)]
    assert r["computed_after_issue"] is True and r["hs0_cm"] is None


def test_scoring_depth_change_new_snow_and_temperature():
    r = fc.compact_issue(_forecast(ISSUE, 100.0, {24: 108.0, 48: 108.0, 72: 104.0}, ta=-5.0),
                         {"genome_hash": "g"}, "hrdps", 100.0, ISSUE)
    # sensor: 1.00 m, +10 cm on day 1, flat after; station 1 K warmer than the forecast at the plot elevation
    obs = _sensor(ISSUE - pd.Timedelta(hours=3), 80, lambda t: 1.0 if t <= ISSUE + pd.Timedelta(hours=12) else 1.10)
    ta = _sensor(ISSUE - pd.Timedelta(hours=3), 80, lambda t: -4.0)
    rows = fc.score_issue("bow_summit", r, obs, ta, ISSUE + pd.Timedelta(hours=60))
    assert [x["lead_h"] for x in rows] == [24, 48]  # day 3 has not passed yet
    d1, d2 = rows
    assert d1["model_change_cm"] == 8.0 and d1["sensor_change_cm"] == 10.0
    assert d1["model_day_new_cm"] == 8.0 and d1["sensor_day_rise_cm"] == 10.0
    assert d1["ta_bias_c"] == -1.0 and d1["ta_mae_c"] == 1.0 and d1["ta_hours"] == 24
    assert d2["model_day_new_cm"] == 0.0 and d2["sensor_day_rise_cm"] == 0.0
    s = fc.summarize(pd.DataFrame(rows))
    assert s["24h"]["depth_mae_cm"] == 2.0 and s["24h"]["no_change_mae_cm"] == 10.0
    assert s["24h"]["snow_days"] == 1 and s["24h"]["snow_days_caught"] == 1
    assert s["48h"]["dry_days"] == 1 and s["48h"]["dry_days_false_snow"] == 0


def test_no_sensor_reading_means_no_depth_score():
    r = fc.compact_issue(_forecast(ISSUE, 100.0, {24: 108.0}), {}, "hrdps", 100.0, ISSUE)
    rows = fc.score_issue("bow_summit", r, pd.Series(dtype=float), pd.Series(dtype=float),
                          ISSUE + pd.Timedelta(days=4))
    assert len(rows) == 3 and "model_change_cm" not in rows[0] and "ta_mae_c" not in rows[0]


def test_station_temperature_is_moved_to_the_plot_elevation():
    cfg = {"plots": {"p": {"ta": ["a", "b"], "elevation_m": 2280}}, "station_elevation_m": {"a": 2200, "b": 2640}}
    t = pd.date_range("2026-12-01", periods=3, freq="h", tz="UTC")
    tables = {"a": pd.DataFrame(), "b": pd.DataFrame({"time_utc": t, "ta_k": [273.15] * 3, "ta_k_qc": ["ok"] * 3})}
    s = fc.station_temperature(cfg, "p", tables.get)
    assert np.allclose(s.to_numpy(), 0.0065 * 360)  # 360 m below Lookout: warmer


def test_check_writes_record_summary_and_report(tmp_path):
    base = tmp_path / "check"
    web = _web(tmp_path, [_forecast(ISSUE, 100.0, {24: 108.0, 48: 108.0, 72: 108.0})], {fc._key(ISSUE): 100.0})
    obs_t = pd.date_range(ISSUE - pd.Timedelta(hours=3), periods=90, freq="h")
    table = pd.DataFrame({"time_utc": obs_t, "hs_m": [1.0 if t < ISSUE + pd.Timedelta(hours=12) else 1.1 for t in obs_t],
                          "hs_m_qc": "ok", "ta_k": 268.15, "ta_k_qc": "ok"})
    cfg = {"plots": {"bow_summit": {"hs_check": ["bow"], "ta": ["bow"], "elevation_m": 2040}},
           "station_elevation_m": {"bow": 2040}}
    res = fc.check_main_forecasts(2026, web, ISSUE + pd.Timedelta(hours=13), base,
                                  loader=lambda plot: (cfg, lambda st: table if st == "bow" else pd.DataFrame()))
    # same check the next days: the record keeps one line, the scores grow as the hours pass
    res = fc.check_main_forecasts(2026, web, ISSUE + pd.Timedelta(days=4), base,
                                  loader=lambda plot: (cfg, lambda st: table if st == "bow" else pd.DataFrame()))
    assert res["added"]["bow_summit"] == 0 and res["scored_days"] == 3 and not res["warnings"]
    lines = (base / "2026-2027" / "issued" / "bow_summit.jsonl").read_text().splitlines()
    assert len(lines) == 1
    summ = json.loads((base / "2026-2027" / "summary.json").read_text())
    assert summ["as_issued"]["24h"]["depth_mae_cm"] == 2.0 and summ["as_issued"]["24h"]["ta_mae_c"] == 0.0
    assert "Day 1: 1 checks" in (base / "2026-2027" / "report.md").read_text()
    assert res["summary_line"].startswith("Main model 3-day forecasts (1 day-1 checks, kept as issued)")


def test_sensor_spike_is_not_a_snow_day_and_called_days_are_counted(tmp_path):
    """ADR-311: a one-day spike that passes the station QC (Bow read 2.2 m on 15 Nov 2022) is dropped, and the days
    the forecast itself called 5 cm+ are counted with what the sensor got on them."""
    base = tmp_path / "check"
    web = _web(tmp_path, [_forecast(ISSUE, 100.0, {24: 108.0, 48: 108.0, 72: 108.0})], {fc._key(ISSUE): 100.0})
    obs_t = pd.date_range(ISSUE - pd.Timedelta(hours=3), periods=90, freq="h")
    spike = (ISSUE + pd.Timedelta(hours=23), ISSUE + pd.Timedelta(hours=25))  # 3 of the 5 readings at +24 h
    hs = [2.209 if spike[0] <= t <= spike[1] else (1.0 if t < ISSUE + pd.Timedelta(hours=12) else 1.1) for t in obs_t]
    table = pd.DataFrame({"time_utc": obs_t, "hs_m": hs, "hs_m_qc": "ok", "ta_k": 268.15, "ta_k_qc": "ok"})
    cfg = {"plots": {"bow_summit": {"hs_check": ["bow"], "ta": ["bow"], "elevation_m": 2040}},
           "station_elevation_m": {"bow": 2040}}
    fc.check_main_forecasts(2026, web, ISSUE + pd.Timedelta(hours=13), base,
                            loader=lambda plot: (cfg, lambda st: table if st == "bow" else pd.DataFrame()))
    fc.check_main_forecasts(2026, web, ISSUE + pd.Timedelta(days=4), base,
                            loader=lambda plot: (cfg, lambda st: table if st == "bow" else pd.DataFrame()))
    d1 = json.loads((base / "2026-2027" / "summary.json").read_text())["as_issued"]["24h"]
    assert d1["snow_days_sensor_cm"] == 10.0  # not the spike's 121 cm
    assert d1["called_days"] == 1 and d1["called_days_model_cm"] == 8.0 and d1["called_days_sensor_cm"] == 10.0
    assert "Days the forecast called 5 cm or more: 1, forecast 8 cm, sensor 10 cm." in (
        base / "2026-2027" / "report.md").read_text()
