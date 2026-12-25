"""Which recorded weak layers should also be at the study plots (twelfth list ideas 14 to 16, ADR-798).

A layer counts when at least one avalanche problem assessment that names it grades it widespread, lists it at treeline and
on more than sunny slopes, and is not a wind slab problem. Every other recorded layer is set aside: the model is neither
rewarded for having it nor marked down for it. A blank band or aspect is no reason to set a layer aside; a blank grade is.

``observed`` and ``score`` take the place of their namesakes in ``train.py`` for a training that uses this rule.
"""

from __future__ import annotations

import datetime as dt
import json
import re
from collections import defaultdict
from dataclasses import dataclass, field

import pandas as pd

from snowagent.infoex import train
from snowagent.infoex.guard import VaultError
from snowagent.infoex.match import place
from snowagent.infoex.settings import Settings
from snowagent.infoex.terms import date_in_name, grain_family, problem_kind, season_of

SUNNY = {"SE", "S", "SW"}
MIN_LAYERS, MIN_WINTERS = 15, 5  # fewer than this cannot steer a training: stop before it starts
KIND = "assessment"  # the record type these rows travel under; no check reads it


@dataclass
class PlotLike(train.Observed):
    aside: dict[tuple[str, str], list[dt.date]] = field(default_factory=dict)  # burial dates


def _flags(cell) -> dict | None:
    """A cell written as JSON switches (``{"N": true, "S": false}``), else None."""
    try:
        v = json.loads(str(cell))
    except ValueError:
        return None
    return v if isinstance(v, dict) else None


def _on(v) -> bool:
    return str(v).strip().lower() not in ("", "false", "0", "no", "none", "null", "[]", "{}")


def listed(cell) -> bool:
    """Whether an elevation band's cell says the problem is there."""
    f = _flags(cell)
    return any(_on(v) for v in f.values()) if f is not None else cell is not None and _on(cell)


def aspects(cell) -> set[str]:
    """Compass directions in one cell (``N NE``, ``["N","NE"]``, JSON switches, ``north-east``); empty when none can be read."""
    f = _flags(cell)
    s = " ".join(k for k, v in f.items() if _on(v)) if f is not None else str(cell or "")
    s = re.sub(r"\b(north|south)[\s-]?(east|west)", lambda m: m.group(1)[0] + m.group(2)[0], s, flags=re.I)
    s = re.sub(r"\b(north|east|south|west)", lambda m: m.group(1)[0], s, flags=re.I)
    return set(re.findall(r"\b(NE|NW|SE|SW|N|E|S|W)\b", s.upper()))


def assessments(name: str, recs: list[dict]) -> list[dict]:
    """One row per avalanche problem and dated weak layer it names, from one of the download's two problem tables."""
    from snowagent.infoex.download import BANDS, MAX_PROBLEMS, layer_names

    out = []
    for r in recs:
        if r.get("date_local") is None:
            continue
        for s in [""] if name == "avProblems" else [f"_{i}" for i in range(1, MAX_PROBLEMS + 1)]:
            bands = [b for b in BANDS if listed(r.get(b + s))]
            for n in layer_names(r["layers" + s]) if r.get("layers" + s) else []:
                burial = date_in_name(n, season_of(r["date_local"]))
                if burial:
                    out.append({"rec": f"{r['rec']}{s}|{n}", "date_local": r["date_local"], "location": r["location"],
                                "burial": burial, "family": grain_family(n), "problem": r.get("problem" + s),
                                "distribution": r.get("distribution" + s), "banded": bool(bands),
                                "treeline": r.get("Treeline" + s) if "Treeline" in bands else None})
    return out


def fits(row: dict) -> bool:
    """Whether one assessment puts its layer at a place like the plots."""
    if "widespread" not in str(row.get("distribution") or "").lower() or problem_kind(row.get("problem")) == "wind":
        return False
    if not row["banded"]:
        return True
    slopes = aspects(row["treeline"])
    return listed(row["treeline"]) and (not slopes or bool(slopes - SUNNY))


def observed(data: dict[str, pd.DataFrame], st: Settings) -> PlotLike:
    """The records of ``train.observed`` with the layers that do not fit set aside. ``data`` has passed the fatality list."""
    base = train.observed(data, st)
    good: dict[tuple[str, dt.date], set[str | None]] = defaultdict(set)
    rows = data.get(KIND, pd.DataFrame())
    if not rows.empty:
        rows = rows[[fits(r) for r in rows.to_dict("records")]]
        for r in place(rows, st, region_wide=True).to_dict("records"):
            good[(r["plot"], r["burial"])].add(r["family"])
    keep: dict = defaultdict(list)
    aside: dict = defaultdict(list)
    for (plot, winter), layers in base.layers.items():
        for burial, fam in layers:
            fams = good.get((plot, burial), set())
            if fam in fams or None in fams or (fam is None and fams):
                keep[(plot, winter)].append((burial, fam))
            else:
                aside[(plot, winter)].append(burial)
    kept = {x for v in keep.values() for x in v}
    if len(kept) < MIN_LAYERS or len({s for _, s in keep}) < MIN_WINTERS:
        raise VaultError("Too few widespread, plot-like weak layers in the records to train on. This test ends here.")
    return PlotLike(dict(keep), base.depth, dict(aside))


def score(runs: dict[tuple[str, str], dict], obs: PlotLike, winters: set[str]) -> float | None:
    """``train.record_score`` without the model layers that match only a layer set aside."""
    def near(d: dt.date, dates) -> bool:
        return any(abs((d - x).days) <= train.TOL_DAYS for x in dates)

    out = {}
    for k, run in runs.items():
        off, on = obs.aside.get(k, []), [d for d, _ in obs.layers.get(k, [])]
        out[k] = {**run, "layers": [(b, g) for b, g in run["layers"] if near(b, on) or not near(b, off)]}
    return train.record_score(out, obs, winters)
