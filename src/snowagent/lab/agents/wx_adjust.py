"""Experiment (ADR-330, lab only, off by default): reanalysis hours mapped onto the plot stations' own record.

The plots' measured weather (station winters) and the ERA5 hours that fill the older winters and the gaps differ in
their spread, not only their mean: ERA5's 10 m wind at a 30 km cell is gentler than a ridge anemometer, and its
humidity runs differently from the plot's sensor. ``SNOWAGENT_WX_ADJUST`` names a JSON table fitted by
``scripts/fit_wx_qmap.py`` on the open station winters only (never the locked winters or 2026-27):

    {"frac": 1.0, "vars": ["vw", "rh"], "table": {plot_id: {var: {month: {"src": [...], "dst": [...]}}}}}

Each ERA5-sourced hour of a listed variable is moved along the month's quantile map (``np.interp``; beyond the ends
by the end ratio for wind, clipped for humidity), by ``frac`` of the way. Station hours and forecast hours are not
touched. Unset (the default) nothing changes. The case's reference calendar keeps the real day of year, so the
month is the real month; the year stays unknown to the agent.
"""

from __future__ import annotations

import json
import os
from functools import lru_cache

import numpy as np
import pandas as pd

ENV = "SNOWAGENT_WX_ADJUST"
SRC_COL = {"vw": "vw_src", "rh": "rh_src"}


@lru_cache(maxsize=4)
def _load(path: str) -> dict:
    with open(path) as fh:
        return json.load(fh)


def table() -> dict | None:
    path = os.environ.get(ENV)
    return _load(path) if path else None


def _map(v: np.ndarray, src: list[float], dst: list[float], var: str) -> np.ndarray:
    s, d = np.asarray(src, float), np.asarray(dst, float)
    out = np.interp(v, s, d)
    if var == "vw":  # beyond the fitted range: keep the end ratio, never below zero
        hi = v > s[-1]
        out[hi] = v[hi] * (d[-1] / s[-1] if s[-1] > 0 else 1.0)
        out = np.maximum(out, 0.0)
    else:
        out = np.clip(out, 0.05, 1.0)
    return out


def adjust(f: pd.DataFrame, h: pd.DataFrame, plot_id: str) -> pd.DataFrame:
    """``f``: the engine forcing (columns vw, rh, ...), ``h``: the case's hours on the same index with ``*_src``."""
    t = table()
    if not t:
        return f
    plot = (t.get("table") or {}).get(plot_id)
    if not plot:
        return f
    frac = float(t.get("frac", 1.0))
    f = f.copy()
    month = f.index.month.to_numpy()
    for var in t.get("vars", []):
        maps = plot.get(var)
        col = SRC_COL.get(var)
        if not maps or col is None or col not in h:
            continue
        era5 = h[col].astype(str).str.startswith("era5").to_numpy()
        v = f[var].to_numpy(dtype=float).copy()
        new = v.copy()
        for m, q in maps.items():
            sel = era5 & (month == int(m))
            if sel.any():
                new[sel] = _map(v[sel], q["src"], q["dst"], var)
        f[var] = v + frac * (new - v)
    return f
