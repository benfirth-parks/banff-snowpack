"""The version fixed on 2026-12-25 for one test on the 2026-27 bulletins (ADR-882). Numbers:
config/instability_measure_2026-12-25.json. Rules: docs/lab/instability_spring_2027.md.
fit:      python spring.py fit FEATURES_NPZ LABELS_CSV GENES_JSON OUT_JSON      (done once, on winters 2012-13 to 2021-22)
rehearse: python spring.py rehearse FEATURES_NPZ LABELS_CSV FROZEN_JSON         (each past winter hidden and judged as spring will be)
score:    python spring.py score FEATURES_NPZ LABELS_CSV FROZEN_JSON            (2026-27, once)

Two regressions of the same form per part and answer key: plain weather, and plain weather plus our buried-layer number.
Research only: decision support, not an avalanche forecast."""
import json
import sys
from pathlib import Path

import numpy as np

sys.path.insert(0, str(Path(__file__).parent))
import measure as M  # noqa: E402
from features import LAYER  # noqa: E402
from swiss import structure  # noqa: E402

PARTS = ("persistent", "deep")
WX = ["hs", "h24", "h72", "w24", "w72", "w168", "vmax24", "drift72_3", "ta24", "dta", "tmax24", "sw24"]


def inputs(D, genes):
    """Per day: the weather columns (same as evolve.weather) and our number for each part."""
    day, nd = D["day"], len(D["lab"])
    n = np.bincount(day, minlength=nd)
    X = np.stack([np.bincount(day, D["S"][:, M.S_[c]].astype(float), nd) / n for c in WX], 1)
    d = D["lab"]["d"].to_numpy()
    L, out = D["L"], {"wx": np.column_stack([X, d, (d - 135.0) ** 2 / 1000])}
    st = np.mean([structure(g, L[:, [LAYER.index(c[0]) for c in M.BURIED]]) for g in genes], 0)
    depth, dry = L[:, LAYER.index("depth")], L[:, LAYER.index("wet")] < 1
    for p in PARTS:
        k = (depth >= M.BAND[p][0]) & (depth <= M.BAND[p][1]) & dry
        worst = np.zeros(len(D["S"]))
        np.maximum.at(worst, L[k, 0].astype(int), st[k])
        out[p] = np.bincount(day, worst, nd) / n
    return out


def fit(X, y):
    from sklearn.linear_model import LogisticRegression

    mu, sd = X.mean(0), X.std(0)
    m = LogisticRegression(C=0.1, max_iter=2000).fit((X - mu) / sd, y)
    return {"mean": mu.tolist(), "sd": sd.tolist(), "coef": m.coef_[0].tolist(), "b": float(m.intercept_[0])}


def read(m, X):
    return 1 / (1 + np.exp(-(((X - m["mean"]) / m["sd"]) @ np.array(m["coef"]) + m["b"])))


def models(inp, keys, use):
    return {p: {n: [fit(X[k & use], y[k & use]) for y, k in keys[p]] for n, X in
                (("weather", inp["wx"]), ("combined", np.column_stack([inp["wx"], inp[p]])))} for p in PARTS}


def judge(mods, inp, keys, use, d, seed=5, draws=2000):
    """One winter: both scores, their difference and its 90% range with whole weeks redrawn."""
    rng, res = np.random.default_rng(seed), {}
    week = d // 7
    for p in PARTS:
        x = {n: sum(read(m, X) for m in mods[p][n]) for n, X in
             (("weather", inp["wx"]), ("combined", np.column_stack([inp["wx"], inp[p]])))}

        def score(v, i, p=p):
            a = [M.auc(v[i][k[i]], y[i][k[i]]) for y, k in keys[p]]
            return np.nan if np.all(np.isnan(a)) else float(np.nanmean(a))

        i = np.flatnonzero(use)
        by = [i[week[i] == w] for w in np.unique(week[i])]
        dif = []
        for _ in range(draws):
            j = np.concatenate([by[t] for t in rng.integers(len(by), size=len(by))])
            dif.append(score(x["combined"], j) - score(x["weather"], j))
        a, b = score(x["weather"], i), score(x["combined"], i)
        res[p] = {"yes days": [int(y[i][k[i]].sum()) for y, k in keys[p]], "weather": round(a, 3), "combined": round(b, 3),
                  "gain": round(b - a, 3), "range": np.nanpercentile(dif, [5, 95]).round(3).tolist()}
    return res


if __name__ == "__main__":
    mode, gj = sys.argv[1], json.loads(Path(sys.argv[4]).read_text())
    sys.argv = [sys.argv[0], *sys.argv[2:]]
    import evolve as E

    E.load()
    D, keys, win = E.D, E.D["keys"], E.D["winter"]
    inp, d, every = inputs(D, gj["genes"]), D["lab"]["d"].to_numpy(), np.ones(len(win), bool)
    if mode == "fit":
        assert win.max() <= 2021, "never fit on a kept-aside or blind winter"
        Path(sys.argv[4]).write_text(json.dumps({"fixed": "2026-12-25", "winters": np.unique(win).tolist(), "genes": gj["genes"],
                                                 "signs": gj["signs"], "source": gj["source"], "weather": [*WX, "d", "d2"],
                                                 "models": models(inp, keys, every)}, indent=1))
    elif mode == "rehearse":
        got = []
        for w in np.unique(win):
            r = judge(models(inp, keys, win != w), inp, keys, win == w, d, draws=500)
            got.append(r)
            print(w, json.dumps(r))
        for p in PARTS:
            g = [r[p]["gain"] for r in got]
            print(p, "mean gain", np.nanmean(g).round(3), "winters at +0.02 or more:", int(np.nansum(np.array(g) >= 0.02)),
                  "; also with the range above zero:", sum(r[p]["gain"] >= 0.02 and r[p]["range"][0] > 0 for r in got))
    else:
        print(json.dumps(judge(gj["models"], inp, keys, every, d), indent=1))
