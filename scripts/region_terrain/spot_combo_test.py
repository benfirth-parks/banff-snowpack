"""Field-pit check of the two region-run variants together (exploratory, 2026-12-06): snowfall rule (nearest
station / height rule + station correction) x faceting (standard / slower x2.5), at Parks pits away from the plots
and at the plots, ERA5 temperatures. Facet error = |model facet share - pit facet share|."""
import sys
from concurrent.futures import ProcessPoolExecutor
from pathlib import Path

import pandas as pd

sys.path.insert(0, str(Path(__file__).parent))
from facet_check import pits  # noqa: E402
from spot_snow_test import rule  # noqa: E402

SLOW = {"col_facet_gradient_k_m": 11.979326428550275 * 2.5}
COMBOS = [(s, f) for s in ("nearest station", "height rule + station correction") for f in ("standard", "slower")]


def one(job):
    from carver_at_point import run_point_detail
    p, (s, f) = job
    snap = pd.Timestamp(p["t"].date()).tz_localize("UTC") + pd.Timedelta(hours=18)
    r = run_point_detail(p["lat"], p["lon"], p["season0"], snap=snap, boost_fn=rule(s),
                         genes=SLOW if f == "slower" else None)
    return p | {"snow": s, "facets": f, "hs_model": r.get("mar1_hs_cm"), "facet_model": r.get("mar1_facet_cm")}


def main():
    ps = list(pits())
    with ProcessPoolExecutor(4) as ex:
        d = pd.DataFrame(list(ex.map(one, [(p, c) for p in ps for c in COMBOS])))
    d = d.dropna(subset=["hs_model"])
    d = d[d.hs_obs > 0]
    d["depth_err"] = (d.hs_model - d.hs_obs).abs()
    d["depth_bias"] = d.hs_model - d.hs_obs
    d["facet_err"] = (d.facet_model / d.hs_model.clip(lower=1) - d.facet_obs / d.hs_obs).abs()
    d["where"] = d.group.where(d.group == "plot", "away")
    d.to_csv("data/raw/region_terrain/spot_combo_test.csv", index=False)
    pd.set_option("display.width", 200)
    print(d.groupby(["where", "snow", "facets"])[["depth_bias", "depth_err", "facet_err"]].mean().round(2).to_string())
    print(d.groupby(["where", "snow", "facets"]).id.count().to_string())
    print(d.groupby(["group", "snow", "facets"])[["depth_bias", "depth_err", "facet_err"]].mean().round(2).to_string())


if __name__ == "__main__":
    main()
