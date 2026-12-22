"""Verify GEFS storm chances against the despiked depth sensor, leave-one-winter-out (test-card.md).
python verify.py GEFS_RUNS_DIR DAYS_CSV OUT_DIR
"""

import json
import sys
from pathlib import Path

import numpy as np
import pandas as pd
from scipy.optimize import minimize

PLOTS = ("bow_summit", "goats_eye", "simpson")
W_DAY = (3, 5, 7, 10, 12, 15, 20)
W_3D = (10, 15, 20, 25, 30, 40)
E1, E3 = 15.0, 30.0


def gefs_table(runs: Path) -> pd.DataFrame:
    """issue, plot, member -> water day1, day2, day3, 3-day (mm)."""
    out = []
    for f in sorted(runs.glob("gefs_*.csv")):
        d = pd.read_csv(f)
        d = d[d.point.isin(PLOTS)]
        if d.empty:
            continue
        d["day"] = (d.lead_h - 1) // 24 + 1
        p = d.pivot_table(index=["point", "member"], columns="day", values="apcp_kgm2", aggfunc="sum")
        cnt = d.groupby(["point", "member"]).size()
        p = p[cnt.reindex(p.index) == 12]  # all 12 six-hour steps present
        p.columns = [f"g{c}" for c in p.columns]
        p["g3d"] = p.sum(axis=1)
        p["issue"] = pd.Timestamp(d.run_utc.iloc[0]).strftime("%Y-%m-%dT%H")
        out.append(p.reset_index().rename(columns={"point": "plot"}))
    return pd.concat(out, ignore_index=True)


def frac(gm: pd.DataFrame, col: str, w: float) -> pd.Series:
    g = gm.groupby(["plot", "issue"])[col]
    k, n = g.apply(lambda s: (s >= w).sum()), g.size()
    return (k + 0.5) / (n + 1)


def logit(p):
    return np.log(p / (1 - p))


def fit_logistic(x, y):
    x, y = np.asarray(x, float), np.asarray(y, float)

    def nll(b):
        z = np.clip(b[0] + b[1] * x, -30, 30)
        p = 1 / (1 + np.exp(-z))
        return -np.sum(y * np.log(p + 1e-12) + (1 - y) * np.log(1 - p + 1e-12))

    r = minimize(nll, [logit(max(min(y.mean(), 0.99), 0.01)), 1.0], method="Nelder-Mead")
    return r.x, r.fun


def predict(b, x):
    return 1 / (1 + np.exp(-np.clip(b[0] + b[1] * np.asarray(x, float), -30, 30)))


def auc(p, y):
    p, y = np.asarray(p), np.asarray(y).astype(bool)
    if y.all() or (~y).all():
        return np.nan
    r = pd.Series(p).rank().values
    return (r[y].sum() - y.sum() * (y.sum() + 1) / 2) / (y.sum() * (~y).sum())


def build_cases(days: pd.DataFrame, gm: pd.DataFrame) -> dict[str, pd.DataFrame]:
    """One frame per target (day1, day2, day3, 3d): plot, season, issue, y, gfs water, GEFS fractions per W."""
    days = days[days["plot"].isin(PLOTS)].copy()
    days["rise"] = pd.to_numeric(days["rise"], errors="coerce")
    cases = {}
    for d in (1, 2, 3):
        t = days[days.day == d][["plot", "season", "issue", "P", "rise"]].dropna(subset=["rise"]).copy()
        t["y"] = (t.rise >= E1).astype(int)
        t = t.rename(columns={"P": "gfs"})
        for w in W_DAY:
            t = t.join(frac(gm, f"g{d}", w).rename(f"f{w}"), on=["plot", "issue"])
        t = t.join(gm.groupby(["plot", "issue"])[f"g{d}"].mean().rename("gmean"), on=["plot", "issue"])
        cases[f"day{d}"] = t.dropna(subset=[f"f{W_DAY[0]}"])
    g = days.groupby(["plot", "season", "issue"]).agg(gfs=("P", "sum"), schg=("schg", "last"), n=("day", "size"))
    t = g[g.n == 3].dropna(subset=["schg"]).reset_index()
    t["y"] = (t.schg >= E3).astype(int)
    for w in W_3D:
        t = t.join(frac(gm, "g3d", w).rename(f"f{w}"), on=["plot", "issue"])
    t = t.join(gm.groupby(["plot", "issue"])["g3d"].mean().rename("gmean"), on=["plot", "issue"])
    cases["3d"] = t.dropna(subset=[f"f{W_3D[0]}"])
    return cases


def lowo(t: pd.DataFrame, ws) -> pd.DataFrame:
    """Held-out chances: clim, gfs, gefs (W picked on training winters per plot)."""
    rows = []
    for plot in PLOTS:
        tp = t[t["plot"] == plot]
        for s in sorted(tp.season.unique()):
            tr, te = tp[tp.season != s], tp[tp.season == s].copy()
            te["clim"] = tr.y.mean()
            bg, _ = fit_logistic(np.log1p(tr.gfs), tr.y)
            te["gfs_p"] = predict(bg, np.log1p(te.gfs))
            best = min(((fit_logistic(logit(tr[f"f{w}"]), tr.y), w) for w in ws), key=lambda r: r[0][1])
            (b, _), w = best
            te["gefs_p"] = predict(b, logit(te[f"f{w}"]))
            te["gefs_w"] = w
            te["raw_frac"] = te[f"f{w}"]
            rows.append(te)
    return pd.concat(rows)


def brier(p, y):
    return float(np.mean((np.asarray(p) - np.asarray(y)) ** 2))


def summarize(h: pd.DataFrame) -> dict:
    out = {"n": int(len(h)), "events": int(h.y.sum())}
    bc, bg, be = brier(h.clim, h.y), brier(h.gfs_p, h.y), brier(h.gefs_p, h.y)
    out.update(bss_gefs=1 - be / bc, bss_gfs=1 - bg / bc, auc_gefs=auc(h.gefs_p, h.y), auc_gfs=auc(h.gfs_p, h.y))
    per = {}
    for s, g in h.groupby("season"):
        c = brier(g.clim, g.y)
        per[int(s)] = {
            "events": int(g.y.sum()),
            "bss_gefs": 1 - brier(g.gefs_p, g.y) / c,
            "bss_gfs": 1 - brier(g.gfs_p, g.y) / c,
        }
    out["winters"] = per
    out["winters_gefs_skill"] = sum(v["bss_gefs"] > 0 for v in per.values())
    out["winters_gefs_beats_gfs"] = sum(v["bss_gefs"] > v["bss_gfs"] for v in per.values())
    perplot = {}
    for p, g in h.groupby("plot"):
        c = brier(g.clim, g.y)
        perplot[p] = {
            "events": int(g.y.sum()),
            "bss_gefs": 1 - brier(g.gefs_p, g.y) / c,
            "bss_gfs": 1 - brier(g.gfs_p, g.y) / c,
            "w_picked": sorted(set(int(x) for x in g.gefs_w)),
        }
    out["plots"] = perplot
    bins = [0, 0.05, 0.15, 0.3, 0.5, 1.01]
    rel = []
    for lo, hi in zip(bins[:-1], bins[1:], strict=False):
        g = h[(h.gefs_p >= lo) & (h.gefs_p < hi)]
        rel.append(
            {
                "bin": f"{int(lo * 100)}-{int(min(hi, 1) * 100)}%",
                "n": int(len(g)),
                "mean_chance": float(g.gefs_p.mean()) if len(g) else None,
                "happened": float(g.y.mean()) if len(g) else None,
            }
        )
    out["reliability"] = rel
    for name, col in (("gefs", "gefs_p"), ("gfs", "gfs_p")):
        c = h[col] >= 1 / 3
        out[f"warn_{name}"] = {
            "warned": int(c.sum()),
            "hits": int((c & (h.y == 1)).sum()),
            "missed": int((~c & (h.y == 1)).sum()),
        }
    return out


def main():
    runs, days_csv, out = Path(sys.argv[1]), Path(sys.argv[2]), Path(sys.argv[3])
    out.mkdir(parents=True, exist_ok=True)
    gm = gefs_table(runs)
    gm.to_parquet(out / "gefs_members.parquet")
    days = pd.read_csv(days_csv)
    cases = build_cases(days, gm)
    res, held = {}, []
    for k, t in cases.items():
        h = lowo(t, W_3D if k == "3d" else W_DAY)
        h["target"] = k
        held.append(h)
        res[k] = summarize(h)
    pooled = pd.concat([h for h in held if h.target.iloc[0].startswith("day")])
    res["days1-3"] = summarize(pooled)
    pd.concat(held).to_csv(out / "heldout_chances.csv", index=False)
    (out / "summary.json").write_text(json.dumps(res, indent=1, default=float))
    for k, v in res.items():
        print(
            k,
            f"n={v['n']} ev={v['events']} BSS gefs={v['bss_gefs']:.3f} gfs={v['bss_gfs']:.3f} "
            f"AUC {v['auc_gefs']:.3f}/{v['auc_gfs']:.3f} winters skill {v['winters_gefs_skill']}/5 "
            f"beats gfs {v['winters_gefs_beats_gfs']}/5 warn gefs {v['warn_gefs']} gfs {v['warn_gfs']}",
        )


if __name__ == "__main__":
    main()
