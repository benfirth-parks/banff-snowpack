"""Round two: what an unstable buried layer looks like, learned from Swiss pits (EnviDat doi 10.16904/envidat.351, ODbL).
usage: python swiss.py SWISS_DIR OUT_JSON   (SWISS_DIR holds the unpacked observed/simulated profiles and the two property files)

The simulated Swiss profiles are read through our own formulas (hardness, strength, skier index, crack length), so a sign means
the same there as in our columns. Learned on the Davos pits, checked once on the pits from the rest of Switzerland.
The pit files are not in this repository. Decision support research only, not an avalanche forecast."""
import json
import sys
import warnings
from concurrent.futures import ProcessPoolExecutor
from pathlib import Path

import numpy as np
import pandas as pd

sys.path.insert(0, str(Path(__file__).parent))
import measure as M  # noqa: E402

GT = {0: "PP", 1: "PP", 2: "DF", 3: "RG", 4: "FC", 5: "DH", 6: "SH", 7: "MF", 8: "IF", 9: "FC"}
WEAK = ("FC", "DH", "SH")
FACET_OFFSET = -0.5  # the site model's col_hard_facet_offset
COLS = [c[0] for c in M.BURIED]


def layers(f):
    """One profile (surface first): the failed layer and every other weak piece, as rows of COLS, plus a failed flag."""
    from snowagent.lab.agents.common import hardness_from_density
    from snowagent.lab.services import instability as ins
    from snowagent.lab.services.column_stability import shear_strength, sk38

    p = pd.read_csv(f).sort_values("layer_top", ascending=False)
    dz = (p["layer_top"] - p["layer_bottom"]).to_numpy(float) / 100
    ok = dz > 0
    p, dz = p[ok], dz[ok]
    rho, age = p["rho_wl"].to_numpy(float), np.maximum(p["age_wl"].to_numpy(float), 0) * 24
    # five surface layers in the whole set carry no grain type: old new snow if light, else rounds
    gt = p["gt1"].fillna(pd.Series(np.where(rho < 180, 2, 3), index=p.index))
    cl = ["MFcr" if c == 1 else GT[int(g)] for g, c in zip(gt, p["crust"], strict=True)]
    fail = p["failure_layer"].to_numpy() == 1
    hard = np.clip([1.0 if k == "SH" else hardness_from_density(r) + (FACET_OFFSET if k in ("FC", "DH") else 0)
                    for k, r in zip(cl, rho, strict=True)], 1, 6)
    hard = np.where(np.array(cl) == "MFcr", np.maximum(hard, 4.0), hard)
    top = np.concatenate([[0], np.cumsum(dz)[:-1]])
    load = np.concatenate([[0], np.cumsum(rho * dz)[:-1]])
    sig = (np.cumsum(rho * dz) - 0.5 * rho * dz) * 9.81 / 1000 * np.cos(np.radians(38)) ** 2
    hs = float(dz.sum())
    tau = np.array([shear_strength(k, r, s, age_d=a / 24, depth_m=d, hs_m=hs, thick_m=z, temp_c=-4.0)[0]
                    for k, r, s, a, d, z in zip(cl, rho, sig, age, top, dz, strict=True)])
    sk = np.array(sk38(dz, rho, cl, age_h=age, temp_c=np.full(len(dz), -4.0)))
    gs, _ = ins.estimate_grains([ins.CARVER_KEY.get(k) for k in cl], age, None)
    rc = np.nan_to_num(ins.rc_flat(dz, rho, np.asarray(gs, float), tau), nan=2.0)
    ratio = (load + 0.5 * dz * rho) * 9.81 / 1000 * 0.62 / np.maximum(tau, 0.05)
    cl = np.array(cl)

    def row(j):
        ab, be = (top < top[j]) & (top >= top[j] - 0.3), (top > top[j]) & (top <= top[j] + 0.1)
        sh = np.average(hard[ab], weights=dz[ab]) if ab.any() else 1.0
        bh = np.average(hard[be], weights=dz[be]) if be.any() else 5.0
        v = {"slab_rho": load[j] / max(top[j], 0.01), "step_above": sh - hard[j], "step_below": bh - hard[j], "hard": hard[j],
             "ratio": ratio[j], "rc": rc[j], "dh": float(cl[j] == "DH"),
             "crust_below": float(np.isin(cl[be], ("MF", "IF", "MFcr")).any()), "sk": sk[j]}
        return [v[c] for c in COLS]

    out = []
    j = np.flatnonzero(fail)
    if not len(j):
        return None
    j = j[np.argmax(ratio[j])]
    if cl[j] not in WEAK or top[j] < 0.05:
        return None
    out.append(row(j))
    weak = np.isin(cl, WEAK) & (top >= 0.1)
    edge = np.flatnonzero(np.diff(np.concatenate([[0], weak.astype(int), [0]])))
    for a0, a1 in zip(edge[::2], edge[1::2], strict=True):  # same 15 cm pieces as features.py
        tp = top[a0:a1]
        for c0 in np.arange(tp[0], tp[-1] + 1e-6, 0.15):
            k = a0 + np.flatnonzero((tp >= c0) & (tp < c0 + 0.15))
            if len(k) and not fail[k].any() and abs(top[k] - top[j]).min() > 0.02:
                out.append(row(k[np.argmax(ratio[k])]))
    return np.array(out)


def load(d, name, folder):
    d = Path(d)
    p = pd.read_csv(d / f"properties_observed_and_simulated_{name}.csv").drop_duplicates("profID")
    X, pit, info = [], [], []
    for r in p.itertuples():
        x = layers(next(d.glob(f"sim/*/{folder}/{r.profID}.csv")))
        if x is None:
            continue
        pit += [len(info)] * len(x)
        X.append(x)
        t = pd.Timestamp(r.datetime)
        info.append((r.RB_class, r.similarity_obs_sim == 1, t.year + (t.month > 8), r.D_sl))
    X, pit = np.concatenate(X), np.array(pit)
    first = np.r_[True, np.diff(pit) > 0]
    cls, sim, win, dep = map(np.array, zip(*info, strict=True))
    return dict(X=X, pit=pit, first=first, cls=cls, sim=sim, win=win, depth=dep)


def structure(g, X):
    n = len(M.BURIED)
    w, v = np.asarray(g[:n]), 0.0
    for j, c in enumerate(M.BURIED):
        v = v + w[j] * M.ramp(X[:, j], c[1], c[3] + (c[4] - c[3]) * g[n + j], c[5])
    return v / (w.sum() + 1e-6)


def goals(x, D, use):
    """(1) weaker block-test class ranks above stronger, over all pit pairs of different class; (2) the failed layer's rank among
    its own pit's weak layers. 0.5 is a coin toss for both."""
    f = x[D["first"]]
    m = use & D["sim"]
    a, c = f[m], D["cls"][m]
    d = np.sign(a[:, None] - a[None, :])[c[:, None] < c[None, :]]
    rest = ~D["first"]
    q = D["pit"][rest]
    win = (f[q] > x[rest]) + 0.5 * (f[q] == x[rest])
    n = np.bincount(q, minlength=len(f))
    s = np.bincount(q, win, len(f)) / np.maximum(n, 1)
    return float((d.mean() + 1) / 2), float(s[(n > 0) & use].mean())


def evolve(a):
    D, use, seed, rounds, pop = a
    n = len(M.BURIED)
    rng = np.random.default_rng(seed)
    base = np.array([0.5] * n + [(c[2] - c[3]) / (c[4] - c[3]) for c in M.BURIED])
    fit = lambda g: np.mean(goals(structure(g, D["X"]), D, use)) - 0.02 * np.mean((g - base) ** 2)  # noqa: E731
    P = np.clip(base + rng.normal(0, 0.25, (pop, 2 * n)), 0, 1)
    P[0] = base
    F = np.array([fit(g) for g in P])
    for _ in range(rounds):
        best = P[np.argmax(F)].copy()
        for i in range(pop):
            r1, r2 = P[rng.integers(pop)], P[rng.integers(pop)]
            v = P[i] + rng.uniform(0.3, 0.9) * (best - P[i]) + rng.uniform(0.3, 0.9) * (r1 - r2)
            v = np.clip(np.where(rng.random(2 * n) < 0.7, v, P[i]), 0, 1)
            f = fit(v)
            if f >= F[i]:
                P[i], F[i] = v, f
    return P[np.argmax(F)].tolist()


if __name__ == "__main__":
    warnings.filterwarnings("ignore")
    dav, che = load(sys.argv[1], "dav", "DAV"), load(sys.argv[1], "swiss", "SWISS")
    for k, D in (("Davos", dav), ("rest of Switzerland", che)):
        print(k, len(D["cls"]), "pits with a facet, depth hoar or hoar failure;", int(D["sim"].sum()), "similar; other weak layers",
              int((~D["first"]).sum()), "; classes", np.unique(D["cls"][D["sim"]], return_counts=True))
    every = np.ones(len(dav["cls"]), bool)
    fold = pd.factorize(dav["win"], sort=True)[0] % 5
    jobs = [(dav, every, s, 60, 32) for s in range(3)] + [(dav, fold != k, s, 60, 32) for k in range(5) for s in range(3)]
    with ProcessPoolExecutor(4) as pool:
        G = list(pool.map(evolve, jobs))
    n, sk = len(M.BURIED), COLS.index("sk")
    base = np.array([0.5] * n + [(c[2] - c[3]) / (c[4] - c[3]) for c in M.BURIED])
    mean = lambda gs, X: np.mean([structure(g, X) for g in gs], 0)  # noqa: E731
    left = np.array([goals(mean(G[3 + 3 * k:6 + 3 * k], dav["X"]), dav, fold == k) for k in range(5)])
    size = np.bincount(fold)
    show = lambda k, v: print(f"{k:42s} unstable v stable {v[0]:.3f}   which layer failed {v[1]:.3f}")  # noqa: E731
    show("Davos, winters left out: learned", np.average(left, axis=0, weights=size))
    show("Davos, winters left out: skier index", np.average([goals(-dav["X"][:, sk], dav, fold == k) for k in range(5)], axis=0,
                                                            weights=size))
    show("Davos, learned and scored on the same pits", goals(mean(G[:3], dav["X"]), dav, every))
    e2 = np.ones(len(che["cls"]), bool)
    show("rest of Switzerland: learned", goals(mean(G[:3], che["X"]), che, e2))
    show("rest of Switzerland: published numbers", goals(structure(base, che["X"]), che, e2))
    show("rest of Switzerland: skier index", goals(-che["X"][:, sk], che, e2))
    for j, c in enumerate(M.BURIED):
        w = [g[j] for g in G[:3]]
        t = [c[3] + (c[4] - c[3]) * g[n + j] for g in G[:3]]
        print(f"   {c[0]:12s} weight {np.mean(w):.2f} ({min(w):.2f}-{max(w):.2f})  turning point {np.mean(t):7.2f}, published {c[2]}")
    Path(sys.argv[2]).write_text(json.dumps({"signs": COLS, "genes": G[:3], "source": "EnviDat 10.16904/envidat.351, Davos pits"}))
