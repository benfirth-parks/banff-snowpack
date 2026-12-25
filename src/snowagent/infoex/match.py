"""Place InfoEx records at study plots: by the vault's location table first, then by coordinates and height."""

from __future__ import annotations

import math

import pandas as pd

from snowagent.infoex.download import location_names
from snowagent.infoex.settings import PLOTS, Settings
from snowagent.infoex.terms import season_of


def km(lat1: float, lon1: float, lat2: float, lon2: float) -> float:
    p1, p2 = math.radians(lat1), math.radians(lat2)
    dp, dl = p2 - p1, math.radians(lon2 - lon1)
    a = math.sin(dp / 2) ** 2 + math.cos(p1) * math.cos(p2) * math.sin(dl / 2) ** 2
    return 6371.0 * 2 * math.asin(math.sqrt(a))


def plots_for(row: dict, st: Settings, region_wide: bool = False) -> list[str]:
    """Plots one record belongs to (possibly none)."""
    loc = row.get("location")
    if loc is not None and not pd.isna(loc):
        hits: set[str] = set()
        known = False
        for name in location_names(loc):  # a record may name several places: it belongs to every plot they stand for
            v = st.locations.get(name)
            if v is not None:
                known = True
                hits |= set(st.plots) if v == "all" else {v} if isinstance(v, str) else set(v)
        if known:
            return [p for p in st.plots if p in hits]
    lat, lon = row.get("lat"), row.get("lon")
    if lat is not None and lon is not None and not (pd.isna(lat) or pd.isna(lon)):
        best = None
        for p in st.plots:
            plat, plon, pel = PLOTS[p]
            d = km(lat, lon, plat, plon)
            el = row.get("elev_m")
            if d > st.matching.radius_km:
                continue
            if el is not None and not pd.isna(el) and abs(el - pel) > st.matching.elev_tol_m:
                continue
            if best is None or d < best[0]:
                best = (d, p)
        if best:
            return [best[1]]
    return list(st.region_wide_plots) if region_wide else []


def place(df: pd.DataFrame, st: Settings, region_wide: bool = False) -> pd.DataFrame:
    """One row per record and plot (a record may sit at several plots), with ``plot`` and ``season`` added, cut
    to the settings' winters. Records with no plot are dropped (counted by the caller)."""
    if df.empty:
        return df.assign(plot=[], season=[])
    recs = []
    for r in df.to_dict("records"):
        d = r.get("date_local") or r.get("burial_date")
        if d is None or pd.isna(d):
            continue
        season = season_of(d)
        if not st.seasons_ok(season):
            continue
        for p in plots_for(r, st, region_wide):
            recs.append({**r, "plot": p, "season": season})
    return pd.DataFrame(recs)
