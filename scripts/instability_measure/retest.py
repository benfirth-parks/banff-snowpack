"""Round two on our bulletins: the structure learned from Swiss pits, frozen, against the simple rivals.
usage: python retest.py FEATURES_NPZ LABELS_CSV GENES_JSON [--csv OUT_CSV]"""
import json
import sys
from pathlib import Path

import numpy as np
from scipy.stats import kendalltau
from sklearn.isotonic import IsotonicRegression
from sklearn.linear_model import LogisticRegression, Ridge
from sklearn.pipeline import make_pipeline
from sklearn.preprocessing import StandardScaler

sys.path.insert(0, str(Path(__file__).parent))
import evolve as E  # noqa: E402
import measure as M  # noqa: E402
from features import LAYER  # noqa: E402
from swiss import structure  # noqa: E402

E.load()
D = E.D
S, L, day, lab, win = D["S"], D["L"], D["day"], D["lab"], D["winter"]
W, every, nd = np.unique(win), np.ones(len(win), bool), len(win)
nspot = np.bincount(day, minlength=nd)
G = json.loads(Path(sys.argv[3]).read_text())["genes"]
X = L[:, [LAYER.index(c[0]) for c in M.BURIED]]
st = np.mean([structure(g, X) for g in G], 0)
depth, wet, row = L[:, LAYER.index("depth")], L[:, LAYER.index("wet")], L[:, 0].astype(int)
mean = lambda c: np.bincount(day, S[:, M.S_[c]].astype(float), nd) / nspot  # noqa: E731
D["keys"]["buried"] = [tuple(np.array(v) for v in z) for z in
                       ((D["keys"]["persistent"][i][0] | D["keys"]["deep"][i][0], D["keys"]["deep"][i][1]) for i in (0, 1))]
IDX = {w: np.flatnonzero(win == w) for w in W}
rng = np.random.default_rng(11)
DR = [rng.choice(W, len(W)) for _ in range(1000)]
table = {"date": lab["date"]}


def lead(a, b, keys):
    out = []
    for dr in DR:
        i = np.concatenate([IDX[w] for w in dr])
        ww = np.repeat(np.arange(len(dr)), [len(IDX[w]) for w in dr])
        ks = [(y[i], k[i]) for y, k in keys]
        m = np.ones(len(i), bool)
        out.append(M.score(a[i], ks, ww, m) - M.score(b[i], ks, ww, m))
    return np.nanpercentile(out, [5, 95])


def beside(x, keys):
    """Weather with x added, fitted leaving the winter out."""
    Z, out = np.column_stack([D["WX"], x]), np.zeros(nd)
    for y, k in keys:
        for w in W:
            tr = k & (win != w)
            m = make_pipeline(StandardScaler(), LogisticRegression(C=0.1, max_iter=2000)).fit(Z[tr], y[tr])
            out[win == w] += m.predict_proba(Z[win == w])[:, 1]
    return out


for part in ("buried", "persistent", "deep"):
    lo, hi = M.BAND[part]
    k = (depth >= lo) & (depth <= hi) & (wet < 1)
    worst, at = np.zeros(len(S)), np.zeros(len(S))
    np.maximum.at(worst, row[k], st[k])
    hit = k.copy()
    hit[k] = st[k] >= worst[row[k]] - 1e-9
    at[row[hit]] = depth[hit]
    ours = np.bincount(day, worst, nd) / nspot
    dep = np.bincount(day, at, nd) / nspot
    keys = D["keys"][part]
    wx = E.weather(part)
    rivals = {"plain weather": wx, "Swiss number": mean("pu_max"), "skier index": -mean("sk_min")}
    s0 = M.score(ours, keys, win, every)
    print(f"\n== {part} ==\nOURS, learned from Swiss pits   {s0:.3f}   keys A, B:", *[f"{M.score(ours, [z], win, every):.3f}" for z in keys])
    for n, x in {**rivals, "weather + ours": beside(ours, keys)}.items():
        a, b = (x, wx) if "+" in n else (ours, x)
        r = lead(a, b, keys)
        wins = sum(M.score(a, keys, win, win == w) > M.score(b, keys, win, win == w) for w in W)
        print(f"{n:30s} {M.score(x, keys, win, every):.3f}   {'its lead over weather' if '+' in n else 'our lead'} "
              f"{M.score(a, keys, win, every) - M.score(b, keys, win, every):+.3f} ({r[0]:+.3f}..{r[1]:+.3f}), better in {wins}/10")
    parts = ["persistent", "deep"] if part == "buried" else [part]
    lk = lab[[p + "_lik" for p in parts]].max(axis=1).to_numpy()
    sz = lab[[p + "_size" for p in parts]].max(axis=1).to_numpy()
    F, on = np.column_stack([ours, dep, mean("h72"), mean("w168"), mean("hs")]), sz > 0
    q = {n: np.zeros(nd) for n in ("lo", "lw", "so", "sw")}
    for w in W:
        tr, te = win != w, win == w
        q["lo"][te] = IsotonicRegression(out_of_bounds="clip").fit(ours[tr], lk[tr]).predict(ours[te])
        q["lw"][te] = IsotonicRegression(out_of_bounds="clip").fit(wx[tr], lk[tr]).predict(wx[te])
        q["so"][te] = make_pipeline(StandardScaler(), Ridge(30)).fit(F[tr & on], sz[tr & on]).predict(F[te])
        q["sw"][te] = make_pipeline(StandardScaler(), Ridge(30)).fit(D["WX"][tr & on], sz[tr & on]).predict(D["WX"][te])
    kt = lambda a, b: kendalltau(a, b)[0]  # noqa: E731
    print(f"likelihood match: ours {kt(q['lo'], lk):.2f}, weather {kt(q['lw'], lk):.2f}; size match on {on.sum()} listed days: ours "
          f"{kt(q['so'][on], sz[on]):.2f}, weather {kt(q['sw'][on], sz[on]):.2f}; typical size miss {np.abs(q['so'] - sz)[on].mean():.2f}, "
          f"weather {np.abs(q['sw'] - sz)[on].mean():.2f}, always the average {np.abs(sz[on] - sz[on].mean()).mean():.2f}")
    table |= {part: ours, part + "_depth": dep, part + "_likelihood": q["lo"], part + "_size": q["so"]}
if "--csv" in sys.argv:
    __import__("pandas").DataFrame(table).to_csv(sys.argv[sys.argv.index("--csv") + 1], index=False, float_format="%.4f")
