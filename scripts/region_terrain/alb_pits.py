"""Albedo-refresh threshold checked on Parks field pits (exploratory, 2026-12-06): combined spot rule with
col_albedo_refresh_mm = 0 (now), 3, 5 or 10 mm; depth, facet share and melt-freeze crust count against each pit."""
import glob
import json
import sys
from concurrent.futures import ProcessPoolExecutor
from pathlib import Path

import pandas as pd

sys.path.insert(0, str(Path(__file__).parent))
from facet_check import pits  # noqa: E402
from snow_rule_loso import NEED  # noqa: E402
from spot_combined_rule import SLOW, tree_share  # noqa: E402
from spot_snow_test import near  # noqa: E402
from station_depth_test import ST  # noqa: E402

THR = [0, 3, 5, 10]


def obs_crusts(rid: str) -> int:
    f = glob.glob(f"observations/transcriptions/*/{rid}.json")
    if not f:
        return -1
    ly = sorted((x for x in json.load(open(f[0]))["layers"] if x.get("top_cm") is not None and x.get("bottom_cm") is not None), key=lambda x: x["bottom_cm"])
    g = [(x.get("grain_form") or "")[:4] for x in ly]
    return sum(1 for k in range(len(g)) if g[k].startswith(("MFcr", "IF")) and (k == 0 or not g[k - 1].startswith(("MFcr", "IF"))))


def one(job):
    from carver_at_point import run_point_detail
    p, thr = job
    _, k = near(p["lat"], p["lon"])[0]
    b = NEED[k] + 0.14 * max(p["elev"] - ST[k][2], 0.0) / 100.0
    genes = (SLOW if tree_share(p["lat"], p["lon"]) < 0.5 else {}) | {"col_albedo_refresh_mm": thr}
    snap = pd.Timestamp(p["t"].date()).tz_localize("UTC") + pd.Timedelta(hours=18)
    r = run_point_detail(p["lat"], p["lon"], p["season0"], snap=snap, boost_fn=lambda *a: b, genes=genes)
    return p | {"thr": thr, "hs_model": r.get("mar1_hs_cm"), "facet_model": r.get("mar1_facet_cm"),
                "crusts_model": r.get("mar1_crusts")}


def main():
    ps = list(pits())
    with ProcessPoolExecutor(4) as ex:
        d = pd.DataFrame(list(ex.map(one, [(p, t) for p in ps for t in THR])))
    d.to_csv("data/raw/region_terrain/alb_pits_raw.csv", index=False)
    d = d.dropna(subset=["hs_model"])
    d = d[d.hs_obs > 0]
    d["crusts_obs"] = d.id.map(obs_crusts)
    d["depth_err"] = (d.hs_model - d.hs_obs).abs()
    d["depth_bias"] = d.hs_model - d.hs_obs
    d["facet_err"] = (d.facet_model / d.hs_model.clip(lower=1) - d.facet_obs / d.hs_obs).abs()
    d["crust_err"] = (d.crusts_model - d.crusts_obs).abs()
    d["where"] = d.group.where(d.group == "plot", "away")
    d.to_csv("data/raw/region_terrain/alb_pits.csv", index=False)
    pd.set_option("display.width", 200)
    print(d.groupby(["where", "thr"])[["depth_bias", "depth_err", "facet_err", "crusts_model", "crusts_obs",
                                       "crust_err"]].mean().round(2).to_string())
    print(d.groupby(["where", "thr"]).id.count().to_string())


if __name__ == "__main__":
    main()
