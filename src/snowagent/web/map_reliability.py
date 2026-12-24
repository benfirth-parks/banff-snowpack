"""How often past field pits agreed with the regional map's layers (ADR-440).

The regional map draws one answer per layer. This module sets the map's own column, run at the spot and day of past
Parks field pits, beside what the pit showed, and counts: where the map drew this layer type in this third of the
pack, on what share of the depth did the pit show the same. The page draws that share beside each layer. It is a count
of past outcomes, not a model output, and it never changes a layer.

Layer types are the five of ``obs.region_check.grain_class``. A cell's evidence is its number of pits, not its depth, so
a thin layer drawn at 24 pits counts as 24; each cell borrows ``SHRINK`` pits from its parent (type, then all types).
Crusts are thin, so a crust is judged by whether the pit had one near it (the tolerance of ``region_check``).

Height, tree cover, aspect and part of the winter did not sharpen the table on winters left out, so it is the same
everywhere; the pits themselves are listed by place, so the page can show where the map was checked and how it did.
Only the winters it is given enter the table: the build script gives it the open winters.
"""

from __future__ import annotations

import math

import pandas as pd

from snowagent.obs.region_check import (
    WEAK_TOL_CM,
    WEAK_TOL_FRAC,
    _class_at,
    _spans,
    grain_class,
    model_rows,
    pit_rows,
)

VERSION = "map-reliability-1"
DECISION = "ADR-440"
TYPES = ("new", "rounded", "facets", "melt", "crust")
BANDS = ("top", "mid", "low")  # thirds of the pack from the surface
SHRINK = 3.0  # pits borrowed from the parent cell
N_HEIGHTS = 50
MONTHS = (12, 1, 2, 3, 4)  # the months the pits cover
KEYS = ("pg", "band")
PLACE_KM = 0.5  # pits closer than this are shown as one place
HEIGHTS = (("below 1,900 m", 0, 1900), ("1,900 to 2,250 m", 1900, 2250), ("2,250 m and up", 2250, 9999))


def band(rel_depth: float) -> str:
    """The third of the pack, from depth below the surface as a share of the pack (0 = top)."""
    return "top" if rel_depth < 1 / 3 else "mid" if rel_depth < 2 / 3 else "low"


def pit_slices(tr: dict, layers: list) -> tuple[list[dict], list[bool], float | None, float]:
    """One pit against the map's column: the map's and the pit's type (``pg``, ``og``) at evenly spaced shares of the
    depth, whether each map crust had a pit crust near it, and the two snow depths (cm)."""
    hs, prow = pit_rows(tr)
    mrow = model_rows(layers)
    hm = mrow[-1]["top"] if mrow else 0.0
    if not hs or not prow or hm <= 0:
        return [], [], hs, hm
    rows = []
    for i in range(N_HEIGHTS):
        f = (i + 0.5) / N_HEIGHTS
        o, p = _class_at(prow, f * hs), _class_at(mrow, f * hm)
        if o and p:
            rows.append({"pg": p, "og": o, "band": band(1 - f), "hit": float(o == p)})
    tol = max(WEAK_TOL_CM, WEAK_TOL_FRAC * hs)
    pc = _spans(prow, lambda r: r["crust"])
    mc = _spans(mrow, lambda r: grain_class(r["g"]) == "crust")
    k = hs / hm
    return rows, [any(a * k - tol <= y and x <= b * k + tol for x, y in pc) for a, b in mc], hs, hm


def typed_heights(tr: dict, layers: list) -> list[int]:
    """Which of the evenly spaced heights ``pit_slices`` compared: both the map and the pit name a type there."""
    hs, prow = pit_rows(tr)
    mrow = model_rows(layers)
    hm = mrow[-1]["top"]
    return [i for i in range(N_HEIGHTS)
            if _class_at(prow, (i + 0.5) / N_HEIGHTS * hs) and _class_at(mrow, (i + 0.5) / N_HEIGHTS * hm)]


def predict(train: pd.DataFrame, cells: pd.DataFrame, k: float = SHRINK) -> list[float]:
    """The chance that a pit shows the map's own type, for ``cells`` (``pg``, ``band``), counted on ``train`` slices
    (``id``, ``pg``, ``band``, ``hit``). Every pit counts the same in the overall share the cells fall back on."""
    p = pd.Series(train.groupby("id")["hit"].mean().mean(), index=cells.index)
    for i in range(1, len(KEYS) + 1):
        lv = list(KEYS[:i])
        g = train.groupby([*lv, "id"])["hit"].mean().groupby(level=lv).agg(hits="sum", pits="size")
        j = cells[lv].merge(g, left_on=lv, right_index=True, how="left").fillna(0.0)
        j.index = cells.index
        p = (j["hits"] + k * p) / (j["pits"] + k)
    return p.tolist()


def table(slices: pd.DataFrame) -> dict[str, dict]:
    """``type|third`` -> the chance (``p``), the pits behind it (``n``) and what those pits showed instead
    (``other``: share of the depth by type, the map's own left out, largest first)."""
    grid = pd.MultiIndex.from_product([TYPES, BANDS], names=list(KEYS)).to_frame(index=False)
    p = predict(slices, grid)
    out = {}
    for i, r in grid.iterrows():
        d = slices[(slices["pg"] == r["pg"]) & (slices["band"] == r["band"])]
        o = d[d["og"] != d["pg"]].groupby(["og", "id"]).size() / d.groupby("id").size() if len(d) else pd.Series(dtype=float)
        n = d["id"].nunique()
        sh = (o.groupby(level="og").sum() / n).sort_values(ascending=False) if len(o) else {}
        out[f"{r['pg']}|{r['band']}"] = {"p": round(p[i], 3), "n": int(n),
                                        "other": [[g, round(float(v), 2)] for g, v in sh.items() if v >= 0.05]}
    return out


def expected_match(tab: dict, layers: list) -> float | None:
    """The depth-weighted chance over a whole map profile (``[thickness, grain, ...]`` bottom to top); the page's
    ``REL.expected`` does the same."""
    rows = model_rows([(a[0], a[1], None) for a in layers if a[0] > 0])
    total = rows[-1]["top"] if rows else 0.0
    if total <= 0:
        return None
    s = 0.0
    for i in range(N_HEIGHTS):
        f = (i + 0.5) / N_HEIGHTS
        g = _class_at(rows, f * total)
        if g is None:
            return None
        s += tab[f"{g}|{band(1 - f)}"]["p"]
    return s / N_HEIGHTS


def held_out(slices: pd.DataFrame) -> dict:
    """Each winter judged by the table of the others: squared error of the chance against one overall number (each pit
    the same weight), said against seen by layer type, and by thirds of the pits ranked on their expected match."""
    parts = []
    for w, te in slices.groupby("winter"):
        tr = slices[slices["winter"] != w]
        parts.append(te.assign(said=predict(tr, te), one=tr.groupby("id")["hit"].mean().mean()))
    h = pd.concat(parts)
    h["e_table"], h["e_one"] = (h["said"] - h["hit"]) ** 2, (h["one"] - h["hit"]) ** 2
    pit = h.groupby(["winter", "id"])[["said", "hit", "e_table", "e_one"]].mean()
    per = pit.groupby(level="winter").mean()
    pit["third"] = pd.qcut(pit["said"].rank(method="first"), 3, labels=["low", "middle", "high"])
    th = pit.groupby("third", observed=True)[["said", "hit"]].agg(["mean", "size"])
    ty = h.groupby(["pg", "id"])[["said", "hit"]].mean().groupby(level="pg").agg(["mean", "size"])
    return {"error_one_number": round(float(pit["e_one"].mean()), 4), "error_table": round(float(pit["e_table"].mean()), 4),
            "winters_better": int((per["e_table"] < per["e_one"]).sum()), "winters": len(per),
            "by_type": {str(t): {"pits": int(r[("said", "size")]), "said": round(float(r[("said", "mean")]), 2),
                                 "seen": round(float(r[("hit", "mean")]), 2)} for t, r in ty.iterrows()},
            "spots": [{"group": str(t), "pits": int(r[("said", "size")]), "said": round(float(r[("said", "mean")]), 2),
                       "seen": round(float(r[("hit", "mean")]), 2)} for t, r in th.iterrows()]}


def km(a: tuple[float, float], b: tuple[float, float]) -> float:
    dy = (a[0] - b[0]) * 111.2
    return math.hypot(dy, (a[1] - b[1]) * 111.2 * math.cos(math.radians((a[0] + b[0]) / 2)))


def places(pits: pd.DataFrame) -> list[dict]:
    """Pits (``lat``, ``lon``, ``elev``, ``plot``, ``date``, ``match``, ``depth_miss``) gathered into places."""
    groups: list[list] = []
    for r in pits.sort_values("date").itertuples():
        near = [g for g in groups if g[0].plot == r.plot and abs(g[0].elev - r.elev) <= 100
                and km((g[0].lat, g[0].lon), (r.lat, r.lon)) <= PLACE_KM]
        near[0].append(r) if near else groups.append([r])
    out = []
    for g in groups:
        m = [x.match for x in g]
        out.append({"lat": round(sum(x.lat for x in g) / len(g), 5), "lon": round(sum(x.lon for x in g) / len(g), 5),
                    "elev": round(sum(x.elev for x in g) / len(g)), "plot": bool(g[0].plot), "n": len(g),
                    "match": round(sum(m) / len(m), 2), "worst": round(min(m), 2), "best": round(max(m), 2),
                    "depth_miss": round(sum(x.depth_miss for x in g) / len(g)), "from": g[0].date, "to": g[-1].date})
    return out


def by_height(pits: pd.DataFrame, draws: int = 4000, seed: int = 0) -> list[dict]:
    """Match and depth miss by height away from the study plots, with the 90% range from resampling pits."""
    import numpy as np

    rng = np.random.default_rng(seed)
    out = []
    for name, lo, hi in HEIGHTS:
        d = pits[~pits["plot"] & (pits["elev"] >= lo) & (pits["elev"] < hi)]
        m = d["match"].to_numpy()
        q = np.percentile(m[rng.integers(0, len(m), (draws, len(m)))].mean(axis=1), [5, 95])
        out.append({"name": name, "pits": len(d), "match": round(float(m.mean()), 2),
                    "range": [round(float(x), 2) for x in q], "depth_miss": round(float(d["depth_miss"].median()))})
    return out
