"""Score the locked measure (ADR-882) on several winters at once, by test-card-4-three-winters.md. Reads the frozen numbers, never fits.
usage: python three.py FEATURES_NPZ LABELS_CSV FROZEN_JSON OUT_JSON"""
import json
import sys
from pathlib import Path

import numpy as np

sys.path.insert(0, str(Path(__file__).parent))
import evolve as E  # noqa: E402
import measure as M  # noqa: E402
import spring as S  # noqa: E402

E.load()
D, frozen = E.D, json.loads(Path(sys.argv[3]).read_text())
inp, win, d = S.inputs(D, frozen["genes"]), D["winter"], D["lab"]["d"].to_numpy()
keys = {p: D["keys"][p] for p in S.PARTS}
x = {}
for p in S.PARTS:
    X = {"weather": inp["wx"], "combined": np.column_stack([inp["wx"], inp[p]])}
    x[p] = {n: sum(S.read(m, X[n]) for m in frozen["models"][p][n]) for n in X} | {"ours alone": inp[p]}
x["together"] = {n: x["persistent"][n] + x["deep"][n] for n in ("weather", "combined", "ours alone")}
keys["together"] = [(a[0] | b[0], a[1]) for a, b in zip(keys["persistent"], keys["deep"], strict=True)]
W = [w for w in np.unique(win) if (win == w).sum() >= 90]


def auc(v, i, k):
    y, use = k
    return M.auc(v[i][use[i]], y[i][use[i]])


def mean(v, i, p):
    a = np.array([auc(v, i, k) for k in keys[p]])
    return np.nan if np.isnan(a).all() else float(np.nanmean(a))


rng, out = np.random.default_rng(5), {"winters": [int(w) for w in W], "days": {int(w): int((win == w).sum()) for w in np.unique(win)}}
blocks = []
for w in W:
    i = np.flatnonzero(win == w)
    blocks.append([i[d[i] // 7 == t] for t in np.unique(d[i] // 7)])
draws = [[np.concatenate([b[t] for t in rng.integers(len(b), size=len(b))]) for b in blocks] for _ in range(2000)]
for p in x:
    gain = lambda i, p=p: mean(x[p]["combined"], i, p) - mean(x[p]["weather"], i, p)  # noqa: E731
    per = {}
    for w in W:
        i = np.flatnonzero(win == w)
        per[int(w)] = {n: round(mean(v, i, p), 3) for n, v in x[p].items()} | {
            "gain": round(gain(i), 3), "yes days": [int(y[i][k[i]].sum()) for y, k in keys[p]],
            "by key": {n: [round(float(auc(x[p][n], i, k)), 3) for k in keys[p]] for n in ("weather", "combined")}}
    g = np.array([gain(np.flatnonzero(win == w)) for w in W])
    lo, hi = np.nanpercentile([np.nanmean([gain(i) for i in dr]) for dr in draws], [5, 95])
    m = float(np.nanmean(g))
    verdict = "holds" if m >= 0.02 and lo > 0 and (g > 0).sum() >= 2 else "fails" if m <= 0 else "unclear"
    out[p] = {"gain": round(m, 3), "range": [round(float(lo), 3), round(float(hi), 3)], "winters better": int((g > 0).sum()),
              "verdict": verdict if p != "together" and len(W) >= 2 else "shown only", "winter by winter": per} | {
        n: round(float(np.nanmean([v[n] for v in per.values()])), 3) for n in ("weather", "combined", "ours alone")}
Path(sys.argv[4]).write_text(json.dumps(out, indent=1))
print(json.dumps(out, indent=1))
