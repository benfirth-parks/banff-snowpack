"""Over-faceting fixes for open slopes checked on Parks field pits (exploratory, 2026-12-06).

Same pits and set-up as spot_combined_rule.py (snowfall: nearest station + 0.14 per 100 m above it; new snow must
reach 5 mm to refresh the surface brightness), with the open-slope settings of each region_columns.py variant
(combined_v2, v2_heal, v2_wind, v2_slow4, v2_heal_wind). Forest pits are the same in every variant, so only open
pits are run. Writes data/raw/region_terrain/facet_fix_pits.csv.
"""
import sys
from concurrent.futures import ProcessPoolExecutor
from pathlib import Path

import pandas as pd

sys.path.insert(0, str(Path(__file__).parent))
from facet_check import pits  # noqa: E402
from region_columns import OPEN_EXTRA, SLOW, VARIANTS  # noqa: E402
from spot_combined_rule import snow_rule, tree_share  # noqa: E402

NAMES = ["combined_v2", "v2_heal", "v2_wind", "v2_slow4", "v2_heal_wind"]


def genes_for(variant: str) -> dict:
    how = VARIANTS[variant][1]
    g = dict(SLOW)
    for k, v in OPEN_EXTRA.items():
        if f"+ {k}" in how:
            g |= v
    return g | {"col_albedo_refresh_mm": 5.0}


def one(job):
    from carver_at_point import run_point_detail
    p, v = job
    snap = pd.Timestamp(p["t"].date()).tz_localize("UTC") + pd.Timedelta(hours=18)
    r = run_point_detail(p["lat"], p["lon"], p["season0"], snap=snap, boost_fn=snow_rule("station + height above it"),
                         genes=genes_for(v))
    return p | {"variant": v, "hs_model": r.get("mar1_hs_cm"), "facet_model": r.get("mar1_facet_cm")}


def main():
    ps = [p for p in pits() if tree_share(p["lat"], p["lon"]) < 0.5]
    print(len(ps), "open-slope pits", flush=True)
    with ProcessPoolExecutor(4) as ex:
        d = pd.DataFrame(list(ex.map(one, [(p, v) for p in ps for v in NAMES])))
    d = d.dropna(subset=["hs_model"])
    d = d[d.hs_obs > 0]
    d["depth_err"] = (d.hs_model - d.hs_obs).abs()
    d["facet_share_model"] = d.facet_model / d.hs_model.clip(lower=1)
    d["facet_share_obs"] = d.facet_obs / d.hs_obs
    d["facet_err"] = (d.facet_share_model - d.facet_share_obs).abs()
    d["high"] = d.elev >= 2200 if "elev" in d else False
    d.to_csv("data/raw/region_terrain/facet_fix_pits.csv", index=False)
    pd.set_option("display.width", 200)
    cols = ["depth_err", "facet_share_model", "facet_share_obs", "facet_err"]
    print(d.groupby("variant")[cols].mean().round(3).to_string())
    print(d.groupby(["high", "variant"])[cols].agg(["mean"]).round(3).to_string())
    print(d.groupby(["high"]).size().to_string())


if __name__ == "__main__":
    main()
