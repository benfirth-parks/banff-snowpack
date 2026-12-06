"""ECCC RDPS 10 km forecasts at points (MSC Datamart, hpfx.collab.science.gc.ca, ~7 weeks kept), ADR-205.

Same Datamart layout as HRDPS (``ops.hrdps``: one GRIB2 file per variable and lead, values at the 4 nearest grid
points, inverse-distance weighted, model surface height at lead 0; URL and sha256 of every file kept), but the
2024 descriptive file names and the 0.09 deg rotated grid. RDPS runs reach 84 h. Accumulations (precipitation in
kg m-2, radiation in J m-2) run from the run start, so any lead spacing can be differenced; the region spot runs
take every 3rd hour, like their GFS extracts.

``rdps_hourly`` turns one extracted run into hourly forcing with the columns of ``forecast.gfs_point.gfs_hourly``
(ta K, rh 0-1, vw, dw, iswr, ilwr W m-2, psum mm h-1): instantaneous fields linearly interpolated, each interval's
accumulation spread evenly over its hours. Values are at the RDPS surface height (``model_elev_m``).
"""

from __future__ import annotations

from datetime import datetime
from pathlib import Path

import numpy as np
import pandas as pd

from snowagent.ops import hrdps

MAX_LEAD = 84
OLDEST_ON_DATAMART = pd.Timestamp("2026-10-16", tz="UTC")  # first day still on hpfx when this was written
FIELDS = {  # file variable/level token -> output column (same columns as HRDPS)
    "AirTemp_AGL-2m": "tmp2m_k", "RelativeHumidity_AGL-2m": "rh2m_pct", "WindSpeed_AGL-10m": "wind10m_ms",
    "WindDir_AGL-10m": "wdir10m_deg", "Precip-Accum_Sfc": "apcp_kgm2",
    "DownwardShortwaveRadiationFlux-Accum_Sfc": "dswrf_jm2", "DownwardLongwaveRadiationFlux-Accum_Sfc": "dlwrf_jm2",
    "Pressure_Sfc": "pres_pa", "Snow-Accum_Sfc": "snow_kgm2",
}
ELEV_TOKEN = "GeopotentialHeight_Sfc"  # GRIB orography, m


def file_url(base: str, run: datetime, lead: int, token: str) -> str:
    ymd, hh = run.strftime("%Y%m%d"), run.strftime("%H")
    return (f"{base}/{ymd}/WXO-DD/model_rdps/10km/{hh}/{lead:03d}/"
            f"{ymd}T{hh}Z_MSC_RDPS_{token}_RLatLon0.09_PT{lead:03d}H.grib2")


def extract_run(run: datetime, leads: list[int], points: dict[str, tuple[float, float]],
                workers: int = hrdps.WORKERS) -> tuple[list[dict], list[dict]]:
    """Rows (one per kept lead and point) and file provenance for one RDPS cycle."""
    rows, prov = hrdps.extract_run(run, points, max(leads), workers, url_fn=file_url, fields=FIELDS,
                                   elev_token=ELEV_TOKEN, leads=leads)
    return rows, prov


def run_path(run: pd.Timestamp, out_dir: Path) -> Path:
    return Path(out_dir) / f"rdps_{run:%Y%m%d%H}.csv"


def run_complete(path: Path, points, max_lead: int) -> bool:
    return hrdps.run_complete(path, points, max_lead)


def write_run(rows: list[dict], prov: list[dict], out_dir: Path, run: datetime) -> Path:
    return hrdps.write_run(rows, prov, out_dir, run, prefix="rdps")


def rdps_hourly(df: pd.DataFrame, point: str) -> tuple[pd.DataFrame, float]:
    """Hourly forcing from one run at ``point`` (hours after lead 0 up to the last lead) and its surface height."""
    sub = df[df["point"] == point].sort_values("lead_h")
    if sub.empty:
        raise KeyError(point)
    run = pd.Timestamp(sub["run_utc"].iloc[0])
    t = pd.DatetimeIndex(run + pd.to_timedelta(sub["lead_h"].to_numpy(), unit="h"))
    idx = pd.date_range(t[0], t[-1], freq="h")
    rad = np.deg2rad(sub["wdir10m_deg"].to_numpy(dtype=float))
    ws = sub["wind10m_ms"].to_numpy(dtype=float)
    inst = pd.DataFrame({"ta": sub["tmp2m_k"].to_numpy(dtype=float),
                         "rh": sub["rh2m_pct"].to_numpy(dtype=float) / 100.0,
                         "vw": ws, "u": ws * np.sin(rad), "v": ws * np.cos(rad)}, index=t)
    inst = inst.reindex(idx).interpolate(limit_area="inside")
    out = pd.DataFrame(index=idx)
    out["ta"] = inst["ta"]
    out["rh"] = inst["rh"].clip(0.05, 1.0)
    out["vw"] = inst["vw"]
    out["dw"] = np.mod(np.rad2deg(np.arctan2(inst["u"], inst["v"])), 360.0)
    for col, name, scale in (("apcp_kgm2", "psum", 1.0), ("dswrf_jm2", "iswr", 1 / 3600.0),
                             ("dlwrf_jm2", "ilwr", 1 / 3600.0)):
        acc = pd.Series(sub[col].to_numpy(dtype=float), index=t)
        step = (acc.diff().clip(lower=0.0) * scale)  # amount over (previous lead, lead]
        hours = pd.Series(np.diff(t.asi8) / 3.6e12, index=t[1:])
        per_h = (step.iloc[1:] / hours).reindex(idx).bfill(limit=int(hours.max()) - 1 if len(hours) else 0)
        out[name] = per_h
    elev = float(pd.to_numeric(sub["model_elev_m"], errors="coerce").dropna().iloc[0])
    return out.iloc[1:], elev
