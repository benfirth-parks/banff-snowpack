"""The measure itself. Three parts, each a short list of signs taken from the research. A sign is a ramp from 0 to 1 around
a turning point; its direction is fixed by the papers, only its weight and turning point can evolve.

A layer part (persistent, deep): for every buried weak layer, structure (weighted mean of its signs) times what is pushing it
(weighted mean of the trigger signs, never below a floor), worst layer per spot. The storm part: three sub-parts from the storm
snow and the weather, joined as "any of them". A region number = power mean over the spots, so a few bad slopes count more
or less as evolution decides."""
from __future__ import annotations

import numpy as np

try:
    from .features import LAYER, SPOT
except ImportError:
    from features import LAYER, SPOT

S_, L_ = {k: i for i, k in enumerate(SPOT)}, {k: i for i, k in enumerate(LAYER)}
# sign: (column, direction, published or textbook turning point, low, high, width of the ramp, source)
STORM = {
    "storm_slab": [
        ("h72", +1, 0.30, 0.10, 0.60, 0.20, "3-day new snow (Mayer 2023; Horton 2020)"),
        ("h24", +1, 0.12, 0.05, 0.35, 0.10, "24 h new snow 12 cm (Mayer 2023)"),
        ("rho72", +1, 113, 80, 160, 40, "slab over 113 kg/m3 (Horton 2020)"),
        ("weak_ratio", +1, 0.50, 0.15, 1.0, 0.3, "stress over strength in the storm snow (Conway and Wilbour 1999)"),
        ("rate6", +1, 4.0, 1.0, 12.0, 4.0, "loading rate"),
        ("inversion", +1, 25, 5, 80, 25, "denser snow over lighter"),
        ("dta", +1, 3.0, -2.0, 10.0, 4.0, "warming during the storm"),
    ],
    "wind_slab": [
        ("drift24_3", +1, 20, 2, 80, 20, "wind over the drift threshold, 24 h (de Leeuw 2023)"),
        ("drift72_3", +1, 50, 5, 200, 50, "same, 3 days"),
        ("vmax24", +1, 4.0, 2.5, 7.0, 1.5, "strongest wind"),
        ("loose", +1, 0.10, 0.02, 0.35, 0.10, "loose snow left to move"),
        ("w168", +1, 12, 3, 40, 12, "a week's new snow"),
        ("tmax24", -1, -9.0, -18.0, 0.0, 6.0, "colder than -9 C (Horton 2020)"),
    ],
    "dry_loose": [
        ("pen", +1, 0.18, 0.12, 0.45, 0.10, "ski depth over 18 cm (Horton 2020)"),
        ("rho72", -1, 139, 70, 180, 40, "slab lighter than 139 kg/m3 (Horton 2020)"),
        ("h72", +1, 0.15, 0.05, 0.40, 0.15, "new snow"),
        ("ta24", -1, -8.0, -20.0, 0.0, 6.0, "cold keeps it loose"),
        ("vmax24", -1, 4.0, 2.5, 7.0, 1.5, "little wind"),
        ("sw24", +1, 90, 30, 250, 60, "sun on new snow"),
    ],
}
STRUCT = [
    ("slab_rho", +1, 214, 140, 300, 60, "slab over 214 kg/m3 (Horton 2020)"),
    ("step_above", +1, 0.7, -0.5, 1.7, 1.0, "softer than the slab (Schweizer and Jamieson 2007)"),
    ("step_below", +1, 1.0, 0.0, 2.0, 1.0, "softer than the bed (Schweizer and Jamieson 2007; Conlan and Jamieson 2017)"),
    ("hard", -1, 2.7, 1.5, 4.5, 1.0, "soft layer, 1 finger minus or less (Schweizer and Jamieson 2007)"),
    ("ratio", +1, 0.6, 0.2, 1.2, 0.4, "stress over strength"),
    ("rc", -1, 0.42, 0.2, 1.0, 0.3, "critical crack 42 cm or less (Reuter 2022; Perfler 2023)"),
    ("dh", +1, 0.5, 0.49, 0.51, 1.0, "depth hoar"),
    ("crust_below", +1, 0.5, 0.49, 0.51, 1.0, "crust or ice underneath (Conlan and Jamieson 2017)"),
]
PERS = STRUCT + [("age", -1, 30, 10, 90, 20, "young layer (Horton 2020)")]
DEEP = STRUCT + [("depth", +1, 0.8, 0.6, 1.4, 0.3, "80 cm down or more (Conlan and Jamieson 2017)")]
# round two: structure alone, learned from Swiss pits (swiss.py), with the skier index added
BURIED = STRUCT + [("sk", -1, 1.0, 0.4, 2.0, 0.5, "skier index near or below 1 (Foehn 1987; Jamieson and Johnston 1998)")]
TRIG = [
    ("w24", +1, 12, 4, 30, 10, "24 h load (Conlan and Jamieson 2016)"),
    ("w72", +1, 25, 8, 60, 20, "3-day load (Conlan and Jamieson 2016)"),
    ("w168", +1, 40, 12, 90, 30, "7-day load (Marienthal 2015)"),
    ("drift72_3", +1, 50, 5, 200, 50, "wind loading (Conlan and Jamieson 2016)"),
    ("dta", +1, 5.0, 0.0, 12.0, 5.0, "warming (Conlan and Jamieson 2016; Marienthal 2015)"),
    ("tmax24", +1, 0.0, -8.0, 6.0, 5.0, "thaw (Marienthal 2015)"),
    ("early", -1, 130, 50, 250, 80, "thin early winter (Marienthal 2015)"),
]
BAND = {"persistent": (0.15, 1.0), "deep": (0.6, 2.5), "buried": (0.15, 2.5)}  # where each part looks for its layer (m below the surface)


def ramp(x, d, t, w):
    return np.clip(0.5 + d * (x - t) / (2 * w), 0.0, 1.0)


class Part:
    """One part: its genes (weights 0-1, turning points as 0-1 inside the allowed range) and how to read a day."""

    def __init__(self, name, S, L, day_of, n_days, n_spots):
        self.name, self.day_of, self.n_days, self.n_spots = name, day_of, n_days, n_spots
        if name in STORM or name == "storm":
            self.groups = [(k, STORM[k]) for k in (STORM if name == "storm" else [name])]
            self.X = [np.stack([S[:, S_[c[0]]] for c in signs], 1) for _, signs in self.groups]
        else:
            lo, hi = BAND[name]
            keep = (L[:, L_["depth"]] >= lo) & (L[:, L_["depth"]] <= hi) & (L[:, L_["wet"]] < 1)
            L = L[keep]
            self.row = L[:, 0].astype(int)
            signs = PERS if name == "persistent" else DEEP
            self.groups = [("structure", signs), ("trigger", TRIG)]
            self.X = [np.stack([L[:, L_[c[0]]] for c in signs], 1), np.stack([S[:, S_[c[0]]] for c in TRIG], 1)]
            self.starts = np.flatnonzero(np.r_[True, np.diff(self.row) > 0])
            self.urow = self.row[self.starts]
            self.depth = L[:, L_["depth"]]
        self.n_rows = len(S)
        self.signs = [c for _, g in self.groups for c in g]
        self.n = len(self.signs)
        self.extra = len(self.groups) if name == "storm" else (0 if name in STORM else 1)
        self.dim = 2 * self.n + self.extra + 1

    def published(self):
        t = [(c[2] - c[3]) / (c[4] - c[3]) for c in self.signs]
        return np.array([0.5] * self.n + t + [0.8] * self.extra + [0.25])

    def turning(self, g):
        return [c[3] + (c[4] - c[3]) * v for c, v in zip(self.signs, g[self.n:2 * self.n], strict=False)]

    def spots(self, g):
        w, t = np.asarray(g[:self.n]), self.turning(g)
        out, k = [], 0
        for X, (_, signs) in zip(self.X, self.groups, strict=False):
            v, tot = 0.0, w[k:k + len(signs)].sum() + 1e-6
            for j, c in enumerate(signs):
                if w[k + j] > 1e-3:
                    v = v + w[k + j] * ramp(X[:, j], c[1], t[k + j], c[5])
            out.append(np.broadcast_to(v / tot, (len(X),)))
            k += len(signs)
        ex = g[2 * self.n:2 * self.n + self.extra]
        if self.name == "storm":
            return 1 - np.prod([1 - e * o ** 2 for e, o in zip(ex, out, strict=False)], axis=0)
        if self.name in STORM:
            return out[0]
        worst = np.zeros(self.n_rows)
        worst[self.urow] = np.maximum.reduceat(out[0], self.starts)
        self.last_struct = out[0]
        return worst * (ex[0] + (1 - ex[0]) * out[1])

    def days(self, g):
        p = 0.5 * 32 ** g[-1]  # power mean from 0.5 (every slope counts) to 16 (the worst slopes decide)
        s = np.maximum(self.spots(g), 1e-6) ** p
        return (np.bincount(self.day_of, s, self.n_days) / np.maximum(np.bincount(self.day_of, minlength=self.n_days), 1)) ** (1 / p)


def auc(x, y):
    n1 = int(y.sum())
    n0 = len(y) - n1
    if not n1 or not n0:
        return np.nan
    u, inv, cnt = np.unique(x, return_inverse=True, return_counts=True)
    r = np.cumsum(cnt) - (cnt - 1) / 2
    return (r[inv][y].sum() - n1 * (n1 + 1) / 2) / (n1 * n0)


def score(x, keys, winter, use):
    """keys: list of (y bool, known bool). Half over all the days, half within each winter; averaged over the keys."""
    out = []
    for y, known in keys:
        m = use & known
        a = auc(x[m], y[m])
        num = den = 0.0
        for w in np.unique(winter[m]):
            q = m & (winter == w)
            n = y[q].sum() * (~y[q]).sum()
            if n:
                k = np.sqrt(n)
                num += k * auc(x[q], y[q])
                den += k
        out.append(0.5 * a + 0.5 * (num / den if den else a))
    return float(np.mean(out))
