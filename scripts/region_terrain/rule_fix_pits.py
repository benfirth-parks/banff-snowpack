"""Regional map: rule settings against rounded-for-facets and extra crusts, on Parks field pits of the training
winters 2015-16..2022-23 (facet_check.pits(): plots and away pits). Exploratory, 2026-12-22. Locked and blind winters
are not touched. Test card: lab/analysis/map-grain-crust-rules-2026-12-22/test-card.md (project files), written
before any variant was run.

  run VARIANT...   the map's column (rule casr_valley = combined_v4, weather only) at each pit's spot on the pit day
                   with that variant's gene overrides; saves data/raw/region_terrain/rule_fix/<variant>.json
  report           scores per variant and the leave-one-winter-out choice

Variants: base | s1 s1.5 s2 (open-slope faceting slow-down, map 2.5) | cf3 cf2 (crust breakdown, map 5) |
rain2 rain3 (crust gate rain mm, map 1) | warm48 (crust gate warm hours, map 24) | cw1.5 cw2 (refrozen water for a
crust, x map's) | any of these joined with "+".
"""
import argparse
import json
import sys
from concurrent.futures import ProcessPoolExecutor
from pathlib import Path

import pandas as pd

sys.path.insert(0, str(Path(__file__).parent))
import region_rules  # noqa: E402
from facet_check import pits  # noqa: E402
from region_columns import winter_end  # noqa: E402
from spot_combined_rule import SLOW, tree_share  # noqa: E402

OUT = Path("data/raw/region_terrain/rule_fix")
RULE = "casr_valley"
K0 = SLOW["col_facet_gradient_k_m"] / 2.5


def overrides(variant: str, open_slope: bool, main: dict) -> dict:
    g: dict = {}
    for part in variant.split("+"):
        if part == "base":
            continue
        if part.startswith("cf"):
            g["proc_crust_facet_mult"] = float(part[2:])
        elif part.startswith("cw"):
            g["col_crust_water_frac"] = float(main["col_crust_water_frac"]) * float(part[2:])
        elif part.startswith("rain"):
            g["proc_cg_rain_mm"] = float(part[4:])
        elif part.startswith("warm"):
            g["proc_cg_warm_h"] = float(part[4:])
        elif part.startswith("s"):
            if open_slope:
                g["col_facet_gradient_k_m"] = K0 * float(part[1:])
        else:
            raise KeyError(part)
    return g


def one(job):
    from carver_at_point import run_point_detail

    from snowagent.ops.main_model import load_main, model_parts
    p, variant = job
    fn, genes = region_rules.setup(RULE, p["lat"], p["lon"])
    main, _, _ = model_parts(load_main().checked_genome())
    open_slope = tree_share(p["lat"], p["lon"]) < 0.5
    genes = dict(genes or {}) | overrides(variant, open_slope, main)
    snap = pd.Timestamp(p["t"].date()).tz_localize("UTC") + pd.Timedelta(hours=18)
    q = {k: (str(v.date()) if k == "t" else v) for k, v in p.items()} | {"open": open_slope}
    try:
        r = run_point_detail(p["lat"], p["lon"], p["season0"], snap=snap, boost_fn=fn, genes=genes,
                             end_date=winter_end(p["season0"]))
    except Exception as e:  # noqa: BLE001
        return q | {"error": str(e)[:80]}
    return q | {"layers": [[float(a), b, None] for a, b in r["mar1_layers"]]}


def run(variants, workers):
    OUT.mkdir(parents=True, exist_ok=True)
    for v in variants:
        if (OUT / f"{v}.json").exists():
            continue
        with ProcessPoolExecutor(workers) as ex:
            rows = list(ex.map(one, [(p, v) for p in pits()], chunksize=2))
        (OUT / f"{v}.json").write_text(json.dumps(rows))
        print(v, len(rows), "pits,", sum("error" in r for r in rows), "errors", flush=True)


if __name__ == "__main__":
    ap = argparse.ArgumentParser()
    ap.add_argument("cmd", choices=["run", "report"])
    ap.add_argument("variants", nargs="*")
    ap.add_argument("--workers", type=int, default=4)
    a = ap.parse_args()
    if a.cmd == "run":
        run(a.variants, a.workers)
    else:
        from rule_fix_report import report
        report(a.variants or None)
