"""Snowfall rules at the Parker Ridge study plot pits (north end of the region, 52.19 N), training winters only
(2001-02..2022-23 where the regional ERA5 box has the months), exploratory 2026-12-07. Pit depths from
data/interim/obs/observed_profiles.jsonl (`snowagent obs profiles` after `obs pits-restore`).

Note the regional ERA5 box stops at 52.0 N, so Parker takes the edge square ~20 km south.
Usage: parker_pits.py [--variants a,b]   Output: data/raw/region_terrain/parker_pits.csv
"""
import argparse
import os
import json
import sys
from concurrent.futures import ProcessPoolExecutor
from pathlib import Path

import pandas as pd

sys.path.insert(0, str(Path(__file__).parent))
import region_rules  # noqa: E402
from region_columns import winter_end  # noqa: E402

LAT, LON, ELEV = 52.1916, -117.10982, 2010.0
OUT = Path("data/raw/region_terrain/parker_pits.csv")
ERA5 = Path(os.environ.get("REGION_ERA5_DIR", "data/interim/era5"))  # the Jasper lab's north-west box for a test


def pits():
    out = []
    for line in open("data/interim/obs/observed_profiles.jsonl"):
        r = json.loads(line)
        if r.get("site_key") != "parker_ridge" or r.get("duplicate_of") or not r.get("hs_cm"):
            continue
        t = pd.Timestamp(r["obs_time_utc"])
        y = t.year - (t.month < 9)
        if t.month not in (12, 1, 2, 3) or y > 2022:
            continue
        months = {(t.year, t.month)} | {(y, 10), (y, 11), (y, 12)} | {(t.year, m) for m in range(1, t.month + 1)}
        if not all((ERA5 / f"era5_box_{a}{b:02d}.npz").exists() for a, b in months):
            continue
        out.append({"id": r["profile_id"], "t": t, "season0": y, "hs_obs": float(r["hs_cm"])})
    return out


def one(job):
    from carver_at_point import run_point_detail
    p, v = job
    fn, genes = region_rules.setup(v, LAT, LON)
    snap = p["t"].floor("D") + pd.Timedelta(hours=18)
    try:
        end = winter_end(p["season0"], ERA5) or f"{(p['t'].tz_localize(None).to_period('M').end_time).date()} 23:00"
        r = run_point_detail(LAT, LON, p["season0"], snap=snap, boost_fn=fn, genes=genes, end_date=end, era5_dir=ERA5)
    except Exception as e:  # noqa: BLE001
        return p | {"variant": v, "error": str(e)[:80]}
    return p | {"variant": v, "hs_model": r.get("mar1_hs_cm"), "boost": r.get("boost")}


if __name__ == "__main__":
    ap = argparse.ArgumentParser()
    ap.add_argument("--variants", default="combined_v2,casr_fade")
    a = ap.parse_args()
    ps = pits()
    print(len(ps), "Parker pits, winters", sorted({p["season0"] for p in ps}), flush=True)
    with ProcessPoolExecutor(4) as ex:
        d = pd.DataFrame(list(ex.map(one, [(p, v) for p in ps for v in a.variants.split(",")])))
    d.to_csv(OUT.with_name(OUT.stem + os.environ.get("REGION_OUT_TAG", "") + ".csv"), index=False)
    d = d.dropna(subset=["hs_model"])
    d["bias"] = d.hs_model - d.hs_obs
    d["err"] = d.bias.abs()
    print(d.groupby("variant")[["boost", "bias", "err"]].mean().round(2))
    print(d.groupby(["season0", "variant"]).bias.mean().round(1).unstack())
