"""Regional map grain types blended with a simple guess, on Parks field pits of the training winters 2015-16..2022-23
(facet_check.pits(): plots and away pits). Exploratory, 2026-12-22. Locked and blind winters are not touched here.
Test card: lab/analysis/region-blend-2026-12-22/test-card.md (project files), written before any blend was scored.

  run     the map's column (rule casr_valley = combined_v4, weather only) at each pit's spot on the pit day at 18 UTC;
          saves the layers to data/raw/region_terrain/blend_pits.json
  report  leave-one-winter-out scores of the map, the guesses and the blends (snowagent.web.region_blend)

Usage: blend_pits.py run ; blend_pits.py report
"""
import argparse
import glob
import json
import sys
from concurrent.futures import ProcessPoolExecutor
from pathlib import Path

import pandas as pd

sys.path.insert(0, str(Path(__file__).parent))
import region_rules  # noqa: E402
from facet_check import pits  # noqa: E402
from region_columns import winter_end  # noqa: E402

OUT = Path("data/raw/region_terrain/blend_pits.json")
RULE = "casr_valley"


def one(p):
    from carver_at_point import run_point_detail
    fn, genes = region_rules.setup(RULE, p["lat"], p["lon"])
    snap = pd.Timestamp(p["t"].date()).tz_localize("UTC") + pd.Timedelta(hours=18)
    q = {k: (str(v.date()) if k == "t" else v) for k, v in p.items()}
    try:
        r = run_point_detail(p["lat"], p["lon"], p["season0"], snap=snap, boost_fn=fn, genes=genes or None,
                             end_date=winter_end(p["season0"]))
    except Exception as e:  # noqa: BLE001
        return q | {"error": str(e)[:80]}
    return q | {"layers": [[float(a), b, None] for a, b in r["mar1_layers"]]}


def run(workers):
    with ProcessPoolExecutor(workers) as ex:
        rows = list(ex.map(one, list(pits()), chunksize=2))
    OUT.write_text(json.dumps(rows))
    print(len(rows), "pits,", sum("error" in r for r in rows), "errors")


def load():
    out = []
    for r in json.loads(OUT.read_text()):
        if "error" in r or not r.get("layers"):
            continue
        r["tr"] = json.load(open(glob.glob(f"observations/transcriptions/*/{r['id']}.json")[0]))
        r["month"] = pd.Timestamp(r["t"]).month
        out.append(r)
    return out


if __name__ == "__main__":
    ap = argparse.ArgumentParser()
    ap.add_argument("cmd", choices=["run", "report"])
    ap.add_argument("--workers", type=int, default=4)
    a = ap.parse_args()
    if a.cmd == "run":
        run(a.workers)
    else:
        from blend_report import report
        report(load())
