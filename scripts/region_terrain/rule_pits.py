"""Snowfall rules (region_rules.py) at the Parks field pits of the training winters 2015-16..2022-23
(facet_check.pits(); plots and away pits), exploratory 2026-12-07. Locked and blind winters are not touched.

Usage: rule_pits.py run --variants a,b ; rule_pits.py report
Output: data/raw/region_terrain/rule_pits.csv
"""
import argparse
import sys
from concurrent.futures import ProcessPoolExecutor
from pathlib import Path

import pandas as pd

sys.path.insert(0, str(Path(__file__).parent))
import region_rules  # noqa: E402
from facet_check import pits  # noqa: E402
from region_columns import winter_end  # noqa: E402

OUT = Path("data/raw/region_terrain/rule_pits.csv")


def one(job):
    from carver_at_point import run_point_detail
    p, v = job
    fn, genes = region_rules.setup(v, p["lat"], p["lon"])
    snap = pd.Timestamp(p["t"].date()).tz_localize("UTC") + pd.Timedelta(hours=18)
    try:
        r = run_point_detail(p["lat"], p["lon"], p["season0"], snap=snap, boost_fn=fn, genes=genes,
                             end_date=winter_end(p["season0"]))
    except Exception as e:  # noqa: BLE001
        return p | {"variant": v, "error": str(e)[:80]}
    return p | {"variant": v, "hs_model": r.get("mar1_hs_cm"), "facet_model": r.get("mar1_facet_cm"),
                "boost": r.get("boost")}


def run(variants):
    ps = list(pits())
    with ProcessPoolExecutor(4) as ex:
        d = pd.DataFrame(list(ex.map(one, [(p, v) for p in ps for v in variants])))
    if OUT.exists():
        old = pd.read_csv(OUT)
        d = pd.concat([old[~old.variant.isin(variants)], d], ignore_index=True)
    d.to_csv(OUT, index=False)
    report()


def report():
    d = pd.read_csv(OUT).dropna(subset=["hs_model"])
    d = d[d.hs_obs > 0]
    d["bias"] = d.hs_model - d.hs_obs
    d["err"] = d.bias.abs()
    d["facet_err"] = (d.facet_model / d.hs_model.clip(lower=1) - d.facet_obs / d.hs_obs).abs()
    pd.set_option("display.width", 220)
    print(d.groupby(["group", "variant"])[["boost", "bias", "err", "facet_err"]].mean().round(2).unstack(0).to_string())
    d["where"] = d.group.where(d.group == "plot", "away")
    print(d.groupby(["where", "variant"])[["bias", "err"]].mean().round(1).unstack(0).to_string())
    print(d.groupby(["season0", "where", "variant"]).err.mean().round(1).unstack("variant").to_string())


if __name__ == "__main__":
    ap = argparse.ArgumentParser()
    ap.add_argument("cmd", choices=["run", "report"])
    ap.add_argument("--variants", default="combined_v2,casr0.5,casr1")
    a = ap.parse_args()
    run(a.variants.split(",")) if a.cmd == "run" else report()
