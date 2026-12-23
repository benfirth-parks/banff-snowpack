"""ADR-207: a nearby station's daily snow depth (GHCN-Daily) as a stand-in sensor in old winters."""

from __future__ import annotations

import gzip
from datetime import UTC
from types import SimpleNamespace

import numpy as np
import pandas as pd
import pytest

pytest.importorskip("pyarrow", reason="lab extra not installed (pip install -e '.[lab]')")

from snowagent.lab.agents.snowpack import measured_snow_depth  # noqa: E402
from snowagent.lab.ingest.weather import add_standin_snow_depth  # noqa: E402


def _case(readings: dict[float, float], source: str | None):
    hours = [SimpleNamespace(t_rel_h=t, snow_depth_m=v, qc={"snow_depth_m": "ok"},
                             sources={"snow_depth_m": source} if source else {}) for t, v in sorted(readings.items())]
    return SimpleNamespace(weather_observed=hours + [SimpleNamespace(t_rel_h=-1.0, snow_depth_m=None, qc={},
                                                                     sources={})])


def test_daily_standin_readings_drive_only_the_standin_path_and_are_spread_over_the_hours():
    ref = pd.Timestamp("2004-01-10T19:00", tz=UTC)
    days = np.arange(-20, 0)
    readings = {d * 24.0 - 4.0: 0.02 * (d + 21) for d in days}  # one reading a day, 2 cm a day
    index = pd.date_range(ref - pd.Timedelta(hours=490), ref + pd.Timedelta(hours=72), freq="h")
    start, end = index[0], index[-1]
    case = _case(readings, "ghcnd_CA003056267")
    assert measured_snow_depth(case, index, ref, start, end) == (None, None)  # never a sensor
    hs, switch = measured_snow_depth(case, index, ref, start, end, standin="on")
    assert switch == pd.Timestamp("2004-01-10T00:00", tz=UTC)
    last = ref + pd.Timedelta(hours=-28.0)  # the last reading, 15 UTC the day before
    seg = hs[(index >= index[6]) & (index <= last)]
    assert seg.notna().all() and seg.diff().dropna().max() < 0.002  # spread linearly, no daily steps
    assert hs[index < index[6]].isna().all() and hs[index > last].isna().all()  # precipitation outside the readings
    # a sensor's own readings are never taken as a stand-in
    assert measured_snow_depth(_case(readings, None), index, ref, start, end, standin="on") == (None, None)


def test_standin_fills_only_hours_without_a_good_sensor_reading(tmp_path):
    f = tmp_path / "CA003056267.csv.gz"
    rows = ["ID,DATE,ELEMENT,DATA_VALUE,M_FLAG,Q_FLAG,S_FLAG,OBS_TIME",
            "CA003056267,20040105,SNWD,500,,,C,", "CA003056267,20040106,SNWD,520,,,C,",
            "CA003056267,20040107,SNWD,999,,X,C,"]
    with gzip.open(f, "wt") as fh:
        fh.write("\n".join(rows) + "\n")
    t = pd.date_range("2004-01-05T00:00", "2004-01-07T23:00", freq="h", tz=UTC)
    df = pd.DataFrame({"observed_at": t, "snow_depth_m": np.nan, "snow_depth_m_source": None,
                       "snow_depth_m_qc": "missing"})
    sensor_hour = t == pd.Timestamp("2004-01-06T15:00", tz=UTC)
    df.loc[sensor_hour, ["snow_depth_m", "snow_depth_m_source", "snow_depth_m_qc"]] = [0.7, "bow_summit", "ok"]
    from snowagent.lab.schemas.weather import WEATHER_VARIABLES
    for v in WEATHER_VARIABLES:
        if v != "snow_depth_m":
            df[f"{v}_qc"] = "missing"
    out = add_standin_snow_depth(df, [f])
    got = out[out["snow_depth_m"].notna()].set_index("observed_at")
    assert got.loc[pd.Timestamp("2004-01-05T15:00", tz=UTC), "snow_depth_m"] == pytest.approx(0.5)
    assert got.loc[pd.Timestamp("2004-01-05T15:00", tz=UTC), "snow_depth_m_source"] == "ghcnd_CA003056267"
    assert got.loc[pd.Timestamp("2004-01-06T15:00", tz=UTC), "snow_depth_m_source"] == "bow_summit"  # sensor kept
    assert len(got) == 2  # the flagged reading is not used


def test_a_reading_held_for_weeks_is_flagged_suspect_after_its_first_day(tmp_path):
    f = tmp_path / "CA003056267.csv.gz"
    days = pd.date_range("2004-01-01", periods=20, freq="D")
    rows = ["ID,DATE,ELEMENT,DATA_VALUE,M_FLAG,Q_FLAG,S_FLAG,OBS_TIME"]
    rows += [f"CA003056267,{d:%Y%m%d},SNWD,1070,,,C," for d in days]
    with gzip.open(f, "wt") as fh:
        fh.write("\n".join(rows) + "\n")
    t = pd.date_range("2004-01-01T00:00", "2004-01-21T00:00", freq="h", tz=UTC)
    from snowagent.lab.schemas.weather import WEATHER_VARIABLES
    df = pd.DataFrame({"observed_at": t} | {f"{v}_qc": "missing" for v in WEATHER_VARIABLES})
    df["snow_depth_m"], df["snow_depth_m_source"] = np.nan, None
    out = add_standin_snow_depth(df, [f])
    qc = out.loc[out["snow_depth_m"].notna(), "snow_depth_m_qc"].tolist()
    assert qc[0] == "ok" and qc[1:] == ["suspect"] * 19


def _winter(level: float, days: pd.DatetimeIndex) -> pd.Series:
    return pd.Series(level * np.linspace(0.3, 1.5, len(days)), index=days)


def _records():
    target, near, far = [], [], []
    for y, k in zip(range(1999, 2004), (1.0, 1.1, 0.9, 1.05, 1.0), strict=False):
        days = pd.date_range(f"{y}-11-01", f"{y + 1}-04-01", freq="D", tz=UTC)
        target.append(_winter(1.0, days)), near.append(_winter(0.5 * k, days)), far.append(_winter(2.0, days))
    return pd.concat(target), {"near": pd.concat(near), "far": pd.concat(far)}


def test_gaps_are_filled_from_scaled_neighbours_and_only_from_readings_up_to_the_day():
    from snowagent.lab.ingest.standin_fill import fill_from_neighbours
    truth, donors = _records()
    gap = (truth.index >= pd.Timestamp("2002-01-01", tz=UTC)) & (truth.index < pd.Timestamp("2002-02-15", tz=UTC))
    filled = fill_from_neighbours(truth[~gap], donors)
    assert filled.index.equals(truth.index[gap].normalize())  # only days without a reading
    assert (filled - truth[gap]).abs().max() < 0.06
    # readings after a filled day, within its winter, move it only through the record-long ratios
    late = donors | {"near": donors["near"].where(donors["near"].index != pd.Timestamp("2002-03-10", tz=UTC), 5.0)}
    day = pd.Timestamp("2002-01-20", tz=UTC)
    assert fill_from_neighbours(truth[~gap], late)[day] == pytest.approx(filled[day], rel=0.03)
    assert fill_from_neighbours(truth[~gap], {"near": donors["near"].iloc[:60]}).empty  # too little shared record


def test_filled_days_are_named_and_read_only_by_the_choices_that_ask_for_them():
    ref = pd.Timestamp("2004-01-10T19:00", tz=UTC)
    index = pd.date_range(ref - pd.Timedelta(hours=490), ref + pd.Timedelta(hours=72), freq="h")
    def case(source, qc):
        c = _case({d * 24.0 - 3.0: 0.02 * (d + 21) for d in range(-20, 0)}, source)
        for h in c.weather_observed[:-1]:
            h.qc = {"snow_depth_m": qc}
        return c
    def read(c, mode):
        return measured_snow_depth(c, index, ref, index[0], index[-1], standin=mode)[0] is not None
    fill, ext = case("ghcndfill_CA003056267", "filled"), case("ghcndext_CA003056267", "filled")
    assert [read(fill, m) for m in (None, "on", "filled", "extended")] == [False, False, True, True]
    assert [read(ext, m) for m in (None, "on", "filled", "extended")] == [False, False, False, True]
    assert not read(case("ghcnd_CA003056267", "suspect"), "extended")
