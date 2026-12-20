"""Deep slab flags at the regional steep high columns against the Banff-Yoho-Kootenay bulletins (ADR-254).
usage: python scripts/deep_slab/region_eval.py REGION_DAILY_DIR BULLETIN_CSV OUT_JSON [PLOTS_DAYS_CSV]

One regional value a day from all columns (mean sum, share of columns at 4+ and 6+, share of columns with each flag).
Fitted numbers are made with one winter held out. PLOTS_DAYS_CSV (evaluate.py's banff_days.csv) adds the plots' sum
on the same days for comparison."""
import csv
import json
import sys
from collections import defaultdict
from pathlib import Path

import numpy as np
from sklearn.linear_model import LogisticRegression
from sklearn.metrics import roc_auc_score

from snowagent.web import deep_slab as ds

daily, bull_csv, out = Path(sys.argv[1]), Path(sys.argv[2]), Path(sys.argv[3])
plots_csv = Path(sys.argv[4]) if len(sys.argv) > 4 else None
FLAGS = [k for k in ds.POINTS if k not in ds.OPEN]
rng = np.random.default_rng(0)

bull = {}
for r in csv.DictReader(open(bull_csv)):
    if r["area"] == "BYK":
        deep = r["type"] == "deeppersistentslab"
        bull[r["date"]] = (int(deep and bool(r["lik_hi"]) and int(r["lik_hi"]) >= 3), int(deep))


def season_of(d):
    y = int(d[:4]) - (int(d[5:7]) < 8)
    return f"{y}-{y + 1}"


by = defaultdict(list)
for f in sorted(daily.glob("*.json")):
    d = json.loads(f.read_text())
    for day, v in d["days"].items():
        if day in bull:
            by[day].append((d, v))
DATES = [d for d in sorted(by) if len(by[d]) >= 20]
S = np.array([season_of(d) for d in DATES])


def feats(sel=lambda c: True):
    rows = []
    for d in DATES:
        vs = [v for c, v in by[d] if sel(c)]
        sm = np.array([v["sum"] for v in vs], float)
        rows.append({"mean_sum": sm.mean(), "max_sum": sm.max(), "share4": (sm >= 4).mean(), "share6": (sm >= 6).mean(),
                     "share8": (sm >= 8).mean(), "snowpack": np.mean([v["groups"]["snowpack"] for v in vs]),
                     "weather": np.mean([v["groups"]["weather"] for v in vs]),
                     **{k: np.mean([bool(v["answers"][k]) for v in vs]) for k in FLAGS},
                     "hs": np.mean([v["hs"] for v in vs]),
                     "snow3d": np.mean([v["numbers"].get("snow_cm_3d") or 0.0 for v in vs]),
                     "snow7d": np.mean([v["numbers"].get("snow_cm_7d") or 0.0 for v in vs]),
                     "tmax": np.mean([v["numbers"].get("tmax_c") or 0.0 for v in vs]),
                     "doy": (np.datetime64(d) - np.datetime64(f"{season_of(d)[:4]}-10-01")).astype(int) / 100.0})
    return rows


def lowo(rows, cols, y):
    X = np.array([[r[c] for c in cols] for r in rows], float)
    p = np.full(len(rows), np.nan)
    for w in sorted(set(S)):
        tr, te = S != w, S == w
        mu, sd = X[tr].mean(0), X[tr].std(0) + 1e-9
        p[te] = LogisticRegression(C=1.0, max_iter=3000).fit((X[tr] - mu) / sd, y[tr]).predict_proba((X[te] - mu) / sd)[:, 1]
    return p


def auc(y, s):
    return round(float(roc_auc_score(y, s)), 3)


def boot(y, a, b, n=2000):
    ws = sorted(set(S))
    idx = {w: np.where(S == w)[0] for w in ws}
    g = []
    for _ in range(n):
        pick = np.concatenate([idx[w] for w in rng.choice(ws, len(ws))])
        if 0 < y[pick].sum() < len(pick):
            g.append(roc_auc_score(y[pick], a[pick]) - roc_auc_score(y[pick], b[pick]))
    return [round(float(np.percentile(g, q)), 3) for q in (5, 50, 95)]


def brier_skill(y, p):
    ref = np.array([y[S != w].mean() for w in S])
    return round(float(1 - np.mean((p - y) ** 2) / np.mean((ref - y) ** 2)), 3)


if __name__ == "__main__":
    rows = feats()
    BASE = ["hs", "snow3d", "snow7d", "tmax", "doy"]
    res = {"days": len(DATES), "winters": sorted(set(S)), "columns_per_day": int(np.median([len(by[d]) for d in DATES]))}
    plots = {}
    if plots_csv and plots_csv.is_file():
        plots = {r["date"]: float(r["sum"]) for r in csv.DictReader(open(plots_csv))}
    for li, label in enumerate(("deep_likely", "deep_listed")):
        y = np.array([bull[d][li] for d in DATES])
        ms = np.array([r["mean_sum"] for r in rows])
        p_base, p_flag, p_both = lowo(rows, BASE, y), lowo(rows, FLAGS, y), lowo(rows, BASE + FLAGS, y)
        p_ms = lowo(rows, ["mean_sum"], y)
        r = {"days_yes": int(y.sum()), "share_yes": round(float(y.mean()), 3),
             "auc": {k: auc(y, [q[k] for q in rows]) for k in ("mean_sum", "max_sum", "share4", "share6", "snowpack", "weather")}
             | {"plain_weather_fit": auc(y, p_base), "flag_shares_refit": auc(y, p_flag), "plain_weather_plus_flags": auc(y, p_both)},
             "gain_mean_sum_vs_plain_weather": boot(y, ms, p_base),
             "gain_flags_added_to_plain_weather": boot(y, p_both, p_base),
             "brier_skill": {"mean_sum": brier_skill(y, p_ms), "plain_weather": brier_skill(y, p_base),
                             "plain_weather_plus_flags": brier_skill(y, p_both)},
             "by_mean_sum": {f"{a}-{b}": {"days": int(m.sum()), "share_yes": round(float(y[m].mean()), 3) if m.any() else None}
                             for a, b in ((0, 1), (1, 2), (2, 3), (3, 4), (4, 6), (6, 24)) for m in [(ms >= a) & (ms < b)]},
             "by_share6": {k: {"days": int(m.sum()), "share_yes": round(float(y[m].mean()), 3) if m.any() else None}
                           for k, m in (("none", np.array([q["share6"] == 0 for q in rows])),
                                        ("under 10%", np.array([0 < q["share6"] < 0.1 for q in rows])),
                                        ("10-30%", np.array([0.1 <= q["share6"] < 0.3 for q in rows])),
                                        ("30%+", np.array([q["share6"] >= 0.3 for q in rows])))},
             "flag_auc": {k: auc(y, [q[k] for q in rows]) for k in FLAGS},
             "flag_mean_share": {k: round(float(np.mean([q[k] for q in rows])), 3) for k in FLAGS},
             "by_winter": {w: {"days": int((S == w).sum()), "yes": int(y[S == w].sum()),
                               "mean_sum": auc(y[S == w], ms[S == w]), "plain": auc(y[S == w], p_base[S == w])}
                           for w in sorted(set(S)) if 0 < y[S == w].sum() < (S == w).sum()}}
        if plots:
            m = np.array([d in plots for d in DATES])
            ps = np.array([plots.get(d, np.nan) for d in DATES])
            r["same_days_as_plots"] = {"days": int(m.sum()), "region_mean_sum": auc(y[m], ms[m]), "plots_sum": auc(y[m], ps[m])}
        for name, sel in (("2200-2500", lambda c: c["z_band"] == "2200-2500"), ("2500-2800", lambda c: c["z_band"] == "2500-2800"),
                          ("north half", lambda c: c["aspect"] in ("N", "NE", "NW", "E")),
                          ("south half", lambda c: c["aspect"] in ("S", "SE", "SW", "W")),
                          ("open", lambda c: c["tree_share"] < 0.5)):
            r.setdefault("subsets_mean_sum_auc", {})[name] = auc(y, [q["mean_sum"] for q in feats(sel)])
        res[label] = r
    res["sum_distribution_column_days"] = {int(k): int(v) for k, v in zip(*np.unique(
        [v["sum"] for d in DATES for _c, v in by[d]], return_counts=True), strict=False)}
    out.write_text(json.dumps(res, indent=1))
    print(json.dumps(res, indent=1))
