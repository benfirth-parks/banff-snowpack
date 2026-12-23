"""The table behind "What to check when you dig" (ADR-474): web/research-data/what_to_check.json.

usage: python scripts/build_what_to_check.py DATA_DIR --genome-hash HASH [--out FILE]

DATA_DIR holds ``{banff,parker}-{hide,pits}-layers.parquet``, the main model's layers beside each past pit's
(lab/analysis/worst-misses-2026-12-22). The locked and blind-test winters are dropped before anything is counted.
"""

from __future__ import annotations

import argparse
import hashlib
import json
from datetime import UTC, datetime
from pathlib import Path

import pandas as pd

from snowagent.lab.training.loop import BLIND_FROM, LOCKED_TEST_WINTERS
from snowagent.web import what_to_check as wc

ROOT = Path(__file__).resolve().parents[1]


def build(data: Path, genome_hash: str) -> dict:
    parts, inputs = [], []
    for area in ("banff", "parker"):
        for mode in wc.MODES:
            f = data / f"{area}-{mode}-layers.parquet"
            inputs.append(f"{f.name}:{hashlib.sha256(f.read_bytes()).hexdigest()[:12]}")
            parts.append(pd.read_parquet(f).assign(area=area, mode=mode))
    d = pd.concat(parts, ignore_index=True)
    d = d[~d["season"].isin(LOCKED_TEST_WINTERS) & (d["season"] < BLIND_FROM)]
    drawn, tests = wc.outcomes(d)
    return {"version": wc.VERSION, "decision": wc.DECISION, "built_utc": datetime.now(UTC).strftime("%Y-%m-%dT%H:%MZ"),
            "label": "Research and decision support only, not an avalanche forecast. Counts of past pits, not a model "
                     "output: the model's layers are unchanged.",
            "model_genome_hash": genome_hash, "inputs": inputs, "seasons": sorted(set(drawn["season"])),
            "thick": wc.THICK, "cut": wc.CUT, "max": wc.MAX_NAMED, "held_out": wc.held_out(drawn),
            "instead": wc.instead(drawn), "left_out": wc.left_out(tests), "wrong": wc.cells(drawn)}


def main() -> None:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("data", type=Path)
    ap.add_argument("--genome-hash", required=True)
    ap.add_argument("--out", type=Path, default=ROOT / "web" / "research-data" / "what_to_check.json")
    a = ap.parse_args()
    table = build(a.data, a.genome_hash)
    a.out.write_text(json.dumps(table, indent=1) + "\n")
    print(json.dumps({k: table[k] for k in ("held_out", "instead", "left_out")}, indent=1))


if __name__ == "__main__":
    main()
