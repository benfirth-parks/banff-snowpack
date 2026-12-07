"""Spot weather from station actuals: Carver at each Parks field pit with ERA5 temperatures against the nearest
stations' readings, and with the open-slope faceting setting (exploratory, 2026-12-05). Winters with station
temperatures on file: 2016-17, 2017-18, 2021-22, 2022-23."""
import sys
from concurrent.futures import ProcessPoolExecutor
from pathlib import Path

import pandas as pd

sys.path.insert(0, str(Path(__file__).parent))
from facet_check import pits  # noqa: E402

BASE = 11.979326428550275
VARIANTS = {"ERA5 temps": ("era5", {}), "station temps": ("stations", {}),
            "station temps + open-slope faceting": ("stations", {"col_facet_gradient_k_m": BASE * 2.5})}


def one(job):
    from carver_at_point import run_point_detail
    p, name = job
    temps, genes = VARIANTS[name]
    snap = pd.Timestamp(p["t"].date()).tz_localize("UTC") + pd.Timedelta(hours=18)
    r = run_point_detail(p["lat"], p["lon"], p["season0"], snap=snap, genes=genes, temps=temps)
    return p | {"variant": name, "hs_model": r.get("mar1_hs_cm"), "facet_model": r.get("mar1_facet_cm"),
                "station_share": r.get("station_share")}


def main():
    ps = [p for p in pits() if p["season0"] in (2016, 2017, 2021, 2022)]
    with ProcessPoolExecutor(4) as ex:
        d = pd.DataFrame(list(ex.map(one, [(p, v) for p in ps for v in VARIANTS])))
    d = d.dropna(subset=["hs_model"])
    d = d[d.hs_obs > 0]
    d["depth_err"] = (d.hs_model - d.hs_obs).abs()
    d["depth_bias"] = d.hs_model - d.hs_obs
    d["facet_err"] = (d.facet_model / d.hs_model.clip(lower=1) - d.facet_obs / d.hs_obs).abs()
    d["where"] = d.group.where(d.group == "plot", "away")
    d.to_csv("data/raw/region_terrain/spot_actuals_test.csv", index=False)
    pd.set_option("display.width", 200)
    print(d.groupby(["where", "variant"])[["depth_bias", "depth_err", "facet_err", "station_share"]].mean().round(2).to_string())
    print(d.groupby(["where", "variant"]).id.count().to_string())


if __name__ == "__main__":
    main()
