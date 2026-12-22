"""Past GEFS 00 UTC runs (November-April) at the plots, one CSV per run, for verify.py and fit.py (ADR-345).
About 4 s a run.   python scripts/storm_chance/hindcast.py OUT_DIR --seasons 2021 2022 2023 2024 2025"""
import argparse
from pathlib import Path

import pandas as pd

from snowagent.ingest import gefs
from snowagent.ops.storm_chance import load_config, plot_points

ap = argparse.ArgumentParser()
ap.add_argument("out", type=Path)
ap.add_argument("--seasons", type=int, nargs="+", required=True)
a = ap.parse_args()
a.out.mkdir(parents=True, exist_ok=True)
pts = plot_points(load_config()["plots"])
for y in a.seasons:
    for run in pd.date_range(f"{y}-11-01", f"{y + 1}-04-30"):
        f = a.out / f"gefs_{run:%Y%m%d%H}.csv"
        if f.exists():
            continue
        try:
            rows, _ = gefs.extract_run(run.to_pydatetime(), pts, workers=48)
        except Exception as exc:  # noqa: BLE001 - a gap in the public archive is reported, not filled
            print(f"{run.date()}: {type(exc).__name__}: {exc}", flush=True)
            continue
        pd.DataFrame(rows).to_csv(f, index=False)
