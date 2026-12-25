"""Is a recorded weak layer still there in the model when the crews call it active? (twelfth list ideas 29 to 31, ADR-862)

``score`` takes the place of ``train.record_score`` for a training that uses this rule. The days a layer is recorded as active
count apart for the first two weeks after burial, for 20 to 50 days after it, and for layers that woke up again after going
dormant. The credit the model would get for the same layer moved some weeks away is taken off, so weak snow everywhere earns
nothing. A layer the records don't name is never held against the model, and a dormant layer that stays dormant is not scored.
"""

from __future__ import annotations

import datetime as dt
from collections import defaultdict
from dataclasses import dataclass, field

import numpy as np
import pandas as pd

from snowagent.infoex import train
from snowagent.infoex.checks import infoex_layers
from snowagent.infoex.guard import VaultError
from snowagent.infoex.match import place
from snowagent.infoex.settings import Settings

HALF_DAYS, FAR_DAYS = 7, 21     # credit for a burial date this far off is halved, and gone
STAY_DAYS = 2                   # a model layer missed for this long is still there
SHIFTS = (-56, -42, -28, 28, 42, 56)
SNOW_CM = 20.0                  # a moved layer needs this much snow on the ground when it is buried
YOUNG, MIDDLE = (0, 14), (20, 50)
MIN_PART = 10                   # layers a part needs
MIN_LAYERS, MIN_WINTERS = 15, 5  # fewer than this cannot steer a training


@dataclass
class Lives(train.Observed):
    """``life``: (plot, winter) -> (burial date, grain family, ((day, "active" or "dormant"), ...)) per layer."""
    life: dict[tuple[str, str], list[tuple]] = field(default_factory=dict)


def states(history: list[tuple]) -> tuple[tuple[dt.date, str], ...]:
    """One state a day from a layer's entries; entries without a status are left out, and active wins over dormant."""
    out: dict[dt.date, str] = {}
    for d, state, *_ in history:
        if state and out.get(d) != "active":
            out[d] = state
    return tuple(sorted(out.items()))


def observed(data: dict[str, pd.DataFrame], st: Settings) -> Lives:
    """The records of ``train.observed``, unnamed layers dated (ADR-795), with each layer's states. Open winters only."""
    base = train.observed(data, st, join=True)
    life: dict = defaultdict(list)
    lay = infoex_layers(data["pwl"], True) if "pwl" in data else pd.DataFrame()
    if not lay.empty:
        for r in place(lay, st, region_wide=True).to_dict("records"):
            seen = states(r["history"])
            if r["season"] <= train.LAST_OPEN and not r["basal"] and r["family"] != "CR" and any(s == "active" for _, s in seen):
                life[(r["plot"], r["season"])].append((r["burial"], r["family"], seen))
    if len({(b, f) for v in life.values() for b, f, _ in v}) < MIN_LAYERS or len({s for _, s in life}) < MIN_WINTERS:
        raise VaultError("Too few dated weak layers with a status in the records to train on. This test ends here.")
    return Lives(base.layers, base.depth, dict(life))


# --------------------------------------------------------------------------------------------- is the layer still there?

def credit(run: dict, fam: str | None) -> np.ndarray:
    """Credit (0-1) on each model day (row) for a layer of grain ``fam`` buried on each day (column)."""
    days = run["marks"]["days"]
    at = {d: i for i, d in enumerate(days)}
    n = len(days)
    have = np.zeros((n, n))
    for t in run["tracks"]:
        if not t["weak"] or t["basal"] or t["kind"] not in train.WEAK:
            continue
        w = 1.0 if fam is None or t["kind"] == fam else 0.5
        if t["buried"] in at:
            rows = [at[d] for d in t["days"]]
            have[rows, at[t["buried"]]] = np.maximum(have[rows, at[t["buried"]]], w)
    stay = have.copy()
    for k in range(1, STAY_DAYS + 1):
        stay[k:] = np.maximum(stay[k:], have[:-k])
        stay[:-k] = np.maximum(stay[:-k], have[k:])
    out = stay.copy()
    for k in range(1, FAR_DAYS + 1):
        f = 0.5 ** (k / HALF_DAYS)
        out[:, k:] = np.maximum(out[:, k:], f * stay[:, :-k])
        out[:, :-k] = np.maximum(out[:, :-k], f * stay[:, k:])
    return out * (np.arange(n)[:, None] >= np.arange(n)[None])  # nothing is held before it is buried


def parts(burial: dt.date, seen: tuple) -> dict[str, list[dt.date]]:
    """The days on which the model should hold this layer: young, middle-aged, and all days of a layer that woke up."""
    active = [d for d, s in seen if s == "active"]
    out = {"young": [d for d in active if YOUNG[0] <= (d - burial).days <= YOUNG[1]],
           "middle": [d for d in active if MIDDLE[0] <= (d - burial).days <= MIDDLE[1]]}
    span = [(d, s) for d, s in seen if active and active[0] <= d <= active[-1] and d >= burial]
    out["woken"] = [d for d, _ in span] if any(s == "dormant" for _, s in span) else []
    return {k: v for k, v in out.items() if v}


def held_parts(runs: dict[tuple[str, str], dict], obs: Lives, winters: set[str]) -> dict[str, float]:
    """Mean credit above chance (-1 to 1) of each part with enough layers."""
    got: dict[str, list[float]] = defaultdict(list)
    who: dict[str, set] = defaultdict(set)
    for k, run in runs.items():
        lays = obs.life.get(k, []) if k[1] in winters else []
        if not lays:
            continue
        days, table = run["marks"]["days"], {}
        first, last = days[0], days[-1]
        for b, fam, seen in lays:
            if not first <= b <= last:
                continue
            others = [x for x, *_ in lays if x != b]
            moves = [s for s in SHIFTS if first <= (m := b + dt.timedelta(days=s)) <= last and run["hs"].get(m, 0.0) >= SNOW_CM
                     and all(abs((m - x).days) > train.TOL_DAYS for x in others)]
            if fam not in table:
                table[fam] = credit(run, fam)
            c, i = table[fam], (b - first).days
            for part, on in parts(b, seen).items():
                rows = np.array([(d - first).days for d in on if d <= last], int)
                chance = [c[rows + s, i + s].mean() for s in moves if len(rows) and rows.max() + s < len(days)]
                if len(rows) and chance:
                    got[part].append(float(c[rows, i].mean() - np.mean(chance)))
                    who[part].add((k[1], b, fam))
    return {p: float(np.mean(v)) for p, v in got.items() if len(who[p]) >= MIN_PART}


def score(runs: dict[tuple[str, str], dict], obs: Lives, winters: set[str]) -> float | None:
    """0-100 for one version: the mean of the parts in place of the weak-layer score; snow depth keeps its share."""
    p, depth = held_parts(runs, obs, winters), train.record_parts(runs, obs, winters)["depth"]
    rows = [(v, w) for v, w in ((float(np.mean(list(p.values()))) if p else None, train.LAYER_SHARE), (depth, 1 - train.LAYER_SHARE))
            if v is not None]
    return 100.0 * sum(v * w for v, w in rows) / sum(w for _, w in rows) if rows else None
