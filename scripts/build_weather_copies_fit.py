"""Fit for the weather copies' disagreement on the profiles page (ADR-580): how often past pits showed the main
model's grain group, given the layer confidence table's share (ADR-288) and the share of weather copies that drew
another group.

usage: python scripts/build_weather_copies_fit.py LAYERS.parquet --genome-hash HASH
           [--table web/research-data/layer_confidence.json] [--out web/research-data/weather_copies.json]

LAYERS.parquet is the per-layer extract of the lab test (lab/analysis/weather-disagreement-2026-12-23/scripts:
wd_run.py runs the main model and its copies on every past case, wd_layers.py writes one row per layer). Only open
winters are counted: the locked test winters and the blind-test winter are dropped here, before anything is fitted.
Rebuild after the main model or the layer confidence table changes.
"""

from __future__ import annotations

import argparse
import hashlib
import json
from datetime import UTC, datetime
from pathlib import Path

import pandas as pd

from snowagent.lab.training.loop import BLIND_FROM, LOCKED_TEST_WINTERS
from snowagent.web import weather_copies as wc

ROOT = Path(__file__).resolve().parents[1]


def build(
    layers: pd.DataFrame, table: dict, genome_hash: str, inputs: list[str]
) -> dict:
    d = layers[
        ~layers["season"].isin(LOCKED_TEST_WINTERS) & (layers["season"] < BLIND_FROM)
    ]
    f = wc.fit(d, table)
    return {
        "version": wc.VERSION,
        "decision": wc.DECISION,
        "built_utc": datetime.now(UTC).strftime("%Y-%m-%dT%H:%MZ"),
        "label": "Research and decision support only, not an avalanche forecast. Counts of past pits, not a "
        "model output: the model's layers are unchanged.",
        "model_genome_hash": genome_hash,
        "table_built_utc": table.get("built_utc"),
        "inputs": inputs,
        "seasons": sorted(set(d["season"])),
        "copies": wc.N_COPIES,
        "agree_max": 0.1,
        "disagree_min": 0.3,
        **f,
    }


def main() -> None:
    ap = argparse.ArgumentParser(
        description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter
    )
    ap.add_argument("layers", type=Path)
    ap.add_argument("--genome-hash", required=True)
    ap.add_argument(
        "--table",
        type=Path,
        default=ROOT / "web" / "research-data" / "layer_confidence.json",
    )
    ap.add_argument(
        "--out",
        type=Path,
        default=ROOT / "web" / "research-data" / "weather_copies.json",
    )
    a = ap.parse_args()
    inputs = [
        f"{f.name}:{hashlib.sha256(f.read_bytes()).hexdigest()[:12]}"
        for f in (a.layers, a.table)
    ]
    out = build(
        pd.read_parquet(a.layers),
        json.loads(a.table.read_text()),
        a.genome_hash,
        inputs,
    )
    a.out.write_text(json.dumps(out, indent=1) + "\n")
    print(f"{a.out}: coefficients {out['coef']}")
    for k, r in out["held_out"].items():
        print(
            f"  held out {k}: Brier table {r['brier_table']} -> with copies {r['brier_with_copies']}; right "
            f"{r['right_when_agree']} when copies agree, {r['right_when_disagree']} when they differ "
            f"({r['snow_share_disagree']} of the snow)"
        )


if __name__ == "__main__":
    main()
