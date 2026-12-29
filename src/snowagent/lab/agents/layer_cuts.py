"""ADR-790: the drawn layers chosen as one best set of cuts, priced by how thick real layers usually are.

The column's thin elements are drawn as pit-like layers. Instead of joining neighbours step by step, every set of cuts
is weighed at once (dynamic programming, exact) and the cheapest is drawn. A drawn layer costs

    sum over its elements of thickness x (grain mismatch + ``hard`` x (hardness gap / 2)^2) + ``price`` + ``odds`` x z^2 / 2

in metres. Grain mismatch: 0 the same class, 0.5 a neighbour on the usual path (new snow, fragments, rounds, facets, depth
hoar; loose melt forms and crusts), otherwise 1. z: how unusual the layer's log thickness is for its grain class, its
depth in the pack and the snow depth, from pits of past winters (``config/layer_thickness_odds.json``, per area; ``SNOWAGENT_LAYER_ODDS``
names another file, for a check that leaves winters out). Surface hoar is never joined with anything else.

The gene ``col_layer_cuts`` (default off) replaces the element, facet, melt, base, thin and late/deep joins. The prices were picked
leave-one-winter-out on open winters, apart for runs with and without a start pit.

ADR-900 (``Naming``, off unless ``proc_grain_blend`` is ``v1-cuts``): names and cuts are chosen in the same search. The
second opinion acts on the elements first, and the mismatch of a plain element is ``SHARE`` x the mismatch expected from the
grain blend's shares at its height plus (1 - ``SHARE``) x its own. A layer may then take a bulk type none of its elements has.

ADR-961: with the gene ``col_crust_price_m`` above 0 a melt-freeze crust costs that much more than another layer, in runs from a
start pit and not at Parker Ridge. Priced like any other layer, thin crusts of a spring pit were drawn far more often than
observers draw them.
"""

from __future__ import annotations

import hashlib
import json
import math
import os
from dataclasses import dataclass
from functools import lru_cache
from pathlib import Path

import numpy as np

ODDS_FILE = Path(__file__).resolve().parents[4] / "config" / "layer_thickness_odds.json"
KINDS = ("PP", "DF", "RG", "FC", "DH", "SH", "MF", "IF", "MFcr", "other")
SH = KINDS.index("SH")
CRUST = KINDS.index("MFcr")
NEAR = {("PP", "DF"), ("DF", "RG"), ("RG", "FC"), ("FC", "DH"), ("MF", "MFcr")}
MISMATCH = np.array(
    [
        [
            0.0 if a == b else 0.5 if (a, b) in NEAR or (b, a) in NEAR else 1.0
            for b in KINDS
        ]
        for a in KINDS
    ]
)
# metres: price of a layer, weight of the thickness odds; weight of the hardness gap
PRICES = {
    "weather": {"price": 0.01, "odds": 0.01, "hard": 2.0},
    "pit": {"price": 0.005, "odds": 0.01, "hard": 1.0},
}


SHARE = 0.8  # weight of the network's shares against the column's own grain (ADR-900)
BULK_KINDS = [KINDS.index(k) for k in ("PP", "DF", "RG", "FC", "DH", "MF")]  # the order of grain_blend.BULK


@dataclass
class Naming:
    """What the search needs to name layers as well as cut them (ADR-900). ``shares``: grain blend shares (bands from the
    ground up, bulk types). ``faceted``: relative depths (top, bottom) of the elements the weather-only column has as
    facets or depth hoar, None without a start pit or second opinion; ``frac`` and ``classes`` as in ADR-278. ``draw``
    fills ``not_weak``: the drawn layers that are second-opinion facets, not weak layers."""

    shares: np.ndarray
    faceted: np.ndarray | None = None
    frac: float = 0.5
    classes: tuple[str, ...] = ()
    not_weak: set[int] | None = None

    def second(self, grain: str | None, top: float, bottom: float) -> bool:
        if self.faceted is None or not grain or grain.startswith("MFcr") or grain[:2] not in self.classes:
            return False
        o = np.minimum(bottom, self.faceted[:, 1]) - np.maximum(top, self.faceted[:, 0])
        return float(np.maximum(o, 0.0).sum()) >= self.frac * (bottom - top)


def kind(grain: str | None) -> int:
    g = grain or ""
    if g.startswith("MFcr"):
        return KINDS.index("MFcr")
    return KINDS.index(g[:2]) if g[:2] in KINDS else KINDS.index("other")


def odds_file() -> Path:
    return Path(os.environ.get("SNOWAGENT_LAYER_ODDS") or ODDS_FILE)


def odds_hash() -> str:
    """sha256 (16 hex) of the odds file in use, '' when there is none."""
    f = odds_file()
    return hashlib.sha256(f.read_bytes()).hexdigest()[:16] if f.is_file() else ""


@lru_cache(maxsize=64)
def _load(path: str, mtime: int) -> dict[str, np.ndarray]:
    d = json.loads(Path(path).read_text())["areas"]
    return {a: np.array([d[a][k] for k in KINDS], dtype=float) for a in d}


def odds(plot: str) -> np.ndarray:
    """One row per kind: ln thickness = a + b x relative mid depth + c x ln snow depth, and its spread."""
    f = odds_file()
    if not f.is_file():
        raise ValueError(f"col_layer_cuts is on but {f} is missing")
    return _load(str(f), f.stat().st_mtime_ns)["parker" if plot == "PARK" else "banff"]


def best_cuts(
    top,
    bottom,
    hard,
    kinds,
    hs: float,
    table: np.ndarray,
    price: float,
    odds: float,
    hard_weight: float,
    shares: np.ndarray | None = None,
    crust: float = 0.0,
) -> list[tuple[int, int, int]]:
    """The cheapest layers as (first element, one past the last, kind), surface first. ``shares``: ADR-900, bands from the
    ground up; plain elements then also count as every bulk kind. ``crust``: ADR-961, what a crust costs on top of ``price``."""
    n = len(kinds)
    if n == 0:
        return []
    d = np.asarray(bottom, float) - np.asarray(top, float)
    h, k = np.asarray(hard, float), np.asarray(kinds, int)
    z = np.r_[float(top[0]), np.asarray(bottom, float)]

    def cum(x: np.ndarray) -> np.ndarray:
        return np.concatenate([np.zeros((1, *x.shape[1:])), np.cumsum(x, axis=0)])

    own = MISMATCH[k]
    holds = k[:, None] == np.arange(len(KINDS))
    if shares is not None:
        height = 1.0 - (np.asarray(top, float) + np.asarray(bottom, float)) / 2.0 / hs
        band = np.clip((height * len(shares)).astype(int), 0, len(shares) - 1)
        plain = np.isin(k, BULK_KINDS)
        net = np.asarray(shares, float)[band] @ MISMATCH[BULK_KINDS]
        own = np.where(plain[:, None], (1.0 - SHARE) * own + SHARE * net, own)
        holds = holds | (plain[:, None] & np.isin(np.arange(len(KINDS)), BULK_KINDS))
    w, wh, whh, mm = cum(d), cum(d * h), cum(d * h * h), cum(d[:, None] * own)
    hoar, lhs = cum((k == SH).astype(float)), math.log(hs)
    count = cum(holds.astype(float))
    use = np.array([q for q in range(len(KINDS)) if q != SH and holds[:, q].any()], int)
    cost, back, pick = (
        np.full(n + 1, np.inf),
        np.zeros(n + 1, int),
        np.zeros(n + 1, int),
    )
    cost[0] = 0.0
    for j in range(1, n + 1):
        i = np.arange(j)
        dw = w[j] - w[i]
        gap = np.maximum(whh[j] - whh[i] - (wh[j] - wh[i]) ** 2 / dw, 0.0)
        c = cost[i] + price + hard_weight * gap / 4.0
        nh = hoar[j] - hoar[i]
        kk = np.full(j, SH)
        body = np.full(j, np.inf)
        if len(use):
            lt, x = np.log(z[j] - z[i]), (z[i] + z[j]) / 2.0 / hs
            u = (
                lt[:, None]
                - table[use, 0]
                - np.outer(x, table[use, 1])
                - table[use, 2] * lhs
            ) / table[use, 3]
            v = mm[j][use] - mm[i][:, use] + odds * u * u / 2.0
            if crust:
                v = v + crust * (use == CRUST)
            v = np.where(
                count[j][use] > count[i][:, use], v, np.inf
            )  # only a kind that is in the layer
            b = v.argmin(axis=1)
            body, kk = v[i, b], use[b]
        body = np.where(nh == 0, body, np.where(nh == j - i, 0.0, np.inf))
        kk = np.where(nh == 0, kk, SH)
        t = c + body
        a = int(j - 1 - np.argmin(t[::-1]))  # a tie goes to the thinner layer
        cost[j], back[j], pick[j] = t[a], a, kk[a]
    out, j = [], n
    while j > 0:
        out.append((int(back[j]), j, int(pick[j])))
        j = int(back[j])
    return out[::-1]


def draw(
    layers: list,
    hs: float,
    nopit: bool,
    plot: str,
    naming: Naming | None = None,
    crust: float = 0.0,
) -> list:
    """The column's elements (``EngineLayer``, surface first) as the best set of drawn layers. Each takes the grain of its
    thickest element among those of the chosen kind and most common concern class, thickness-weighted hardness and density.
    ``crust``: the gene ``col_crust_price_m`` (ADR-961), used only from a start pit and not at Parker Ridge."""
    from snowagent.lab.ingest.mapping import critical_class

    els = [x for x in layers if x.bottom_depth_m - x.top_depth_m > 0]
    if not els or hs <= 0:
        return els
    second = set()
    if naming is not None:
        naming.not_weak = set()
        second = {
            i
            for i, x in enumerate(els)
            if naming.second(x.grain, x.top_depth_m / hs, x.bottom_depth_m / hs)
        }
        els = [
            x.model_copy(update={"grain": "FCxr"}) if i in second else x
            for i, x in enumerate(els)
        ]
    ks = [kind(x.grain) for x in els]
    th = np.array([x.bottom_depth_m - x.top_depth_m for x in els])
    p = PRICES["weather" if nopit else "pit"]

    def concern(i: int) -> str:
        if i in second:  # ADR-278: faceted snow, not a weak layer
            return "other"
        return critical_class(els[i].grain or "UNKNOWN")[0].value

    out = []
    for a, b, q in best_cuts(
        [x.top_depth_m for x in els],
        [x.bottom_depth_m for x in els],
        [x.hardness_index for x in els],
        ks,
        hs,
        odds(plot),
        p["price"],
        p["odds"],
        p["hard"],
        naming.shares if naming is not None else None,
        0.0 if nopit or plot == "PARK" else crust,
    ):
        same = [i for i in range(a, b) if ks[i] == q]
        share: dict[str, float] = {}
        for i in same:
            c = concern(i)
            share[c] = share.get(c, 0.0) + th[i]
        if same:
            cls = max(share, key=lambda c: share[c])
            rep = max((i for i in same if concern(i) == cls), key=lambda i: th[i])
            grain = els[rep].grain
            if rep in second and naming is not None:
                naming.not_weak.add(len(out))
        else:  # named by the network (ADR-900)
            grain = KINDS[q]
        t = th[a:b] / th[a:b].sum()
        out.append(
            els[a].model_copy(
                update={
                    "bottom_depth_m": els[b - 1].bottom_depth_m,
                    "grain": grain,
                    "hardness_index": float(t @ [x.hardness_index for x in els[a:b]]),
                    "density_kg_m3": float(t @ [x.density_kg_m3 for x in els[a:b]]),
                }
            )
        )
    return out


__all__ = ["Naming", "best_cuts", "draw", "kind", "odds", "odds_file", "odds_hash"]
