"""CaSR v3.2 (Canadian Surface Reanalysis, ~10 km, hourly; README §6) nearest-cell series for the lab's weather
backfill, as an alternative to ERA5 (ADR-215; config ``weather.backfill_source: casr``).

``scripts/casr_lab_cells.py`` extracts, from the CaSR tile files (``snowagent.ingest.casr``, read only), the hourly
series of the cells nearest the lab's sites into ``<casr_dir>/cell_<i>_<j>.parquet`` (SI) and the tile grid into
``<casr_dir>/grid.npz`` (lat, lon, model surface height). Temperature and dew point are the hourly model fields
nudged by CaSR's 3-hourly station-assimilating surface analysis (A_TT_1.5m, A_TD_1.5m), precipitation the CaPA analysis (A_PR0_SFC); wind, radiation and
pressure are the 6-18 h RDRS model fields (P_*). Values are at the cell's model height, named in the source label
``casr_cell_<height>m``, exactly as ERA5 values are (``era5_cell_<height>m``).
"""

from __future__ import annotations

from pathlib import Path

import numpy as np
import pandas as pd

COLUMNS = ("air_temperature_k", "relative_humidity_frac", "precipitation_mm", "wind_speed_ms", "wind_direction_deg",
           "shortwave_radiation_wm2", "longwave_radiation_wm2", "station_pressure_pa")


def casr_files(casr_dir: Path) -> list[Path]:
    d = Path(casr_dir)
    if not (d / "grid.npz").is_file():
        return []
    return [d / "grid.npz", *sorted(d.glob("cell_*.parquet"))]


def nearest_cell(casr_dir: Path, lat: float, lon: float) -> tuple[int, int, float, float]:
    """(i, j, distance km, model surface height m) of the CaSR cell nearest a point."""
    g = np.load(Path(casr_dir) / "grid.npz")
    d = np.hypot((g["lat"] - lat) * 111.2, (g["lon"] - lon) * 111.2 * np.cos(np.radians(lat)))
    i, j = np.unravel_index(int(np.argmin(d)), d.shape)
    return int(i), int(j), float(d[i, j]), float(g["elev"][i, j])


def casr_site_series(lat: float, lon: float, idx: pd.DatetimeIndex, casr_dir: Path) -> tuple[pd.DataFrame, float]:
    """Canonical-variable CaSR series over ``idx`` (NaN where the extract has no hour) and the cell height (m)."""
    i, j, _d, elev = nearest_cell(casr_dir, lat, lon)
    f = Path(casr_dir) / f"cell_{i}_{j}.parquet"
    if not f.is_file():
        raise FileNotFoundError(f"no CaSR extract for cell {i},{j} at {f}; run scripts/casr_lab_cells.py")
    df = pd.read_parquet(f)
    df.index = pd.DatetimeIndex(df.index).tz_convert("UTC") if df.index.tz else pd.DatetimeIndex(df.index, tz="UTC")
    out = df.reindex(idx)
    return pd.DataFrame({c: out[c].astype(float) if c in out else np.nan for c in COLUMNS}, index=idx), elev


def source_label(elev: float) -> str:
    return f"casr_cell_{elev:.0f}m"
