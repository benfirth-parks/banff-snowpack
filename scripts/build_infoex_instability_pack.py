"""Public file for ``snowagent-infoex instability`` (ADR-886): what many possible sets of layer numbers say on every past winter day.
usage: python scripts/build_infoex_instability_pack.py F0_NPZ F1_NPZ MEASURE_DIR SWISS_JSON OUT_NPZ [--sets 800]

F0/F1: saved features of the instability measure (first and held-back spots); MEASURE_DIR: scripts/instability_measure of the branch that
holds them (its sign table and allowed ranges); SWISS_JSON: any file with the learned Swiss ``genes``, read only. Public weather and model
snow only: no InfoEx record is read or needed. Decision support research only, not an avalanche forecast."""
import json
import sys
from pathlib import Path

import numpy as np
from scipy.sparse import csr_matrix

SEED = 886
BINS_CM = np.round(10 * 1.32 ** np.arange(13))  # slab thickness steps, 10 to 280 cm
NEAR = 1.35                                    # a layer this many times off still counts as the one that broke
WX = ["hs", "h24", "h72", "w24", "w72", "w168", "vmax24", "drift72_3", "ta24", "dta", "tmax24", "sw24"]  # as in spring.py
LAST = 2021  # 2021-22: later winters are locked or blind, or not in the saved features


class Snow:
    """One set of spots: the buried layers of every spot and day, ready to be read with any set of numbers."""

    def __init__(self, f, M, LAYER, SPOT):
        z = np.load(f)
        S, L = z["S"], z["L"]
        if S[:, 0].max() > LAST:
            raise SystemExit("These features hold a winter that must stay out.")
        self.signs = [c for c in M.BURIED if c[0] in LAYER[:L.shape[1]] and c[0] != "sk"]
        self.days, day = np.unique(S[:, :2].astype(int), axis=0, return_inverse=True)
        day = day.ravel()
        self.nd, self.spots = len(self.days), np.bincount(day)
        self.wx = np.stack([np.bincount(day, S[:, SPOT.index(c)].astype(float)) / self.spots for c in WX], 1)
        depth = L[:, LAYER.index("depth")]
        L = L[(depth >= M.BAND["buried"][0]) & (depth <= M.BAND["buried"][1]) & (L[:, LAYER.index("wet")] < 1)]
        self.row = L[:, 0].astype(int)
        self.start = np.flatnonzero(np.r_[True, np.diff(self.row) > 0])
        self.day_of = day[self.row[self.start]]
        self.X = [L[:, LAYER.index(c[0])] for c in self.signs]
        self.cm = 100.0 * L[:, LAYER.index("depth")]
        self.ramp = M.ramp
        self._pairs(day)

    def _pairs(self, day):
        """Within a spot and day, every layer near a thickness against every layer that isn't: the weights of the depth credit."""
        n = np.diff(np.r_[self.start, len(self.row)])
        i = np.repeat(np.arange(len(self.row)), np.repeat(n, n))
        first = np.repeat(np.repeat(self.start, n), np.repeat(n, n))
        j = first + np.arange(len(i)) - np.repeat(np.cumsum(np.repeat(n, n)) - np.repeat(n, n), np.repeat(n, n))
        near = np.abs(np.log(self.cm[:, None] / BINS_CM)) <= np.log(NEAR)
        spot = np.repeat(np.arange(len(n)), n)[i]
        rr, cc, vv = [], [], []
        for b in range(len(BINS_CM)):
            k = np.flatnonzero(near[i, b] & ~near[j, b])
            per = np.bincount(spot[k], minlength=len(n))
            at = self.day_of * len(BINS_CM) + b
            usable = np.bincount(at[per > 0], minlength=self.nd * len(BINS_CM))
            rr.append(at[spot[k]])
            cc.append(k)
            vv.append(1.0 / per[spot[k]] / usable[at[spot[k]]])
        used, cc = np.unique(np.concatenate(cc), return_inverse=True)
        rr = np.concatenate(rr)
        self.i, self.j = i[used], j[used]
        shape = (self.nd * len(BINS_CM), len(used))
        self.A = csr_matrix((np.concatenate(vv).astype("f4"), (rr, cc)), shape)
        self.known = np.bincount(rr, minlength=shape[0]) > 0

    def layers(self, g):
        """Structure (0-1) of every layer; ``g``: weights, then turning points as 0-1 inside the allowed range."""
        n, v = len(self.signs), 0.0
        for k, c in enumerate(self.signs):
            if g[k] > 1e-3:
                v = v + g[k] * self.ramp(self.X[k], c[1], c[3] + (c[4] - c[3]) * g[n + k], c[5]).astype("f4")
        return v / (np.sum(g[:n]) + 1e-6)

    def day_number(self, s):
        """Worst layer per spot, plain average over the spots: as in the fixed version."""
        return np.bincount(self.day_of, np.maximum.reduceat(s, self.start), self.nd) / self.spots

    def credit(self, s):
        """Per day and thickness step: how often the layer at that depth ranks above the spot's other layers (0.5 = no better than luck)."""
        d = s[self.i] - s[self.j]
        c = self.A @ ((d > 1e-6) + 0.5 * (np.abs(d) <= 1e-6)).astype("f4")
        return np.where(self.known, c, np.nan).reshape(self.nd, -1)


def swiss_genes(genes, all_signs, signs):
    """The learned sets without the signs the saved features lack (the skier index: under 1% of the weight)."""
    k = [i for i, c in enumerate(all_signs) if c in signs]
    n = len(all_signs)
    return [np.r_[np.array(g)[k], np.array(g)[[n + i for i in k]]] for g in genes]


def sets(n, count, swiss, rng):
    """Possible sets of numbers: a few signs carry most of the weight, turning points anywhere in range, then drawn part of the way to the Swiss
    numbers. Returned with that share of the way (1 = the Swiss numbers)."""
    out, close = [], []
    for _ in range(count):
        w = rng.gamma(0.5, size=n)
        g = np.r_[w / w.max(), rng.random(n)]
        a = rng.random()
        s = swiss[rng.integers(len(swiss))]
        out.append(a * s + (1 - a) * g)
        close.append(a)
    return np.array(out), np.array(close)


def tools(folder):
    sys.path.insert(0, str(folder))
    import features
    import measure
    return measure, features.LAYER, features.SPOT


def main():
    f0, f1, folder, sj, out = sys.argv[1:6]
    count = int(sys.argv[sys.argv.index("--sets") + 1]) if "--sets" in sys.argv else 800
    M, LAYER, SPOT = tools(folder)
    a, b = (Snow(f, M, LAYER, SPOT) for f in (f0, f1))
    if not np.array_equal(a.days, b.days):
        raise SystemExit("The two sets of spots do not cover the same days.")
    names = [c[0] for c in a.signs]
    sw = swiss_genes(json.loads(Path(sj).read_text())["genes"], [c[0] for c in M.BURIED], names)
    G, close = sets(len(names), count, sw, np.random.default_rng(SEED))
    num, held, cred = [], [], []
    for g in [*sw, *G]:
        s = a.layers(g)
        num.append(a.day_number(s))
        cred.append(a.credit(s))
        held.append(b.day_number(b.layers(g)))
    k = len(sw)

    def lead(x):  # the Swiss number is the average of its sets, as in the fixed version
        return np.concatenate([np.mean(x[:k], 0, keepdims=True), x[k:]])

    num, held, cred = (lead(np.array(x)) for x in (num, held, cred))
    byte = np.where(np.isnan(cred), 255, np.round(np.nan_to_num(cred) * 250)).astype("u1")
    np.savez_compressed(out, format=1, days=a.days.astype("i2"), wx=a.wx.astype("f4"), number=num.astype("f4"), held=held.astype("f4"), credit=byte,
                        bins_cm=BINS_CM, close=np.r_[1.0, close], sets=np.concatenate([np.mean(sw, 0, keepdims=True), G]).astype("f4"),
                        signs=np.array(names), ranges=np.array([[c[3], c[4]] for c in a.signs]))
    print(len(num), "sets,", a.nd, "days,", names, f"{Path(out).stat().st_size / 1e6:.1f} MB")


if __name__ == "__main__":
    main()
