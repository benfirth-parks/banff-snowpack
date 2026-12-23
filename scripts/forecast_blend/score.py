"""Leave-one-winter-out scoring of forecast-water candidates against the day's sensor depth change (test-card.md).
Shared by part A and part B: score(df, cands, control) with df columns plot, season, y and one water column each.
"""

import numpy as np
import pandas as pd

STORM, BIG, DRY = 5.0, 15.0, 1.0


def lowo_predict(df: pd.DataFrame, col: str) -> pd.Series:
    """rise = a*W + c per plot, fitted on the other winters."""
    pred = pd.Series(np.nan, index=df.index)
    for s in sorted(df.season.unique()):
        for p in df["plot"].unique():
            tr = df[(df.season != s) & (df["plot"] == p)].dropna(subset=[col, "y"])
            te = df[(df.season == s) & (df["plot"] == p)]
            if len(tr) < 30 or te.empty:
                continue
            a, c = np.polyfit(tr[col], tr.y, 1)
            pred[te.index] = a * te[col] + c
    return pred


def stats(d: pd.DataFrame, pred: pd.Series) -> dict:
    ok = pred.notna() & d.y.notna()
    y, f = d.y[ok], pred[ok]
    snow, called = y >= STORM, f >= STORM
    return {
        "n": int(ok.sum()),
        "mae": float((f - y).abs().mean()),
        "rmse": float(np.sqrt(((f - y) ** 2).mean())),
        "snow_days": int(snow.sum()),
        "snow_share": float(f[snow].clip(lower=0).sum() / y[snow].sum()),
        "called": int(called.sum()),
        "called_fc_cm": float(f[called].sum()),
        "called_sensor_cm": float(y[called].clip(lower=0).sum()),
        "false": int((called & (y < DRY)).sum()),
        "hit5": int((called & snow).sum()),
        "miss5": int((~called & snow).sum()),
        "hit15": int(((f >= BIG) & (y >= BIG)).sum()),
        "big_days": int((y >= BIG).sum()),
        "call15": int((f >= BIG).sum()),
    }


def score(
    df: pd.DataFrame, cands: list[str], control: str, common: bool = True
) -> pd.DataFrame:
    preds = {c: lowo_predict(df, c) for c in cands}
    d = df
    if common:  # same days for every candidate
        keep = pd.concat(preds, axis=1).notna().all(axis=1)
        d = df[keep]
    rows = []
    for c in cands:
        r = stats(d, preds[c][d.index])
        pw = {
            s: float((preds[c][x.index] - x.y).abs().mean())
            for s, x in d.groupby("season")
        }
        r.update(cand=c, per_winter=pw)
        rows.append(r)
    out = pd.DataFrame(rows).set_index("cand")
    base = out.loc[control]
    out["mae_vs_ctl_pct"] = 100 * (out.mae / base.mae - 1)
    out["winters_better"] = [
        sum(out.per_winter[c][s] < base.per_winter[s] for s in base.per_winter)
        for c in out.index
    ]
    out["n_winters"] = len(base.per_winter)
    return out
