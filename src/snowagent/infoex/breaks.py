"""Does the model hold a weak layer where avalanches broke? (twelfth list idea 46, ADR-884)

``score`` takes the place of ``train.record_score`` for a training that uses this rule. For each recorded persistent avalanche with
a slab thickness, the model earns credit for a weak layer at that depth on that day: all of it at the same depth, half for each
40% it is too shallow or too deep. What the same model would earn that day for the thicknesses of all the recorded avalanches is
taken off, so weak snow at many depths earns nothing. The result counts as much as the fair layer score (ADR-812).

A day or a slope without a recorded avalanche is never used: nobody may have looked, or the day may be on the fatality list.
"""

from __future__ import annotations

import datetime as dt
from collections import defaultdict
from dataclasses import dataclass, field

import numpy as np
import pandas as pd

from snowagent.infoex import train
from snowagent.infoex.fair import layer_skill
from snowagent.infoex.guard import VaultError
from snowagent.infoex.match import place
from snowagent.infoex.settings import Settings
from snowagent.infoex.terms import persistent, problem_kind, season_of

HALF_RATIO = 1.4        # a depth this many times off earns half
SHALLOW_CM = 10.0       # model layers nearer the surface don't count
THICK_CM = (10.0, 300.0)  # thicknesses outside this are left out as slips
MIN_AVALANCHES, MIN_WINTERS = 30, 5  # fewer than this cannot steer a training


@dataclass
class Breaks(train.Observed):
    """``breaks``: (plot, winter) -> (day, slab thickness in cm) of each persistent avalanche."""
    breaks: dict[tuple[str, str], list[tuple[dt.date, float]]] = field(default_factory=dict)


def _given(v) -> bool:
    return v is not None and not pd.isna(v)


def is_persistent(row: dict) -> bool:
    """By the avalanche's character; only when that is blank, by the grain or name of the layer that failed."""
    kind = problem_kind(row["character"]) if _given(row.get("character")) else None
    if kind is not None:
        return kind in ("persistent", "deep persistent")
    return any(persistent(row[f]) for f in ("layer_grain", "layer_name") if _given(row.get(f)))


def observed(data: dict[str, pd.DataFrame], st: Settings) -> Breaks:
    """The records of ``train.observed`` with the persistent avalanches at the plots. ``data`` has already passed the fatality
    list, which checks both the day an avalanche was reported and the day it ran. Open winters only."""
    base = train.observed(data, st)
    out: dict = defaultdict(list)
    seen: set = set()
    av = data.get("avalanche", pd.DataFrame())
    if not av.empty and "slab_cm" in av:
        for i, r in enumerate(place(av, st).to_dict("records")):
            cm = r["slab_cm"]
            if not _given(cm) or not THICK_CM[0] <= float(cm) <= THICK_CM[1] or not is_persistent(r):
                continue
            day = r["date_occurred"] if _given(r.get("date_occurred")) else r["date_local"]
            season = season_of(day)
            if season <= train.LAST_OPEN and st.seasons_ok(season):
                out[(r["plot"], season)].append((day, float(cm)))
                seen.add((r.get("rec") if _given(r.get("rec")) else i, day, float(cm)))
    if len(seen) < MIN_AVALANCHES or len({s for _, s in out}) < MIN_WINTERS:
        raise VaultError("Too few persistent avalanches with a slab thickness near the plots to train on. This test ends here.")
    return Breaks(base.layers, base.depth, dict(out))


def depth_credit(model: list[float], slabs: np.ndarray) -> np.ndarray:
    """Credit (0-1) for each slab thickness from the model's nearest weak layer, both in cm."""
    if not model:
        return np.zeros(len(slabs))
    off = np.abs(np.log(slabs[:, None] / np.array(model)[None]))
    return 0.5 ** (off.min(axis=1) / np.log(HALF_RATIO))


def break_skill(runs: dict[tuple[str, str], dict], obs: Breaks, winters: set[str]) -> float | None:
    """Credit above luck (0-1) over the avalanches of these winters; luck is every one of their thicknesses on the same day."""
    keys = [k for k in runs if k[1] in winters and obs.breaks.get(k)]
    rows = [(k, d, cm) for k in keys for d, cm in obs.breaks[k] if d in runs[k]["hs"]]
    if not rows:
        return None
    slabs = np.array([cm for *_, cm in rows])
    got = luck = 0.0
    depths: dict = {}
    for i, (k, d, _) in enumerate(rows):
        if (k, d) not in depths:
            c = depth_credit([t["days"][d][0] for t in runs[k]["tracks"] if t["weak"] and t["kind"] in train.WEAK
                              and d in t["days"] and t["days"][d][0] >= SHALLOW_CM], slabs)
            depths[(k, d)] = c, c.mean()
        c, mean = depths[(k, d)]
        got, luck = got + float(c[i]), luck + float(mean)
    return max(0.0, (got - luck) / (len(rows) - luck)) if len(rows) > luck else 0.0


def score(runs: dict[tuple[str, str], dict], obs: Breaks, winters: set[str]) -> float | None:
    """0-100 for one version: ``break_skill`` and the fair layer score, half each; snow depth keeps its share."""
    skill = layer_skill([(k[1], obs.layers[k], runs[k]["layers"]) for k in runs if k[1] in winters and obs.layers.get(k)])
    both = [v for v in (break_skill(runs, obs, winters), skill) if v is not None]
    depth = train.record_parts(runs, obs, winters)["depth"]
    rows = [(v, w) for v, w in ((float(np.mean(both)) if both else None, train.LAYER_SHARE), (depth, 1 - train.LAYER_SHARE))
            if v is not None]
    return 100.0 * sum(v * w for v, w in rows) / sum(w for _, w in rows) if rows else None
