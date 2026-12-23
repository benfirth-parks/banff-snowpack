"""Layer confidence table and hardness range rates for the profiles page (ADR-288, ADR-360), from the main model's per-depth comparison with past pits.

usage: python scripts/build_layer_confidence.py DATA_DIR --genome-hash HASH [--out web/research-data/layer_confidence.json]

DATA_DIR holds the pit-misses extract of the main model (one compete run per area and run type, extract.py in
lab/analysis/pit-misses-2026-12-20/scripts): ``{banff,parker}-{hide,pits}-slices.parquet`` and ``...-weak.parquet``.
Only open winters are counted (the locked test winters and the blind-test winter are dropped here, before anything
is counted). Writes the table with a held-out check (leave one winter out) and the provenance.
"""

from __future__ import annotations

import argparse
import hashlib
import json
from datetime import UTC, datetime
from pathlib import Path

import pandas as pd

from snowagent.lab.training.loop import BLIND_FROM, LOCKED_TEST_WINTERS
from snowagent.web import layer_confidence as lc

ROOT = Path(__file__).resolve().parents[1]
AREAS = ("banff", "parker")
RUN_TYPES = {"pits": "pits", "hide": "hide"}  # file tag -> table mode


def open_winters(df: pd.DataFrame) -> pd.DataFrame:
    return df[~df["season"].isin(LOCKED_TEST_WINTERS) & (df["season"] < BLIND_FROM)]


def load(data: Path, kind: str) -> tuple[pd.DataFrame, list[str]]:
    parts, hashes = [], []
    for area in AREAS:
        for tag, mode in RUN_TYPES.items():
            f = data / f"{area}-{tag}-{kind}.parquet"
            hashes.append(f"{f.name}:{hashlib.sha256(f.read_bytes()).hexdigest()[:12]}")
            parts.append(pd.read_parquet(f).assign(area=area, mode=mode))
    return pd.concat(parts, ignore_index=True), hashes


def build(data: Path, genome_hash: str) -> dict:
    slices, h1 = load(data, "slices")
    weak, h2 = load(data, "weak")
    slices, weak = open_winters(slices), open_winters(weak)
    slices = slices[slices["pred"] != "none"]
    f = lc.weak_outcomes(weak)
    seasons = sorted(set(slices["season"]))
    return {"version": lc.VERSION, "decision": lc.DECISION, "built_utc": datetime.now(UTC).strftime("%Y-%m-%dT%H:%MZ"),
            "label": "Research and decision support only, not an avalanche forecast. Counts of past pits, not a "
                     "model output: the model's layers are unchanged.",
            "model_genome_hash": genome_hash, "inputs": h1 + h2, "seasons": seasons,
            "tests": {f"{a}-{m}": int(slices[(slices.area == a) & (slices["mode"] == m)]["case_id"].nunique())
                      for a in AREAS for m in RUN_TYPES.values()},
            "groups": {g: list(v) for g, v in lc.GROUPS.items()}, "group_names": lc.GROUP_NAMES,
            "order": list(lc.GROUP_ORDER), "shrink": lc.SHRINK,
            "grain": lc.grain_cells(slices), "weak": lc.weak_rates(f), "hardness": lc.hardness_rates(slices),
            "rel_tol": lc.REL_TOL,
            "held_out": lc.held_out_check(slices)}


def main() -> None:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("data", type=Path)
    ap.add_argument("--genome-hash", required=True)
    ap.add_argument("--out", type=Path, default=ROOT / "web" / "research-data" / "layer_confidence.json")
    a = ap.parse_args()
    table = build(a.data, a.genome_hash)
    a.out.parent.mkdir(parents=True, exist_ok=True)
    a.out.write_text(json.dumps(table, indent=1) + "\n")
    print(f"{a.out}: {len(table['grain'])} cells, {len(table['seasons'])} winters, tests {table['tests']}")
    for area, r in table["held_out"].items():
        print(f"  held out {area}: Brier one number {r['brier_one_number']} -> table {r['brier_table']}")


if __name__ == "__main__":
    main()
