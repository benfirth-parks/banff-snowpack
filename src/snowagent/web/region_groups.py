"""Groups of regional-map spots whose modelled snowpacks look alike (ADR-365).

Idea from Horton, Herla and Haegeli (2025, Geosci. Model Dev. 18, 193-209, doi:10.5194/gmd-18-193-2025), who cluster
simulated profiles into forecast regions by profile similarity. This is a light version for a few hundred spots:

* a profile is cut into ``BINS`` equal slices of its own height; each slice holds the share of each grain class;
* two slices are compared with a grain-class similarity table (simplified from the one in Herla et al. 2021,
  doi:10.5194/gmd-14-239-2021), the profile structure similarity is the sum over slices, scaled so a profile against itself is 1;
* snow depth similarity is ``min(hs) / max(hs)``; the two are mixed ``W_STRUCT : 1 - W_STRUCT``;
* average-linkage clustering on ``1 - similarity``; the number of groups in ``K_RANGE`` with the best silhouette.

No dynamic time warping: the spots are runs of one model on related weather, so their layers already line up by
relative height, and the grouping has to be cheap enough for every daily build. Display only: groups are a reading
aid over the model's own output, they add no layer, property or probability.
"""

from __future__ import annotations

import gzip
import json
from datetime import date
from pathlib import Path
from typing import Any

import numpy as np
from scipy.cluster.hierarchy import fcluster, linkage
from scipy.spatial.distance import squareform

FORMAT = "region-groups-1"
LIVE_FILE = "groups.json"
CLASSES = ("PP", "DF", "RG", "FC", "DH", "SH", "MF", "CR")
BINS = 20
W_STRUCT = 0.7
K_RANGE = (3, 6)
MIN_HS_CM = 10.0  # thinner than this is "little or no snow", not grouped by structure
MIN_SPOTS = 8  # fewer snow-covered spots than this are not grouped
LABEL = ("Groups of spots whose modelled snowpacks look alike today (layer types by height, and snow depth). A reading "
         "aid over the model's own profiles, not a field observation. Decision support only, not an avalanche forecast.")

_PAIRS = {("PP", "DF"): 0.8, ("DF", "RG"): 0.5, ("PP", "RG"): 0.2, ("FC", "DH"): 0.8, ("FC", "SH"): 0.6,
          ("DH", "SH"): 0.6, ("FC", "RG"): 0.2, ("MF", "CR"): 0.5}
SIM = np.eye(len(CLASSES))
for (_a, _b), _v in _PAIRS.items():
    SIM[CLASSES.index(_a), CLASSES.index(_b)] = SIM[CLASSES.index(_b), CLASSES.index(_a)] = _v

WORDS = {"PP": "new snow", "DF": "new snow", "RG": "settled snow", "FC": "facets", "DH": "depth hoar",
         "SH": "surface hoar", "MF": "melt forms", "CR": "crust"}


def class_mix(grain: str | None) -> dict[str, float]:
    """Grain code -> weights over ``CLASSES`` (rounding facets count half facets, half rounds; unknown -> {})."""
    g = (grain or "").strip()
    if g.startswith("FCxr"):
        return {"FC": 0.5, "RG": 0.5}
    if g.startswith("MFcr") or g.startswith("IF"):
        return {"CR": 1.0}
    return {g[:2]: 1.0} if g[:2] in CLASSES else {}


def vector(layers: list, bins: int = BINS) -> tuple[float, np.ndarray] | None:
    """(snow depth cm, ``bins`` x classes shares by relative height, bottom first) of a bottom-to-top profile of
    ``[thickness cm, grain, ...]`` layers. None for an empty profile."""
    hs = sum(float(x[0]) for x in layers or [] if float(x[0]) > 0)
    if hs <= 0:
        return None
    v = np.zeros((bins, len(CLASSES)))
    z = 0.0
    for layer in layers:
        t = float(layer[0])
        if t <= 0:
            continue
        lo, hi = z / hs * bins, (z + t) / hs * bins
        z += t
        mix = class_mix(layer[1])
        if not mix:
            continue
        for b in range(int(lo), min(bins, int(np.ceil(hi - 1e-9)))):
            share = min(hi, b + 1) - max(lo, b)
            for c, w in mix.items():
                v[b, CLASSES.index(c)] += share * w
    return hs, v


def similarity(hs: np.ndarray, vec: np.ndarray, w_struct: float = W_STRUCT) -> np.ndarray:
    """n x n similarity (0-1) of profiles given their depths (n) and vectors (n x bins x classes)."""
    flat = vec.reshape(len(vec), -1)
    struct = (vec @ SIM).reshape(len(vec), -1) @ flat.T
    own = np.sqrt(np.clip(np.diag(struct), 1e-12, None))  # a profile against itself scores 1, mixed slices too
    struct = struct / np.outer(own, own)
    hi = np.maximum(hs[:, None], hs[None, :])
    depth = np.minimum(hs[:, None], hs[None, :]) / np.where(hi > 0, hi, 1.0)
    s = w_struct * struct + (1 - w_struct) * depth
    np.fill_diagonal(s, 1.0)
    return np.clip(s, 0.0, 1.0)


def _silhouette(d: np.ndarray, lab: np.ndarray) -> np.ndarray:
    ks = np.unique(lab)
    member = (lab[None, :] == ks[:, None]).astype(float)  # groups x n
    size = member.sum(axis=1)
    mean_to = d @ member.T / size  # n x groups: mean distance to each group's members
    own = np.searchsorted(ks, lab)
    rows = np.arange(len(lab))
    n_own = size[own]
    a = mean_to[rows, own] * n_own / np.maximum(n_own - 1, 1)
    other = mean_to.copy()
    other[rows, own] = np.inf
    b = other.min(axis=1)
    return np.where(n_own > 1, (b - a) / np.maximum(np.maximum(a, b), 1e-9), 0.0)


def cluster(sim: np.ndarray, k_range: tuple[int, int] = K_RANGE) -> tuple[np.ndarray, float]:
    """(group number per profile from 0, mean silhouette). Average linkage; the group count in ``k_range`` with the
    best mean silhouette (fewer groups on a tie)."""
    n = len(sim)
    d = 1.0 - sim
    np.fill_diagonal(d, 0.0)
    if n < 3:
        return np.zeros(n, dtype=int), 0.0
    tree = linkage(squareform((d + d.T) / 2, checks=False), method="average")
    best: tuple[float, np.ndarray] | None = None
    for k in range(k_range[0], min(k_range[1], n - 1) + 1):
        lab = fcluster(tree, k, criterion="maxclust") - 1
        if len(np.unique(lab)) < 2:
            continue
        s = float(_silhouette(d, lab).mean())
        if best is None or s > best[0] + 1e-9:
            best = (s, lab)
    if best is None:
        return np.zeros(n, dtype=int), 0.0
    return best[1], round(best[0], 3)


def _describe(hs: np.ndarray, vec: np.ndarray) -> dict[str, Any]:
    """Plain-word summary of one group from its members' depths and vectors."""
    mean = vec.mean(axis=0)  # bins x classes
    share = {c: float(mean[:, i].mean()) for i, c in enumerate(CLASSES)}
    third = max(1, mean.shape[0] // 3)
    weak = lambda rows: float(rows[:, [CLASSES.index(c) for c in ("FC", "DH", "SH")]].sum(axis=1).mean())  # noqa: E731
    low, mid, top = weak(mean[:third]), weak(mean[third:-third]), weak(mean[-third:])
    med = float(np.median(hs))
    size = "Thin" if med < 60 else ("Medium" if med < 120 else "Deep")
    all_weak = share["FC"] + share["DH"] + share["SH"]
    if all_weak >= 0.6:
        what = "mostly facets and depth hoar"
    elif low >= 0.5 and all_weak >= 0.25:
        what = "weak sugary base under " + ("a crust and " if share["CR"] >= 0.08 else "") + "stronger snow"
    elif mid >= 0.4 or top >= 0.4:
        what = "facets in the middle or upper snowpack"
    elif share["MF"] + share["CR"] >= 0.4:
        what = "mostly melt forms and crusts"
    elif all_weak < 0.15:
        what = "mostly settled snow, few weak layers"
    else:
        what = "settled snow with some facets"
    new = (share["PP"] + share["DF"]) * med
    return {"name": f"{size}, {what}", "hs_cm": [int(round(float(np.percentile(hs, q)))) for q in (10, 50, 90)],
            "weak_share": int(round(100 * all_weak)), "weak_base": int(round(100 * low)),
            "crust_share": int(round(100 * share["CR"])), "new_cm": int(round(new)),
            "mix": {c: int(round(100 * v)) for c, v in share.items() if v >= 0.005}}


def group_profiles(profiles: dict[str, list], k_range: tuple[int, int] = K_RANGE) -> dict[str, Any] | None:
    """Group spots by their profiles ({spot id: bottom-to-top layers}).

    Returns ``{"groups": [...], "spot": {id: [group number, fit 0-100]}, "silhouette", "bare": [ids]}``. Groups are
    numbered from 1 by median snow depth, thinnest first; each carries its size, typical (most central) spot and a
    plain-word summary. ``fit`` is the spot's similarity to its group's typical spot. Spots under ``MIN_HS_CM`` are
    listed in ``bare`` and not grouped. None with fewer than ``MIN_SPOTS`` snow-covered spots."""
    ids, hs, vecs, bare = [], [], [], []
    for sid in sorted(profiles):
        v = vector(profiles[sid])
        if v is None or v[0] < MIN_HS_CM:
            bare.append(sid)
            continue
        ids.append(sid)
        hs.append(v[0])
        vecs.append(v[1])
    if len(ids) < MIN_SPOTS:
        return None
    hs_a, vec_a = np.array(hs), np.array(vecs)
    sim = similarity(hs_a, vec_a)
    lab, sil = cluster(sim, k_range)
    order = sorted(np.unique(lab), key=lambda k: (float(np.median(hs_a[lab == k])), int(k)))
    groups, spot = [], {}
    for num, k in enumerate(order, start=1):
        idx = np.flatnonzero(lab == k)
        centre = idx[int(np.argmax(sim[np.ix_(idx, idx)].mean(axis=1)))]
        g = {"id": num, "n": int(len(idx)), "typical": ids[centre]} | _describe(hs_a[idx], vec_a[idx])
        g["alike"] = int(round(100 * float(sim[np.ix_(idx, idx)].mean())))
        groups.append(g)
        for i in idx:
            spot[ids[i]] = [num, int(round(100 * float(sim[i, centre])))]
    return {"groups": groups, "spot": spot, "silhouette": sil, "bare": bare}


def live_groups(recs: list[dict]) -> dict[str, Any]:
    """Groups for the "This winter" view: one grouping for the latest nowcast profile ("now") and one per forecast
    step, over the named places (station check spots are left out: they are flat sensor sites)."""
    recs = [r for r in recs if r.get("kind") != "station" and r.get("profiles")]
    out: dict[str, Any] = {}
    now = {r["id"]: r["profiles"].get(r.get("nowcast_end")) or r["profiles"][sorted(r["profiles"])[-1]] for r in recs}
    g = group_profiles(now)
    if not g:
        return {"format": FORMAT, "label": LABEL, "method": method(), "times": out}
    out["now"] = g
    k = (len(g["groups"]),) * 2  # the forecast steps keep today's number of groups, so the slider reads steadily
    for step in sorted({s for r in recs for s in (r.get("forecast") or {})}):
        f = group_profiles({r["id"]: r["forecast"][step]["layers"] for r in recs
                            if (r.get("forecast") or {}).get(step, {}).get("layers")}, k)
        if f:
            out[step] = f
    return {"format": FORMAT, "label": LABEL, "method": method(), "times": out}


def method() -> dict[str, Any]:
    return {"bins": BINS, "w_struct": W_STRUCT, "k_range": list(K_RANGE), "min_hs_cm": MIN_HS_CM,
            "linkage": "average", "classes": list(CLASSES)}


def past_groups_file(out: Path, variant: str) -> str | None:
    """Groups per winter and week from 1 November for one setting of the past-winters map, read from the built spot
    files (``groups_<variant>.json.gz``). None when the setting has no weekly profiles."""
    vdir = out / "spots" / variant
    prof: dict[str, dict[int, dict[str, list]]] = {}
    for f in sorted(vdir.glob("*.json.gz")):
        for sid, sp in json.loads(gzip.decompress(f.read_bytes()))["spots"].items():
            for w, wv in sp["winters"].items():
                nov1 = date(int(w[:4]), 11, 1)
                for d, layers in (wv.get("profiles") or {}).items():
                    k = (date.fromisoformat(d) - nov1).days
                    if k >= 0 and k % 7 == 0:
                        prof.setdefault(w, {}).setdefault(k, {})[sid] = layers
    winters: dict[str, dict[str, Any]] = {}
    for w in sorted(prof):
        for k in sorted(prof[w]):
            g = group_profiles(prof[w][k])
            if g:
                g.pop("bare")
                winters.setdefault(w, {})[str(k)] = g
    if not winters:
        return None
    blob = {"format": FORMAT, "variant": variant, "label": LABEL, "method": method(), "winters": winters}
    name = f"groups_{variant}.json.gz"
    (out / name).write_bytes(gzip.compress(json.dumps(blob, separators=(",", ":")).encode(), 9, mtime=0))
    return name
