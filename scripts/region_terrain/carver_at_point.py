"""Carver at any point, from ERA5 weather alone (exploratory, wider-region groundwork, 2026-12-05).

The site's main model (``config/site_main_model.json``) runs from bare ground on 15 September to 30 June at a point
that has no station: ERA5 nearest cell moved to the point's height (lapse rate, dew point kept; no station-fitted
offset), a flat open unit, no snow depth sensor, no pits. ERA5 precipitation is multiplied by one regional snowfall
factor ``--snow-factor`` (the total that reaches the column, after the genome's own Bow multiplier, which unknown
plot codes fall back to). Returns the daily snow depth.

    python scripts/region_terrain/carver_at_point.py --lat 51.457 --lon -116.358 --elev 2210 --season 2016
"""

from __future__ import annotations

import argparse
import json
import tempfile
from pathlib import Path

import numpy as np
import pandas as pd
import yaml

VIRT = "VIRT"  # plot code with no plot genes: Carver's Bow snowfall gene applies (column.plot_snow_mult)


CASR_DIR = Path("data/raw/casr")


def casr_precip(lat: float, lon: float, idx: pd.DatetimeIndex) -> pd.Series:
    """CaSR v3.2 hourly precipitation (CaPA analysis, ~10 km, README §6), nearest cell, mm per hour."""
    import h5py

    from snowagent.ingest.casr import _read, nearest_cell

    parts = []
    for f in sorted(CASR_DIR.glob("CaSR_v3.2_A_PR0_SFC_*.nc")):
        with h5py.File(f, "r") as h:
            i, j, _ = nearest_cell(h["lat"][:], h["lon"][:], lat, lon)
        parts.append(_read(f, "A_PR0_SFC", i, j) * 1000.0)
    s = pd.concat(parts).sort_index()
    s = s[~s.index.duplicated()]
    return s.reindex(idx)


def run_point(lat: float, lon: float, elev: float, season: int, snow_factor: float,
              era5_dir: Path = Path("data/interim/era5"), unit=None, precip: str = "era5") -> pd.Series:
    from snowagent.baseline.assemble import assemble
    from snowagent.lab.agents.column import run_hours
    from snowagent.ops.main_model import column_inputs, load_main, model_parts
    from snowagent.spatial_forcing.builder import ForcingConfig, build_unit_forcing
    from snowagent.terrain.units import site_unit

    g, new_ext, _ = model_parts(load_main().checked_genome())
    bow = float(g.get("col_precip_mult_bow", 1.0))
    p = {"lat": lat, "lon": lon, "elevation_m": elev, "psum_factor": 1.0, "era5_psum_factor": snow_factor / bow}
    with tempfile.NamedTemporaryFile("w", suffix=".yaml", delete=False) as fh:
        yaml.safe_dump({"plots": {"pt": p}, "station_elevation_m": {}}, fh)
        cfg_path = Path(fh.name)
    start = pd.Timestamp(f"{season}-09-15", tz="UTC")
    end = pd.Timestamp(f"{season + 1}-06-30", tz="UTC")
    pf = assemble("pt", str(start - pd.Timedelta(hours=6)), str(end), cfg_path=cfg_path, era5_dir=era5_dir,
                  era5_only={"method": "constant", "ta_offset_k": 0.0, "psum_ratio": 1.0})
    cfg_path.unlink()
    if precip == "casr":  # CaSR precipitation in place of ERA5's; sources stay "era5" so the same factor applies
        c = casr_precip(lat, lon, pf.data.index)
        pf.data["psum"] = c.fillna(pf.data["psum"]).clip(lower=0.0)
    unit = unit or site_unit("pt", "region", "flat-open-v1", lat, lon, elev)
    smet = build_unit_forcing(pf.data, lat, lon, elev, unit, ForcingConfig()).smet
    smet = smet[(smet.index >= start) & (smet.index <= end)].dropna(subset=["TA", "RH", "ISWR"])
    wx, _ = column_inputs(pf, smet, p, None)
    hs = np.full(len(smet), np.nan)
    for col, _notes, i in run_hours(wx, None, g, new_ext(), VIRT, float(wx.t[-1])):
        if i >= 0:
            hs[i] = col.hs
    return pd.Series(hs, index=smet.index).resample("D").mean()


def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("--lat", type=float, required=True)
    ap.add_argument("--lon", type=float, required=True)
    ap.add_argument("--elev", type=float, required=True)
    ap.add_argument("--season", type=int, required=True, help="first year, e.g. 2016 for 2016-17")
    ap.add_argument("--snow-factor", type=float, default=1.3)
    ap.add_argument("--precip", choices=["era5", "casr"], default="era5")
    a = ap.parse_args()
    s = run_point(a.lat, a.lon, a.elev, a.season, a.snow_factor, precip=a.precip)
    print(json.dumps({"peak_cm": round(float(s.max()) * 100, 1), "peak_day": str(s.idxmax().date())}))


if __name__ == "__main__":
    main()
