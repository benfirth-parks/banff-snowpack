"""Combined spot rule checked on field pits (exploratory, 2026-12-06).

Snowfall: nearest station's depth-matching boost, plus 0.14 per 100 m that the spot sits above that station
("up") or above/below it ("both"), or neither. Faceting: slower (x2.5) only where WorldCover shows under half
tree cover in the 210 m square around the spot (open slopes); standard in forest. Plain nearest-station runs with
standard / slower faceting everywhere are in spot_combo_test.csv for comparison.
"""
import sys
from concurrent.futures import ProcessPoolExecutor
from pathlib import Path

import pandas as pd

sys.path.insert(0, str(Path(__file__).parent))
from facet_check import pits  # noqa: E402
from snow_rule_loso import NEED  # noqa: E402
from spot_snow_test import near  # noqa: E402
from station_depth_test import ST  # noqa: E402

B = 0.14
SLOW = {"col_facet_gradient_k_m": 11.979326428550275 * 2.5}
SNOW = ["nearest station", "station + height above it", "station + height difference"]
_COV = None


def tree_share(lat: float, lon: float, w: int = 3) -> float:
    global _COV
    import rasterio
    from pyproj import Transformer
    if _COV is None:
        with rasterio.open("data/raw/region_terrain/cover_30m.tif") as s:
            _COV = (s.read(1), s.transform)
    a, t = _COV
    x, y = Transformer.from_crs("EPSG:4326", "EPSG:32611", always_xy=True).transform(lon, lat)
    c, r = ~t * (x, y)
    r, c = int(r), int(c)
    return float((a[r - w:r + w + 1, c - w:c + w + 1] == 10).mean())


def snow_rule(name: str):
    def f(lat, lon, z, ez):
        _, k = near(lat, lon)[0]
        dz = z - ST[k][2]
        if name == "station + height above it":
            dz = max(dz, 0.0)
        elif name == "nearest station":
            dz = 0.0
        return NEED[k] + B * dz / 100.0
    return f


def one(job):
    from carver_at_point import run_point_detail
    p, s = job
    open_slope = tree_share(p["lat"], p["lon"]) < 0.5
    snap = pd.Timestamp(p["t"].date()).tz_localize("UTC") + pd.Timedelta(hours=18)
    r = run_point_detail(p["lat"], p["lon"], p["season0"], snap=snap, boost_fn=snow_rule(s),
                         genes=SLOW if open_slope else None)
    return p | {"snow": s, "open": open_slope, "hs_model": r.get("mar1_hs_cm"),
                "facet_model": r.get("mar1_facet_cm"), "boost": r.get("boost")}


def main():
    ps = list(pits())
    with ProcessPoolExecutor(4) as ex:
        d = pd.DataFrame(list(ex.map(one, [(p, s) for p in ps for s in SNOW])))
    d = d.dropna(subset=["hs_model"])
    d = d[d.hs_obs > 0]
    d["depth_err"] = (d.hs_model - d.hs_obs).abs()
    d["depth_bias"] = d.hs_model - d.hs_obs
    d["facet_err"] = (d.facet_model / d.hs_model.clip(lower=1) - d.facet_obs / d.hs_obs).abs()
    d.to_csv("data/raw/region_terrain/spot_combined_rule.csv", index=False)
    pd.set_option("display.width", 200)
    print(d.groupby(["group", "snow"])[["boost", "depth_bias", "depth_err", "facet_err"]].mean().round(2).to_string())
    d["where"] = d.group.where(d.group == "plot", "away")
    print(d.groupby(["where", "snow"])[["depth_bias", "depth_err", "facet_err"]].mean().round(2).to_string())
    print(d.groupby(["group"])["open"].mean().round(2).to_string())


if __name__ == "__main__":
    main()
