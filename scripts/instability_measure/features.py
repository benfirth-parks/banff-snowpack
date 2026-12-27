"""Step 3: one row per spot and day (storm snow and weather) and one row per buried weak layer, from columns.py's files.
usage: python features.py COLS_DIR OUT_NPZ [--workers 3] [--repeat 0]"""
import os
import sys
from concurrent.futures import ProcessPoolExecutor
from pathlib import Path

import numpy as np

DAY, TOP, DZ, RHO, HARD, LOAD, AGE, T, GBAR, CLS, TAU, SK, RC, PU, WET = range(15)
FC, DH, SH, MF, MFCR = 3, 4, 5, 6, 8
MAXAGE = float(os.environ.get("HOAR_MAX_AGE_D", 1e9)) * 24  # hours; older surface hoar is not read as weak
SPOT = ["season", "day", "spot", "hs", "h24", "h72", "load72", "rho72", "rho_top", "weak_ratio", "inversion", "pen",
        "w24", "w72", "w168", "vmax24", "drift24_4", "drift72_4", "drift24_3", "drift72_3", "ta24", "dta", "tmax24", "sw24",
        "rh24", "pu_max", "sk_min", "rate6", "early", "t_new", "loose"]
LAYER = ["row", "depth", "thick", "hard", "slab_rho", "slab_hard", "step_above", "step_below", "crust_below", "age", "tau",
         "ratio", "rc", "pu", "gbar", "load", "dh", "wet", "sk", "sh"]


def one(a):
    f, si = a
    z = np.load(f)
    el, t = z["el"], z["t"]
    y = int(f.stem.rsplit("_", 1)[1])
    ta, vw, sw, rh = z["ta"], z["vw"], z["sw"], z["rh"]
    snow = z["psum"] * np.clip((2.0 - ta) / 2.0, 0, 1)
    cum = lambda x: np.concatenate([[0.0], np.cumsum(np.nan_to_num(x.astype(float)))])  # noqa: E731, B023
    cs, ct, csw, crh = cum(snow), cum(ta), cum(sw), cum(rh)
    dr = {v: cum(np.clip(vw - v, 0, None) ** 2) for v in (3.0, 4.0)}
    ix = {int(d): n for d, n in zip(*np.unique(el[:, DAY], return_index=True), strict=False)}
    ends = np.append(np.sort(np.array(list(ix.values()))), len(el))
    S, L = [], []
    first = int(np.flatnonzero(t >= 24 * 47)[0])  # 1 November
    for n, d in enumerate(sorted(ix)):
        e = el[ends[n]:ends[n + 1]].astype(float)
        i = min(int(np.searchsorted(t, d * 24 + 18)) + 1, len(t))
        w = lambda c, h, h0=0, i=i: c[i - h0] - c[max(i - h0 - h, 0)]  # noqa: E731, B023
        hs = e[:, DZ].sum()
        new = lambda h, e=e: (e[:, AGE] <= h) & (e[:, CLS] <= 2)  # noqa: E731, B023
        n24, n72 = new(24), new(72)
        h24, h72 = e[n24, DZ].sum(), e[n72, DZ].sum()
        m72 = (e[n72, DZ] * e[n72, RHO]).sum()
        stress = (e[:, LOAD] + 0.5 * e[:, DZ] * e[:, RHO]) * 9.81 / 1000 * 0.62
        ratio = stress / np.maximum(e[:, TAU], 0.05)
        # penetration: mean density of the top 30 cm (Jamieson and Johnston 1998)
        top30 = e[:, TOP] < 0.3
        r30 = (e[top30, DZ] * e[top30, RHO]).sum() / max(e[top30, DZ].sum(), 1e-6)
        pen = min(34.6 / max(r30, 40), hs)
        inv = 0.0
        if n72.sum() > 1:
            r = e[n72, RHO]
            inv = float(np.max(np.maximum.accumulate(r) - r))  # denser snow over lighter
        near = (e[:, TOP] <= h72 + 0.02) & (e[:, TOP] > 0.05)
        below = e[:, TOP] >= pen
        loose = min(((e[:, DZ] * (e[:, RHO] < 180) * (np.cumsum(e[:, RHO] >= 180) == 0)).sum()), 0.6)
        row = len(S)
        S.append([y, d, si, hs, h24, h72, w(cs, 72), m72 / h72 if h72 > 0.01 else 300.0,
                  e[0, RHO], ratio[near].max() if near.any() else 0.0, inv, pen,
                  w(cs, 24), w(cs, 72), w(cs, 168), vw[max(i - 24, 0):i].max(), w(dr[4.0], 24), w(dr[4.0], 72), w(dr[3.0], 24),
                  w(dr[3.0], 72), w(ct, 24) / 24, w(ct, 24) / 24 - w(ct, 72, 24) / 72, ta[max(i - 24, 0):i].max(),
                  w(csw, 24) / 24, w(crh, 24) / 24, np.nanmax(e[below, PU]) if below.any() and np.isfinite(e[below, PU]).any() else 0.0,
                  np.nanmin(e[e[:, TOP] >= pen + 0.1, SK]) if (e[:, TOP] >= pen + 0.1).any() else 6.0,
                  np.diff(cs[max(i - 24, 0):i + 1:6]).max() if i > 30 else 0.0, cs[min(i, first + 24 * 61)] - cs[first],
                  ta[max(i - 72, 0):i][snow[max(i - 72, 0):i] > 0.05].mean() if (snow[max(i - 72, 0):i] > 0.05).any() else 0.0,
                  loose])
        weak = np.isin(e[:, CLS], (FC, DH, SH)) & (e[:, TOP] >= 0.1) & ~((e[:, CLS] == SH) & (e[:, AGE] > MAXAGE))
        edge = np.flatnonzero(np.diff(np.concatenate([[0], weak.astype(int), [0]])))
        for a0, a1 in zip(edge[::2], edge[1::2], strict=False):
            # a thick faceted run is cut into 15 cm pieces, each read at its weakest element
            tp = e[a0:a1, TOP]
            for c0 in np.arange(tp[0], tp[-1] + 1e-6, 0.15):
                k = a0 + np.flatnonzero((tp >= c0) & (tp < c0 + 0.15))
                if not len(k):
                    continue
                j = k[np.argmax(ratio[k])]
                if e[j, TOP] > 2.5:
                    continue
                ab = (e[:, TOP] < e[j, TOP]) & (e[:, TOP] >= e[j, TOP] - 0.3)
                be = (e[:, TOP] > e[j, TOP]) & (e[:, TOP] <= e[j, TOP] + 0.1)
                sh = np.average(e[ab, HARD], weights=e[ab, DZ])
                bh = np.average(e[be, HARD], weights=e[be, DZ]) if be.any() else 5.0
                L.append([row, e[j, TOP], e[k, DZ].sum(), e[j, HARD], e[j, LOAD] / max(e[j, TOP], 0.01), sh, sh - e[j, HARD],
                          bh - e[j, HARD], float((e[be, CLS] >= MF).any()), e[j, AGE] / 24, e[j, TAU], ratio[j],
                          e[j, RC] if np.isfinite(e[j, RC]) else 2.0, np.nan_to_num(e[j, PU]), e[j, GBAR], e[j, LOAD],
                          float(e[j, CLS] == DH), e[j, WET],
                          e[j, SK], float((e[k, CLS] == SH).any())])
    return np.array(S, "f4"), np.array(L, "f4").reshape(-1, len(LAYER))


def main():
    arg = lambda k, d: sys.argv[sys.argv.index(k) + 1] if k in sys.argv else d  # noqa: E731, B023
    fs = sorted(f for f in Path(sys.argv[1]).glob("*.npz") if not f.name.endswith(".tmp.npz"))
    rep = arg("--repeat", None)
    if rep is not None:
        fs = [f for f in fs if f.stem.rsplit("_", 1)[0].endswith("-" + rep)]
    names = sorted({f.stem.rsplit("_", 1)[0] for f in fs})
    S, L, off = [], [], 0
    with ProcessPoolExecutor(int(arg("--workers", 3))) as pool:
        for s, la in pool.map(one, [(f, names.index(f.stem.rsplit("_", 1)[0])) for f in fs], chunksize=4):
            la[:, 0] += off
            off += len(s)
            S.append(s)
            L.append(la)
    L = np.concatenate(L).astype("f8")  # row numbers need more than f4 holds past 16 million; safe either way
    np.savez(sys.argv[2], S=np.concatenate(S), L=L.astype("f4") if off < 1 << 24 else L, spots=np.array(names))
    print(len(fs), "files,", off, "spot-days,", len(L), "weak layers")


if __name__ == "__main__":
    main()
