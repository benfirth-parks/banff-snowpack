"""Storm part, second try (test-card-3-storm.md): five ways to add to plain weather, chosen inside each hidden-winter round.
usage: python storm.py features COLS_DIR OUT_NPZ --repeat 0   (per spot-day storm inputs, joined to features.py's by season, day, spot)
       python storm.py test FEATURES_NPZ LABELS_CSV STORM_NPZ
Research only: decision support, not an avalanche forecast."""
import sys
from concurrent.futures import ProcessPoolExecutor
from pathlib import Path

import numpy as np

sys.path.insert(0, str(Path(__file__).parent))
NAMES = ["season", "day", "spot", "heal", "heal_new", "wind", "wind_new", "warm_end", "calm", "rain24", "sk_storm"]


def one(a):
    f, si = a
    z = np.load(f)
    el, t = z["el"], z["t"]
    ta, vw, p = (np.nan_to_num(z[k].astype(float)) for k in ("ta", "vw", "psum"))
    share = np.clip((2.0 - ta) / 2.0, 0, 1)
    snow, rain = p * share, p * (1 - share)
    k = np.exp(67000 / 8.314 * (1 / 268.15 - 1 / (np.minimum(ta, 0) + 273.15))) / 48  # healing per hour, Arrhenius
    H, B, Q, C = (np.zeros(len(t)) for _ in range(4))  # healing load, blowable snow, blown snow, calm fresh snow
    h = b = q = c = 0.0
    for i in range(len(t)):
        h = h * np.exp(-k[i]) + snow[i]
        b = b * np.exp(-1 / 72) + snow[i] - 0.5 * b * min(rain[i], 1.0)
        moved = min(b, 0.002 * vw[i] ** 3 * (ta[i] < 0))
        b -= moved
        q = q * np.exp(-1 / 36) + moved
        c = c * np.exp(-1 / 24) + snow[i] * np.exp(-vw[i] / 3) * (ta[i] < -5)
        H[i], B[i], Q[i], C[i] = h, b, q, c
    y, out = int(f.stem.rsplit("_", 1)[1]), []
    days, start = np.unique(el[:, 0], return_index=True)
    ends = np.append(start[1:], len(el))
    for d, a0, a1 in zip(days, start, ends, strict=True):
        e = el[a0:a1]
        i = min(int(np.searchsorted(t, d * 24 + 18)) + 1, len(t)) - 1
        s1, s0 = slice(max(i - 23, 0), i + 1), slice(max(i - 71, 0), max(i - 23, 0))
        warm = 0.0
        if snow[s1].sum() > 1 and snow[s0].sum() > 1:
            warm = np.average(ta[s1], weights=snow[s1]) - np.average(ta[s0], weights=snow[s0])
        new = (e[:, 6] <= 96) & (e[:, 9] <= 2) & (e[:, 1] > 0.05)
        sk = e[new, 11]
        out.append([y, d, si, H[i], H[i] - H[max(i - 24, 0)], Q[i], Q[i] - Q[max(i - 24, 0)], warm, C[i], rain[s1].sum(),
                    float(np.nanmin(sk)) if len(sk) and np.isfinite(sk).any() else 6.0])
    return np.array(out, "f4")


def tops(x, day, n, share=0.1):
    """Mean of the worst tenth of the spots, per day."""
    o = np.lexsort((-x, day))
    first = np.r_[0, np.cumsum(np.bincount(day, minlength=n))[:-1]]
    rank = np.arange(len(x)) - first[day[o]]
    k = rank < np.maximum(np.round(share * np.bincount(day, minlength=n)[day[o]]), 1)
    return np.bincount(day[o][k], x[o][k], n) / np.bincount(day[o][k], minlength=n)


def main_test():
    import json

    import evolve as E
    import measure as M
    from sklearn.linear_model import LogisticRegression

    sys.argv = [sys.argv[0], *sys.argv[2:]]
    E.load()
    D, z = E.D, np.load(sys.argv[3])["X"]
    S, day, win, nd = D["S"], D["day"], D["winter"], len(D["lab"])
    key = lambda a: a[:, 0].astype(int) * 1000000 + a[:, 1].astype(int) * 1000 + a[:, 2].astype(int)  # noqa: E731
    o = np.argsort(key(z))
    at = o[np.searchsorted(key(z)[o], key(S))]
    assert (key(z)[at] == key(S)).all()
    z, n = z[at], np.bincount(day, minlength=nd)
    mean = lambda x: np.bincount(day, x.astype(float), nd) / n  # noqa: E731
    col = lambda c: S[:, M.S_[c]].astype(float)  # noqa: E731
    new = {c: z[:, i].astype(float) for i, c in enumerate(NAMES)}
    lg = np.log1p
    V1 = np.column_stack([mean(np.minimum(col("weak_ratio"), 2)), mean(col("inversion")), mean(col("pen")), mean(col("rho72")),
                          mean(col("loose")), mean(new["sk_storm"])])
    V2 = np.column_stack([mean((col(c) > v).astype(float)) for c, v in (("h72", 0.30), ("h24", 0.12), ("weak_ratio", 0.5), ("drift72_3", 50))]
                         + [lg(tops(col(c), day, nd)) for c in ("h72", "h24", "weak_ratio", "drift72_3")])
    V3 = np.column_stack([lg(mean(new["heal"])), mean(new["heal_new"]), lg(mean(new["wind"])), mean(new["wind_new"]), mean(new["warm_end"]),
                          lg(mean(new["calm"])), lg(mean(new["rain24"]))])
    wx, keys = D["WX"] if "WX" in D else None, D["keys"]
    base = E.weather("storm")
    wx = D["WX"]
    X = {"V1": np.column_stack([wx, V1]), "V2": np.column_stack([wx, V2]), "V3": np.column_stack([wx, V3]),
         "V5": np.column_stack([wx, V1, V2, V3])}
    W = np.unique(win)

    def prob(F, y, tr):
        mu, sd = F[tr].mean(0), F[tr].std(0) + 1e-9
        m = LogisticRegression(C=0.1, max_iter=2000).fit((F[tr] - mu) / sd, y[tr])
        return m.predict_proba((F - mu) / sd)[:, 1]

    def predict(v, tr):
        """The number for every day, fitted on the days in tr."""
        if v == "V4":
            out = 0
            for i in (0, 1):
                out = out + 1 - np.prod([1 - prob(X["V3"], keys[s][i][0], tr & keys[s][i][1])
                                         for s in ("storm_slab", "wind_slab", "dry_loose")], axis=0)
            return out
        return sum(prob(wx if v == "weather" else X[v], y, tr & k) for y, k in keys["storm"])

    names = ["V1", "V2", "V3", "V4", "V5"]
    held, nested, picks = {v: np.zeros(nd) for v in names}, np.zeros(nd), {}
    for w in W:
        inner = {}
        for v in names:
            held[v][win == w] = predict(v, win != w)[win == w]
            x = np.zeros(nd)
            for u in W[W != w]:
                x[win == u] = predict(v, (win != w) & (win != u))[win == u]
            inner[v] = M.score(x, keys["storm"], win, win != w)
        picks[int(w)] = max(inner, key=inner.get)
        nested[win == w] = held[picks[int(w)]][win == w]
    IDX = {w: np.flatnonzero(win == w) for w in W}
    rng, every = np.random.default_rng(3), np.ones(nd, bool)
    DR = [rng.choice(W, len(W)) for _ in range(1000)]

    def lead(a, b, ks):
        out = []
        for dr in DR:
            i = np.concatenate([IDX[w] for w in dr])
            ww = np.repeat(np.arange(len(dr)), [len(IDX[w]) for w in dr])
            q, m = [(y[i], k[i]) for y, k in ks], np.ones(len(i), bool)
            out.append(M.score(a[i], q, ww, m) - M.score(b[i], q, ww, m))
        return np.nanpercentile(out, [5, 95]).round(3)

    s = lambda x, ks: M.score(x, ks, win, every)  # noqa: E731
    print(f"plain weather {s(base, keys['storm']):.3f}")
    for v, x in {"NESTED PICK": nested, **held}.items():
        wins = sum(M.score(x, keys["storm"], win, win == w) > M.score(base, keys["storm"], win, win == w) for w in W)
        print(f"{v:12s} {s(x, keys['storm']):.3f} lead {s(x, keys['storm']) - s(base, keys['storm']):+.3f} {lead(x, base, keys['storm'])} "
              f"better in {wins}/10; keys " + " ".join(f"{s(x, [k]):.3f} v {s(base, [k]):.3f}" for k in keys["storm"]))
    print("picks", json.dumps(picks))
    for p in ("storm_slab", "wind_slab", "dry_loose"):
        b, r = E.weather(p), {}
        for v in ("V1", "V2", "V3", "V5"):
            x = np.zeros(nd)
            for w in W:
                x[win == w] = sum(prob(X[v], y, (win != w) & k) for y, k in keys[p])[win == w]
            r[v] = round(s(x, keys[p]), 3)
        print(p, "weather", round(s(b, keys[p]), 3), r)


if __name__ == "__main__":
    if sys.argv[1] == "test":
        main_test()
    else:
        rep = sys.argv[sys.argv.index("--repeat") + 1]
        fs = [f for f in sorted(Path(sys.argv[2]).glob("*.npz")) if f.stem.rsplit("_", 1)[0].endswith("-" + rep)]
        spots = sorted({f.stem.rsplit("_", 1)[0] for f in fs})
        with ProcessPoolExecutor(2) as pool:
            X = np.concatenate(list(pool.map(one, [(f, spots.index(f.stem.rsplit("_", 1)[0])) for f in fs], chunksize=4)))
        np.savez(sys.argv[3], X=X, spots=np.array(spots))
        print(len(fs), "files", X.shape)
