"""Named spots for the regional snowpack map (ADR-198): highway avalanche start zones and ski touring slopes.

Reads config/region_named_places.json (Parks Canada closure areas and rated touring trips in Banff, Yoho and
Kootenay, located from the Canadian Geographical Names Database) and picks real 30 m cells around each place from
the region terrain (``scripts/region_terrain/build_region_terrain.py --step dem`` and ``--step cover``):

* highway places: start-zone cells 30-45 degrees, within 3.5 km of the place, at least 500 m above the highway and
  within 4 km of it, facing it (aspect within 50 degrees of the direction to the nearest highway point). Two per
  place: an upper cell (75th percentile of height) and a lower one (40th), at least 300 m apart.
* touring places: cells 25-40 degrees, within 2.5 km and above 1,900 m, one per quarter (north, east, south, west)
  near that quarter's median height, if the quarter has at least 20 cells.

Each spot gets the region work's terrain unit (``slope_unit.slope_unit``: slope, aspect, horizon, sky view) and the
nearest snow station's snowfall boost, and is written in the format of ``region_columns.json`` (plus name, kind,
park, role) so ``region_columns.py run`` can model it unchanged. ``era5_elev_m`` is left for the run step.

usage: python scripts/region_named_spots.py --region-root PATH_WITH_data/raw/region_terrain_AND_scripts/region_terrain
           [--roads roads.geojson] [--out data/processed/region_named_columns.json]
"""

from __future__ import annotations

import argparse
import json
import math
import re
import sys
from pathlib import Path

import numpy as np

ROOT = Path(__file__).resolve().parents[1]
LON_BANDS = {"east": (-115.95, -115.30), "middle": (-116.55, -115.95), "west": (-117.20, -116.55)}
Z_BANDS = [(1600, 1900), (1900, 2200), (2200, 2500), (2500, 2800), (2800, 3600)]
ASPECTS = ["N", "NE", "E", "SE", "S", "SW", "W", "NW"]
# snow stations and the boost matching each one's depth: copied from scripts/region_terrain (station_depth_test.ST,
# snow_rule_loso.NEED, 2026-12-05) so this step needs no weather data; the run step may recompute them
STATIONS = {"bow_summit": (51.70946, -116.47950, 1.09), "stanley_lower": (51.185, -116.089, 1.15),
            "bosworth_lower": (51.457, -116.358, 1.54), "sunshine_village_ab_env": (51.078358, -115.782455, 1.51),
            "simpson_lower": (50.98516, -115.98430, 1.89)}


def km(a: float, b: float, c: float, d: float) -> float:
    return math.hypot((a - c) * 111.2, (b - d) * 111.2 * math.cos(math.radians(a)))


def slug(s: str) -> str:
    return re.sub(r"[^a-z0-9]+", "-", s.lower()).strip("-")


def band_of(lon: float) -> str:
    return next((k for k, (w, e) in LON_BANDS.items() if w <= lon < e), "west" if lon < -116.55 else "east")


def z_band_of(z: float) -> str:
    for z0, z1 in Z_BANDS:
        if z0 <= z < z1:
            return f"{z0}-{z1}"
    return "1600-1900" if z < 1600 else "2800-3600"


def road_points(roads: Path, to_utm) -> dict[str, np.ndarray]:
    """Highway vertices in UTM, densified to about 100 m, by highway number."""
    g = json.loads(roads.read_text())
    out: dict[str, list] = {}
    for f in g["features"]:
        geom = f["geometry"]
        lines = geom["coordinates"] if geom["type"] == "MultiLineString" else [geom["coordinates"]]
        for line in lines:
            xy = np.array([to_utm.transform(lo, la) for lo, la in line])
            for a, b in zip(xy[:-1], xy[1:], strict=False):
                n = max(1, int(np.hypot(*(b - a)) // 100))
                out.setdefault(f["properties"]["road"], []).extend(a + (b - a) * t for t in np.linspace(0, 1, n, endpoint=False))
    return {k: np.array(v) for k, v in out.items()}


def main() -> None:
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    ap.add_argument("--region-root", type=Path, default=ROOT,
                    help="folder holding data/raw/region_terrain/*_30m.tif and scripts/region_terrain/")
    ap.add_argument("--places", type=Path, default=ROOT / "config" / "region_named_places.json")
    ap.add_argument("--roads", type=Path, default=ROOT / "web" / "research-data" / "region" / "roads.geojson")
    ap.add_argument("--out", type=Path, default=ROOT / "data" / "processed" / "region_named_columns.json")
    a = ap.parse_args()

    import os

    import rasterio
    from pyproj import Transformer

    os.chdir(a.region_root)  # slope_unit reads data/raw/region_terrain/elev_30m.tif relative to the root
    sys.path.insert(0, str(a.region_root / "scripts" / "region_terrain"))
    from slope_unit import slope_unit

    with rasterio.open("data/raw/region_terrain/elev_30m.tif") as s:
        z = s.read(1).astype(float)
        t = s.transform
    with rasterio.open("data/raw/region_terrain/cover_30m.tif") as s:
        cov = s.read(1)
    gy, gx = np.gradient(z, 30.0)
    slope = np.degrees(np.arctan(np.hypot(gx, gy)))
    aspect = np.degrees(np.arctan2(-gx, gy)) % 360.0  # direction the slope faces, clockwise from north
    to_utm = Transformer.from_crs("EPSG:4326", "EPSG:32611", always_xy=True)
    to_ll = Transformer.from_crs("EPSG:32611", "EPSG:4326", always_xy=True)
    roads = road_points(a.roads, to_utm)
    places = json.loads(a.places.read_text())["places"]
    spots = []
    for p in places:
        px, py = to_utm.transform(p["lon"], p["lat"])
        rad = 3500 if p["kind"] == "hwy" else 2500
        c0, r0 = int((px - t.c) / t.a), int((py - t.f) / t.e)
        n = int(rad / 30) + 1
        rs, cs = slice(max(r0 - n, 0), r0 + n + 1), slice(max(c0 - n, 0), c0 + n + 1)
        zz, sl, asp, cv = z[rs, cs], slope[rs, cs], aspect[rs, cs], cov[rs, cs]
        rr, cc = np.indices(zz.shape)
        x = t.c + (cc + cs.start + 0.5) * t.a
        y = t.f + (rr + rs.start + 0.5) * t.e
        ok = (np.hypot(x - px, y - py) <= rad) & (cv != 80) & (cv != 0) & np.isfinite(zz)
        picks: list[tuple[int, str]] = []
        if p["kind"] == "hwy":
            rp = roads[p["road"]]
            near = rp[np.hypot(rp[:, 0] - px, rp[:, 1] - py) < rad + 5000]
            if not len(near):
                print(f"{p['name']}: no highway nearby, skipped")
                continue
            idx = np.flatnonzero(ok & (sl >= 30) & (sl <= 45))
            dx = near[None, :, 0] - x.flat[idx][:, None]
            dy = near[None, :, 1] - y.flat[idx][:, None]
            d = np.hypot(dx, dy)
            j = d.argmin(1)
            dist = d[np.arange(len(idx)), j]
            bearing = (np.degrees(np.arctan2(dx[np.arange(len(idx)), j], dy[np.arange(len(idx)), j]))) % 360
            diff = np.abs((asp.flat[idx] - bearing + 180) % 360 - 180)
            road_z = np.array([_z_at(z, t, *near[k]) for k in j])
            keep = (dist <= 4000) & (diff <= 50) & (zz.flat[idx] >= road_z + 500)
            idx = idx[keep]
            if len(idx) < 5:
                print(f"{p['name']}: only {len(idx)} start-zone cells facing the highway, skipped")
                continue
            for q, role in ((0.75, "upper start zone"), (0.40, "lower start zone")):
                target = np.quantile(zz.flat[idx], q)
                order = idx[np.argsort(np.abs(zz.flat[idx] - target))]
                for k in order:
                    if all(math.hypot(x.flat[k] - x.flat[m], y.flat[k] - y.flat[m]) >= 300 for m, _ in picks):
                        picks.append((int(k), role))
                        break
        else:
            idx = np.flatnonzero(ok & (sl >= 25) & (sl <= 40) & (zz >= 1900))
            quarter = ((asp.flat[idx] + 45) % 360 // 90).astype(int)
            for qi, qn in enumerate(["north", "east", "south", "west"]):
                sub = idx[quarter == qi]
                if len(sub) < 20:
                    continue
                k = sub[np.argmin(np.abs(zz.flat[sub] - np.median(zz.flat[sub])))]
                picks.append((int(k), f"{qn}-facing slope"))
        for i, (k, role) in enumerate(picks):
            lo, la = to_ll.transform(x.flat[k], y.flat[k])
            sid = f"named-{p['kind']}-{slug(p['name'])}-{i}"
            unit, elev = slope_unit(la, lo, sid)
            st = min(STATIONS, key=lambda s_: km(la, lo, STATIONS[s_][0], STATIONS[s_][1]))
            sec = ASPECTS[int(((unit.aspect_deg + 22.5) % 360) // 45)]
            spots.append({"id": sid, "name": p["name"], "kind": p["kind"], "park": p["park"], "role": role,
                          "note": p.get("note"), "band": band_of(lo), "z_band": z_band_of(elev),
                          "steep": "steep" if unit.slope_deg >= 30 else "gentle", "aspect": sec, "lat": la,
                          "lon": lo, "elev_m": elev, "era5_elev_m": None, "station": st,
                          "station_km": round(km(la, lo, *STATIONS[st][:2]), 1), "boost": STATIONS[st][2],
                          "unit": json.loads(unit.model_dump_json())})
        print(f"{p['name']}: {len(picks)} spots")
    a.out.parent.mkdir(parents=True, exist_ok=True)
    a.out.write_text(json.dumps(spots, indent=0))
    print(len(spots), "named spots ->", a.out)


def _z_at(z: np.ndarray, t, x: float, y: float) -> float:
    r, c = int((y - t.f) / t.e), int((x - t.c) / t.a)
    if 0 <= r < z.shape[0] and 0 <= c < z.shape[1]:
        return float(z[r, c])
    return float("nan")


if __name__ == "__main__":
    main()
