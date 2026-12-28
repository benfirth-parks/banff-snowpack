"""A stronger weak-layer slab version? (test-card-7-stronger-persistent.md; past winters only, the locked numbers are not touched)
usage: python stronger.py FEATURES_NPZ LABELS_CSV FROZEN_JSON OUT_JSON [--step2]

Hides each winter in turn and compares fixed versions with the locked form on days with a persistent or a deep problem.
Research only: decision support, not an avalanche forecast."""
import json
import sys
from pathlib import Path

import numpy as np

sys.path.insert(0, str(Path(__file__).parent))
import evolve as E  # noqa: E402
import measure as M  # noqa: E402
import spring as S  # noqa: E402
from features import LAYER  # noqa: E402
from swiss import structure  # noqa: E402

PUSH = [c for c in M.TRIG if c[0] != "early"]


def extras(D, genes):
    """Per day: load on the weakest layer, its fading memory, and the share of spots with a weak layer."""
    day, nd, L, X = D["day"], len(D["lab"]), D["L"], D["S"]
    st = np.mean([structure(g, L[:, [LAYER.index(c[0]) for c in M.BURIED]]) for g in genes], 0)
    lo, hi = M.BAND["buried"]
    k = (L[:, LAYER.index("depth")] >= lo) & (L[:, LAYER.index("depth")] <= hi) & (L[:, LAYER.index("wet")] < 1)
    worst = np.zeros(len(X))
    np.maximum.at(worst, L[k, 0].astype(int), st[k])
    push = np.mean([M.ramp(X[:, M.S_[c[0]]], c[1], c[2], c[5]) for c in PUSH], 0)
    n = np.bincount(day, minlength=nd)
    load, spread = np.bincount(day, worst * push, nd) / n, np.bincount(day, worst >= 0.5, nd) / n
    d, win, mem = D["lab"]["d"].to_numpy(), D["winter"], load.copy()
    for i in range(1, nd):  # rows are in date order; only earlier days are read
        if win[i] == win[i - 1]:
            assert d[i] > d[i - 1]
            mem[i] = max(load[i], mem[i - 1] * 0.5 ** ((d[i] - d[i - 1]) / 5))
    return {"load": load, "memory": mem, "spread": spread}


def together(D):
    a, b = D["keys"]["persistent"], D["keys"]["deep"]
    return [(p[0] | q[0], p[1]) for p, q in zip(a, b, strict=True)]


def tables(inp, ex):
    base = [inp["wx"], inp["persistent"], inp["deep"]]
    add = {"target only": (), "+ load": ("load",), "+ memory": ("memory",), "+ spread": ("spread",), "+ all three": ("load", "memory", "spread")}
    return {n: np.column_stack(base + [ex[k] for k in c]) for n, c in add.items()}


if __name__ == "__main__":
    E.load()
    D, frozen = E.D, json.loads(Path(sys.argv[3]).read_text())
    win, inp = D["winter"], S.inputs(D, frozen["genes"])
    assert win.max() <= 2025, "2026-27 stays unread"
    keys, T, W = together(D), tables(inp, extras(D, frozen["genes"])), np.unique(win)
    names = list(T) if "--step2" in sys.argv else ["+ all three"]
    got = {n: [] for n in ["weather", "locked form", "trees", *names]}
    from sklearn.ensemble import HistGradientBoostingClassifier as Trees

    for w in W:
        tr, te = win != w, np.flatnonzero(win == w)

        def sc(v, te=te):
            return float(np.nanmean([M.auc(v[k[te]], y[te][k[te]]) for y, k in keys]))

        def reg(X, on=keys, tr=tr, te=te):
            return sum(S.read(S.fit(X[k & tr], y[k & tr]), X[te]) for y, k in on)

        got["weather"].append(sc(reg(inp["wx"])))
        got["locked form"].append(sc(sum(reg(np.column_stack([inp["wx"], inp[p]]), D["keys"][p]) for p in S.PARTS)))
        X = T["+ all three"]
        got["trees"].append(sc(sum(Trees(max_iter=80, learning_rate=0.05, max_leaf_nodes=6, min_samples_leaf=60, l2_regularization=10, random_state=0)
                                   .fit(X[k & tr], y[k & tr]).predict_proba(X[te])[:, 1] for y, k in keys)))
        for n in names:
            got[n].append(sc(reg(T[n])))
    ref, wx, out = np.array(got["locked form"]), np.array(got["weather"]), {"winters": W.tolist()}
    pick = np.random.default_rng(5).integers(len(W), size=(2000, len(W)))
    for n, v in got.items():
        g = np.array(v) - ref
        out[n] = {"score": round(float(np.mean(v)), 3), "above locked": round(float(g.mean()), 3), "range95": np.percentile(g[pick].mean(1), [2.5, 97.5]).round(3).tolist(),
                  "winters ahead": int((g > 0).sum()), "above weather": round(float(np.mean(v - wx)), 3), "by winter": np.round(v, 3).tolist()}
        print(f"{n:12s}", {k: x for k, x in out[n].items() if k != "by winter"})
    Path(sys.argv[4]).write_text(json.dumps(out, indent=1))
