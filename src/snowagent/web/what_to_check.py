"""Which layers of today's main model profile are most likely wrong, from past pits (ADR-474).

For every layer the main model drew at a past pit, was the pit's snow there another kind of grain? The share that was,
by kind of layer, is the chance the profiles page gives beside the few layers it names under "What to check when you
dig". A count of past outcomes, not a model output: it never changes a layer.

A drawn layer is wrong when the pit has no layer of the same grain group (``layer_confidence.GROUPS``) centred within
``REL_TOL`` of the pack of its centre, and the pit's grain at the layer's centre is of another group. Cells go from the
grain group down through thickness, third of the pack, run type and part of winter, each shrunk to the one before.

Input: the main model's ``*-layers`` extract (one row per layer, ``side`` obs/pred, ``top``/``bottom`` as shares of the
snow depth from the surface), ``scripts/build_what_to_check.py``. Open winters only.
"""

from __future__ import annotations

import pandas as pd

from snowagent.web.layer_confidence import (
    BANDS,
    GROUP_ORDER,
    MODES,
    REL_TOL,
    SEASON_PARTS,
    band,
    grain_group,
    season_part,
)

VERSION = "what-to-check-1"
DECISION = "ADR-474"
SHRINK = 30.0
THICK = {"thin": 0.04, "mid": 0.10}  # upper edges, share of the snow depth; thicker is "thick"
CUT = 0.25  # a layer is named only at this chance of being wrong or more
MAX_NAMED = 3
LEFT_OUT_MIN = 0.25  # a kind of layer the model leaves out is listed only where at least this share of pits had one
BURIED = 0.02  # surface hoar counts as buried from this share of the snow depth down
LEVELS = [["g"], ["g", "tc"], ["g", "tc", "band"], ["g", "tc", "band", "mode"], ["g", "tc", "band", "mode", "part"]]
KEY = ["area", "mode", "case_id"]


def thickness_class(share: float) -> str:
    return next((k for k, edge in THICK.items() if share < edge), "thick")


def _at(rows: list[tuple], z: float) -> str | None:
    return next((g for g, top, bottom in rows if top <= z < bottom), None)


def outcomes(layers: pd.DataFrame) -> tuple[pd.DataFrame, pd.DataFrame]:
    """One row per drawn layer (``wrong``, and ``there``: the pit's group at its centre), and one per test with whether
    the pit had a crust (or ice) or buried surface hoar that the model drew nowhere near (``crust``, ``hoar``)."""
    d = layers.assign(g=[grain_group(m) for m in layers["major"]])
    drawn, tests = [], []
    for key, c in d.groupby(KEY):
        side = {s: [(r.g, r.top, r.bottom) for r in x.itertuples()] for s, x in c.groupby("side")}
        obs, pred = side.get("obs"), side.get("pred")
        if not obs or not pred:
            continue
        base = dict(zip(KEY, key, strict=True)) | {"season": c["season"].iloc[0], "part": season_part(int(c["month"].iloc[0]))}

        def near(rows, g, mid):
            return any(a == g and abs((t + b) / 2 - mid) <= REL_TOL for a, t, b in rows)

        for g, top, bottom in pred:
            mid = (top + bottom) / 2
            there, ok = _at(obs, mid), near(obs, g, mid)
            if g is None or (there is None and not ok):
                continue
            drawn.append(base | {"g": g, "tc": thickness_class(bottom - top), "band": band(mid), "there": there,
                                 "wrong": float(not ok and there != g)})
        miss = {}
        for name, group, start in (("crust", "melt", 0.0), ("hoar", "hoar", BURIED)):
            mids = [(t + b) / 2 for g, t, b in obs if g == group and t >= start]
            miss[name] = float(any(not near(pred, group, z) and _at(pred, z) != group for z in mids))
        tests.append(base | miss)
    return pd.DataFrame(drawn), pd.DataFrame(tests)


def chances(train: pd.DataFrame, cells: pd.DataFrame, k: float = SHRINK) -> pd.Series:
    """The chance of being wrong for the cells (columns ``g``, ``tc``, ``band``, ``mode``, ``part``)."""
    p = pd.Series(train["wrong"].mean(), index=cells.index)
    for lv in LEVELS:
        agg = train.groupby(lv)["wrong"].agg(["sum", "count"])
        j = cells[lv].merge(agg, left_on=lv, right_index=True, how="left")
        j.index = cells.index
        p = (j["sum"].fillna(0.0) + k * p) / (j["count"].fillna(0.0) + k)
    return p


def named(p: pd.Series, tests: pd.DataFrame) -> pd.Series:
    """Which layers the page names: the ``MAX_NAMED`` highest chances of each test, from ``CUT`` up."""
    rank = p.groupby([tests[c] for c in KEY]).rank(method="first", ascending=False)
    return (rank <= MAX_NAMED) & (p >= CUT)


def held_out(drawn: pd.DataFrame) -> dict[str, dict]:
    """Every winter named from the other winters: how often the named layers and the rest were wrong."""
    p = pd.concat([chances(drawn[drawn["season"] != s], te) for s, te in drawn.groupby("season")]).reindex(drawn.index)
    pick = named(p, drawn)
    out = {}
    for (area, mode), e in drawn.groupby(["area", "mode"]):
        n = pick[e.index]
        out[f"{area}|{mode}"] = {"tests": int(e["case_id"].nunique()), "winters": int(e["season"].nunique()),
                                 "named": int(n.sum()), "said": round(float(p[e.index][n].mean()), 3),
                                 "named_wrong": round(float(e["wrong"][n].mean()), 3),
                                 "rest_wrong": round(float(e["wrong"][~n].mean()), 3),
                                 "wrong_layers_named": round(float(e["wrong"][n].sum() / e["wrong"].sum()), 3)}
    return out


def cells(drawn: pd.DataFrame) -> dict[str, float]:
    grid = pd.MultiIndex.from_product([GROUP_ORDER, (*THICK, "thick"), BANDS, MODES, SEASON_PARTS],
                                      names=LEVELS[-1]).to_frame(index=False)
    p = chances(drawn, grid)
    return {"|".join(r): round(float(v), 3) for r, v in zip(grid.itertuples(index=False), p, strict=True)}


def instead(drawn: pd.DataFrame) -> dict[str, dict]:
    """Where a layer of each group was wrong: the shares of what the pits had there."""
    w = drawn[(drawn["wrong"] == 1) & drawn["there"].notna()]
    return {g: {"n": int(len(x)), "p": {k: round(float(v), 2) for k, v in x["there"].value_counts(normalize=True).items()}}
            for g, x in w.groupby("g")}


def left_out(tests: pd.DataFrame) -> dict[str, dict]:
    """``area|mode|part`` -> the kinds of layer at least ``LEFT_OUT_MIN`` of its pits had and the model did not draw,
    with the 10th-90th percentile of single winters."""
    out: dict[str, dict] = {}
    for key, e in tests.groupby(["area", "mode", "part"]):
        for kind in ("crust", "hoar"):
            if (rate := float(e[kind].mean())) >= LEFT_OUT_MIN:
                per = e.groupby("season")[kind].mean()
                out.setdefault("|".join(key), {})[kind] = {"pits": int(len(e)), "rate": round(rate, 3), "winter_range":
                                                          [round(float(per.quantile(q)), 2) for q in (0.1, 0.9)]}
    return out
