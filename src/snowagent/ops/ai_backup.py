"""Backup snowfall water for day 3 of the main model's forecast, from the GraphCast AI weather model (ADR-890).

Used only when the nine-model average (``ops.model_blend``, ADR-405) is not there for the day, for example when
Open-Meteo refuses the request; without this backup too, the forecast keeps GFS water. On 2,426 past forecasts (January
2022 to April 2026, Bow Summit, Goat's Eye, Simpson, each winter held out) the average of NOAA's two GraphCast runs, one
started from the GFS analysis and one from ECMWF's, brought the main model's day 3 depth change closer to the depth
sensors than GFS water (miss 2.66 -> 2.46 cm, false snowfalls 43 -> 19). On days with both, the nine-model average is
still slightly better. GraphCast water calls no day of 15 cm or more.

``fetch_backup`` reads only the precipitation block of the two public files (NOAA open data, no sign-in) and stores the
values at the plots, one file a day, never rewritten. ``backup_psum`` returns the same kind of answer as
``model_blend.blend_psum``. Decision support only, not an avalanche forecast.
"""

from __future__ import annotations

import hashlib
import json
from pathlib import Path

import numpy as np
import pandas as pd

from snowagent.ops import model_blend

ARCHIVE = Path("archive/forecasts/ai_backup")
URL = ("https://noaa-oar-mlwp-data.s3.amazonaws.com/GRAP_v100_{start}/{day:%Y}/{day:%m%d}/"
       "GRAP_v100_{start}_{day:%Y%m%d}00_f000_f240_06.nc")
STARTS = {"GFS": "graphcast_gfs", "IFS": "graphcast_ecmwf"}  # the analysis each run starts from
STEP_H = 6  # hours between the files' steps; ``apcp`` is the water of the 6 h before each step
MAX_MM = 500.0  # per 6 h; anything above is the files' missing value


def day_path(day: pd.Timestamp, archive: Path = ARCHIVE) -> Path:
    return Path(archive) / f"graphcast_{day:%Y%m%d}.csv.gz"


def read_run(url: str, valid: pd.DatetimeIndex, points: dict[str, tuple[float, float, float]]) -> dict[str, np.ndarray]:
    """Water (mm in the 6 h before each time of ``valid``) at each point's nearest 0.25 degree grid cell."""
    import aiohttp
    import fsspec
    import h5py

    fs = fsspec.filesystem("http", skip_instance_cache=True,
                           client_kwargs={"timeout": aiohttp.ClientTimeout(total=120)})
    with fs.open(url, block_size=2**20, cache_type="readahead") as fh, h5py.File(fh, "r") as f:
        x, units = f["apcp"], f["apcp"].attrs.get("units", b"")
        units = units.decode() if isinstance(units, bytes) else str(units)
        times = pd.to_datetime(f["time"][:], unit="s", utc=True)
        at = times.get_indexer(valid)
        if units != "m" or x.shape[1:] != (721, 1440) or (at < 0).any():
            raise ValueError(f"unexpected file layout (units {units!r}, shape {x.shape})")
        block = x[int(at[0]):int(at[-1]) + 1]
    if len(block) != len(valid):
        raise ValueError("unexpected time steps")
    out = {}
    for p, (lat, lon, _elev) in points.items():
        mm = block[:, round((90 - lat) * 4), round((lon % 360) * 4) % 1440].astype(float) * 1000
        out[p] = np.where(np.isfinite(mm) & (np.abs(mm) < MAX_MM), mm, np.nan)
    return out


def _steps(day: pd.Timestamp, hours: list[int]) -> pd.DatetimeIndex:
    return pd.DatetimeIndex([day + pd.Timedelta(hours=h) for h in range(hours[0] + STEP_H, hours[1] + 1, STEP_H)])


def fetch_backup(now: pd.Timestamp | None = None, archive: Path = ARCHIVE, config: Path | None = None,
                 blend_archive: Path | None = None, read=read_run) -> dict:
    """Today's two GraphCast runs at the plots, once, and only when a plot has no usable nine-model average today."""
    from snowagent.ops.update import warning

    now = now or pd.Timestamp.now(tz="UTC")
    cfg = model_blend.load_config(config or model_blend.CONFIG)
    b, day = cfg.get("backup") or {}, now.floor("D")
    f = day_path(day, archive)
    if (not cfg.get("enabled") or not b.get("enabled") or day.month not in cfg["months"] or now.hour < b["from_hour_utc"]
            or f.exists()):
        return {"added": None, "warnings": []}
    if all(model_blend.blend_psum(day, p, blend_archive or model_blend.ARCHIVE, cfg) for p in b["plots"]):
        return {"added": None, "warnings": []}
    pts, valid = model_blend._points(b["plots"]), _steps(day, cfg["hours"])
    urls = {start: URL.format(start=start, day=day) for start in STARTS}
    rows = []
    try:
        for start, model in STARTS.items():
            got = read(urls[start], valid, pts)
            if any(np.isnan(v).any() for v in got.values()):
                raise ValueError(f"missing values in the {model} run")
            rows += [{"valid_utc": t.isoformat(), "point": p, "model": model, "precip_6h_mm": round(float(v), 4)}
                     for p, vals in got.items() for t, v in zip(valid, vals, strict=True)]
    except Exception as exc:  # noqa: BLE001 - the forecast keeps GFS water for day 3; tried again at the next fetch
        msg = f"{type(exc).__name__}: {str(exc)[:160]}"
        return {"added": None, "failed": msg,
                "warnings": [warning("info", "ai_backup", f"AI forecast backup not fetched ({msg}): day 3 of today's "
                                                          "main-model forecast uses GFS snowfall.")]}
    d = pd.DataFrame(rows)
    d.insert(0, "fetched_utc", now.isoformat(timespec="seconds"))
    Path(archive).mkdir(parents=True, exist_ok=True)
    d.to_csv(f, index=False)
    prov = {"source": "NOAA open data, GraphCast (GRAP_v100)", "urls": list(urls.values()), "variable": "apcp",
            "fetched_utc": now.isoformat(timespec="seconds"), "sha256": hashlib.sha256(f.read_bytes()).hexdigest(),
            "models": list(STARTS.values())}
    f.with_name(f.name.replace(".csv.gz", ".provenance.json")).write_text(json.dumps(prov, indent=1))
    return {"added": f"{day:%Y-%m-%d}", "models": len(STARTS), "warnings": []}


def backup_psum(issue: pd.Timestamp, plot: str, archive: Path = ARCHIVE, cfg: dict | None = None
                ) -> tuple[pd.Series, dict] | None:
    """Scaled average of the two runs (mm per hour, each 6 h amount spread evenly) for the configured hours after
    ``issue`` at ``plot`` and what went into it, or ``None`` (off, plot not checked, no file, a run missing)."""
    cfg = cfg or model_blend.load_config()
    b = cfg.get("backup") or {}
    f = day_path(issue, archive)
    if (not cfg.get("enabled") or not b.get("enabled") or plot not in b["plots"] or issue.month not in cfg["months"]
            or not f.exists()):
        return None
    d = pd.read_csv(f)
    d = d[d["point"] == plot]
    wide = d.assign(valid_utc=pd.to_datetime(d.valid_utc, utc=True)).pivot_table(
        index="valid_utc", columns="model", values="precip_6h_mm").reindex(
        index=_steps(issue, cfg["hours"]), columns=list(STARTS.values()))
    if wide.isna().any().any():
        return None
    h0, h1 = cfg["hours"]
    hours = pd.date_range(issue + pd.Timedelta(hours=h0 + 1), issue + pd.Timedelta(hours=h1), freq="h")
    scale = float(b["plots"][plot])
    water = np.repeat(wide.clip(lower=0.0).mean(axis=1).to_numpy() / STEP_H, STEP_H) * scale
    return pd.Series(water, index=hours), {"hours": [h0, h1], "models": list(wide.columns), "scale": scale, "backup": True,
                                           "file_sha256": hashlib.sha256(f.read_bytes()).hexdigest()[:16]}


def day3_psum(issue: pd.Timestamp, plot: str, cfg: dict) -> tuple[pd.Series, dict] | None:
    """Day 3 water for the main model's forecast: the nine-model average, else this backup, else ``None`` (GFS)."""
    return (model_blend.blend_psum(issue, plot, archive=model_blend.ARCHIVE, cfg=cfg)
            or backup_psum(issue, plot, archive=ARCHIVE, cfg=cfg))
