"""ERA5 hourly box from the Copernicus Climate Data Store (CDS), for months the NSF NCAR mirror lacks (ADR-234).

The mirror read by :mod:`snowagent.ingest.era5` runs about three months behind. The CDS publishes the same
reanalysis about five days behind real time (the preliminary "ERA5T" stream, replaced by final ERA5 two to three
months later; the two rarely differ). Owner approval 2026-12-14: use it to rebuild this winter's blind-test cases
with real sky and wind once it covers them. It writes the same ``era5_box_YYYYMM.npz`` layout as the mirror
reader (same box, 0.25 deg grid, variables, units, latitude descending, longitude -180..180, flux values the mean
over the hour ending at ``time_utc``), plus a provenance file naming the CDS, the stream and the last hour.

Write into a scratch directory, not the lab's ERA5 cache or its bundle branch: the mirror fetch skips months that
already have a file, so a partial or preliminary month there would never be replaced by the final one.

The key is read from the environment (``CDSAPI_KEY``, as the ``cdsapi`` client does) or injected by the network
proxy; it is never written to code or config.
"""

from __future__ import annotations

import json
import os
import tempfile
from datetime import UTC, datetime
from pathlib import Path

import numpy as np
import pandas as pd

from snowagent.ingest.era5 import AN, BOX, MF

URL = "https://cds.climate.copernicus.eu/api"
DATASET = "reanalysis-era5-single-levels"
# CDS request names, keyed by the mirror's short names (snowagent.ingest.era5.AN / MF)
REQUEST = {
    "2t": "2m_temperature", "2d": "2m_dewpoint_temperature", "10u": "10m_u_component_of_wind",
    "10v": "10m_v_component_of_wind", "sp": "surface_pressure", "tcc": "total_cloud_cover",
    "mtpr": "mean_total_precipitation_rate", "msdwswrf": "mean_surface_downward_short_wave_radiation_flux",
    "msdwlwrf": "mean_surface_downward_long_wave_radiation_flux",
}
# netCDF variable names in CDS output (the new CDS uses avg_* for mean rates; older files used the GRIB names)
NC_NAMES = {
    "2t": ("t2m",), "2d": ("d2m",), "10u": ("u10",), "10v": ("v10",), "sp": ("sp",), "tcc": ("tcc",),
    "mtpr": ("avg_tprate", "mtpr"), "msdwswrf": ("avg_sdswrf", "msdwswrf"), "msdwlwrf": ("avg_sdlwrf", "msdwlwrf"),
}
assert set(REQUEST) == set(AN) | set(MF) == set(NC_NAMES)


def area(box=BOX) -> list[float]:
    """CDS area order: north, west, south, east."""
    return [box[1], box[2], box[0], box[3]]


def request(variables: list[str], year: int, month: int, box=BOX) -> dict:
    days = pd.Timestamp(year, month, 1).days_in_month
    return {
        "product_type": ["reanalysis"], "variable": [REQUEST[v] for v in variables],
        "year": [f"{year}"], "month": [f"{month:02d}"], "day": [f"{d:02d}" for d in range(1, days + 1)],
        "time": [f"{h:02d}:00" for h in range(24)], "area": area(box), "grid": [0.25, 0.25],
        "data_format": "netcdf", "download_format": "unarchived",
    }


def _client():
    import cdsapi

    key = os.environ.get("CDSAPI_KEY") or "injected-by-proxy"  # the network proxy replaces a placeholder
    return cdsapi.Client(url=os.environ.get("CDSAPI_URL", URL), key=key, quiet=True, progress=False)


def read_nc(path: Path, variables: list[str]) -> tuple[pd.DatetimeIndex, dict[str, np.ndarray], np.ndarray,
                                                       np.ndarray, np.ndarray | None]:
    """Times, {short name: (time, lat, lon) float32}, lat, lon, expver per hour (or None) from a CDS netCDF file.

    Rows are sorted by time and latitude made descending, as the mirror files are. Missing values become NaN.
    """
    import h5py

    with h5py.File(path, "r") as h:
        tname = "valid_time" if "valid_time" in h else "time"
        tv = h[tname]
        units = tv.attrs.get("units", b"seconds since 1970-01-01")
        units = units.decode() if isinstance(units, bytes) else str(units)
        step, _, origin = units.partition(" since ")
        t = pd.to_datetime(tv[:].astype("int64"), unit={"seconds": "s", "hours": "h"}[step.strip()],
                           origin=pd.Timestamp(origin.strip()[:19]), utc=True)
        lat, lon = h["latitude"][:], h["longitude"][:]
        out = {}
        for v in variables:
            name = next((n for n in NC_NAMES[v] if n in h), None)
            if name is None:
                raise KeyError(f"{path.name}: none of {NC_NAMES[v]} in {sorted(h)}")
            d = h[name]
            a = d[:].astype("float64")
            fill = d.attrs.get("_FillValue")
            if fill is not None:
                a[a == float(np.asarray(fill).ravel()[0])] = np.nan
            a = a * float(d.attrs.get("scale_factor", 1.0)) + float(d.attrs.get("add_offset", 0.0))
            if a.ndim == 4:  # (time, expver, lat, lon) in old mixed ERA5/ERA5T files: take whichever is present
                a = np.nanmax(a, axis=1) if np.isfinite(a).any() else a[:, 0]
            out[v] = a.astype("float32")
        expver = None
        if "expver" in h and h["expver"].shape == tv.shape:
            ev = h["expver"][:]
            expver = np.array([x.decode() if isinstance(x, bytes) else str(x) for x in ev])
    order = np.argsort(t.to_numpy())
    t = t[order]
    lon_w = np.where(lon > 180, lon - 360, lon)
    flip = lat[0] < lat[-1]
    for v in out:
        a = out[v][order]
        out[v] = a[:, ::-1, :] if flip else a
    lat = lat[::-1] if flip else lat
    return t, out, lat, lon_w, (expver[order] if expver is not None else None)


def assemble(parts: list[tuple[pd.DatetimeIndex, dict, np.ndarray, np.ndarray, np.ndarray | None]],
             year: int, month: int) -> tuple[pd.DatetimeIndex, dict[str, np.ndarray], np.ndarray, np.ndarray, dict]:
    """Join the analysis and flux parts on the analysis hours of the month; flux hours missing stay NaN."""
    t0, data0, lat, lon, ev0 = parts[0]
    keep = (t0.year == year) & (t0.month == month)
    times = t0[keep]
    data = {v: a[keep] for v, a in data0.items()}
    for t, d, la, lo, _ in parts[1:]:
        if not (np.allclose(la, lat) and np.allclose(lo, lon)):
            raise ValueError("CDS parts on different grids")
        s = pd.Series(range(len(t)), index=t)
        s = s[~s.index.duplicated()].reindex(times)
        ok = s.notna().to_numpy()
        for v, a in d.items():
            arr = np.full((len(times),) + a.shape[1:], np.nan, dtype="float32")
            arr[ok] = a[s[ok].astype(int).to_numpy()]
            data[v] = arr
    info = {"first_hour_utc": times[0].isoformat() if len(times) else None,
            "last_hour_utc": times[-1].isoformat() if len(times) else None,
            "hours": int(len(times)), "complete_month": bool(len(times) == 24 * pd.Timestamp(year, month, 1)
                                                            .days_in_month)}
    if ev0 is not None:
        info["expver_hours"] = {str(k): int(n) for k, n in zip(*np.unique(ev0[keep], return_counts=True), strict=True)}
    return times, data, lat, lon, info


def _covering(boxes) -> tuple[float, float, float, float]:
    """The smallest box on the 0.25 deg grid that holds every box (the CDS queues by request, not by area, so one
    request serves several boxes)."""
    b = np.array(list(boxes))
    lo, hi = np.ceil(b[:, [0, 2]].min(axis=0) * 4) / 4, np.floor(b[:, [1, 3]].max(axis=0) * 4) / 4
    return float(lo[0]), float(hi[0]), float(lo[1]), float(hi[1])


def extract_boxes(year: int, month: int, boxes: dict[Path, tuple], client=None) -> list[Path]:
    """One month (or the published part of the current month) from one pair of requests, cut to each box and written
    to ``<folder>/era5_box_YYYYMM.npz``. ``boxes`` maps output folder to (lat_min, lat_max, lon_min, lon_max)."""
    client = client or _client()
    cover = _covering(boxes.values())
    parts = []
    with tempfile.TemporaryDirectory() as tmp:
        for name, variables in (("an", list(AN)), ("mf", list(MF))):
            target = Path(tmp) / f"{name}.nc"
            client.retrieve(DATASET, request(variables, year, month, cover), str(target))
            parts.append(read_nc(target, variables))
    times, data, lat, lon, info = assemble(parts, year, month)
    if not len(times):
        raise FileNotFoundError(f"CDS returned no hours for {year}-{month:02d}")
    written = []
    for out_dir, box in boxes.items():
        ii = np.where((lat >= box[0]) & (lat <= box[1]))[0]
        jj = np.where((lon >= box[2]) & (lon <= box[3]))[0]
        out_dir.mkdir(parents=True, exist_ok=True)
        dest = out_dir / f"era5_box_{year}{month:02d}.npz"
        np.savez_compressed(dest, time_utc=times.astype("int64").to_numpy(), lat=lat[ii], lon=lon[jj],
                            **{v: a[:, ii][:, :, jj] for v, a in data.items()})
        dest.with_suffix(".json").write_text(json.dumps({
            "source": f"{URL} {DATASET}", "stream": "ERA5 / ERA5T (preliminary) as published by the CDS",
            "retrieved_utc": datetime.now(UTC).isoformat(timespec="seconds"), "variables": list(data),
            "box": list(box), "note": "flux values are means over the hour ending at time_utc", **info}, indent=1))
        written.append(dest)
    return written


def extract_month(year: int, month: int, out_dir: Path, client=None) -> Path:
    """The study plots' box only, written to ``out_dir/era5_box_YYYYMM.npz``."""
    return extract_boxes(year, month, {out_dir: BOX}, client)[0]
