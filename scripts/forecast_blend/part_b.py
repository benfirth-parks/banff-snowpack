"""Part B: blends of different models at fixed lead (Open-Meteo Previous Runs). python part_b.py RAW_DIR DAYS_CSV OUT_DIR [--side HRDPS_DAYS_CSV]"""

import glob
import json
import sys
from pathlib import Path

import numpy as np
import pandas as pd
import score as S
from scipy.optimize import nnls

MODELS = {
    "gfs_global": "GFS",
    "ecmwf_ifs025": "ECMWF",
    "gem_global": "GDPS",
    "gem_regional": "RDPS",
    "gem_hrdps_continental": "HRDPS",
    "icon_global": "ICON",
    "meteofrance_arpege_world": "ARPEGE",
    "ukmo_global_deterministic_10km": "UKMO",
    "jma_gsm": "JMA",
}
SITE4 = ["HRDPS", "RDPS", "GDPS", "GFS"]


def load(raw: str) -> pd.DataFrame:
    """plot, date (UTC day), lead, one water column per model (mm in the 24 h; NaN unless all 24 hours present)."""
    out = []
    for f in sorted(glob.glob(raw + "/*.json")):
        plot = Path(f).stem.rsplit("_", 1)[0]
        h = pd.DataFrame(json.load(open(f))["hourly"])
        t = pd.to_datetime(h.pop("time"))
        day = (t - pd.Timedelta(hours=1)).dt.floor(
            "D"
        )  # hourly value = the hour before its stamp
        for lead in (1, 2, 3):
            cols = {
                f"precipitation_previous_day{lead}_{m}": n for m, n in MODELS.items()
            }
            x = h[[c for c in cols if c in h]].rename(columns=cols).astype(float)
            d = x.groupby(day).sum(min_count=24).where(x.groupby(day).count() == 24)
            d = d.reset_index(names="date")
            d["plot"] = plot
            d["lead"] = lead
            out.append(d)
    return pd.concat(out, ignore_index=True)


def fold_cols(d: pd.DataFrame, models: list[str], s) -> pd.DataFrame:
    """Blend columns whose recipe is fitted on winters other than s."""
    tr = d[d.season != s]
    X = d[models]
    fill = X.apply(lambda c: c.fillna(X.mean(axis=1)))
    # B3: three best single models on the training winters (lowest miss after the per-plot line fit)
    err = {}
    for m in models:
        e = []
        for _p, t in tr.groupby("plot"):
            t = t.dropna(subset=[m])
            if len(t) >= 30:
                a, c = np.polyfit(t[m], t.y, 1)
                e.append((a * t[m] + c - t.y).abs().mean())
        err[m] = np.mean(e) if e else np.inf
    rank = sorted(err, key=err.get)
    out = pd.DataFrame(index=d.index)
    out["top3"] = X[rank[:3]].mean(axis=1)
    out["best1"] = fill[rank[0]]
    # B4: non-negative weights per plot
    w4 = pd.Series(np.nan, index=d.index)
    for p in d["plot"].unique():
        i = d["plot"] == p
        A = fill[i & (d.season != s)]
        A = A[A.notna().all(axis=1) & d.y[A.index].notna()]
        if len(A) < 30:
            continue
        w, _ = nnls(
            A.values, d.y[A.index].clip(lower=0).values
        )  # the per-plot line fit that follows adds the offset
        w4[i] = fill[i].values @ w
    out["nnls"] = w4
    return out, rank


def run(d: pd.DataFrame, lead: int, control: str):
    models = [m for m in MODELS.values() if m in d and d[m].notna().mean() > 0.5]
    X = d[models]
    enough = X.notna().sum(axis=1) >= max(3, len(models) // 2 + 1)
    d = d.copy()
    d["mean_all"] = X.mean(axis=1).where(enough)
    d["median_all"] = X.median(axis=1).where(enough)
    d["p75_all"] = X.quantile(0.75, axis=1).where(enough)
    s4 = [m for m in SITE4 if m in models]
    d["site4"] = d[s4].mean(axis=1).where(d[s4].notna().sum(axis=1) >= 2)
    preds, ranks = {}, {}
    for c in models + ["mean_all", "median_all", "p75_all", "site4"]:
        preds[c] = S.lowo_predict(d, c)
    for c in ("top3", "best1", "nnls"):
        preds[c] = pd.Series(np.nan, index=d.index)
    for s in sorted(d.season.unique()):
        fc, ranks[int(s)] = fold_cols(d, models, s)
        for c in fc:
            dd = d.assign(**{c: fc[c]})
            preds[c][d.season == s] = S.lowo_predict(dd, c)[d.season == s]
    blends = [
        control,
        "best1",
        "mean_all",
        "median_all",
        "top3",
        "nnls",
        "site4",
        "p75_all",
    ]
    keep = pd.concat({c: preds[c] for c in blends}, axis=1).notna().all(axis=1)
    rows = []
    for c in blends + [m for m in models if m != control]:
        k = keep & preds[c].notna()
        r = S.stats(d[k], preds[c][k])
        r["per_winter"] = {
            int(s): float((preds[c][x.index] - x.y).abs().mean())
            for s, x in d[k].groupby("season")
        }
        r["per_plot"] = {
            p: float((preds[c][x.index] - x.y).abs().mean())
            for p, x in d[k].groupby("plot")
        }
        r["cand"] = c
        rows.append(r)
    t = pd.DataFrame(rows).set_index("cand")
    b = t.loc[control]
    t["mae_vs_ctl_pct"] = 100 * (t.mae / b.mae - 1)
    t["winters_better"] = [
        sum(t.per_winter[c].get(s, np.inf) < v for s, v in b.per_winter.items())
        for c in t.index
    ]
    return t, ranks, models


if __name__ == "__main__":
    raw, days_csv, out = sys.argv[1:4]
    fc = load(raw)
    days = pd.read_csv(days_csv)
    days = days[days.day == 1][["plot", "season", "issue", "rise"]].rename(
        columns={"rise": "y"}
    )
    days["date"] = pd.to_datetime(days.issue.str[:10])
    res = {}
    for lead in (1, 2, 3):
        d = days.merge(fc[fc.lead == lead], on=["plot", "date"]).reset_index(drop=True)
        d = d[d.season.isin(d.dropna(subset=["GFS"]).season.unique())].reset_index(
            drop=True
        )
        control = "HRDPS" if lead == 1 else "GFS"
        t, ranks, models = run(d, lead, control)
        print(
            f"\nlead {lead} day(s), control {control}, models {models}, rows/winter {d.dropna(subset=['GFS']).groupby('season').size().to_dict()}"
        )
        print("ranking by fold:", ranks)
        print(t.drop(columns=["per_winter", "per_plot"]).round(3).to_string())
        print(pd.DataFrame(t.per_winter.to_dict()).T.round(3).to_string())
        res[lead] = {
            "control": control,
            "ranks": ranks,
            "table": json.loads(t.to_json(orient="index")),
        }
    json.dump(res, open(out + "/part_b.json", "w"), indent=1)
