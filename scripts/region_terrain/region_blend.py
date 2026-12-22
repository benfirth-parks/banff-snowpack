"""Blend of the regional map's grain types with a simple guess (exploratory, 2026-12-22; display rule only).

Classes are the five of ``snowagent.obs.region_check.grain_class`` (new, rounded, facets, melt, crust). A table counts,
over pits of other winters, the centimetres of each pit class seen for a key; a piece of the map's profile is relabelled
to the most common pit class of its key. Keys:
  G2  (height band of 10, month)                 the learned simple guess: the map is not used
  B1  (map class, height band of 5, month)       table blend
  B2  as B1, map facets / hoar never relabelled  weak layers kept
  B3  as B2 with 10 height bands
  B4  (map class, height band of 10, month), no protection; a thin key falls back to G2's class, not the map's
      (added after the first scores, see the test card)
A key with under MIN_CM of pit samples keeps the map's class. November uses December's table, May April's.
"""
from collections import defaultdict

from snowagent.obs.region_check import STEP_CM, _class_at, grain_class, model_rows, pit_rows

MIN_CM = 30.0
CODE = {"new": "DF", "rounded": "RG", "facets": "FC", "melt": "MF", "crust": "MFcr"}
KINDS = {"G2": (10, False, False), "B1": (5, True, False), "B2": (5, True, True), "B3": (10, True, True), "B4": (10, True, False)}


def month_bin(m: int) -> int:
    return {11: 12, 10: 12, 5: 4, 6: 4}.get(m, m)


def _key(kind: str, mclass: str | None, rel: float, month: int):
    bands, use_map, _ = KINDS[kind]
    b = min(int(rel * bands), bands - 1)
    return (mclass or "none", b, month_bin(month)) if use_map else (b, month_bin(month))


def samples(tr: dict, layers: list):
    """(relative height, pit class, map class) at each 1 cm of the pit, as compare_pit steps."""
    hs_p, prow = pit_rows(tr)
    mrow = model_rows(layers)
    if not prow or not hs_p or not mrow or mrow[-1]["top"] <= 0:
        return
    hs_m = mrow[-1]["top"]
    z = STEP_CM / 2
    while z < hs_p:
        a = _class_at(prow, z)
        if a is not None:
            yield z / hs_p, a, _class_at(mrow, z / hs_p * hs_m)
        z += STEP_CM


def fit(kind: str, pits: list[dict]) -> dict:
    """pits: [{tr, layers, month}] -> {key: {pit class: cm}}."""
    t: dict = defaultdict(lambda: defaultdict(float))
    for p in pits:
        for rel, a, b in samples(p["tr"], p["layers"]):
            t[_key(kind, b, rel, p["month"])][a] += STEP_CM
    return {k: dict(v) for k, v in t.items()}


def apply(kind: str, table: dict, layers: list, month: int, backoff: dict | None = None) -> list:
    """The map's layers ``[thickness cm, grain, P]`` relabelled piece by piece; same total depth."""
    bands, _, protect = KINDS[kind]
    rows = model_rows(layers)
    if not rows:
        return layers
    hs = rows[-1]["top"]
    if kind == "G2":
        rows = [{"bot": 0.0, "top": hs, "g": None}]
    cuts = [hs * i / bands for i in range(1, bands)]
    out: list = []
    for r in rows:
        edges = [r["bot"]] + [c for c in cuts if r["bot"] < c < r["top"]] + [r["top"]]
        mc = grain_class(r["g"])
        for a, b in zip(edges[:-1], edges[1:], strict=True):
            g = r["g"]
            if not (protect and mc == "facets"):
                cell = table.get(_key(kind, mc, min((a + b) / 2 / hs, 0.999), month)) or {}
                if sum(cell.values()) < MIN_CM and backoff is not None:
                    cell = backoff.get(_key("G2", None, min((a + b) / 2 / hs, 0.999), month)) or {}
                if sum(cell.values()) >= MIN_CM:
                    best = max(cell, key=cell.get)
                    if best != mc:
                        g = CODE[best]
            if g is None:
                g = r["g"]
            if out and out[-1][1] == g:
                out[-1][0] += b - a
            else:
                out.append([b - a, g, None])
    return [[round(th, 2), g, p] for th, g, p in out]


def plain_guess(layers: list) -> list:
    hs = sum(float(x[0]) for x in layers)
    return [[hs / 2, "FC", None], [hs / 2, "DF", None]]
