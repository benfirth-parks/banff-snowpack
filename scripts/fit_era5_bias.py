"""Fit config/era5_bias.yaml (ADR-175, ADR-234 quantile map): per plot, station-minus-ERA5 air temperature by month (all, wet, dry hours)
and the gauge/ERA5 precipitation ratio, on station winters that are neither locked (2023-24 on) nor excluded.

    python scripts/fit_era5_bias.py [--exclude 2016-2017 --exclude ...] [--out config/era5_bias.yaml]

ERA5 is moved to the plot height by the lab's lapse rate (as the agents see it); Banff's stations by the same lapse
rate from their own height (the Jasper test set's stations are moved already). Weather only: no pit is read.

ADR-234 adds ``ta_qmap``: per month, the ERA5 and station temperature quantiles (QUANTS) of the same hours, so an
ERA5 hour is moved to the station temperature of its own rank (cold hours by the cold-tail gap, mild ones by the
mild-tail gap), and ``ta_band``: the mean gap by ERA5 temperature band, Nov-Apr (a diagnosis, not used by the model).
"""

from __future__ import annotations

import argparse
from pathlib import Path

import numpy as np
import pandas as pd
import yaml

from snowagent.lab.ingest.era5 import era5_site_series

LAPSE = -0.0065
QUANTS = [0.005, 0.02, 0.05, 0.1, 0.2, 0.3, 0.4, 0.5, 0.6, 0.7, 0.8, 0.9, 0.95, 0.98, 0.995]
BANDS = [-60, -25, -20, -15, -10, -6, -3, 0, 3, 40]  # degC, ERA5 at the plot
WET = 0.2
NIGHT_UTC = list(range(5, 14))  # 22:00-06:59 Mountain Standard Time (ADR-176)
LAST_SEASON_START = 2022  # 2022-23 is the last training winter; 2023-24 on are locked (and 2026-27 blind)
AREAS = [  # (weather table, plot config, ERA5 folder, site code -> plot id)
    ("data/lab/processed/weather/weather_hourly.parquet", "config/plot_forcing.yaml", "data/interim/era5",
     {"BOW": "bow_summit", "GOAT": "goats_eye", "SIMP": "simpson"}),
    ("data/lab_jasper/processed/weather/weather_hourly.parquet", "config/new_sites.yaml",
     "data/interim/era5_north_west", {"PARK": "parker_ridge"}),
]


def season_start(idx: pd.DatetimeIndex) -> np.ndarray:
    return np.where(idx.month >= 9, idx.year, idx.year - 1)


def fit_plot(g: pd.DataFrame, p: dict, st_elev: dict, era5_dir: Path, exclude: set[int]) -> dict:
    g = g.set_index("observed_at").sort_index()
    ss = season_start(g.index)
    g = g[(ss <= LAST_SEASON_START) & ~np.isin(ss, list(exclude))]
    e5, cell = era5_site_series(p["lat"], p["lon"], g.index, era5_dir)
    e5ta = e5["air_temperature_k"] + LAPSE * (p["elevation_m"] - cell)
    src = g["air_temperature_k_source"].astype(str)
    st_ok = ~src.str.startswith("era5") & g["air_temperature_k_qc"].eq("ok")
    st_h = src.map(lambda s: st_elev.get(s, p["elevation_m"])).astype(float)
    st_ta = g["air_temperature_k"] + LAPSE * (p["elevation_m"] - st_h)
    d = pd.DataFrame({"diff": st_ta - e5ta, "m": g.index.month, "wet": e5["precipitation_mm"] >= WET,
                      "night": g.index.hour.isin(NIGHT_UTC)})[st_ok].dropna()
    out = {"era5_cell_m": round(float(cell), 1), "hours": int(len(d)),
           "seasons": sorted({f"{y}-{y + 1}" for y in season_start(d.index)}),
           "ta_month": {int(k): round(float(v), 2) for k, v in d.groupby("m")["diff"].mean().items()},
           "ta_wet": {int(k): round(float(v), 2) for k, v in d[d.wet].groupby("m")["diff"].mean().items()},
           "ta_dry": {int(k): round(float(v), 2) for k, v in d[~d.wet].groupby("m")["diff"].mean().items()},
           "ta_night": {int(k): round(float(v), 2) for k, v in d[d.night].groupby("m")["diff"].mean().items()}}
    d["e5"] = (e5ta - 273.15)[d.index]
    d["st"] = d["e5"] + d["diff"]
    qm = {}
    for m, x in d.groupby("m"):
        if len(x) >= 500:
            qm[int(m)] = {"era5": [round(float(v), 2) for v in x["e5"].quantile(QUANTS)],
                          "station": [round(float(v), 2) for v in x["st"].quantile(QUANTS)]}
    out["ta_qmap"] = qm
    w = d[d.m.isin([11, 12, 1, 2, 3, 4])]
    band = pd.cut(w["e5"], BANDS)
    out["ta_band"] = {str(k): [round(float(v["diff"].mean()), 2), int(len(v)),
                               round(float(v.loc[v.night, "diff"].mean()), 2) if v.night.any() else None]
                      for k, v in w.groupby(band, observed=True)}
    psrc = g["precipitation_mm_source"].astype(str)
    p_ok = ~psrc.str.startswith("era5") & g["precipitation_mm_qc"].eq("ok")
    q = pd.DataFrame({"st": g["precipitation_mm"], "e5": e5["precipitation_mm"]})[p_ok].dropna()
    q = q[q.index.month.isin([11, 12, 1, 2, 3, 4])]
    if q["e5"].sum() > 0:
        out["psum_ratio"] = round(float(q["st"].sum() * float(p.get("psum_factor", 1.0)) / q["e5"].sum()), 3)
    wsrc = g["wind_speed_ms_source"].astype(str)
    w_ok = g["wind_speed_ms_source"].notna() & ~wsrc.str.startswith("era5") & g["wind_speed_ms_qc"].eq("ok")
    v = pd.DataFrame({"st": g["wind_speed_ms"], "e5": e5["wind_speed_ms"]})[w_ok].dropna()
    v = v[v.index.month.isin([11, 12, 1, 2, 3, 4])]
    if len(v) and v["st"].mean() > 0:
        out["wind_ratio"] = round(float(v["e5"].mean() / v["st"].mean()), 3)
    return out


def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("--exclude", action="append", default=[], help="season YYYY-YYYY left out of the fit (repeat)")
    ap.add_argument("--out", default="config/era5_bias.yaml")
    a = ap.parse_args()
    exclude = {int(s[:4]) for s in a.exclude}
    plots = {}
    for table, cfg, era5_dir, sites in AREAS:
        if not Path(table).is_file():
            print(f"skip {table}: not built")
            continue
        c = yaml.safe_load(Path(cfg).read_text())
        w = pd.read_parquet(table)
        for code, pid in sites.items():
            plots[pid] = fit_plot(w[w.site_code == code], c["plots"][pid], c.get("station_elevation_m", {}),
                                  Path(era5_dir), exclude if cfg.endswith("plot_forcing.yaml") else set())
            print(pid, plots[pid]["ta_month"], plots[pid].get("psum_ratio"), plots[pid].get("wind_ratio"))
    head = ("# ADR-234: ta_qmap = per month ERA5 / station temperature quantiles of the same hours (degC);\n"
            "# ta_band = Nov-Apr mean gap [all hours, hours, night hours] by ERA5 temperature band (diagnosis only).\n"
            "# ADR-175: station-minus-ERA5 air temperature (K) by month at each plot (all, wet and dry hours; wet = ERA5\n"
            "# >= 0.2 mm/h), and the gauge (x the plot's psum_factor) / ERA5 precipitation ratio, Nov-Apr.\n"
            "# Generated by scripts/fit_era5_bias.py from station winters up to 2022-23 (never the locked or blind\n"
            f"# winters). Banff winters left out: {sorted(a.exclude) or 'none'}. Weather only; no pit is read.\n")
    Path(a.out).write_text(head + yaml.safe_dump({"plots": plots}, sort_keys=False))
    print("wrote", a.out)


if __name__ == "__main__":
    main()
