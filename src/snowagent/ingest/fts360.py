"""FTS360 station records (README §6 primary actuals) via the FTS360 data API.

Same request the user's Rockies Weather Explorer makes: GET
https://fts360api.com/data/v1/agencies/<agency>/records/csv?stationIds=<hex>&startDate=<iso>&endDate=<iso>
with ``Authorization: Bearer <token>``. The token is never stored in code or config: it comes from the
environment's credential (the network proxy adds the header for fts360api.com) or, if set, the
FTS360_TOKEN environment variable.

Raw CSV responses are written unchanged, one file per station and calendar month, and logged in the
manifest (URL, time, sha256, data rows). A reply with fewer data rows than the month's existing file is logged
but never replaces it. Column names vary by station (e.g. ATCAvg vs TA), so parsing to SI is a
separate step after inspecting the headers.
"""

from __future__ import annotations

import hashlib
import json
import os
import time
from datetime import UTC, datetime
from pathlib import Path

import pandas as pd
import requests

BASE = "https://fts360api.com/data/v1/agencies/{agency}/records/csv"


class CredentialRefused(PermissionError):
    """FTS360 replied 401/403: the credential is missing or not accepted, the same for every station (a
    ``PermissionError`` from the file system is not one)."""


def month_windows(start: str, end: str) -> list[tuple[pd.Timestamp, pd.Timestamp]]:
    s, e = pd.Timestamp(start, tz="UTC"), pd.Timestamp(end, tz="UTC")
    edges = [s] + [t for t in pd.date_range(s.normalize(), e, freq="MS", tz="UTC") if t > s] + [e]
    return [(a, b) for a, b in zip(edges, edges[1:], strict=False) if b > a]


def _iso_ms(t: pd.Timestamp) -> str:
    """Same form as JavaScript Date.toISOString(), which the API validates: 2026-09-29T00:00:00.000Z."""
    return t.tz_convert("UTC").strftime("%Y-%m-%dT%H:%M:%S.") + f"{t.microsecond // 1000:03d}Z"


def csv_data_rows(content: bytes) -> int:
    """Data rows (non-empty lines after the header) of a CSV reply or file; 0 for an empty or header-only one."""
    return max(sum(1 for ln in content.splitlines() if ln.strip()) - 1, 0)


def fetch_station(agency: int, station_key: str, hex_id: str, start: str, end: str, raw_dir: Path) -> list[dict]:
    """Monthly raw CSVs of one station. A reply with fewer data rows than the month's existing file (an empty or
    header-only 200 reply included) never replaces it: the file is kept and the record carries a ``warning``."""
    headers = {"Authorization": f"Bearer {os.environ['FTS360_TOKEN']}"} if os.environ.get("FTS360_TOKEN") else {}
    raw_dir.mkdir(parents=True, exist_ok=True)
    manifest = raw_dir / "manifest.jsonl"
    out = []
    for a, b in month_windows(start, end):
        dest = raw_dir / station_key / f"{station_key}_{a:%Y-%m}.csv"
        complete = b < pd.Timestamp.now(tz="UTC") - pd.Timedelta(days=2)
        if dest.exists() and complete:
            out.append({"path": str(dest), "status": "exists"})
            continue
        params = {"stationIds": hex_id, "startDate": _iso_ms(a), "endDate": _iso_ms(b)}
        url = BASE.format(agency=agency)
        r = None
        for attempt in range(5):
            try:
                r = requests.get(url, params=params, headers=headers, timeout=120)
            except requests.RequestException as exc:  # dropped connection: back off, retry, then record
                last_exc = exc
                time.sleep(2 ** (attempt + 2))
                continue
            if r.status_code in (429, 502, 503, 504):
                time.sleep(2 ** (attempt + 2))
                continue
            break
        if r is None:
            rec = {"url": url, "status_code": None, "station": station_key, "window": [params["startDate"],
                   params["endDate"]], "retrieved_utc": datetime.now(UTC).isoformat(timespec="seconds"),
                   "error": f"{type(last_exc).__name__}: {str(last_exc)[:150]}"}
            with open(manifest, "a") as fh:
                fh.write(json.dumps(rec) + "\n")
            out.append(rec)
            continue
        rec = {"url": r.url, "status_code": r.status_code, "retrieved_utc": datetime.now(UTC).isoformat(timespec="seconds"),
               "station": station_key, "window": [params["startDate"], params["endDate"]]}
        if r.status_code == 401 or r.status_code == 403:
            raise CredentialRefused(f"FTS360 {r.status_code}: credential missing or not accepted")
        if r.ok:
            rows = csv_data_rows(r.content)
            rec |= {"bytes": len(r.content), "sha256": hashlib.sha256(r.content).hexdigest(), "data_rows": rows,
                    "complete_window": complete}
            old = csv_data_rows(dest.read_bytes()) if dest.exists() else None
            if old is not None and rows < old:  # raw data are immutable: a shorter reply is logged, not kept
                rec |= {"kept_existing": str(dest),
                        "warning": f"{station_key} {a:%Y-%m}: reply had {rows} data rows, fewer than the {old} in "
                                   "the existing file; existing file kept"}
            else:
                dest.parent.mkdir(parents=True, exist_ok=True)
                dest.write_bytes(r.content)
                rec["path"] = str(dest)
        else:
            rec["error"] = r.text[:200]
        with open(manifest, "a") as fh:
            fh.write(json.dumps(rec) + "\n")
        out.append(rec)
    return out


# FTS360 column -> (canonical SI column, converter). Station loggers name sensors differently.
COLUMNS = {
    "Temp": ("ta_k", lambda v: v + 273.15), "TA": ("ta_k", lambda v: v + 273.15),
    "Rh": ("rh_frac", lambda v: v / 100.0),
    "Wspd": ("vw_ms", lambda v: v / 3.6), "Mx_Spd": ("vw_max_ms", lambda v: v / 3.6),  # logged in km/h
    "Dir": ("dw_deg", lambda v: v),
    "HS": ("hs_m", lambda v: v / 100.0), "SDcm": ("hs_m", lambda v: v / 100.0), "SD": ("hs_m", lambda v: v / 100.0),
    "PC": ("pc_cum_mm", lambda v: v),  # AB Env weighing-gauge cumulative precipitation
    "Rn_1": ("rain_1h_mm", lambda v: v),  # tipping bucket (rain only)
    "SW": ("swe_mm", lambda v: v),  # AB Env snow pillow, snow water equivalent (mm = kg m-2)
    # ADR-330: Big Bend's upward-facing pyranometer (global shortwave, W m-2); no Banff station has one ("Islr" is
    # the solar panel's charging current, not radiation)
    "PYR": ("iswr_wm2", lambda v: v),
}
HS_SPIKE_M = 0.30  # departure from the centred 24 h median that marks a snow-depth value as a spike
RANGES = {"ta_k": (228.15, 308.15), "rh_frac": (0.0, 1.05), "vw_ms": (0.0, 40.0), "vw_max_ms": (0.0, 60.0),
          "dw_deg": (0.0, 360.0), "hs_m": (0.0, 6.0), "pc_cum_mm": (0.0, 5000.0), "rain_1h_mm": (0.0, 50.0),
          "swe_mm": (0.0, 3000.0), "iswr_wm2": (-5.0, 1500.0)}
SWE_DENSITY_KGM3 = (50.0, 650.0)  # plausible bulk density SWE/HS where HS > 0.3 m; outside -> pillow suspect
# ADR-113 stuck gauge: the cumulative reading does not change for at least STUCK_GAUGE_MIN_H hours while the same
# station's snow depth gains at least STUCK_GAUGE_HS_RISE_M (last vs first 24 h median) -> those increments suspect
STUCK_GAUGE_MIN_H = 48
STUCK_GAUGE_HS_RISE_M = 0.10
STUCK_GAUGE_SWE_RISE_MM = 5.0  # ADR-240: a station's own pillow gaining less than this over the run vetoes the flag
# ADR-182 runaway gauge: over RUNAWAY_WINDOW_H hours the gauge adds more than RUNAWAY_GAUGE_MM while the station's
# own snow depth (24 h median, QC ok) rises less than RUNAWAY_HS_RISE_M and the mean air temperature is below
# RUNAWAY_MAX_TA_C (so the catch would have been snow) -> every hour of that window that adds catch bad
RUNAWAY_WINDOW_H = 72
RUNAWAY_GAUGE_MM = 75.0
RUNAWAY_HS_RISE_M = 0.05
RUNAWAY_MAX_TA_C = -1.0
# ADR-272 flat-lined humidity: the same reading for at least STUCK_RH_MIN_H consecutive hours -> suspect. Lookout read
# exactly 100% from 2026-03-23 (3,040 logged hours, through the 2026-27 winter); the longest believable flat runs in
# the archive are about 10 days (Simpson Upper 101%, Jan 2024: 240 h).
STUCK_RH_MIN_H = 336


def parse_station(files: list[Path]) -> pd.DataFrame:
    """Raw monthly CSVs -> hourly SI table with a QC column per variable (ok/bad/missing); never filled.

    Sub-hourly stations (AB Env, 15 min) are taken at the top of the hour. Cumulative gauge precipitation
    becomes hourly increments; negative increments (gauge emptying/resets) and >25 mm/h are flagged bad, and a gauge
    stuck while its own snow depth sensor shows snowfall is flagged suspect (``stuck_gauge_hours``, ADR-113).
    Wind units are km/h in FTS360 exports (checked: Simpson Upper median 10 km/h, max gust ~69 km/h).
    """
    frames = [pd.read_csv(f, dtype=str) for f in files if Path(f).stat().st_size > 0]
    frames = [f for f in frames if len(f)]
    if not frames:
        return pd.DataFrame()
    return parse_frame(pd.concat(frames, ignore_index=True))


def parse_frame(d: pd.DataFrame) -> pd.DataFrame:
    """FTS360-named columns with a UTC ``Date`` column -> hourly SI table with QC (see ``parse_station``).

    Shared by the FTS360 API files and the user's logger-database exports (``ingest.byk_export``), so both
    pass identical QC. A logger's hourly gauge increment (``H2O_Eq_1hr_mm``) is used only where no cumulative
    ``PC`` exists.
    """
    d = d.copy()
    d["time_utc"] = pd.to_datetime(d["Date"], utc=True)
    d = d.drop_duplicates("time_utc").set_index("time_utc").sort_index()
    d = d[d.index.minute == 0]
    out = pd.DataFrame(index=d.index)
    for col, (name, conv) in COLUMNS.items():
        if col in d and name not in out:
            txt = d[col].astype(str)
            v = pd.to_numeric(txt.where(~txt.str.contains("/")), errors="coerce")
            if v.notna().any():
                out[name] = conv(v)
    for name, (lo, hi) in RANGES.items():
        if name in out:
            bad = out[name].notna() & ~out[name].between(lo, hi)
            out[name + "_qc"] = "ok"
            out.loc[out[name].isna(), name + "_qc"] = "missing"
            out.loc[bad, name + "_qc"] = "bad"
    if "hs_m" in out:  # isolated spikes (sensor echo off snowfall/vegetation): suspect, never used for scoring
        valid = out["hs_m"].where(out["hs_m_qc"] == "ok")
        med = pd.Series(valid.to_numpy(), index=out.index).rolling("24h", center=True, min_periods=6).median()
        spike = (valid - med.to_numpy()).abs() > HS_SPIKE_M
        out.loc[spike.to_numpy(), "hs_m_qc"] = "suspect"
    if "swe_mm" in out and "hs_m" in out:  # a pillow reading ~0 under 1.4 m of snow (2023-24) is not data
        hs = out["hs_m"].where(out["hs_m_qc"] == "ok")
        rho = out["swe_mm"] / hs
        off = (hs > 0.3) & ~rho.between(*SWE_DENSITY_KGM3) & (out["swe_mm_qc"] == "ok")
        out.loc[off, "swe_mm_qc"] = "suspect"
    if "rh_frac" in out:
        stuck_rh = flat_hours(out["rh_frac"].where(out["rh_frac_qc"] == "ok"), STUCK_RH_MIN_H)
        out.loc[stuck_rh, "rh_frac_qc"] = "suspect"
    if "pc_cum_mm" in out:
        inc = out["pc_cum_mm"].where(out["pc_cum_mm_qc"] == "ok").diff()
        gap = out.index.to_series().diff() != pd.Timedelta(hours=1)
        out["psum_1h_mm"] = inc.where(~gap)
        out["psum_1h_mm_qc"] = "ok"
        out.loc[out["psum_1h_mm"].isna(), "psum_1h_mm_qc"] = "missing"
        out.loc[(inc < -0.5) | (inc > 25), "psum_1h_mm_qc"] = "bad"
        stuck = stuck_gauge_hours(out)
        out.loc[stuck & (out["psum_1h_mm_qc"] == "ok"), "psum_1h_mm_qc"] = "suspect"
    elif "H2O_Eq_1hr_mm" in d:
        inc = pd.to_numeric(d["H2O_Eq_1hr_mm"], errors="coerce").reindex(out.index)
        out["psum_1h_mm"] = inc
        out["psum_1h_mm_qc"] = "ok"
        out.loc[inc.isna(), "psum_1h_mm_qc"] = "missing"
        out.loc[(inc < -0.5) | (inc > 25), "psum_1h_mm_qc"] = "bad"
    return out.reset_index()


def flat_hours(v: pd.Series, min_h: int) -> pd.Series:
    """Hours inside a run of at least ``min_h`` consecutive hours with exactly the same (non-missing) value: a sensor
    that has stopped responding (ADR-272). A missing value or a gap in the hourly time index ends a run."""
    gap = v.index.to_series().diff() != pd.Timedelta(hours=1) if isinstance(v.index, pd.DatetimeIndex) else False
    same = v.notna() & (v == v.shift()) & ~gap
    start = ~same
    run = start.cumsum()
    size = v.groupby(run).transform("size")
    return (v.notna() & (size >= min_h)).astype(bool)


def stuck_gauge_hours(out: pd.DataFrame) -> pd.Series:
    """Hours of a weighing gauge that is not reporting catch (ADR-113, ADR-240): a run of at least
    ``STUCK_GAUGE_MIN_H`` consecutive zero increments over which the station's own snow depth (QC ok) gains at least
    ``STUCK_GAUGE_HS_RISE_M``. Snow fell and the gauge saw none: Bow Summit from 2026-10-22, when the reading stayed
    at exactly 200.0 mm for weeks after the autumn service while the depth sensor went from 1 to 19 cm.

    The gain is the larger of two measures. ADR-113: the median of the run's last 24 h minus the median of its first
    24 h. ADR-240: the median of the run's last 24 h minus the lowest trailing 24 h median inside the run, because a
    gauge that stops right after a storm starts its run on a fresh, settling pack (Bow Summit, 12-19 Dec 2026: the
    gauge sat at 266.1 mm from 11 Dec while its depth sensor settled 75 -> 55 cm and then rose to 69 cm in the 18 Dec
    storm; start-to-end saw a loss and the storm got no snow). Both measures end on the run's last day, so a noisy
    sensor's swings inside a dry run (Sunshine's 20-30 cm day to day) do not mark a quiet gauge. Where the station has a
    QC-ok snow pillow over the run, a pillow gain under ``STUCK_GAUGE_SWE_RISE_MM`` vetoes the flag (Sunshine,
    11-14 Jan 2025: depth +8 cm from a low, pillow flat). Needs ``psum_1h_mm`` and ``hs_m`` on an hourly time index;
    otherwise nothing is marked."""
    flag = pd.Series(False, index=out.index)
    if "psum_1h_mm" not in out or "hs_m" not in out:
        return flag
    zero = (out["psum_1h_mm"] == 0) & (out["psum_1h_mm_qc"] == "ok")
    hs = out["hs_m"].where(out["hs_m_qc"] == "ok")
    trail = hs.rolling("24h", min_periods=6).median()
    swe = out["swe_mm"].where(out["swe_mm_qc"] == "ok") if "swe_mm" in out and "swe_mm_qc" in out else None
    run = (zero != zero.shift()).cumsum()
    day = pd.Timedelta(hours=24)
    for _, rows in zero[zero].groupby(run[zero]):
        if len(rows) < STUCK_GAUGE_MIN_H:
            continue
        a, b = rows.index[0], rows.index[-1]
        end = hs[b - day:b].median()
        gain = end - hs[a:a + day].median()
        low = trail[a + day:b].min()
        if pd.notna(low):
            gain = max(gain, end - low) if pd.notna(gain) else end - low
        if not gain >= STUCK_GAUGE_HS_RISE_M:
            continue
        if swe is not None:
            w = swe[a:b]
            w_gain = w[b - day:b].median() - w[a:a + day].min() if w.notna().sum() >= 24 else float("nan")
            if pd.notna(w_gain) and w_gain < STUCK_GAUGE_SWE_RISE_MM:
                continue
        flag.loc[rows.index] = True
    return flag


def runaway_gauge_hours(d: pd.DataFrame) -> pd.Series:
    """Hours of a weighing gauge that keeps adding catch while the snow does not deepen (ADR-182): every hour of a
    ``RUNAWAY_WINDOW_H``-hour window in which the gauge's QC-ok increments add more than ``RUNAWAY_GAUGE_MM`` while
    the station's own snow depth (24 h median, QC ok) rises less than ``RUNAWAY_HS_RISE_M`` from the window's start
    to its end and the mean air temperature is below ``RUNAWAY_MAX_TA_C``; only hours that add catch are marked. Big Bend, 16-31 October 2024: about
    630 mm while its depth sensor went from 1 to 35 cm, until a reset; Sunshine, late March to early April 2024.
    Needs ``psum_1h_mm``, ``hs_m`` and ``ta_k`` on an hourly ``time_utc`` column; otherwise nothing is marked."""
    flag = pd.Series(False, index=d.index)
    if not {"psum_1h_mm", "hs_m", "ta_k", "time_utc"} <= set(d.columns):
        return flag
    t = pd.DatetimeIndex(d["time_utc"])
    win = f"{RUNAWAY_WINDOW_H}h"
    p = pd.Series(d["psum_1h_mm"].where(d["psum_1h_mm_qc"] == "ok").clip(lower=0).fillna(0).to_numpy(), index=t)
    hs = pd.Series(d["hs_m"].where(d["hs_m_qc"] == "ok").to_numpy(), index=t)
    ta = pd.Series(d["ta_k"].where(d["ta_k_qc"].isin(["ok", "suspect"])).to_numpy() - 273.15, index=t)
    med = hs.rolling("24h", min_periods=6).median()
    rise = med - med.reindex(t - pd.Timedelta(hours=RUNAWAY_WINDOW_H)).to_numpy()
    end = (p.rolling(win).sum() > RUNAWAY_GAUGE_MM) & (rise < RUNAWAY_HS_RISE_M) & (ta.rolling(win).mean() < RUNAWAY_MAX_TA_C)
    if not end.any():
        return flag
    # an hour is in a flagged window when a flagged window end lies in [hour, hour + window)
    rev = pd.Series(end.to_numpy()[::-1].astype(float), index=pd.DatetimeIndex(t.max() - t[::-1] + t.min()))
    inside = rev.rolling(win).max().to_numpy()[::-1] > 0
    flag[:] = inside & (p.to_numpy() > 0)  # the catch inside the window, not its dry hours
    return flag


def load_station(key: str, fts_raw: Path = Path("data/raw/fts360"),
                 byk_interim: Path = Path("data/interim/byk_export"),
                 dashboard_interim: Path = Path("data/interim/fts_dashboard")) -> pd.DataFrame:
    """All QC'd hourly records of one station, by precedence: FTS360 API files, the logger-database exports
    (ADR-030), the Visitor Safety dashboard history (ADR-034). Each source is QC'd on its own; for an hour
    present in several sources the first one in that order is kept.
    """
    parts = [parse_station(sorted((Path(fts_raw) / key).glob("*.csv")))]
    for f in (Path(byk_interim) / f"{key}.csv", Path(dashboard_interim) / f"{key}.csv"):
        if f.exists():
            parts.append(parse_frame(pd.read_csv(f, dtype=str)))
    parts = [x for x in parts if not x.empty]
    if not parts:
        return pd.DataFrame()
    d = pd.concat(parts, ignore_index=True).drop_duplicates("time_utc", keep="first")
    d = d.sort_values("time_utc").reset_index(drop=True)
    if "psum_1h_mm_qc" in d:  # ADR-182: over the merged record, so a gauge and depth from different sources count
        d.loc[runaway_gauge_hours(d) & d["psum_1h_mm_qc"].isin(["ok", "suspect"]), "psum_1h_mm_qc"] = "bad"
    return d
