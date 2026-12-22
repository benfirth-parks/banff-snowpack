"""Follow-up AFTER the first result was seen (not on the test card's first version): the same held-out scoring with the
ensemble used as a continuous number, like the GFS run is, instead of a share above one threshold.
    python variants.py OUT_DIR   (reads heldout_chances.csv written by verify.py)"""

import sys

import numpy as np
import pandas as pd
from scipy.optimize import minimize

h = pd.read_csv(f"{sys.argv[1]}/heldout_chances.csv")
sets = {"one GFS run": ["gfs"], "GEFS average": ["gmean"], "GFS + GEFS average": ["gfs", "gmean"]}


def fit(X, y):
    X = np.c_[np.ones(len(X)), X]

    def f(b):
        z = X @ b
        p = 1 / (1 + np.exp(-z))
        return np.sum(np.logaddexp(0, z) - y * z) + 0.5 * 0.01 * np.sum(b[1:] ** 2), X.T @ (p - y) + 0.01 * np.r_[
            0, b[1:]
        ]

    return minimize(f, np.zeros(X.shape[1]), jac=True, method="BFGS").x


for name, cols in sets.items():
    h[name] = np.nan
    for (t, p, s), te in h.groupby(["target", "plot", "season"]):
        tr = h[(h.target == t) & (h["plot"] == p) & (h.season != s)]
        b = fit(np.log1p(tr[cols].to_numpy()), tr.y.to_numpy())
        z = np.c_[np.ones(len(te)), np.log1p(te[cols].to_numpy())] @ b
        h.loc[te.index, name] = 1 / (1 + np.exp(-z))
h["GEFS share (test card)"] = h.gefs_p
names = ["GEFS share (test card)", *sets]
h["grp"] = np.where(h.target == "3d", "3 days, 30 cm", "one day, 15 cm")
rng = np.random.default_rng(1)


def report(label, g):
    c = (g.clim - g.y) ** 2
    print(f"\n{label}: n={len(g)} events={int(g.y.sum())}")
    for n in names:
        e = (g[n] - g.y) ** 2
        per = [1 - e[i].sum() / c[i].sum() for i in g.groupby("season").groups.values()]
        w = g[n] >= 1 / 3
        auc = g[n].rank()[g.y == 1]
        k, m = int(g.y.sum()), int((g.y == 0).sum())
        a = (auc.sum() - k * (k + 1) / 2) / (k * m)
        print(
            f"  {n:24s} skill {1 - e.sum() / c.sum():.3f} auc {a:.3f} winters>0 {sum(x > 0 for x in per)}/5 "
            f"{[round(x, 2) for x in per]} warned {w.sum()} hit {int(g.y[w].sum())} | >=10%: {(g[n] >= 0.1).sum()} hit {int(g.y[g[n] >= 0.1].sum())}"
        )
    # paired resampling of whole weeks: skill difference vs one GFS run
    wk = g.season.astype(str) + "_" + (pd.to_datetime(g.issue).dt.dayofyear // 7).astype(str)
    C = c.groupby(wk).sum()
    for n in names:
        if n == "one GFS run":
            continue
        D = (((g["one GFS run"] - g.y) ** 2) - ((g[n] - g.y) ** 2)).groupby(wk).sum()
        ix = rng.integers(0, len(C), (4000, len(C)))
        d = D.to_numpy()[ix].sum(1) / C.to_numpy()[ix].sum(1)
        print(
            f"  {n} minus GFS: {D.sum() / C.sum():+.3f} (95% {np.quantile(d, 0.025):+.3f} to {np.quantile(d, 0.975):+.3f})"
        )


for t in ("day1", "day2", "day3", "3d"):
    report(t, h[h.target == t])
report("days1-3", h[h.target != "3d"])
h.to_csv(f"{sys.argv[1]}/heldout_variants.csv", index=False)
