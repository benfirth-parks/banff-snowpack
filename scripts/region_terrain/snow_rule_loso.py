"""Leave-one-station-out check of a snowfall rule for points with no station (exploratory, 2026-12-05).

Rule: ERA5 snowfall boost = a + b x (point height - ERA5 square height), a and b fitted on the other four stations'
matching boosts (from station_depth_test.py era5). Compared with one shared boost (the others' mean). Real Carver
runs at the held-out station; daily depth error December to April.
"""
import sys
from concurrent.futures import ProcessPoolExecutor
from pathlib import Path
import numpy as np
import pandas as pd
sys.path.insert(0, str(Path(__file__).parent))
from carver_at_point import run_point  # noqa: E402
from station_depth_test import SEASONS, ST, observed  # noqa: E402

NEED = {"bow_summit": 1.09, "stanley_lower": 1.15, "bosworth_lower": 1.54, "sunshine_village_ab_env": 1.51,
        "simpson_lower": 1.89}  # boost matching each station's depth (station_depth_test era5, interpolated)
DZ = {"bow_summit": -204, "stanley_lower": -159, "bosworth_lower": -49, "sunshine_village_ab_env": 196,
      "simpson_lower": 267}  # station height minus ERA5 square height, m


def boosts(k):
    others = [s for s in NEED if s != k]
    b, a = np.polyfit([DZ[s] for s in others], [NEED[s] for s in others], 1)
    return {"shared": float(np.mean([NEED[s] for s in others])), "height": float(a + b * DZ[k])}


def one(job):
    k, y, rule, f = job
    lat, lon, elev, *_ = ST[k]
    s = run_point(lat, lon, elev, y, f)
    s.index = s.index.tz_localize(None)
    return k, y, rule, f, s


def main():
    obs = observed()
    jobs = [(k, y, r, f) for k in NEED for r, f in boosts(k).items() for y in SEASONS
            if len(obs[k][f"{y}-12-01":f"{y + 1}-04-30"]) >= 100]
    rows = []
    with ProcessPoolExecutor(4) as ex:
        for k, y, r, f, s in ex.map(one, jobs):
            o = obs[k][f"{y}-12-01":f"{y + 1}-04-30"]
            e = (s.reindex(o.index) - o).dropna()
            rows.append({"station": k, "season": y, "rule": r, "boost": round(f, 2), "bias_cm": e.mean() * 100,
                         "mae_cm": e.abs().mean() * 100})
    d = pd.DataFrame(rows)
    d.to_csv("data/raw/region_terrain/snow_rule_loso.csv", index=False)
    print(d.groupby(["station", "rule"])[["boost", "bias_cm", "mae_cm"]].mean().round(2))
    print(d.groupby("rule").mae_cm.mean().round(1))


if __name__ == "__main__":
    main()
