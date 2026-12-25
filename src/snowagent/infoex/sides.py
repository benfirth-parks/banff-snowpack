"""The sides of the InfoEx training: ways of using the records, each with a wrong-winter control (ADR-835).

A side is a way to read the records (``observe``) and to score a version against them (``score``). ``P`` uses none. Adding
``x`` to a side's key gives its control: the same training with another winter's records in place of the right ones. If the
control does as well on hidden pits, a gain did not come from what the records say.
"""

from __future__ import annotations

import datetime as dt
import importlib
from collections.abc import Callable
from dataclasses import dataclass, fields, replace

import numpy as np

from snowagent.infoex import train as T
from snowagent.infoex.guard import VaultError

CONTROL = "x"
DRAWS = 500  # winter swaps tried, to keep as many plot-winters with records as possible


@dataclass(frozen=True)
class Side:
    key: str
    title: str                       # plain words for the owner's screen
    observe: str | None              # "module:function" of (records, settings) -> Observed; None = pits only
    score: str = "train:record_score"  # "module:function" of (runs, Observed, winters) -> 0-100 or None
    weight: float = T.WEIGHT
    control: bool = False
    way: str | None = None           # another way for the records to steer (``ways.WAYS``); None = as in the first training
    prepare: str | None = None       # "module:function" of (Observed, the start's runs) -> Observed, once before a training


def _way(key: str, title: str, way: str) -> Side:
    return Side(key, f"pits and your records: {title}", "train:observed", "fair:fair_record_score", way=way)


SIDES = {s.key: s for s in (
    Side("P", "pits only", None),
    Side("I", "pits and your records, as in the first training", "train:observed"),
    Side("F", "pits and your records, scored more fairly", "train:observed", "fair:fair_record_score"),
    Side("D", "pits and your records, scored more fairly, with doubled and shifted dates tidied", "train:observed",
         "fair:fair_record_score", prepare="tidy:tidy"),
    Side("W", "pits and only your widespread, plot-like layers", "plotlike:observed", "plotlike:score"),
    Side("L", "pits and whether layers last while your records call them active", "lifetimes:observed", "lifetimes:score"),
    # the twelfth list's ideas 55 to 61: the fairer score of side F, used in another way (ADR-880)
    _way("F55", "your records count only when they agree with the pits", "agree"),
    _way("F56", "your records only break ties between versions the pits can't separate", "ties"),
    _way("F57", "only the layer settings may move", "layers"),
    _way("F58", "your records choose first, then the pits", "first"),
    _way("F59", "keep the best on pits and the best on your records", "two"),
    _way("F60", "your records count more where pits are few", "few"),
    _way("F61", "a different half of your winters each round", "halves"),
    Side("P57", "pits only, and only the layer settings may move", None, way="layers"),  # what F57 must also beat
    Side("B", "pits, your records scored more fairly, and a weak layer at the depth where avalanches broke", "breaks:observed", "breaks:score"),
)}


def load(ref: str) -> Callable:
    mod, name = ref.split(":")
    try:
        return getattr(importlib.import_module(f"snowagent.infoex.{mod}"), name)
    except (ImportError, AttributeError):
        raise VaultError(f"This copy of the tools has no {ref}. Update the tools first.") from None


def side(key: str) -> Side:
    """A side by its key; ``Ix`` is the wrong-winter control of ``I``."""
    if key in SIDES:
        return SIDES[key]
    base = SIDES.get(key.removesuffix(CONTROL))
    if base is None or base.observe is None or key == base.key:
        raise VaultError(f"No training side called {key}.")
    return replace(base, key=key, title=f"control, with another winter's records ({base.title})", control=True)


# ------------------------------------------------------------------------------------------------- wrong-winter control

def _aug(season: str) -> dt.date:
    return dt.date(int(season[:4]), 8, 1)


def _move(v, by: dt.timedelta):
    """Every date inside a record moved by ``by``."""
    if isinstance(v, dt.date):
        return v + by
    if isinstance(v, dict):
        return {_move(k, by): _move(x, by) for k, x in v.items()}
    if isinstance(v, list | tuple | set | frozenset):
        return type(v)(_move(x, by) for x in v)
    return v


def _tables(obs: T.Observed) -> dict[str, dict]:
    """The parts of ``obs`` kept by (plot, winter)."""
    return {f.name: t for f in fields(obs) if isinstance(t := getattr(obs, f.name), dict)}


def donors(have: set[tuple[str, str]], want: list[tuple[str, str]], seed: int) -> dict[str, str]:
    """Training winter -> the other training winter whose records it gets, one to one. Of many random swaps, the one that
    leaves most plot-winters with records, so that the control sees about as much as the real side."""
    winters = sorted({s for _, s in have} & {s for _, s in want})
    if len(winters) < 2:
        raise VaultError("The control needs records in at least two training winters.")
    rng, best = np.random.default_rng(seed), None
    for _ in range(DRAWS):
        order = [winters[i] for i in rng.permutation(len(winters))]
        d = dict(zip(order, order[1:] + order[:1], strict=True))  # one ring: no winter keeps its own
        n = sum((p, d[s]) in have for p, s in want if s in d)
        if best is None or n > best[0]:
            best = (n, d)
    return best[1]


def wrong_winter(obs: T.Observed, want: list[tuple[str, str]], seed: int) -> T.Observed:
    """``obs`` with whole winters swapped among the plot-winters in ``want``: every plot of a winter gets the same other
    winter, layers and depths together, on the same day of the season. Winters outside ``want`` are never used."""
    tables = _tables(obs)
    have = {k for t in tables.values() for k, v in t.items() if v}
    d = donors(have & set(want), want, seed)
    out = {}
    for name, t in tables.items():
        out[name] = {(p, s): _move(t[(p, d[s])], _aug(s) - _aug(d[s])) for p, s in want if s in d and (p, d[s]) in t}
    return replace(obs, **out)


def records_for(sd: Side, obs: T.Observed | None, pack: dict, group: str, seed: int = 835) -> T.Observed | None:
    """What one training of this side is judged on beside the pits. ``seed`` fixes which winters a control swaps."""
    if not sd.control:
        return obs
    hidden = set(pack["groups"][group])
    want = [(s["plot"], s["season"]) for s in pack["seasons"] if s["season"] not in hidden]
    return wrong_winter(obs, want, seed=seed + sorted(pack["groups"]).index(group))
