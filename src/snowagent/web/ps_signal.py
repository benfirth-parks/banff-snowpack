"""Persistent-slab signal for the regional map, treeline and alpine only: EXPERIMENTAL (ADR-206).

The model's first profile instability number (ADR-192/203, since taken out) did not follow Avalanche Canada's persistent / deep
persistent slab days above treeline (2014-15..2021-22 bulletins, band x aspect: AUC 0.52). This signal adds three
things from a spot's modelled season, each as a z-score against the training-winter region runs, and reports the sum
as a percentile (0-100) of those runs:

1. ``pwl_cm``: buried facets, depth hoar and surface hoar (each layer >= 1 cm) 15-150 cm under the surface;
2. ``slab_cm``: the snow above the shallowest of those layers;
3. ``dry_spell_d``: the longest dry spell (>= 10 days with no daily rise in snow depth above 1 cm, snow on the
   ground) that ended in the last 75 days and has had >= 40 cm of snow onto it since.

Against the bulletins, leave-one-winter-out with the choice of terms made without the test winter: AUC 0.64
(alpine 0.65, treeline 0.63). Against 83 Parks field pits at 2200 m and up with stability tests it did NOT hold up
(0.52, small sample), so it may follow the bulletins' habits more than the snow. Owner (2026-12-06): on the map,
labelled experimental. Constants come from the combined_v2 region runs (384 columns, treeline and alpine,
Dec-Apr weekly profiles, 2014-15..2021-22); no locked or blind winter was used. Decision support only.
"""

from __future__ import annotations

import bisect
from typing import Any

import numpy as np
import pandas as pd

PWL = ("FC", "DH", "SH")
DEPTH_CM = (15.0, 150.0)
DRY_DAYS, DRY_LOOKBACK_D, DRY_LOAD_CM, SNOW_DAY_CM = 10, 75, 40.0, 1.0
BANDS_M = (2200.0, 2800.0)  # treeline and alpine bands of the region runs
LABEL = "Persistent-slab signal (experimental, not checked against pits)"
# from scripts/region_terrain/inst_signal_constants.py (39,936 profiles, combined_v2 runs fc7c05d)
MEAN = {"pwl_cm": 20.848, "slab_cm": 51.788, "dry_spell_d": 6.965}
SD = {"pwl_cm": 23.17, "slab_cm": 47.597, "dry_spell_d": 6.47}
PERCENTILES = [-3.064, -3.064, -3.064, -3.064, -1.783, -1.38, -1.21, -1.055, -0.603, -0.133, 0.144, 0.344, 0.576,
               0.894, 1.35, 1.78, 2.064, 2.294, 2.549, 2.983, 5.094]  # the summed z at 0, 5, ..., 100 %


def features(layers: list, hs_cm_daily: dict[str, float], day: str, pre=None) -> dict[str, float]:
    """The three terms for one bottom-to-top profile ([cm, grain, ...] per layer) on ``day`` (YYYY-MM-DD)."""
    th = np.array([float(x[0]) for x in layers], float)
    above = th[::-1].cumsum()[::-1] - th if len(th) else th
    pw = [k for k, x in enumerate(layers) if x[1] in PWL and float(x[0]) >= 1.0
          and DEPTH_CM[0] <= above[k] <= DEPTH_CM[1]]
    top = min(pw, key=lambda k: above[k]) if pw else None
    return {"pwl_cm": float(th[pw].sum()) if pw else 0.0, "slab_cm": float(above[top]) if top is not None else 0.0,
            "dry_spell_d": float(dry_spell(hs_cm_daily, day, pre))}


def _spells(hs_cm_daily: dict[str, float]) -> tuple[pd.Series, list[tuple[pd.Timestamp, int]]]:
    """Daily snowfall total so far (cm of rise) and every dry spell of >= DRY_DAYS as (last day, length)."""
    hs = pd.Series(hs_cm_daily, dtype=float)
    hs.index = pd.to_datetime(hs.index)
    hs = hs.sort_index().asfreq("D").interpolate()
    inc = hs.diff().clip(lower=0).fillna(0.0)
    snow = (inc > SNOW_DAY_CM).to_numpy()
    dep = hs.to_numpy()
    out, i, n = [], 0, len(hs)
    while i < n:
        if not snow[i] and dep[i] > 10:
            j = i
            while j < n and not snow[j]:
                j += 1
            if j - i >= DRY_DAYS:
                out.append((hs.index[j - 1], j - i))
            i = j
        else:
            i += 1
    return inc.cumsum(), out


def dry_spell(hs_cm_daily: dict[str, float], day: str, pre=None) -> int:
    """Longest dry spell (>= DRY_DAYS) ending within DRY_LOOKBACK_D days before ``day`` with >= DRY_LOAD_CM since
    (only the depth record up to ``day`` counts). ``pre``: ``_spells`` of the same record, to reuse."""
    if not hs_cm_daily:
        return 0
    t = pd.Timestamp(day)
    if pre is None:
        pre = _spells({k: v for k, v in hs_cm_daily.items() if pd.Timestamp(k) <= t})
    cum, spells = pre
    if t not in cum.index:
        return 0
    now = cum[t]
    best = 0
    for end, n in spells:
        if t - pd.Timedelta(days=DRY_LOOKBACK_D) <= end < t and now - cum[end] >= DRY_LOAD_CM:
            best = max(best, n)
    return best


def score(f: dict[str, float]) -> float:
    return float(sum((f[k] - MEAN[k]) / SD[k] for k in MEAN))


def signals(profiles: dict[str, list], hs_cm_daily: dict[str, float]) -> dict[str, int | None]:
    """``signal`` for every dated profile of one winter, reading the depth record once (a spell counts only once
    it has ended and been buried before the profile's day, so the whole record can be scanned)."""
    pre = _spells(hs_cm_daily) if hs_cm_daily else None
    return {d: signal(lay, hs_cm_daily, d[:10], pre) for d, lay in profiles.items()}


def signal(layers: list, hs_cm_daily: dict[str, float], day: str, pre=None) -> int | None:
    """0-100: where this profile's summed score falls among the training-winter treeline/alpine profiles."""
    if not PERCENTILES or not layers:
        return None
    s = score(features(layers, hs_cm_daily, day, pre))
    k = bisect.bisect_right(PERCENTILES, s)
    if k <= 0:
        return 0
    if k >= len(PERCENTILES):
        return 100
    lo, hi = PERCENTILES[k - 1], PERCENTILES[k]
    step = 100.0 / (len(PERCENTILES) - 1)
    return int(round((k - 1) * step + step * ((s - lo) / (hi - lo) if hi > lo else 0.0)))


def applies(elev_m: Any) -> bool:
    """Only treeline and alpine spots (the bands it was tested on)."""
    try:
        return float(elev_m) >= BANDS_M[0]
    except (TypeError, ValueError):
        return False
