"""Snowfall water for day 3 of the main model's forecast from the average of several weather models (ADR-405).

One forecast run under-calls or misses storms. On past forecasts (January 2024 to April 2026, Bow Summit, Goat's Eye,
Simpson) the plain average of nine models' precipitation for hours 48-72, in place of the GFS run's, brought the main
model's depth change closer to the depth sensors (miss 3.08 -> 2.82 cm, fewer false snowfalls), with each winter
held out. For hours 24-48 it did not beat HRDPS, and hours 0-24 could not be tested, so only hours 48-72 change.

``fetch_blend`` stores the models' hourly precipitation at the plots once a day (Open-Meteo forecast API; raw, one
file a day, never rewritten). ``blend_psum`` gives the scaled average for the hours of ``config/forecast_blend.json``
after an issue time, or ``None`` when that day's file is missing or too few models cover the hours: the forecast
then uses the AI backup (``ops.ai_backup``, ADR-890), or keeps the GFS water without it. Decision support only, not an avalanche forecast.
"""

from __future__ import annotations

import hashlib
import json
from pathlib import Path

import pandas as pd
import requests
import yaml

CONFIG = Path("config/forecast_blend.json")
PLOT_CONFIG = Path("config/plot_forcing.yaml")
ARCHIVE = Path("archive/forecasts/model_blend")
URL = "https://api.open-meteo.com/v1/forecast"
READY_HOUR = 6  # UTC; the models' 00 UTC runs are out by then. The config's from_hour_utc overrides it (ADR-845)


def load_config(path: Path = CONFIG) -> dict:
    return json.loads(Path(path).read_text())


def day_path(day: pd.Timestamp, archive: Path = ARCHIVE) -> Path:
    return Path(archive) / f"blend_{day:%Y%m%d}.csv.gz"


def _points(plots, path: Path = PLOT_CONFIG) -> dict[str, tuple[float, float, float]]:
    cfg = yaml.safe_load(Path(path).read_text())["plots"]
    return {p: (cfg[p]["lat"], cfg[p]["lon"], cfg[p]["elevation_m"]) for p in plots}


def parse(answer: list[dict] | dict, plots: list[str], models: list[str]) -> pd.DataFrame:
    """Open-Meteo's answer (one object per plot) -> rows valid_utc, point, model, precip_mm (hours with a value)."""
    answer = [answer] if isinstance(answer, dict) else answer
    rows = []
    for plot, j in zip(plots, answer, strict=True):
        h = j["hourly"]
        for m in models:
            vals = h.get(f"precipitation_{m}", h.get("precipitation") if len(models) == 1 else None)
            if vals is None:
                continue
            rows += [{"valid_utc": t + ":00Z", "point": plot, "model": m, "precip_mm": v}
                     for t, v in zip(h["time"], vals, strict=True) if v is not None]
    return pd.DataFrame(rows, columns=["valid_utc", "point", "model", "precip_mm"])


def fetch_blend(now: pd.Timestamp | None = None, archive: Path = ARCHIVE, config: Path = CONFIG,
                get=requests.get) -> dict:
    """Today's model precipitation at the plots, once (from the config's hour, in the checked months)."""
    from snowagent.ops.update import warning

    now = now or pd.Timestamp.now(tz="UTC")
    cfg = load_config(config)
    day = now.floor("D")
    f = day_path(day, archive)
    if not cfg.get("enabled") or day.month not in cfg["months"] or now.hour < cfg.get("from_hour_utc", READY_HOUR) or f.exists():
        return {"added": None, "warnings": []}
    pts = _points(cfg["plots"])
    params = {"latitude": ",".join(str(v[0]) for v in pts.values()),
              "longitude": ",".join(str(v[1]) for v in pts.values()),
              "elevation": ",".join(str(v[2]) for v in pts.values()), "hourly": "precipitation",
              "models": ",".join(cfg["models"]), "forecast_days": 4, "timezone": "GMT"}
    try:
        r = get(URL, params=params, timeout=60)
        r.raise_for_status()
        rows = parse(r.json(), list(pts), cfg["models"])
        if rows.empty:
            raise ValueError("no values in the answer")
    except Exception as exc:  # noqa: BLE001 - the forecast uses the backup for day 3; tried again at the next fetch
        msg = f"{type(exc).__name__}: {str(exc)[:120]}"
        return {"added": None, "failed": msg,
                "warnings": [warning("info", "model_blend", f"Weather-model average not fetched ({msg}): day 3 of "
                                                            "today's main-model forecast uses the AI forecast "
                                                            "backup, or GFS snowfall without it.")]}
    rows.insert(0, "fetched_utc", now.isoformat(timespec="seconds"))
    Path(archive).mkdir(parents=True, exist_ok=True)
    rows.to_csv(f, index=False)
    prov = {"source": "Open-Meteo forecast API", "url": URL, "params": params,
            "fetched_utc": now.isoformat(timespec="seconds"), "sha256": hashlib.sha256(f.read_bytes()).hexdigest(),
            "models": sorted(rows.model.unique().tolist())}
    f.with_name(f.name.replace(".csv.gz", ".provenance.json")).write_text(json.dumps(prov, indent=1))
    return {"added": f"{day:%Y-%m-%d}", "models": len(prov["models"]), "warnings": []}


def blend_psum(issue: pd.Timestamp, plot: str, archive: Path = ARCHIVE, cfg: dict | None = None
               ) -> tuple[pd.Series, dict] | None:
    """Scaled model-average precipitation (mm per hour) for the configured hours after ``issue`` at ``plot`` and
    what went into it, or ``None`` (plot not checked, month outside the test, no file of that day, too few models)."""
    cfg = cfg or load_config()
    if not cfg.get("enabled") or plot not in cfg["plots"] or issue.month not in cfg["months"]:
        return None
    f = day_path(issue, archive)
    if not f.exists():
        return None
    d = pd.read_csv(f)
    d = d[d["point"] == plot]
    h0, h1 = cfg["hours"]
    hours = pd.date_range(issue + pd.Timedelta(hours=h0 + 1), issue + pd.Timedelta(hours=h1), freq="h")
    wide = d.assign(valid_utc=pd.to_datetime(d.valid_utc, utc=True)).pivot_table(
        index="valid_utc", columns="model", values="precip_mm").reindex(hours)
    wide = wide.loc[:, wide.notna().all()]  # a model counts only if it covers every hour
    if wide.shape[1] < cfg["min_models"]:
        return None
    scale = float(cfg["plots"][plot])
    info = {"hours": [h0, h1], "models": sorted(wide.columns), "scale": scale,
            "file_sha256": hashlib.sha256(f.read_bytes()).hexdigest()[:16]}
    return (wide.mean(axis=1) * scale).clip(lower=0.0), info
