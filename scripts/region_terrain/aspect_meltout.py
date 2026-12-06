"""Melt-out on the four Bow Summit test slopes: Sentinel-2 scene classification (approved as a check only, ADR-122)
against Carver with flat-ground sun and with tilted, shadowed sun (exploratory, 2026-12-05). Springs 2017, 2018,
2022, 2023 (no locked winter)."""
import json
import sys
from concurrent.futures import ProcessPoolExecutor, ThreadPoolExecutor
from pathlib import Path

import numpy as np
import pandas as pd

sys.path.insert(0, str(Path(__file__).parent))
sys.path.insert(0, str(Path(__file__).parent.parent / "site_terrain"))
import carver_at_point as cap  # noqa: E402
from aspect_test import pick  # noqa: E402
from s2_melt import items, read  # noqa: E402

SPRINGS = [2017, 2018, 2022, 2023]


def s2(lat, lon, year):
    jobs = [(d, h, lon, lat) for d, h, _ in items(lon, lat, year)]
    with ThreadPoolExecutor(16) as ex:
        got = list(ex.map(read, jobs))
    obs = {}
    for date, px in got:
        if not px or len(px) != 9:
            continue
        px = np.array(px)
        if np.isin(px, [4, 5, 6, 7, 11, 2]).sum() < 7 or px[4] not in (4, 5, 6, 7, 11, 2):
            continue
        obs[date] = float((px == 11).mean())
    ds = sorted(obs)
    snow = [d for d in ds if obs[d] >= 0.5]
    first = next((d for i, d in enumerate(ds[:-1]) if obs[d] == 0 and obs[ds[i + 1]] == 0 and any(s < d for s in snow)), None)
    last = max((s for s in snow if first is None or s < first), default=None)
    return {"last_snow": last, "first_bare": first, "clear_views": len(ds)}


def model(job):
    name, (lat, lon), y, mode = job
    r = cap.run_point_detail(lat, lon, y - 1, sloped=(mode == "slope"))
    return name, y, mode, r["melt_out"] or "after Jun 30"  # the ERA5 box holds no July or August


def main():
    pts = pick()
    rows = {}
    for n, (lat, lon) in pts.items():
        for y in SPRINGS:
            rows[(n, y)] = s2(lat, lon, y)
            print(n, y, rows[(n, y)], flush=True)
    jobs = [(n, p, y, m) for n, p in pts.items() for y in SPRINGS for m in ("flat", "slope")]
    with ProcessPoolExecutor(4) as ex:
        for n, y, m, mo in ex.map(model, jobs):
            rows[(n, y)][f"model_{m}"] = mo
    d = pd.DataFrame([{"aspect": n, "spring": y, **v} for (n, y), v in rows.items()])
    d.to_csv("data/raw/region_terrain/aspect_meltout.csv", index=False)
    print(d.to_string())


if __name__ == "__main__":
    main()
