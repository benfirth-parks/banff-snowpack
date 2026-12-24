"""Fit for the ten weather runs on the regional map (ADR-743): how often past Parks pits showed the map's layer type,
given the past-pit table (ADR-440) and how many of ten runs on slightly different weather drew another type.

usage: python scripts/build_map_copies_fit.py RUNS_DIR [--out web/research-data/region/weather_copies.json]

RUNS_DIR holds one JSON per pit (``layers`` and ``copies``) from map_copies.py in the project folder
lab/analysis/map-unsure-copies-2026-12-24/scripts. Same pits and rules as scripts/build_map_reliability.py, which refuses
locked and blind winters. Rebuild both when the map's rules or the main model's grain rules change.
"""

from __future__ import annotations

import argparse
import hashlib
import json
from datetime import UTC, datetime
from pathlib import Path

import pandas as pd
from build_map_reliability import REGION, ROOT, load

from snowagent.web import map_copies as mc
from snowagent.web import map_reliability as mr

HIGH_M = 2250  # pits away from the plots from here up, where the map is wrong more often than the runs suggest


def slices(runs: list[dict], root: Path = ROOT) -> pd.DataFrame:
    """The reliability table's slices with ``dis``, the share of runs that draw another type at that height."""
    s, _, _ = load(runs, root)
    by_id = {r["id"]: r for r in runs}
    parts = []
    for i, d in s.groupby("id", sort=False):
        r = by_id[i]
        tr = json.loads(next(iter(sorted((root / "observations" / "transcriptions").glob(f"*/{i}.json")))).read_text())
        dig = mc.differ(r["layers"], r["copies"])
        keep = mr.typed_heights(tr, r["layers"])
        parts.append(d.assign(dis=[mc.DIGITS.index(dig[k]) / mc.N_COPIES for k in keep]))
    return pd.concat(parts).reset_index(drop=True)


def main() -> None:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("runs", type=Path)
    ap.add_argument("--out", type=Path, default=REGION / "weather_copies.json")
    a = ap.parse_args()
    files = sorted(a.runs.glob("*.json"))
    s = slices([json.loads(f.read_text()) for f in files])
    h = mc.judged(s)
    _, pits, _ = load([json.loads(f.read_text()) for f in files])
    high = h[h["id"].isin(pits[~pits["plot"] & (pits["elev"] >= HIGH_M)]["id"])].groupby("id")[["said", "hit"]].mean()
    sha = hashlib.sha256(b"".join(f.read_bytes() for f in files)).hexdigest()
    rel = json.loads((REGION / "reliability.json").read_text())
    d = {"version": mc.VERSION, "decision": mc.DECISION, "built_utc": datetime.now(UTC).strftime("%Y-%m-%dT%H:%MZ"),
         "label": "Research and decision support only, not an avalanche forecast. Counts of past field pits, not a "
                  "model output: the map's layers are unchanged.",
         "variant": rel["variant"], "model_config_sha256": rel["model_config_sha256"], "inputs": {"runs": sha},
         "seasons": sorted(set(s["winter"])), "pits": int(s["id"].nunique()), "copies": mc.N_COPIES,
         "agree_max": mc.AGREE_MAX, "disagree_min": mc.DISAGREE_MIN, "coef": [round(float(x), 4) for x in mc.coef(s)],
         "held_out": mc.held_out(h),
         "high": {"from_m": HIGH_M, "pits": len(high), "said": round(float(high["said"].mean()), 3),
                  "seen": round(float(high["hit"].mean()), 3)}}
    a.out.write_text(json.dumps(d, indent=1) + "\n")
    print(json.dumps(d, indent=1))


if __name__ == "__main__":
    main()
