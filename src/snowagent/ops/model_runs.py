"""The main model's 3-day forecast on each of nine weather models, to show how far they disagree (ADR-611).

``fetch_runs`` stores the models' hourly weather at every site plot once a day (Open-Meteo forecast API; raw, one file
a day, never rewritten). ``spread`` steps the main model from the newest forecast issue on each model's own weather
and returns the snow depth at 24, 48 and 72 h. Each run takes what that model gives for all 72 hours; what it does not
give (always the incoming longwave) stays the site forecast's. Display only: the site's forecast, its profiles and
every score are made without it. Decision support only, not an avalanche forecast.
"""

from __future__ import annotations

import hashlib
import json
import math
from dataclasses import replace
from pathlib import Path

import numpy as np
import pandas as pd
import requests

CONFIG = Path("config/model_runs.json")
ARCHIVE = Path("archive/forecasts/model_runs")
URL = "https://api.open-meteo.com/v1/forecast"
READY_HOUR = 6  # UTC; the models' 00 UTC runs are out by then. The config's from_hour_utc overrides it (ADR-845)
LEADS = (24, 48, 72)
# Open-Meteo's name -> the file's column. Precipitation and sun are over the hour before the stamp, the rest at it.
VARS = {"temperature_2m": "ta_c", "relative_humidity_2m": "rh_pct", "wind_speed_10m": "wind_ms",
        "shortwave_radiation": "sun_wm2", "precipitation": "precip_mm"}
FIELDS = {"ta_c": ("ta", 1.0), "rh_pct": ("rh", 0.01), "wind_ms": ("vw", 1.0), "sun_wm2": ("sw", 1.0),
          "precip_mm": ("psum", 1.0)}  # the file's column -> the column model's forcing and the factor to its unit


def load_config(path: Path = CONFIG) -> dict:
    return json.loads(Path(path).read_text())


def day_path(day: pd.Timestamp, archive: Path = ARCHIVE) -> Path:
    return Path(archive) / f"runs_{day:%Y%m%d}.csv.gz"


def _points() -> dict[str, tuple[float, float, float]]:
    from snowagent.web.build import SITES, _plot_cfg

    out = {}
    for plot in SITES:
        p = _plot_cfg(plot)["plots"][plot]
        out[plot] = (p["lat"], p["lon"], p["elevation_m"])
    return out


def parse(answer: list[dict] | dict, plots: list[str], models: list[str]) -> pd.DataFrame:
    """Open-Meteo's answer (one object per plot) -> one row per plot, model and hour with at least one value."""
    answer = [answer] if isinstance(answer, dict) else answer
    parts = []
    for plot, j in zip(plots, answer, strict=True):
        h = j["hourly"]
        for m in models:
            d = pd.DataFrame({col: pd.to_numeric(pd.Series(h.get(f"{var}_{m}", [None] * len(h["time"]))),
                                                 errors="coerce") for var, col in VARS.items()})
            d.insert(0, "model", m)
            d.insert(0, "point", plot)
            d.insert(0, "valid_utc", [t + ":00Z" for t in h["time"]])
            parts.append(d.dropna(subset=list(VARS.values()), how="all"))
    return pd.concat(parts, ignore_index=True)


def fetch_runs(now: pd.Timestamp | None = None, archive: Path = ARCHIVE, config: Path = CONFIG,
               get=requests.get) -> dict:
    """Today's weather of every model at the plots, once (from the config's hour, in the configured months)."""
    from snowagent.ops.update import warning

    now = now or pd.Timestamp.now(tz="UTC")
    cfg = load_config(config)
    day = now.floor("D")
    f = day_path(day, archive)
    if not cfg.get("enabled") or day.month not in cfg["months"] or now.hour < cfg.get("from_hour_utc", READY_HOUR) or f.exists():
        return {"added": None, "warnings": []}
    pts, models = _points(), list(cfg["models"])
    params = {"latitude": ",".join(str(v[0]) for v in pts.values()),
              "longitude": ",".join(str(v[1]) for v in pts.values()),
              "elevation": ",".join(str(v[2]) for v in pts.values()), "hourly": ",".join(VARS),
              "models": ",".join(models), "wind_speed_unit": "ms", "forecast_days": 4, "timezone": "GMT"}
    try:
        r = get(URL, params=params, timeout=60)
        r.raise_for_status()
        rows = parse(r.json(), list(pts), models)
        if rows.empty:
            raise ValueError("no values in the answer")
    except Exception as exc:  # noqa: BLE001 - only the spread is missing; tried again at the next fetch
        msg = f"{type(exc).__name__}: {str(exc)[:120]}"
        return {"added": None, "failed": msg,
                "warnings": [warning("info", "model_runs", f"The nine weather models were not fetched ({msg}): "
                                                           "the Today page shows no spread for this forecast.")]}
    rows.insert(0, "fetched_utc", now.isoformat(timespec="seconds"))
    Path(archive).mkdir(parents=True, exist_ok=True)
    rows.to_csv(f, index=False)
    prov = {"source": "Open-Meteo forecast API", "url": URL, "params": params,
            "fetched_utc": now.isoformat(timespec="seconds"), "sha256": hashlib.sha256(f.read_bytes()).hexdigest(),
            "models": sorted(rows.model.unique().tolist())}
    f.with_name(f.name.replace(".csv.gz", ".provenance.json")).write_text(json.dumps(prov, indent=1))
    return {"added": f"{day:%Y-%m-%d}", "models": len(prov["models"]), "warnings": []}


def model_weather(rows: pd.DataFrame, hours: pd.DatetimeIndex, models: dict) -> dict[str, pd.DataFrame]:
    """One plot's rows -> per model its weather for exactly ``hours``. A model needs temperature and precipitation at
    every hour (the ones it does not reach come from its ``rest`` model); another variable with a gap is left out."""
    d = rows.assign(valid_utc=pd.to_datetime(rows.valid_utc, utc=True))
    own = {m: x.set_index("valid_utc").reindex(hours)[list(FIELDS)] for m, x in d.groupby("model")}
    out = {}
    for m, about in models.items():
        x = own.get(m)
        if x is None:
            continue
        rest = own.get(about.get("rest"))
        if rest is not None:  # a short run hands over whole hours, not single variables
            end = x[["ta_c", "precip_mm"]].dropna().index.max()
            if pd.isna(end):
                continue
            x = pd.concat([x[x.index <= end], rest[rest.index > end]])
        x = x.loc[:, x.notna().all()]
        if {"ta_c", "precip_mm"} <= set(x):
            out[m] = x
    return out


def with_weather(wx, n: int, x: pd.DataFrame):
    """The run's forcing ``wx`` with the model's values in its forecast hours (``n`` onward)."""
    new = {}
    for col in x:
        name, k = FIELDS[col]
        v = x[col].to_numpy(dtype=float) * k
        if name in ("psum", "sw", "vw"):
            v = v.clip(min=0.0)
        if name == "rh":
            v = v.clip(0.05, 1.0)
        new[name] = np.concatenate([getattr(wx, name)[:n], v])
    return replace(wx, **new)


def depths(wx, pit, g: dict, new_ext, site_code: str, at_h: list[float]) -> list[float]:
    """Modelled snow depth (m) at each clock hour of ``at_h`` from ``pit`` (None: snow-free start), the same numbers
    as the season run's; with the compiled column (ADR-545) when it may be used, else in Python."""
    from snowagent.lab.agents import column as cm
    from snowagent.lab.agents import fastcol

    if fastcol.handles(new_ext() or cm._NO_EXT):
        out = []
        for h in at_h:
            ext = new_ext() or cm._NO_EXT
            done = fastcol.run(cm.begin_run(wx, pit, g, ext, site_code), g, ext, h)
            if done is None:
                break
            out.append(float(done[0].hs))
        else:
            return out
    found = {}
    for col, _notes, i in cm.run_hours(wx, pit, g, new_ext(), site_code, max(at_h)):
        if i >= 0:
            found[round(float(wx.t[i]), 3)] = float(col.hs)
    return [found.get(round(h, 3), math.nan) for h in at_h]


def spread(plot: str, issue: pd.Timestamp, fwx, ftimes: pd.DatetimeIndex, pit, g: dict, new_ext, site_code: str,
           archive: Path = ARCHIVE, cfg: dict | None = None) -> dict | None:
    """The main model from ``issue`` on each weather model: snow depth (cm) at the issue and 24, 48 and 72 h later,
    with each model's precipitation and warmest hour. ``fwx`` is the site's own forecast run's forcing (hours
    ``ftimes``). None when the day's file is missing or fewer than ``min_models`` models reach 72 h."""
    cfg = cfg or load_config()
    f = day_path(issue, archive)
    if not cfg.get("enabled") or not f.exists():
        return None
    d = pd.read_csv(f)
    n = int((ftimes <= issue).sum())
    wxs = model_weather(d[d["point"] == plot], ftimes[n:], cfg["models"])
    if len(wxs) < cfg["min_models"]:
        return None
    t0 = float(fwx.t[n - 1])
    runs = []
    for m, x in wxs.items():
        mwx = with_weather(fwx, n, x)
        hs = depths(mwx, pit, g, new_ext, site_code, [t0 + h for h in LEADS])
        if not all(math.isfinite(v) for v in hs):
            continue
        about = cfg["models"][m]
        runs.append({"model": m, "label": about["label"], "from": about["from"], "hs": [round(v * 100, 1) for v in hs],
                     "water_mm": round(float(mwx.psum[n:].sum()), 1), "ta_max_c": round(float(mwx.ta[n:].max()), 1)})
    if len(runs) < cfg["min_models"]:
        return None
    return {"issue": issue.strftime("%Y-%m-%dT%H"), "leads_h": list(LEADS),
            "hs0": round(depths(fwx, pit, g, new_ext, site_code, [t0])[0] * 100, 1), "runs": runs,
            "source": "Open-Meteo forecast API", "file_sha256": hashlib.sha256(f.read_bytes()).hexdigest()[:16],
            "decision": "ADR-611"}
