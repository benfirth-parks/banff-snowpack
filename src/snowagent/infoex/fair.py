"""A fairer weak-layer score for training with the records (ADR-812): the same arguments as ``train.record_score``.

- A model layer the records do not name is unknown, not wrong: crews log the layers they worry about. It costs nothing by
  itself, but every extra layer also raises what the model would earn on random dates, and only credit above that counts.
- Credit fades with days instead of stopping at 3: half at 7 days (the typical miss of our weather-only layer dates against
  layers dated by observers in our own pits), a quarter at 14, none after 21.

Another weak grain type still earns half, and snow depth still counts for the rest of the score.
"""

from __future__ import annotations

import datetime as dt

import numpy as np

from snowagent.infoex.train import LAYER_SHARE, WEAK, Observed, depth_fit

HALF_DAYS = 7.0   # credit halves every this many days
MAX_DAYS = 21     # and is nothing after this many
WINDOW = ((11, 1), (4, 15))  # random dates are drawn from here: first and last (month, day) of a winter


def _credit(days: np.ndarray, mod: list[tuple[dt.date, str]], fam: str | None) -> np.ndarray:
    """What a layer of grain ``fam`` recorded on each of ``days`` (ordinals) would earn from the model's best layer."""
    if not mod:
        return np.zeros(len(days))
    gap = np.abs(days[:, None] - np.array([b.toordinal() for b, _ in mod]))
    grain = np.array([1.0 if fam is None or k == fam else 0.5 for _, k in mod])
    return (np.where(gap <= MAX_DAYS, 0.5 ** (gap / HALF_DAYS), 0.0) * grain).max(axis=1)


def layer_skill(winters: list[tuple[str, list, list]]) -> float | None:
    """Credit above luck (0-1) over plot-winters ``(winter, recorded, model)`` of (burial date, grain). 0 is no better than
    the same model layers earn on random winter dates, 1 is every recorded layer on its day with its grain."""
    got = luck = 0.0
    seen = 0
    for season, obs, mod in winters:
        first, last = (dt.date(int(season[:4]) + i, *WINDOW[i]).toordinal() for i in (0, 1))
        every = np.arange(first, last + 1)
        by_grain = {f: float(_credit(every, mod, f).mean()) for f in (*WEAK, None)}
        for d, fam in obs:
            got += float(_credit(np.array([d.toordinal()]), mod, fam)[0])
            luck += by_grain[fam]
        seen += len(obs)
    return max(0.0, (got - luck) / (seen - luck)) if seen else None


def fair_record_score(runs: dict[tuple[str, str], dict], obs: Observed, winters: set[str]) -> float | None:
    """0-100 for one version, as ``train.record_score`` but with ``layer_skill`` for the weak layers."""
    keys = [k for k in runs if k[1] in winters]
    skill = layer_skill([(k[1], obs.layers[k], runs[k]["layers"]) for k in keys if obs.layers.get(k)])
    fit = depth_fit([(k[0], z, runs[k]["hs"][d]) for k in keys for d, z in obs.depth.get(k, {}).items() if d in runs[k]["hs"]])
    parts = [(v, w) for v, w in ((skill, LAYER_SHARE), (fit, 1 - LAYER_SHARE)) if v is not None]
    return 100.0 * sum(v * w for v, w in parts) / sum(w for _, w in parts) if parts else None
