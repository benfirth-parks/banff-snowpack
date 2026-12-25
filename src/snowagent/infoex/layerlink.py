"""Join InfoEx's layer table, whose name column can be blank, to the dated layer names other tables use.

The layer table (``pwlAssessment``) gives each layer an ID, a grain type, a status and a depth on each day it was
assessed. Other tables name the same layers by date ("Dec 10 SH"). Two ways to join them, tried in this order:

- ``ID``: another table's cell holds the layer's ID beside its name.
- ``days``: the layer was assessed on the same days a name was in use, the grain types agree, it was not assessed
  before it was buried, and no other name fits nearly as well. This is an inference, so it is counted apart.

A layer that fits neither way stays without a date and is not used. Nothing here is shown but counts.
"""

from __future__ import annotations

from collections import Counter, defaultdict

import pandas as pd

from snowagent.infoex.terms import date_in_name, grain_family, season_of

MIN_DAYS = 3     # days a layer and a name must share
MIN_FIT = 0.5    # balance (F score) between the layer's days and the name's days
MIN_LEAD = 0.15  # over the next best name
EARLY_DAYS = 1   # a layer may be entered this long before its burial date


def _blank(v) -> bool:
    return v is None or (not isinstance(v, (list, dict)) and pd.isna(v))


def _by_days(own: pd.DataFrame, names: pd.DataFrame) -> dict[str, str]:
    """layer ID -> name, for the layers whose days point clearly to one name."""
    assessed: dict[str, set] = defaultdict(set)  # winter -> days with any layer assessed
    layers = {}
    for lid, g in own.groupby("layer_id"):
        days = {d for d in g["date_local"] if not _blank(d)}
        for d in days:
            assessed[season_of(d)].add(d)
        fams = Counter(f for f in map(grain_family, g["grain"]) if f)
        layers[lid] = (days, fams.most_common(1)[0][0] if fams else None)
    said: dict[tuple, dict] = {}  # (winter, burial, grain) -> days in use and the way it is mostly written
    use = defaultdict(set)        # winter -> days on which any name was in use
    for d, n in zip(names["date_local"], names["layer_name"], strict=True):
        s = season_of(d)
        b = date_in_name(n, s)
        if b is None or season_of(b) != s:
            continue
        x = said.setdefault((s, b, grain_family(n)), {"days": set(), "names": Counter()})
        x["days"].add(d)
        x["names"][n] += 1
        use[s].add(d)
    out = {}
    for lid, (days, fam) in layers.items():
        fits = []
        for (s, b, f), x in said.items():
            mine = {d for d in days if season_of(d) == s} & use[s]
            if not mine or (min(days) - b).days < -EARLY_DAYS or (f and fam and f != fam):
                continue
            both, theirs = len(mine & x["days"]), len(x["days"] & assessed[s])
            if both >= MIN_DAYS:
                fits.append((2 * both / (len(mine) + theirs), b, x["names"].most_common(1)[0][0]))
        fits.sort(key=lambda v: (-v[0], v[1], v[2]))
        rival = next((v[0] for v in fits[1:] if v[1] != fits[0][1]), 0.0) if fits else 0.0
        if fits and fits[0][0] >= MIN_FIT and fits[0][0] - rival >= MIN_LEAD:
            out[lid] = fits[0][2]
    return out


def join(pwl: pd.DataFrame) -> tuple[pd.DataFrame, dict[str, int]]:
    """The layer records with a name filled in where one could be joined (``joined`` says how), and counts of layers."""
    counts = {"layers": 0, "own": 0, "ID": 0, "days": 0, "none": 0}
    if pwl.empty or "layer_id" not in pwl or "mention" not in pwl:
        return pwl, counts
    is_name = pwl["mention"].eq(True)
    own = pwl[~is_name & pwl["layer_id"].notna()]
    if own.empty:
        return pwl, counts
    dated = own.apply(lambda r: not _blank(r.get("burial_date")) or (not _blank(r["date_local"]) and date_in_name(
        None if _blank(r["layer_name"]) else r["layer_name"], season_of(r["date_local"])) is not None), axis=1)
    has = set(own.loc[dated, "layer_id"])
    names = pwl[is_name]
    by_id: dict[str, str] = {}
    if "ref_id" in names:
        refs = names[names["ref_id"].notna()]
        by_id = {k: g["layer_name"].mode().iloc[0] for k, g in refs.groupby("ref_id")}
    ids = set(own["layer_id"])
    found = {i: (by_id[i], "ID") for i in ids - has if i in by_id}
    rest = own[~own["layer_id"].isin(has | set(found))]
    if not rest.empty:
        found |= {i: (n, "days") for i, n in _by_days(rest, names).items()}
    counts |= {"layers": len(ids), "own": len(has), "none": len(ids - has - set(found)),
               **{w: sum(v[1] == w for v in found.values()) for w in ("ID", "days")}}
    out = pwl.copy()
    out["joined"] = None
    hit = ~is_name & out["layer_id"].isin(found)
    out.loc[hit, "joined"] = out.loc[hit, "layer_id"].map(lambda i: found[i][1])
    out.loc[hit, "layer_name"] = out.loc[hit, "layer_id"].map(lambda i: found[i][0])
    return out, counts
