"""Side D (ADR-871): the fairer layer score, after tidying the recorded dates.

- Double entries: one layer written with dates up to 3 days apart, with the same grain or no grain, counts once.
- Date shift: recorded dates can run early or late as a whole (a layer named for the day it was noticed, say). One shift
  for all winters is found by lining the records up with the starting model's layers. Only the training's own winters are
  used, and it is found once, before the first round, so every version is judged on the same dates.

The shift is never shown or kept. A wrong-winter control finds its own, so it gets the same freedom.
"""

from __future__ import annotations

import datetime as dt
from dataclasses import replace

import numpy as np

from snowagent.infoex.train import Observed

JOIN_DAYS = 3
MOST_DAYS = 10    # the largest shift tried, either way
FIT_DAYS = 3.0    # how fast the match fades with days while the shift is sought


def join_doubles(layers: list[tuple[dt.date, str | None]]) -> list[tuple[dt.date, str | None]]:
    """Entries within ``JOIN_DAYS`` of the first of their group, on their mean date."""
    groups: list[list] = []
    for d, fam in sorted(layers, key=lambda x: (x[0], x[1] or "")):
        for g in groups:
            known = {f for _, f in g if f}
            if (d - g[0][0]).days <= JOIN_DAYS and (fam is None or not known or fam in known):
                g.append((d, fam))
                break
        else:
            groups.append([(d, fam)])
    return [(dt.date.fromordinal(round(sum(d.toordinal() for d, _ in g) / len(g))), next((f for _, f in g if f), None))
            for g in groups]


def best_shift(layers: dict, runs: dict[tuple[str, str], dict]) -> int:
    """Days to add to every recorded date. Each winter counts once; a tie goes to the smallest shift."""
    steps = np.array(sorted(range(-MOST_DAYS, MOST_DAYS + 1), key=abs))
    winters: dict[str, list] = {}
    for k, obs in layers.items():
        if obs and k in runs and runs[k]["layers"]:
            mod = np.array([b.toordinal() for b, _ in runs[k]["layers"]])
            gap = np.array([d.toordinal() for d, _ in obs])[:, None, None] + steps[None, :, None] - mod
            winters.setdefault(k[1], []).append((0.5 ** (np.abs(gap) / FIT_DAYS)).max(axis=2))
    if not winters:
        return 0
    return int(steps[np.mean([np.concatenate(v).mean(axis=0) for v in winters.values()], axis=0).round(9).argmax()])


def tidy(obs: Observed, runs: dict[tuple[str, str], dict]) -> Observed:
    """``obs`` for one training; ``runs`` are the starting model's winters, the training's own only."""
    layers = {k: join_doubles(v) for k, v in obs.layers.items()}
    by = dt.timedelta(days=best_shift(layers, runs))
    return replace(obs, layers={k: [(d + by, f) for d, f in v] for k, v in layers.items()})
