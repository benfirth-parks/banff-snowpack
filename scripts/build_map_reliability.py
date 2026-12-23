"""Reliability table of the regional map's layers from past Parks field pits (ADR-440).

usage: python scripts/build_map_reliability.py RUNS_JSON [--out web/research-data/region/reliability.json]

RUNS_JSON holds the map's column at each pit's spot and day, written by ``scripts/region_terrain/rule_fix_pits.py run s1``
(s1 = the map since ADR-402). Run both again when the map's rules or the main model change, and this script again after
``build_region_map.py``: it also works out the expected match of every past-winter spot on 1 March for the map's colours.
"""

from __future__ import annotations

import argparse
import gzip
import hashlib
import json
from datetime import UTC, datetime
from pathlib import Path

import pandas as pd

from snowagent.lab.training.loop import BLIND_FROM, LOCKED_TEST_WINTERS
from snowagent.web import map_reliability as mr

ROOT = Path(__file__).resolve().parents[1]
REGION = ROOT / "web" / "research-data" / "region"
# second copies of a pit that is already in the list
COPIES = {"nodate_1100_simpleprofilesunshinemeadowsjr_5ea050", "nodate_tak_falls_2020_12_31_c261e4",
          "2022-01-11_simpson_44cc4e"}
MIN_TYPED = 0.5  # a pit counts when its grain types cover at least this share of the depth


def load(runs: list[dict], root: Path = ROOT) -> tuple[pd.DataFrame, pd.DataFrame, list[bool]]:
    """Slices, pits and map crusts of the runs in open winters."""
    slices, pits, crusts = [], [], []
    for r in runs:
        season = f"{r['season0']}-{r['season0'] + 1}"
        if season in LOCKED_TEST_WINTERS or season >= BLIND_FROM:
            raise ValueError(f"{r['id']}: {season} is a locked or blind winter")
        if r["id"] in COPIES or not r.get("layers"):
            continue
        f = next(iter(sorted((root / "observations" / "transcriptions").glob(f"*/{r['id']}.json"))))
        rows, cr, hs, hm = mr.pit_slices(json.loads(f.read_text()), r["layers"])
        if len(rows) < MIN_TYPED * mr.N_HEIGHTS:
            continue
        slices += [x | {"id": r["id"], "winter": season} for x in rows]
        crusts += cr
        pits.append({"id": r["id"], "winter": season, "lat": r["lat"], "lon": r["lon"], "elev": r["elev"],
                     "plot": r["group"] == "plot", "date": r["t"], "match": sum(x["hit"] for x in rows) / len(rows),
                     "depth_miss": abs(hm - hs)})
    return pd.DataFrame(slices), pd.DataFrame(pits), crusts


def march_values(tab: dict, region: Path, variant: str) -> tuple[list[str], dict[str, list]]:
    """The expected match (whole percent) of every spot on 1 March of every past winter on the map."""
    winters = json.loads((region / "index.json").read_text())["winters"]
    out: dict[str, list] = {}
    for f in sorted((region / "spots" / variant).glob("*.json.gz")):
        for sid, s in json.loads(gzip.decompress(f.read_bytes()))["spots"].items():
            vals = []
            for w in winters:
                p = (s["winters"].get(w) or {}).get("profiles", {}).get(f"{int(w[:4]) + 1}-03-01")
                e = mr.expected_match(tab, p) if p else None
                vals.append(None if e is None else round(100 * e))
            out[sid] = vals
    return winters, out


def build(runs_file: Path, region: Path = REGION) -> dict:
    slices, pits, crusts = load(json.loads(runs_file.read_text()))
    index = json.loads((region / "index.json").read_text())
    variant = index["default_variant"]
    tab = mr.table(slices)
    winters, march = march_values(tab, region, variant)
    return {"version": mr.VERSION, "decision": mr.DECISION, "built_utc": datetime.now(UTC).strftime("%Y-%m-%dT%H:%MZ"),
            "label": "Research and decision support only, not an avalanche forecast. Counts of past field pits, not a "
                     "model output: the map's layers are unchanged.",
            "variant": variant, "model_config_sha256": index.get("model_config_sha256"),
            "inputs": {runs_file.name: hashlib.sha256(runs_file.read_bytes()).hexdigest()},
            "seasons": sorted(set(pits["winter"])), "months": list(mr.MONTHS), "pits": len(pits),
            "pits_away": int((~pits["plot"]).sum()), "match": round(float(pits["match"].mean()), 3),
            "match_away": round(float(pits[~pits["plot"]]["match"].mean()), 3), "shrink": mr.SHRINK, "table": tab,
            "crust_near": {"p": round(sum(crusts) / len(crusts), 3), "n": len(crusts)},
            "held_out": mr.held_out(slices), "by_height": mr.by_height(pits), "places": mr.places(pits),
            "winters": winters, "march": march}


def main() -> None:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("runs", type=Path)
    ap.add_argument("--out", type=Path, default=REGION / "reliability.json")
    a = ap.parse_args()
    d = build(a.runs)
    a.out.write_text(json.dumps(d, separators=(",", ":")) + "\n")
    print(f"{a.out}: {d['pits']} pits, {len(d['places'])} places, {len(d['march'])} spots, {a.out.stat().st_size} bytes")
    print(json.dumps({k: d[k] for k in ("table", "crust_near", "held_out", "by_height")}, indent=1))


if __name__ == "__main__":
    main()
