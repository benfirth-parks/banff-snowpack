"""Other ways for the records to steer a training (twelfth list, ideas 55 to 61; ADR-880).

The first trainings rank versions on the pit score plus a quarter of the record score, in every round and every winter. Each
way here changes one thing about that and nothing else: which rounds the records count in, which versions they may choose
between, which settings may move, or how much each winter's records weigh. Pits always keep the last word.

A way ranks the versions of a round (``order``), may keep a different set of survivors (``survivors``), and may ask for the
record score of a random half of the winters or for lighter weights where pits are many. ``train.train_one`` calls it.
"""

from __future__ import annotations

from collections import Counter
from dataclasses import dataclass

import numpy as np

from snowagent.infoex.train import PIT_FLOOR

LOOSE_FLOOR = 2.0   # points below the start a version may fall on pits while the records alone choose
LAYER_SETTINGS = (  # idea 57: what makes, ages or rounds facets, depth hoar and surface hoar
    "col_facet_gradient_k_m", "col_facet_hours", "col_dh_gradient_k_m", "col_dh_hours", "col_round_hours", "col_sh_max_wind_ms",
    "col_sh_destroy_wind_ms", "col_sh_growth_m_h", "proc_nsf_depth_m", "proc_nsf_gradient_k_m", "proc_nsf_hours", "proc_nsf_max_density",
    "col_young_facet_prob", "col_slow_facet_frac", "proc_crust_facet_mult")
PLOT_OF = {"BOW": "bow_summit", "GOA": "goats_eye", "SIM": "simpson"}  # first letters of a pit case's name
NO = float("-inf")


@dataclass(frozen=True)
class Way:
    rule: str = "sum"                    # how a round's versions are ranked: see ``order``
    free: tuple[str, ...] | None = None  # settings that may move; None = all the pack frees
    halves: bool = False                 # each round reads a random half of the record winters, the last round all
    by_pits: bool = False                # a plot-winter's records count 1 / (1 + its training pits)


WAYS = {
    "agree": Way("agree"),            # 55
    "ties": Way("ties"),              # 56
    "layers": Way(free=LAYER_SETTINGS),  # 57
    "first": Way("first"),            # 58
    "two": Way("two"),                # 59
    "few": Way(by_pits=True),         # 60
    "halves": Way(halves=True),       # 61
}


def first_rounds(rounds: int) -> int:
    """Rounds the records alone choose in, for ``first``: a third, rounded up."""
    return -(-rounds // 3)


def paired_error(a: dict[str, list[float]], b: dict[str, list[float]]) -> float:
    """Standard error of the difference of two versions' mean pit scores, whole winters as the unit; ``winter -> [sum, pits]``."""
    n = np.array([a[w][1] for w in a], float)
    d = np.array([a[w][0] - b[w][0] for w in a], float)
    if len(n) < 2:
        return 0.0
    e = (d - d.sum() / n.sum() * n) / n.sum()
    return float(np.sqrt(len(n) / (len(n) - 1) * (e @ e)))


def _ranks(x: np.ndarray) -> np.ndarray:
    return np.array([(x < v).sum() + ((x == v).sum() - 1) / 2 for v in x], float)


def agree(rows: list[dict]) -> bool:
    """Do pits and records rank these versions the same way (rank match above 0)?"""
    p, r = (_ranks(np.array([x[k] for x in rows], float)) for k in ("pit", "rec"))
    return len(rows) > 2 and float((p - p.mean()) @ (r - r.mean())) > 0


def order(rule: str, rows: list[dict], start_pit: float, r: int, rounds: int, weight: float) -> list[dict]:
    """The round's versions, best first. A row has ``pit``, ``rec`` (0-100 or None) and ``pit_w`` (winter -> [sum, pits]).
    Ties keep the older version, as ``sorted`` is stable."""
    ok = [x["pit"] >= start_pit - PIT_FLOOR for x in rows]
    known = all(x["rec"] is not None for x in rows)

    def ranked(key: list[float]) -> list[dict]:
        return [rows[i] for i in sorted(range(len(rows)), key=lambda i: -key[i])]

    pits = [x["pit"] if good else NO for x, good in zip(rows, ok, strict=True)]
    if not known:
        return ranked(pits)
    if rule == "first":
        if r <= first_rounds(rounds):
            return ranked([x["rec"] if x["pit"] >= start_pit - LOOSE_FLOOR else NO for x in rows])
        return ranked([x["pit"] for x in rows])  # the start may be gone, so there is no floor to hold
    if rule == "two" or (rule == "agree" and not agree(rows)):
        return ranked(pits)
    if rule == "ties":
        best = rows[int(np.argmax(pits))]
        near = [good and best["pit"] - x["pit"] <= paired_error(best["pit_w"], x["pit_w"]) for x, good in zip(rows, ok, strict=True)]
        return ranked([1e6 + x["rec"] if n else p for x, n, p in zip(rows, near, pits, strict=True)])
    return ranked([p + weight * x["rec"] for x, p in zip(rows, pits, strict=True)])


def survivors(rule: str, rows: list[dict], start_pit: float, r: int, rounds: int, weight: float, keep: int) -> list[dict]:
    """The versions that go on, best first; the first of the last round is the training's result."""
    top = order(rule, rows, start_pit, r, rounds, weight)
    if rule != "two" or any(x["rec"] is None for x in rows) or len(top) <= keep:
        return top[:keep]
    mine = top[: keep - 1]
    left = [x for x in top[keep - 1:] if x["pit"] >= start_pit - LOOSE_FLOOR]
    return mine + ([max(left, key=lambda x: x["rec"])] if left else top[keep - 1: keep])


def half(winters: list[str], seed: int, r: int, rounds: int) -> set[str]:
    """The winters whose records round ``r`` reads: a random half, and all of them in the last round."""
    if r >= rounds or len(winters) < 2:
        return set(winters)
    rng = np.random.default_rng(np.random.SeedSequence([int(seed), int(r), 61]))
    return {winters[i] for i in rng.permutation(len(winters))[: -(-len(winters) // 2)]}


def pit_weights(cases: list[dict], keys: list[tuple[str, str]], hidden: set[str]) -> dict[tuple[str, str], float]:
    """(plot, winter) -> 1 / (1 + pits this training sees there)."""
    n = Counter((PLOT_OF.get(c["id"][:3].upper()), c["season"]) for c in cases if c["season"] not in hidden)
    return {k: 1.0 / (1 + n[k]) for k in keys}
