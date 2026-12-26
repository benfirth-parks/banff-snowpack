"""Step 4: evolve each part leaving one winter out, and score it beside the simple things it must beat.
usage: python evolve.py FEATURES_NPZ LABELS_CSV OUT_DIR [--rounds 60] [--pop 32] [--starts 3] [--parts storm,persistent,deep]"""
import json
import sys
import time
from concurrent.futures import ProcessPoolExecutor
from pathlib import Path

import numpy as np
import pandas as pd

sys.path.insert(0, str(Path(__file__).parent))
import measure as M  # noqa: E402

arg = lambda k, d: sys.argv[sys.argv.index(k) + 1] if k in sys.argv else d  # noqa: E731
D = {}


def load():
    z = np.load(sys.argv[1])
    S, L = z["S"], z["L"]
    lab = pd.read_csv(sys.argv[2])
    lab["d"] = [(pd.Timestamp(a) - pd.Timestamp(f"{w}-09-15")).days for a, w in zip(lab["date"], lab["winter"], strict=False)]
    key = {(w, d): i for i, (w, d) in enumerate(zip(lab["winter"], lab["d"], strict=False))}
    day = np.array([key.get((int(a), int(b)), -1) for a, b in S[:, :2]])
    n = np.bincount(day[day >= 0], minlength=len(lab))
    ok = (n >= 0.5 * len(z["spots"])) & (day.max() >= 0)
    day = np.where((day >= 0) & ok[np.maximum(day, 0)], day, -1)
    keep = day >= 0
    new = np.cumsum(keep) - 1
    lk = keep[L[:, 0].astype(int)]
    L = L[lk]
    L[:, 0] = new[L[:, 0].astype(int)]
    ren = np.cumsum(ok) - 1
    lab = lab[ok].reset_index(drop=True)
    D.update(S=S[keep], L=L, day=ren[day[keep]], lab=lab, winter=lab["winter"].to_numpy(), ns=len(z["spots"]))
    known = lab["text_ok"].to_numpy() == 1
    every = np.ones(len(lab), bool)
    seen = lambda *k: lab[[f"{x}_seen" for x in k]].max(axis=1).to_numpy() == 1  # noqa: E731
    D["keys"] = {k: [(lab[k + "_lik"].to_numpy() >= 2.5, every), (seen(*v), known)] for k, v in {
        "storm": ("storm_slab", "wind_slab", "dry_loose"), "persistent": ("persistent",), "deep": ("deep",),
        "storm_slab": ("storm_slab",), "wind_slab": ("wind_slab",), "dry_loose": ("dry_loose",)}.items()}


def part(name):
    if name not in D:
        D[name] = M.Part(name, D["S"], D["L"], D["day"], len(D["lab"]), D["ns"])
    return D[name]


def evolve(a):
    name, held, seed, rounds, pop = a
    p, keys, winter = part(name), D["keys"][name], D["winter"]
    use = winter != held
    rng = np.random.default_rng(1000 * seed + held)
    base = p.published()

    def fit(g):  # a small pull to the published numbers keeps unhelpful genes from wandering
        return M.score(p.days(g), keys, winter, use) - 0.02 * float(np.mean((g - base) ** 2))

    P = np.clip(base + rng.normal(0, 0.25, (pop, p.dim)), 0, 1)
    P[0] = base
    F = np.array([fit(g) for g in P])
    for _ in range(rounds):  # differential evolution, current-to-best
        best = P[np.argmax(F)].copy()
        for i in range(pop):
            r1, r2 = P[rng.integers(pop)], P[rng.integers(pop)]
            v = P[i] + rng.uniform(0.3, 0.9) * (best - P[i]) + rng.uniform(0.3, 0.9) * (r1 - r2)
            v = np.where(rng.random(p.dim) < 0.7, v, P[i])
            v = np.where((v < 0) | (v > 1), rng.random(p.dim) * 0.2 + np.clip(v, 0, 1) * 0.8, v)
            f = fit(v)
            if f >= F[i]:
                P[i], F[i] = v, f
    g = P[np.argmax(F)]
    return name, held, seed, g.tolist(), p.days(g).tolist(), float(F.max())


def rank(x):
    return pd.Series(x).rank(pct=True).to_numpy()


def weather(name, target=None):
    """Plain weather: a small regression fitted leaving the same winter out, one per key, probabilities averaged."""
    from sklearn.linear_model import LogisticRegression
    from sklearn.pipeline import make_pipeline
    from sklearn.preprocessing import StandardScaler
    S, day, lab = D["S"], D["day"], D["lab"]
    cols = ["hs", "h24", "h72", "w24", "w72", "w168", "vmax24", "drift72_3", "ta24", "dta", "tmax24", "sw24"]
    n = np.bincount(day)
    X = np.stack([np.bincount(day, S[:, M.S_[c]].astype(float)) / n for c in cols], 1)
    d = lab["d"].to_numpy()
    X = np.column_stack([np.sqrt(np.maximum(X, 0)) if False else X, d, (d - 135.0) ** 2 / 1000])
    D["WX"] = X
    out = np.zeros(len(lab))
    for y, known in D["keys"][name]:
        for w in np.unique(D["winter"]):
            tr = known & (D["winter"] != w)
            m = make_pipeline(StandardScaler(), LogisticRegression(C=0.1, max_iter=2000)).fit(X[tr], y[tr])
            te = D["winter"] == w
            out[te] += m.predict_proba(X[te])[:, 1]
    return out


if __name__ == "__main__":
    out = Path(sys.argv[3])
    out.mkdir(parents=True, exist_ok=True)
    load()
    parts = arg("--parts", "storm,persistent,deep").split(",")
    rounds, pop, starts = int(arg("--rounds", 60)), int(arg("--pop", 32)), int(arg("--starts", 3))
    W = np.unique(D["winter"])
    print(len(D["lab"]), "days,", len(D["S"]), "spot-days,", D["ns"], "spots, winters", W.tolist(), flush=True)
    t = time.time()
    for n in parts:
        p = part(n)
        p.days(p.published())
        print(n, p.dim, "genes; one reading", round((time.time() - t), 2), "s; yes days",
              [int(y[k].sum()) for y, k in D["keys"][n]], flush=True)
    todo = [(n, int(w), s, rounds, pop) for s in range(starts) for n in parts for w in list(W) + [0]]  # 0 = all winters
    with ProcessPoolExecutor(int(arg("--workers", 4))) as pool:  # forked: the arrays are shared
        for r in pool.map(evolve, todo):
            (out / f"{r[0]}_{r[1]}_{r[2]}.json").write_text(json.dumps(
                {"part": r[0], "held": r[1], "start": r[2], "genes": r[3], "fit": r[5], "days": r[4]}))
            print(r[0], r[1], r[2], round(r[5], 4), f"{time.time() - t:.0f} s", flush=True)
