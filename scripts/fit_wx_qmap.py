"""Fit the ADR-330 quantile maps: ERA5 nearest-cell wind / humidity -> the plot's own station record, per plot and
month, on the open station winters only (hours before 2023-09-15: never the locked winters 2023-26 or 2026-27).

    python scripts/fit_wx_qmap.py OUT.json [--frac 1.0] [--vars vw rh]

Reads each lab's imported weather table (data/lab, data/lab_jasper) for the station hours the model sees (QC ok,
station-sourced) and the ERA5 cell series of the same hours. Writes the table ``lab.agents.wx_adjust`` reads.
"""

from __future__ import annotations

import argparse
import json
from pathlib import Path

import numpy as np
import pandas as pd

from snowagent.lab.ingest.era5 import era5_site_series
from snowagent.lab.settings import load_lab_config

LABS = [("config/lab.yaml", "data/lab"), ("config/lab_jasper.yaml", "data/lab_jasper")]
CUTOFF = pd.Timestamp("2023-09-15", tz="UTC")
VAR = {"vw": ("wind_speed_ms", "wind_speed_ms"), "rh": ("relative_humidity_frac", "relative_humidity_frac")}
Q = np.linspace(0.005, 0.995, 100)


def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("out")
    ap.add_argument("--frac", type=float, default=1.0)
    ap.add_argument("--vars", nargs="+", default=["vw", "rh"])
    a = ap.parse_args()
    table: dict = {}
    report: dict = {}
    for cfg_path, root in LABS:
        cfg = load_lab_config(Path(cfg_path))
        w = pd.read_parquet(Path(root) / "processed/weather/weather_hourly.parquet")
        for code, site in cfg.sites.items():
            d = w[w.site_code == code.value].set_index("observed_at").sort_index()
            d = d[d.index < CUTOFF]
            e5, _ = era5_site_series(site.latitude, site.longitude, pd.DatetimeIndex(d.index),
                                     Path(cfg.weather.era5_dir))
            for v in a.vars:
                col, e5col = VAR[v]
                src = d[f"{col}_source"].astype(str)
                st = (d[f"{col}_qc"] == "ok") & ~src.str.startswith("era5") & d[col].notna()
                pair = pd.DataFrame({"stn": d[col][st].astype(float), "e5": e5[e5col][st.to_numpy()].to_numpy()},
                                    index=d.index[st]).dropna()
                for m in range(1, 13):
                    p = pair[pair.index.month == m]
                    if len(p) < 500:
                        continue
                    qs, qd = np.quantile(p.e5, Q), np.quantile(p.stn, Q)
                    qs = np.maximum.accumulate(qs + np.arange(len(qs)) * 1e-9)  # strictly increasing for interp
                    table.setdefault(site.plot_id, {}).setdefault(v, {})[str(m)] = {
                        "src": [round(float(x), 4) for x in qs], "dst": [round(float(x), 4) for x in qd]}
                    report.setdefault(site.plot_id, {}).setdefault(v, {})[m] = (
                        len(p), round(float(p.e5.mean()), 3), round(float(p.stn.mean()), 3),
                        round(float(np.corrcoef(p.e5, p.stn)[0, 1]), 2))
    Path(a.out).write_text(json.dumps({"frac": a.frac, "vars": a.vars, "fitted_before": str(CUTOFF.date()),
                                       "table": table}))
    for plot, r in report.items():
        for v, ms in r.items():
            print(plot, v, "month: hours, ERA5 mean, station mean, corr")
            for m, x in ms.items():
                print("  ", m, x)


if __name__ == "__main__":
    main()
