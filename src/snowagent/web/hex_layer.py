"""The regional map's 2.5 km hexagon layer: SK38-CCL at the typical start zone of each hexagon (ADR-1027).

Research preview. The numbers come from the main model run at every start zone (`scripts/build_hex_layer.py`); this
module only gathers them per hexagon and places the hexagons on the map picture. It invents nothing: a hexagon with
no start zone, or whose start zones hold no layer to read, carries no value. Not a hazard class or a danger rating.
"""

from __future__ import annotations

from collections.abc import Iterable, Mapping, Sequence
from typing import Any

import numpy as np

BANDS = ("alpine", "treeline", "below treeline")
LABEL = (
    "Research preview, not checked this winter against any pit or bulletin. On ten past winters this reading sorted "
    "the days no better than the weather record alone. Not a hazard class or a danger rating. Decision support only, "
    "not an avalanche forecast."
)


def weighted_median(values: Sequence[float], weights: Sequence[float]) -> float | None:
    """The value at half the total weight (the lower one on a tie); None when nothing is finite."""
    v, w = np.asarray(values, dtype=float), np.asarray(weights, dtype=float)
    ok = np.isfinite(v) & np.isfinite(w) & (w > 0)
    if not ok.any():
        return None
    v, w = v[ok], w[ok]
    i = np.argsort(v, kind="stable")
    c = np.cumsum(w[i])
    return float(v[i][np.searchsorted(c, c[-1] / 2)])


def _cell(rows: list[Mapping[str, Any]]) -> list | None:
    """[SK38-CCL typical, lowest, highest, its layer's depth cm, snow depth cm, start zones] for one group of zones."""
    if not rows:
        return None
    ha = [float(r["hectares"]) for r in rows]
    num = lambda k: [np.nan if r.get(k) is None else float(r[k]) for r in rows]  # noqa: E731
    ccl, finite = num("ccl"), [x for x in num("ccl") if np.isfinite(x)]
    rnd = lambda x, n: None if x is None else round(x, n)  # noqa: E731
    return [
        rnd(weighted_median(ccl, ha), 2),
        rnd(min(finite) if finite else None, 2),
        rnd(max(finite) if finite else None, 2),
        rnd(weighted_median(num("layer_depth_cm"), ha), 0),
        rnd(weighted_median(num("hs_cm"), ha), 0),
        len(rows),
    ]


def _ring(feature: Mapping[str, Any]) -> list[list[float]]:
    g = feature["geometry"]
    ring = g["coordinates"][0] if g["type"] == "Polygon" else g["coordinates"][0][0]
    return [list(p[:2]) for p in ring[:-1]]


def map_xy(lon: float, lat: float, bounds: Sequence[float], crs: str = "EPSG:32611") -> list[float]:
    """Position on the map picture as fractions from its left and top edges."""
    from pyproj import Transformer

    e, n = Transformer.from_crs("EPSG:4326", crs, always_xy=True).transform(lon, lat)
    return [round((e - bounds[0]) / (bounds[2] - bounds[0]), 5), round((bounds[3] - n) / (bounds[3] - bounds[1]), 5)]


def build(
    hexagons: Mapping[str, Any],
    zones: Iterable[Mapping[str, Any]],
    map_meta: Mapping[str, Any],
    *,
    as_of: str,
    trace: Mapping[str, Any],
) -> dict[str, Any]:
    """The layer's file. `zones` rows: hex, height_band, hectares, ccl, layer_depth_cm, hs_cm (None where the run
    holds no value). `trace` must carry run_id, config_sha256, forcing_hash and genome_hash (CLAUDE.md principle 2)."""
    missing = [k for k in ("run_id", "config_sha256", "forcing_hash", "genome_hash") if not trace.get(k)]
    if missing:
        raise ValueError(f"hexagon layer needs its trace: {', '.join(missing)} missing")
    by_hex: dict[str, list[Mapping[str, Any]]] = {}
    n = 0
    for z in zones:
        if z["height_band"] not in BANDS:
            raise ValueError(f"unknown height band {z['height_band']!r}")
        by_hex.setdefault(str(z["hex"]), []).append(z)
        n += 1
    out = []
    for f in hexagons["features"]:
        hid = str(f["properties"].get("id", f.get("id")))
        rows = by_hex.pop(hid, [])
        v = {"all": _cell(rows)} | {b: _cell([r for r in rows if r["height_band"] == b]) for b in BANDS}
        out.append(
            {
                "id": hid,
                "region": f["properties"].get("region"),
                "xy": [map_xy(lon, lat, map_meta["bounds"], map_meta.get("crs", "EPSG:32611")) for lon, lat in _ring(f)],
                "v": {k: c for k, c in v.items() if c},
            }
        )
    if by_hex:
        raise ValueError(f"start zones in hexagons that are not on the map: {sorted(by_hex)[:5]}")
    return {
        "schema_version": 1,
        "label": LABEL,
        "as_of": as_of,
        "cell_km": 2.5,
        "bands": ["all", *BANDS],
        "fields": ["sk38_ccl", "sk38_ccl_low", "sk38_ccl_high", "layer_depth_cm", "hs_cm", "start_zones"],
        "start_zones": n,
        "profile_ids": [],
        **dict(trace),
        "hexagons": out,
    }
