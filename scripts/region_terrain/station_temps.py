"""Hourly air temperature (and humidity where logged) at the Parks stations, from the user's 2018 export
(Dec 2014 - Nov 2018, MST -> UTC +7 h) and the FTS360 archive (from May 2021), with simple QC; and the spot series:
the two nearest stations within 30 km, each moved to the spot's height by -6.5 K/km, weighted by inverse distance
(exploratory, 2026-12-05)."""
from __future__ import annotations

import glob
import math
import zipfile
from functools import lru_cache
from pathlib import Path

import numpy as np
import pandas as pd

STATIONS = {  # key: (lat, lon, elevation m, name in the 2018 export); positions from Avalanche Canada's list
    "bow_summit": (51.709, -116.479, 2040, "Avi - BYK Bow Summit"),
    "vulture": (51.624, -116.472, 2930, "Avi - BYK Vulture Peak"),
    "bosworth_upper": (51.470, -116.350, 2745, "Avi - BYK Bosworth Upper"),
    "bosworth_lower": (51.457, -116.358, 2210, "Avi - BYK Bosworth Lower"),
    "whymper": (51.213, -116.114, 2600, "Avi - BYK Whymper"),
    "stanley_lower": (51.185, -116.089, 1930, "Avi - BYK Stanley Lower"),
    "sunshine_village_ab_env": (51.078, -115.782, 2200, "Avi - BYK Sunshine Village"),
    "lookout": (51.074, -115.754, 2640, "Avi - BYK Lookout"),
    "simpson_upper": (50.990, -115.991, 2320, "Avi - BYK Simpson Upper"),
    "simpson_lower": (50.985, -115.984, 2115, "Avi - BYK Simpson Lower"),
}
LAPSE = -0.0065


def _qc(s: pd.Series) -> pd.Series:
    s = s[(s > -45) & (s < 35)]
    s = s[~s.index.duplicated()].sort_index()
    med = s.rolling("6h", center=True, min_periods=3).median()
    return s[(s - med).abs() < 8]


@lru_cache(maxsize=1)
def _old() -> pd.DataFrame:
    z = zipfile.ZipFile("archive/byk_export/2018-11-06_-_All_Stations_for_Liam_Kenny.zip")
    d = pd.read_csv(z.open(z.namelist()[0]), usecols=["StationName", "DateTime", "Temp"], low_memory=False)
    d["Temp"] = pd.to_numeric(d["Temp"], errors="coerce")
    d = d[d.Temp < 6999]
    d["t"] = (pd.to_datetime(d.DateTime) + pd.Timedelta(hours=7)).dt.tz_localize("UTC")
    return d


@lru_cache(maxsize=None)
def station_ta(key: str) -> pd.Series:
    parts = []
    o = _old()
    o = o[o.StationName == STATIONS[key][3]]
    if len(o):
        s = pd.Series(o.Temp.to_numpy(), index=pd.DatetimeIndex(o.t))
        parts.append(s[s.index.minute == 0])
    for f in sorted(glob.glob(f"archive/fts360/{key}/*.csv.gz")):
        try:
            d = pd.read_csv(f, usecols=["Date", "Temp"], dtype=str)
        except (ValueError, pd.errors.EmptyDataError):
            continue
        v = pd.to_numeric(d.Temp, errors="coerce")
        parts.append(pd.Series(v.to_numpy(), index=pd.DatetimeIndex(pd.to_datetime(d.Date, utc=True))))
    if not parts:
        return pd.Series(dtype=float)
    s = pd.concat(parts).dropna()
    return _qc(s)


def spot_ta(lat: float, lon: float, elev: float, idx: pd.DatetimeIndex, max_km: float = 30.0) -> pd.Series:
    """Spot air temperature (deg C) from the two nearest stations with a reading that hour; NaN where none."""
    dist = {k: math.hypot((v[0] - lat) * 111.2, (v[1] - lon) * 111.2 * math.cos(math.radians(lat)))
            for k, v in STATIONS.items()}
    near = [k for k in sorted(dist, key=dist.get) if dist[k] <= max_km]
    num = pd.Series(0.0, index=idx)
    den = pd.Series(0.0, index=idx)
    used = pd.Series(0, index=idx)
    for k in near:
        s = station_ta(k).reindex(idx)
        ok = s.notna() & (used < 2)
        w = 1.0 / max(dist[k], 1.0)
        num[ok] += w * (s[ok] + LAPSE * (elev - STATIONS[k][2]))
        den[ok] += w
        used[ok] += 1
    return (num / den).where(den > 0)
