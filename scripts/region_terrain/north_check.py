"""North end of the region (Big Bend, Coleman, Parker Ridge), training winters only (exploratory, 2026-12-07).

The locked check (ADR-208) found the map too deep at the Avalanche Canada Big Bend and Coleman stations. The
FTS360 Big Bend record (2125 m, from 2018-11; the Jasper lab's data branch claude/lab-jasper-data,
stations/big_bend) covers the training winters 2018-19..2022-23, so the overshoot can be studied without the
locked winters. Flat-spot runs Dec-Mar, daily depth vs the sensor.

Usage: north_check.py [--boosts 0.8,0.9,1.0,1.09] [--era5 DIR]
"""
import argparse
import json
import sys
from concurrent.futures import ProcessPoolExecutor
from pathlib import Path

import pandas as pd

sys.path.insert(0, str(Path(__file__).parent))
from region_columns import winter_end  # noqa: E402

BB = (52.178288, -117.073326, 2125.0)
WINTERS = (2018, 2019, 2020, 2021, 2022)


def observed() -> pd.Series:
    d = pd.read_csv("data/raw/region_terrain/north/big_bend.csv", low_memory=False)
    s = pd.Series(pd.to_numeric(d.SD, errors="coerce").values, index=pd.to_datetime(d.Date, utc=True)).dropna()
    s = s[(s > -5) & (s < 400)]
    return s.resample("D").median().tz_localize(None)


def one(job):
    from carver_at_point import run_point

    from snowagent.contracts import TerrainUnit
    from snowagent.terrain.units import site_unit
    y, b, era5 = job
    lat, lon, z = BB
    u = site_unit("st-big-bend", "region", "flat-open-v1", lat, lon, z)
    hs = run_point(lat, lon, z, y, b, unit=TerrainUnit(**json.loads(u.model_dump_json())),
                   end_date=winter_end(y, Path(era5)), era5_dir=Path(era5),
                   genes={"col_albedo_refresh_mm": 5.0})
    d = (hs * 100).resample("D").mean()
    d.index = d.index.tz_localize(None)
    return y, b, d


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--boosts", default="0.8,0.9,1.0,1.09,1.2")
    ap.add_argument("--era5", default="data/interim/era5")
    a = ap.parse_args()
    obs = observed()
    jobs = [(y, float(b), a.era5) for y in WINTERS for b in a.boosts.split(",")]
    rows = []
    with ProcessPoolExecutor(4) as ex:
        for y, b, d in ex.map(one, jobs):
            o = obs[f"{y}-12-01":f"{y + 1}-03-31"]
            e = (d.reindex(o.index) - o).dropna()
            rows.append({"winter": y, "boost": b, "obs": o.mean(), "bias": e.mean(), "mae": e.abs().mean()})
    r = pd.DataFrame(rows)
    print(r.pivot(index="winter", columns="boost", values="bias").round(1).to_string())
    print(r.groupby("boost")[["bias", "mae"]].mean().round(1).to_string())
    r.to_csv(f"data/raw/region_terrain/north_check_{Path(a.era5).name}.csv", index=False)


if __name__ == "__main__":
    main()
