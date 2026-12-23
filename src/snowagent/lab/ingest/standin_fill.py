"""Fill gaps in an old daily snow depth record from neighbouring stations (lab only; see docs/decisions.md).

Each neighbour is scaled to the target station with the ratio of their depths over the days both reported, the scaled
neighbours are averaged (weight 1 / error squared, the error on winters left out of the ratio), and the result is tied
to the target's own last reading. Within a winter a filled day uses only readings up to that day, so a past case sees
nothing from after its forecast was made; the fixed ratios and weights are fitted on the whole record. Only station
records are used, never a pit. Filled days are named as filled by the caller.
"""

from __future__ import annotations

import numpy as np
import pandas as pd

LEVEL_PRIOR_M = 5.0  # depth-days (m) that hold a neighbour's level in a winter at its record-long ratio at first
MIN_OVERLAP_DAYS = 15    # a winter counts as shared when both stations reported on at least this many days
MIN_OVERLAP_WINTERS = 3  # shared winters before a neighbour is used
MIN_DEPTH_M = 0.10  # shallower snow is left out of the ratios
TIE_MIN_DEPTH_M = 0.30  # ... and out of the tie to the target's own readings (October or May says little of January)
TIE_FADE_DAYS = 45  # the tie fades with this e-folding time away from the nearest reading
MAX_TIE = 2.0       # largest correction (factor) the target's own readings may put on the neighbours


def winter_of(index: pd.DatetimeIndex) -> np.ndarray:
    """Winter's end year (Sep to Aug)."""
    return np.asarray(index.year + (index.month >= 9))


def daily(hs: pd.Series) -> pd.Series:
    """One value per calendar day (UTC day of the reading), NaN on days without one."""
    s = hs[hs.notna()].copy()
    s.index = pd.DatetimeIndex(s.index).normalize()
    s = s[~s.index.duplicated()].sort_index()
    if s.empty:
        return s
    return s.reindex(pd.date_range(s.index[0], s.index[-1], freq="D"))


def neighbour_estimate(target: pd.Series, donors: dict[str, pd.Series]) -> pd.DataFrame:
    """Daily ``depth_m`` at the target from its neighbours, before the tie to its own readings, and ``n`` neighbours."""
    t = daily(target)
    scaled, weight = {}, {}
    for name, hs in donors.items():
        d = daily(hs)
        both = pd.concat([t, d], axis=1, keys=["t", "d"]).dropna()
        both = both[(both["t"] >= MIN_DEPTH_M) & (both["d"] >= MIN_DEPTH_M)]
        parts = [p for _, p in both.groupby(winter_of(both.index)) if len(p) >= MIN_OVERLAP_DAYS]
        if len(parts) < MIN_OVERLAP_WINTERS:
            continue
        both = pd.concat(parts)
        rest = [both.drop(p.index) for p in parts]  # each shared winter judged with the ratio of the others
        miss = pd.concat([(p["t"] - p["d"] * r["t"].sum() / r["d"].sum()).abs() for p, r in zip(parts, rest, strict=False)])
        scaled[name] = d * (both["t"].sum() / both["d"].sum())
        weight[name] = 1.0 / max(miss.mean(), 0.01) ** 2
    if not scaled:
        return pd.DataFrame({"depth_m": pd.Series(dtype=float), "n": pd.Series(dtype=int)})
    x, w = pd.DataFrame(scaled), pd.Series(weight)

    def mean(v: pd.DataFrame) -> pd.Series:
        ww = v.notna() * w
        return (v * w).sum(axis=1) / ww.sum(axis=1).where(lambda s: s > 0)

    # Within each winter the neighbours are brought to a common level as it goes on, so one that drops out leaves
    # little step in the average.
    first, win = mean(x), winter_of(x.index)
    for c in x:
        both = first.where(x[c].notna()).fillna(0.0).groupby(win).cumsum()
        own = x[c].fillna(0.0).groupby(win).cumsum()
        x[c] *= (both + LEVEL_PRIOR_M) / (own + LEVEL_PRIOR_M)
    return pd.DataFrame({"depth_m": mean(x), "n": x.notna().sum(axis=1)})


def fill_from_neighbours(target: pd.Series, donors: dict[str, pd.Series]) -> pd.Series:
    """Depth (m) on the days the target has no reading and a neighbour does. Within a winter the target's last reading
    before the day sets a correction (its ratio to the estimate), which fades with the days since."""
    est = neighbour_estimate(target, donors)["depth_m"].dropna()
    if est.empty:
        return est
    t = daily(target).reindex(est.index)
    ok = (t >= TIE_MIN_DEPTH_M) & (est >= TIE_MIN_DEPTH_M)
    log = np.log((t / est).where(ok)).clip(-np.log(MAX_TIE), np.log(MAX_TIE))
    win = winter_of(est.index)
    last = log.groupby(win).ffill().fillna(0.0)
    day = pd.Series((est.index - est.index[0]).days.astype(float), index=est.index)
    age = (day - day.where(log.notna()).groupby(win).ffill()).fillna(0.0)
    out = est * np.exp(last * np.exp(-age / TIE_FADE_DAYS))
    return out[t.isna()]
