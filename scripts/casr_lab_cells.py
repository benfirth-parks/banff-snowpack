"""Extract CaSR v3.2 hourly SI series at the cells nearest the lab's sites (ADR-215).

usage: python scripts/casr_lab_cells.py RAW_DIR OUT_DIR --config config/lab.yaml [--config config/lab_jasper.yaml]

RAW_DIR holds the unchanged tile files (CaSR_v3.2_<VAR>_<tile>_<period>.nc, from hpfx, README §6). Writes
OUT_DIR/grid.npz (lat, lon in degrees east -180..180, model surface height m) and OUT_DIR/cell_<i>_<j>.parquet for
the nearest cell of each site and its 8 neighbours, plus OUT_DIR/cells.json (sites, cells, source files).
"""

from __future__ import annotations

import argparse
import glob
import hashlib
import json
from pathlib import Path

import h5py
import numpy as np
import pandas as pd

from snowagent.lab.settings import load_lab_config

TILE = "rlon211-245_rlat421-455"
KT_TO_MS = 0.514444
VARS = {"A_PR0_SFC": "pr", "A_TT_1.5m": "att", "A_TD_1.5m": "atd", "P_TT_1.5m": "ptt", "P_TD_1.5m": "ptd",
        "P_UVC_10m": "uv", "P_WDC_10m": "wd", "P_FB_SFC": "fb", "P_FI_SFC": "fi", "P_P0_SFC": "p0"}
FILL = 1e20  # CaSR's _FillValue is 1e30; the A_TT/A_TD analyses are 3-hourly (other hours filled)


def nudged(model: pd.Series, analysis: pd.Series) -> pd.Series:
    """Hourly model field shifted by the analysis increment (analysis - model at the 3-hourly analysis hours),
    interpolated in time between them (at most 6 h; elsewhere the model value stays)."""
    inc = (analysis - model).where(analysis.notna())
    return model + inc.interpolate(limit=6, limit_area="inside").fillna(0.0)


def es(c):
    return 6.112 * np.exp(17.62 * c / (243.12 + c))  # Magnus (WMO), hPa


def read(files: list[str], var: str, cells: list[tuple[int, int]]) -> dict[tuple[int, int], pd.Series]:
    parts: dict[tuple[int, int], list[pd.Series]] = {c: [] for c in cells}
    for f in sorted(files):
        with h5py.File(f, "r") as h:
            units = h["time"].attrs["units"]
            units = units.decode() if isinstance(units, bytes) else units
            t0 = pd.Timestamp(units.split("since ")[1].strip(), tz="UTC")
            t = t0 + pd.to_timedelta(h["time"][:], unit="h")
            data = h[f"CaSR_v3.2_{var}"][:]  # whole tile (chunked per hour; a partial read saves nothing)
        for c in cells:
            x = data[:, c[0], c[1]].astype(float)
            x[np.abs(x) > FILL] = np.nan
            parts[c].append(pd.Series(x, index=pd.DatetimeIndex(t)))
    out = {}
    for c, ps in parts.items():
        s = pd.concat(ps).sort_index()
        out[c] = s[~s.index.duplicated()]
    return out


def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("raw", type=Path)
    ap.add_argument("out", type=Path)
    ap.add_argument("--config", action="append", required=True)
    a = ap.parse_args()
    a.out.mkdir(parents=True, exist_ok=True)
    gz = sorted(glob.glob(str(a.raw / f"CaSR_v3.2_P_GZ_SFC_{TILE}_*.nc")))[0]
    with h5py.File(gz, "r") as h:
        lat = h["lat"][:].astype(float)
        lon = ((h["lon"][:].astype(float) + 180.0) % 360.0) - 180.0
        g = h["CaSR_v3.2_P_GZ_SFC"]
        elev = np.nanmean(g[: min(24, g.shape[0])], axis=0) * 10.0  # dam -> m
    np.savez(a.out / "grid.npz", lat=lat, lon=lon, elev=elev)
    sites, cells = {}, set()
    for cfg in a.config:
        for code, s in load_lab_config(Path(cfg)).sites.items():
            d = np.hypot((lat - s.latitude) * 111.2, (lon - s.longitude) * 111.2 * np.cos(np.radians(s.latitude)))
            i, j = np.unravel_index(int(np.argmin(d)), d.shape)
            sites[code.value] = {"cell": [int(i), int(j)], "distance_km": round(float(d[i, j]), 2),
                                 "cell_elevation_m": round(float(elev[i, j]), 1), "site_elevation_m": s.elevation_m}
            cells |= {(i + di, j + dj) for di in (-1, 0, 1) for dj in (-1, 0, 1)
                      if 0 <= i + di < lat.shape[0] and 0 <= j + dj < lat.shape[1]}
    cells = sorted((int(i), int(j)) for i, j in cells)
    series, used = {}, []
    for var, key in VARS.items():
        files = sorted(glob.glob(str(a.raw / f"CaSR_v3.2_{var}_{TILE}_*.nc")))
        if not files:
            raise SystemExit(f"no files for {var} in {a.raw}")
        used += files
        series[key] = read(files, var, cells)
        print(var, len(files), "files", flush=True)
    for c in cells:
        df = pd.DataFrame({k: series[k][c] for k in VARS.values()})
        tc, tdc = nudged(df["ptt"], df["att"]), nudged(df["ptd"], df["atd"])
        out = pd.DataFrame({
            "air_temperature_k": tc + 273.15,
            "relative_humidity_frac": np.clip(es(np.minimum(tdc, tc)) / es(tc), 0.05, 1.0),
            "precipitation_mm": (df["pr"] * 1000.0).clip(lower=0),  # m per hour -> mm
            "wind_speed_ms": df["uv"] * KT_TO_MS,
            "wind_direction_deg": df["wd"] % 360,
            "shortwave_radiation_wm2": df["fb"].clip(lower=0),
            "longwave_radiation_wm2": df["fi"],
            "station_pressure_pa": df["p0"] * 100.0,  # hPa -> Pa
        }, index=df.index)
        out.index.name = "time_utc"
        out.to_parquet(a.out / f"cell_{c[0]}_{c[1]}.parquet")
    sha = {Path(f).name: hashlib.sha256(Path(f).read_bytes()).hexdigest()[:16] for f in [gz, *used]}
    (a.out / "cells.json").write_text(json.dumps({"sites": sites, "cells": cells, "tile": TILE,
                                                  "variables": VARS, "source_sha256_16": sha}, indent=1))
    print(json.dumps(sites, indent=1))


if __name__ == "__main__":
    main()
