"""How sure the main model is of each layer, from past pits (ADR-288).

The main model draws one answer per layer. This module turns the lab's per-depth comparison of that model with past
pits into a lookup table the profiles page shows beside each layer: of the past pits where the model drew this kind
of grain at about this depth (top, middle or bottom third of the pack), in this part of the winter, run from the
last pit or from weather alone, what share showed each kind of grain there. The table is a count of past outcomes,
not a model output: it never changes a layer, and the model's layers, depths and scores are untouched.

Inputs are the per-case files ``scripts/build_layer_confidence.py`` reads (the pit-misses extract: ``*-slices`` with
the model's and the pit's grain at 20 depths per test, ``*-weak`` with each forecast weak layer and the pit's weak
layers). Only open winters are counted: the locked test winters and the live blind-test winter never enter the table.

Grain groups follow how a forecaster reads a profile: new snow (PP, DF), rounds (RG), facets and depth hoar (FC, DH),
melt forms and ice (MF, IF), surface hoar (SH). Each cell's shares are shrunk towards the coarser cell (grain only,
then + run type, then + depth third) with ``SHRINK`` pseudo-counts, so thin cells borrow from their parents.

Weak layers get two rates by grain only (FC, DH, SH): how often a pit showed faceted grains or surface hoar of the
same family within ``REL_TOL`` of the layer, and how often it showed a clear weak layer there (slab above, harder
bed, hardness change of more than one step: the scoring's structure, ADR-093/099). Depth and month did not sort these
in held-out winters, so they are shown as one rate with the spread across winters.

Hand hardness gets a fixed range (ADR-360): one step of the hand hardness scale either side of the model's value. The
table counts how often a pit's hardness fell inside it, by the model's grain group. The range is not fitted: ranges
learned per grain and depth did no better on held-out winters. It covers fewer crusts and ice layers, so the rate is
shown with it.
"""

from __future__ import annotations

import pandas as pd

VERSION = "layer-confidence-1"
DECISION = "ADR-288"
GROUPS: dict[str, tuple[str, ...]] = {"new": ("PP", "DF"), "rounds": ("RG",), "facets": ("FC", "DH"),
                                      "melt": ("MF", "IF"), "hoar": ("SH",)}
GROUP_ORDER = tuple(GROUPS)
GROUP_NAMES = {"new": "new or decomposing snow", "rounds": "rounds", "facets": "facets or depth hoar",
               "melt": "melt forms or ice", "hoar": "surface hoar"}
MODES = ("pits", "hide")  # run from the last pit / from weather alone
BANDS = ("top", "mid", "low")  # thirds of the pack from the surface
SEASON_PARTS = ("early", "mid", "spring")  # Oct-Dec, Jan-Feb, Mar onward
SHRINK = 30.0
REL_TOL = 0.15  # the scoring's depth tolerance (share of the pack), lab.competition.scoring.REL_TOL
WEAK_CLASSES = {"facets": "FC", "depth_hoar": "DH", "surface_hoar": "SH"}
WEAK_FAMILY = {"FC": "faceted", "DH": "faceted", "SH": "surface_hoar"}
HARD_STEP = 1.0  # half-width of the hardness range, in hand hardness steps (F=1, 4F=2, 1F=3, P=4, K=5, I=6)
HARD_MIN, HARD_MAX = 1.0, 6.0  # the shown range stops at F and I
MIN_WINTER_SLICES = 200  # a winter (one area) enters the hardness spread only with at least this many depth points
MIN_WINTER_LAYERS = 20  # a winter enters the weak-layer spread only with at least this many forecast weak layers


def grain_group(code: str | None) -> str | None:
    """The display group of a grain code (``FCxr`` -> facets), or None for an unknown code."""
    if not code:
        return None
    major = code[:2]
    for g, majors in GROUPS.items():
        if major in majors:
            return g
    return None


def band(rel_depth: float) -> str:
    """The third of the pack a point lies in, from its depth below the surface as a share of the pack (0 = top)."""
    return "top" if rel_depth < 1 / 3 else "mid" if rel_depth < 2 / 3 else "low"


def season_part(month: int) -> str:
    return "early" if month in (9, 10, 11, 12) else "mid" if month in (1, 2) else "spring"


LEVELS = [["pg"], ["pg", "mode"], ["pg", "mode", "band"], ["pg", "mode", "band", "part"]]


def prepare_slices(slices: pd.DataFrame) -> pd.DataFrame:
    """Slices with the model's and the pit's group (``pg``, ``og``), ``band`` and ``part``; unknown grains dropped."""
    d = slices.assign(pg=slices["pred"].map(grain_group), og=slices["obs"].map(grain_group))
    d = d[d["pg"].notna() & d["og"].notna()].copy()
    d["band"] = d["z"].map(band)
    d["part"] = d["month"].astype(int).map(season_part)
    return d


def shares(train: pd.DataFrame, cells: pd.DataFrame, k: float = SHRINK) -> pd.DataFrame:
    """The shares of each group (columns ``GROUP_ORDER``, rows summing to 1) for the cells of ``cells`` (columns
    ``pg``, ``mode``, ``band``, ``part``), counted on ``train`` (``prepare_slices`` rows)."""
    t = train.assign(**{f"o_{g}": (train["og"] == g).astype(float) for g in GROUP_ORDER})
    out = pd.DataFrame({g: _predict(t, cells, LEVELS, f"o_{g}", k) for g in GROUP_ORDER})
    return out.div(out.sum(axis=1), axis=0)


def held_out_check(slices: pd.DataFrame, k: float = SHRINK) -> dict:
    """Leave one winter out (per area, both areas counted in training): every slice's shares from the other winters.
    Returns, per area, the Brier score of the share given to the model's own group against one overall share (what
    a single confidence number would say), and the said-versus-seen table of all shares in bins."""
    d = prepare_slices(slices)
    parts = []
    for (area, season), te in d.groupby(["area", "season"]):
        tr = d[d["season"] != season]
        sh = shares(tr, te, k)
        own = pd.Series([sh.at[i, g] for i, g in zip(te.index, te["pg"], strict=True)], index=te.index)
        const = float((tr["og"] == tr["pg"]).mean())
        parts.append(pd.DataFrame({"area": area, "own": own, "const": const, "hit": (te["og"] == te["pg"]).astype(float)})
                     .join(sh.add_prefix("s_")).join(te[["og"]]))
    r = pd.concat(parts)
    edges = [0, 0.05, 0.15, 0.3, 0.5, 0.7, 0.85, 1.0]
    out = {}
    for area, g in r.groupby("area"):
        said = pd.concat([g[f"s_{x}"] for x in GROUP_ORDER], ignore_index=True)
        seen = pd.concat([(g["og"] == x).astype(float) for x in GROUP_ORDER], ignore_index=True)
        b = pd.cut(said, edges)
        rel = pd.DataFrame({"said": said, "seen": seen}).groupby(b, observed=True).agg(
            n=("seen", "size"), said=("said", "mean"), seen=("seen", "mean"))
        out[area] = {"slices": int(len(g)),
                     "brier_one_number": round(float(((g["const"] - g["hit"]) ** 2).mean()), 4),
                     "brier_table": round(float(((g["own"] - g["hit"]) ** 2).mean()), 4),
                     "bins": [{"n": int(x.n), "said": round(float(x.said), 3), "seen": round(float(x.seen), 3)}
                              for x in rel.itertuples()]}
    return out


def grain_cells(slices: pd.DataFrame, k: float = SHRINK) -> dict[str, dict]:
    """The grain table: for every cell ``group|mode|band|part`` (all 90 cells, filled from parents where no slice
    fell), the shares of what the pits showed (``p``, in ``GROUP_ORDER``, summing to 1) and the number of depth slices
    behind it (``n``). ``slices`` needs ``pred``, ``obs`` (grain codes), ``mode``, ``z`` (0 = top) and ``month``."""
    d = prepare_slices(slices)
    grid = pd.MultiIndex.from_product([GROUP_ORDER, MODES, BANDS, SEASON_PARTS],
                                      names=["pg", "mode", "band", "part"]).to_frame(index=False)
    sh = shares(d, grid, k)
    counts = d.groupby(["pg", "mode", "band", "part"]).size()
    out = {}
    for i, row in grid.iterrows():
        key = "|".join(row[c] for c in ("pg", "mode", "band", "part"))
        out[key] = {"n": int(counts.get(tuple(row), 0)),
                    "p": [round(float(sh.at[i, g]), 3) for g in GROUP_ORDER]}
    return out


def _predict(train: pd.DataFrame, cells: pd.DataFrame, levels: list[list[str]], outcome: str, k: float) -> pd.Series:
    p = pd.Series(train[outcome].mean(), index=cells.index)
    for lv in levels:
        agg = train.groupby(lv)[outcome].agg(["sum", "count"])
        j = cells[lv].merge(agg, left_on=lv, right_index=True, how="left")
        j.index = cells.index
        p = (j["sum"].fillna(0.0) + k * p) / (j["count"].fillna(0.0) + k)
    return p


def weak_outcomes(weak: pd.DataFrame) -> pd.DataFrame:
    """Each forecast weak layer of ``weak`` (the extract's rows: ``kind`` forecast/observed, ``case_id``, ``cls``,
    ``fam``, ``mid``, ``status``) with ``faceted`` (the pit had a weak layer of its family within ``REL_TOL``: the
    scoring did not call it a false alarm) and ``clear`` (one of those had the structure: slab, harder bed, hardness
    step; the extract keeps only such pit weak layers as ``observed``)."""
    f = weak[weak["kind"] == "forecast"].copy()
    obs = weak[weak["kind"] == "observed"]
    by_case = {c: g for c, g in obs.groupby("case_id")}
    clear = []
    for r in f.itertuples():
        o = by_case.get(r.case_id)
        clear.append(bool(o is not None and ((o["fam"] == r.fam) & ((o["mid"] - r.mid).abs() <= REL_TOL)).any()))
    f["clear"] = [float(x) for x in clear]
    f["faceted"] = (f["status"] != "false").astype(float)
    f["code"] = f["cls"].map(WEAK_CLASSES)
    return f[f["code"].notna()]


def weak_rates(f: pd.DataFrame) -> dict[str, dict]:
    """Per weak-layer grain (FC, DH, SH): overall rates, and the 10th-90th percentile of the rates of single winters
    (winters with at least ``MIN_WINTER_LAYERS`` such layers; both areas together)."""
    out = {}
    for code, g in f.groupby("code"):
        per = g.groupby(["area", "season"]).agg(n=("clear", "size"), clear=("clear", "mean"))
        per = per[per["n"] >= MIN_WINTER_LAYERS]
        rng = [round(float(per["clear"].quantile(q)), 2) for q in (0.1, 0.9)] if len(per) >= 5 else None
        out[code] = {"n": int(len(g)), "faceted": round(float(g["faceted"].mean()), 3),
                     "clear": round(float(g["clear"].mean()), 3), "clear_range": rng, "winters": int(len(per))}
    return out


def hard_range(h: float | None) -> tuple[float, float] | None:
    """The shown hardness range of a model layer, cut at F and I; the page's ``hardRange`` does the same."""
    if h is None or pd.isna(h):
        return None
    return max(HARD_MIN, min(HARD_MAX, h - HARD_STEP)), min(HARD_MAX, max(HARD_MIN, h + HARD_STEP))


def prepare_hardness(slices: pd.DataFrame) -> pd.DataFrame:
    """Slices where both the model (``ph``) and the pit (``oh``) have a hardness, with the model's grain group ``pg``
    and ``inside``: the pit's hardness lies within ``HARD_STEP`` of the model's. Pits are read in thirds of a step, so
    a small margin keeps rounding from deciding."""
    d = slices.assign(pg=slices["pred"].map(grain_group))
    d = d[d["pg"].notna() & d["oh"].notna() & d["ph"].notna()].copy()
    d["inside"] = ((d["oh"] - d["ph"]).abs() <= HARD_STEP + 0.01).astype(float)
    return d


def hardness_rates(slices: pd.DataFrame, k: float = SHRINK) -> dict:
    """How often pits fell inside the range: by grain group (shrunk towards the overall rate), the 10th-90th percentile
    of single winters, and per area the rate said from the other winters against the rate seen."""
    d = prepare_hardness(slices)
    cells = pd.DataFrame({"pg": list(GROUP_ORDER)})
    rate = _predict(d, cells, [["pg"]], "inside", k)
    counts = d.groupby("pg").size()
    per = d.groupby(["area", "season"])["inside"].agg(["mean", "size"])
    per = per[per["size"] >= MIN_WINTER_SLICES]["mean"]
    said = pd.concat([_predict(d[d["season"] != s], te, [["pg"]], "inside", k) for s, te in d.groupby("season")])
    d["said"] = said
    held = {area: {"slices": int(len(g)), "said": round(float(g["said"].mean()), 3),
                   "seen": round(float(g["inside"].mean()), 3)} for area, g in d.groupby("area")}
    return {"step": HARD_STEP, "slices": int(len(d)), "inside": round(float(d["inside"].mean()), 3),
            "by_group": {g: {"n": int(counts.get(g, 0)), "inside": round(float(rate[i]), 3)}
                         for i, g in enumerate(GROUP_ORDER)},
            "winter_range": [round(float(per.quantile(q)), 2) for q in (0.1, 0.9)] if len(per) >= 5 else None,
            "held_out": held}


def lookup(table: dict, grain: str | None, mode: str, rel_depth: float, month: int) -> list[float] | None:
    """The shares (``GROUP_ORDER``) for one model layer; the page's ``layerConf`` does the same in the browser."""
    g = grain_group(grain)
    if g is None or mode not in MODES:
        return None
    cell = table["grain"].get(f"{g}|{mode}|{band(rel_depth)}|{season_part(month)}")
    return None if cell is None else cell["p"]
