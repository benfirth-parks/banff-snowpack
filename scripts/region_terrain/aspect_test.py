"""Sun on slopes: Carver on real 30-40 degree slopes facing N, E, S and W near Bow Summit, flat-ground sun against
tilted and shadowed sun (exploratory, 2026-12-05). Winters 2016-17, 2017-18, 2021-22, 2022-23 (no locked winter)."""
import sys
from concurrent.futures import ProcessPoolExecutor
from pathlib import Path

import numpy as np
import pandas as pd
import rasterio
from pyproj import Transformer

sys.path.insert(0, str(Path(__file__).parent))
D = "data/raw/region_terrain/"
SEASONS = [2016, 2017, 2021, 2022]
CENTRE = (51.70946, -116.47950)  # Bow Summit
SECT = {"N": 0, "E": 90, "S": 180, "W": 270}


def pick():
    r = {n: rasterio.open(D + f"{n}_90m.tif").read(1) for n in ("elev", "slope", "aspect")}
    with rasterio.open(D + "elev_90m.tif") as s:
        t = s.transform
    x0, y0 = Transformer.from_crs("EPSG:4326", "EPSG:32611", always_xy=True).transform(CENTRE[1], CENTRE[0])
    rows, cols = np.mgrid[0:r["elev"].shape[0], 0:r["elev"].shape[1]]
    x, y = t.c + (cols + 0.5) * t.a, t.f + (rows + 0.5) * t.e
    near = np.hypot(x - x0, y - y0) < 8000
    ok = near & (r["elev"] > 2250) & (r["elev"] < 2400) & (r["slope"] > 30) & (r["slope"] < 40)
    to_ll = Transformer.from_crs("EPSG:32611", "EPSG:4326", always_xy=True)
    out = {}
    for name, a in SECT.items():
        d = np.abs((r["aspect"] - a + 180) % 360 - 180)
        m = ok & (d < 15)
        i = np.argmin(np.where(m, np.hypot(x - x0, y - y0), np.inf))
        lon, lat = to_ll.transform(x.flat[i], y.flat[i])
        out[name] = (lat, lon)
    return out


def one(job):
    from carver_at_point import run_point_detail
    name, (lat, lon), y, mode = job
    return name, y, mode, run_point_detail(lat, lon, y, sloped=(mode == "slope"))


def main():
    pts = pick()
    print(pts, flush=True)
    jobs = [(n, p, y, m) for n, p in pts.items() for y in SEASONS for m in ("flat", "slope")]
    rows = []
    with ProcessPoolExecutor(4) as ex:
        for n, y, m, r in ex.map(one, jobs):
            rows.append({"aspect": n, "season": y, "sun": m, **r})
    d = pd.DataFrame(rows)
    d.to_csv(D + "aspect_test.csv", index=False)
    pd.set_option("display.width", 200)
    print(d.groupby(["aspect", "sun"])[[c for c in d.columns if c not in ("aspect", "season", "sun", "melt_out")]].mean().round(1))


if __name__ == "__main__":
    main()
