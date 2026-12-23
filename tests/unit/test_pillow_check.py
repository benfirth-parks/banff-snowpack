"""Daily check of the main model's snow load against a snow pillow (ADR-498)."""

from __future__ import annotations

import json

import pandas as pd

from snowagent.ops import pillow_check as pc

T0 = pd.Timestamp("2026-12-01T00:00", tz="UTC")
HOURS = 24 * 10 + 13
NOW = T0 + pd.Timedelta(hours=HOURS)


def _table(water, depth_m=1.0, ta_k=268.15, hours=HOURS, qc="ok") -> pd.DataFrame:
    t = pd.date_range(T0, periods=hours + 1, freq="h")
    return pd.DataFrame({"time_utc": t, "swe_mm": [float(water(x)) for x in t], "swe_mm_qc": qc, "hs_m": depth_m,
                         "hs_m_qc": "ok", "ta_k": ta_k, "ta_k_qc": "ok"})


def _day(t) -> int:
    return (t - T0) // pd.Timedelta(days=1)


def _run(tmp_path, table, swe, restarts=(), kept=(), now=NOW, plot="goats_eye"):
    web = tmp_path / "web"
    (web / plot).mkdir(parents=True, exist_ok=True)
    times = pd.date_range(T0, T0 + pd.Timedelta(hours=HOURS), freq="6h")
    run = {"run_id": "r1", "genome_hash": "g1", "forcing_hash": "f1",
           "restarts": {"pits": [{"id": "p", "t": t} for t in restarts], "profile_ids": ["p"] * len(restarts)},
           "nowcast": [{"t": t.strftime("%Y-%m-%dT%H"), "hs": 100.0, "swe": swe(t)} for t in times]}
    (web / plot / "2026-2027_main.json").write_text(json.dumps({"main": run}))
    issued = tmp_path / "fc" / "2026-2027" / "issued"
    issued.mkdir(parents=True, exist_ok=True)
    (issued / f"{plot}.jsonl").write_text("".join(json.dumps(k) + "\n" for k in kept))
    cfg = {"plots": {plot: {"swe_check": ["sun"], "hs_check": ["sun"], "ta": ["sun"], "elevation_m": 2280}},
           "station_elevation_m": {"sun": 2280}}

    def loader(p):
        return (cfg if p == plot else {"plots": {p: {}}}), lambda st: table

    res = pc.check_pillows(2026, web, now, tmp_path / "out", tmp_path / "fc", loader)
    out = tmp_path / "out" / "2026-2027"
    if not out.exists():
        return res, None, None
    return (res, json.loads((out / "summary.json").read_text())["plots"][plot],
            [json.loads(x) for x in (out / "daily.jsonl").read_text().splitlines()])


def test_water_density_and_daily_gains(tmp_path):
    # pillow +10 mm a day from 200, the model +8 mm a day from 190
    res, s, daily = _run(tmp_path, _table(lambda t: 200 + 10 * _day(t)), lambda t: 190 + 8 * _day(t))
    assert not res["warnings"] and s["reading"] and s["run_id"] == "r1" and s["genome_hash"] == "g1"
    last = s["latest"]
    assert last["t"] == "2026-12-11T12" and (last["model_mm"], last["pillow_mm"]) == (270.0, 300.0)
    assert last["gap_pct"] == -10.0 and (last["model_kg_m3"], last["pillow_kg_m3"]) == (270, 300)
    assert last["against_usual"] == "usual"  # December: -12 to +6 %
    assert s["week"] == {"model_mm": 56.0, "pillow_mm": 70.0, "restarted": False}
    # the reading at 00 UTC is the median of +-2 h, so the pillow's step at 00 UTC lands on that day
    g = s["model_gains"]
    assert g["days"] == 10 and g["loading_days"] == 10 and g["loading_mm"] == 80.0 and g["loading_pillow_mm"] == 100.0
    assert g["mae_mm"] == 2.0 and len(daily) == res["days"] == 11
    assert "model 270 mm of water, pillow 300 mm (model 10% lighter)" in res["summary_line"]


def test_a_gap_past_winters_did_not_show_is_called_out(tmp_path):
    res, s, _ = _run(tmp_path, _table(lambda t: 100), lambda t: 130)
    assert s["latest"]["against_usual"] == "heavier" and "HEAVIER than the usual gap" in res["summary_line"]
    _, s, _ = _run(tmp_path, _table(lambda t: 200), lambda t: 150)
    assert s["latest"]["against_usual"] == "lighter"


def test_thin_snow_is_not_compared_in_percent(tmp_path):
    res, s, _ = _run(tmp_path, _table(lambda t: 12, depth_m=0.1), lambda t: 20)
    assert "gap_pct" not in s["latest"] and "too little snow" in res["summary_line"]


def test_a_pit_restart_and_thaw_days_are_not_snowfall(tmp_path):
    def swe(t):  # the pit of 4 Dec 20 UTC replaces 200 mm with 150
        return 200 if t < pd.Timestamp("2026-12-04T20", tz="UTC") else 150

    _, s, daily = _run(tmp_path, _table(lambda t: 200), swe, restarts=["2026-12-04T20:00"])
    assert s["model_gains"]["days"] == 9 and s["model_gains"]["mae_mm"] == 0.0 and s["week"]["restarted"]
    assert "model_gain_mm" not in next(d for d in daily if d["t"] == "2026-12-05T00")
    _, s, _ = _run(tmp_path, _table(lambda t: 200, ta_k=275.0), lambda t: 200)
    assert s["model_gains"]["days"] == 0


def test_forecast_precipitation_against_the_pillow(tmp_path):
    late = {"issue": "2026-12-02T00", "computed_after_issue": True, "psum_mm": [0.0] * 72}
    kept = {"issue": "2026-12-01T00", "computed_after_issue": False, "psum_mm": [0.5] * 24 + [0.0] * 48}
    future = {"issue": "2026-12-11T00", "computed_after_issue": False, "psum_mm": [1.0] * 72}
    res, s, _ = _run(tmp_path, _table(lambda t: 100 + (15 if t >= T0 + pd.Timedelta(hours=10) else 0)), lambda t: 100,
                     kept=[kept, late, future])
    d1 = s["as_issued"]["24h"]
    assert (d1["days"], d1["loading_days"], d1["loading_mm"], d1["loading_pillow_mm"]) == (1, 1, 12.0, 15.0)
    assert s["as_issued"]["48h"]["days"] == 1 and s["backfilled"]["24h"]["days"] == 1
    assert "day-1 forecasts gave 12 of 15 mm on 1 loading days" in res["summary_line"]


def test_a_silent_or_suspect_pillow_is_reported_not_scored(tmp_path):
    res, s, _ = _run(tmp_path, _table(lambda t: 200, hours=48), lambda t: 200)
    assert s["reading"] is False and "not reading (last usable reading 2026-12-03T00)" in res["summary_line"]
    res, s, daily = _run(tmp_path, _table(lambda t: 0.7, qc="suspect"), lambda t: 200)
    assert not res["warnings"] and s["reading"] is False and daily == [] and "none this season" in res["summary_line"]


def test_a_pillow_without_a_depth_sensor_still_gives_water(tmp_path):
    res, s, _ = _run(tmp_path, _table(lambda t: 200).drop(columns=["hs_m", "hs_m_qc"]), lambda t: 210)
    assert not res["warnings"] and s["latest"]["sensor_cm"] is None and s["latest"]["pillow_mm"] == 200.0


def test_no_pillow_or_no_run_writes_nothing(tmp_path):
    res = pc.check_pillows(2026, tmp_path, NOW, tmp_path / "out", tmp_path / "fc",
                           lambda p: ({"plots": {p: {}}}, lambda st: pd.DataFrame()))
    assert res["summary_line"] is None and not res["warnings"] and not (tmp_path / "out").exists()


def test_one_plot_failing_is_an_info_warning(tmp_path):
    def broken(plot):
        raise OSError("no station tables")

    res = pc.check_pillows(2026, tmp_path, NOW, tmp_path / "out", tmp_path / "fc", broken)
    assert res["warnings"] and {w["level"] for w in res["warnings"]} == {"info"}
