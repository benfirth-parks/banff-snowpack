"""Chance of a big snow day at the study plots from the GEFS ensemble (ADR-345).

A big snow day is the plot's depth sensor rising 15 cm or more in a day. Per plot and forecast day the chance is a
two-number logistic fit on the share of the 31 members whose precipitation reaches W mm that day; W and the fit
come from November-April 2021-26 (``config/storm_chance.json``, written by ``scripts/storm_chance/fit.py``) and were
checked with each winter held out. It says nothing about the simulated snowpack and changes no profile.
"""

from __future__ import annotations

import hashlib
import json
import math
from pathlib import Path

import pandas as pd
import yaml

from snowagent.ingest import gefs

CONFIG = Path("config/storm_chance.json")
PLOT_CONFIG = Path("config/plot_forcing.yaml")
ARCHIVE = Path("archive/forecasts/gefs")
FILE = "storm_chance.json"
LOOKBACK_DAYS = 3
READY_HOUR = 6  # UTC; the 00 UTC run's 72 h files are out by then
MAX_RUN_AGE = pd.Timedelta(hours=36)


def load_config(path: Path = CONFIG) -> dict:
    return json.loads(Path(path).read_text())


def plot_points(plots, path: Path = PLOT_CONFIG) -> dict[str, tuple[float, float]]:
    cfg = yaml.safe_load(Path(path).read_text())["plots"]
    return {p: (cfg[p]["lat"], cfg[p]["lon"]) for p in plots}


def chance(share_over: int, members: int, fit: dict) -> float:
    """Calibrated chance from the number of members at or over the plot's precipitation mark."""
    s = (share_over + 0.5) / (members + 1)
    return 1 / (1 + math.exp(-(fit["a"] + fit["b"] * math.log(s / (1 - s)))))


def _run_path(run: pd.Timestamp, archive: Path) -> Path:
    return Path(archive) / f"gefs_{run:%Y%m%d%H}.csv.gz"


def _latest_run(now: pd.Timestamp) -> pd.Timestamp:
    return now.floor("D") if now.hour >= READY_HOUR else now.floor("D") - pd.Timedelta(days=1)


def fetch_gefs(now: pd.Timestamp | None = None, archive: Path = ARCHIVE, config: Path = CONFIG) -> dict:
    """The last days' 00 UTC GEFS runs not archived yet. A run is kept only when whole; else retried next time."""
    from snowagent.ops.update import warning

    now = now or pd.Timestamp.now(tz="UTC")
    cfg = load_config(config)
    last = _latest_run(now)
    if last.month not in cfg["months"]:
        return {"runs_added": [], "failed": [], "warnings": []}
    pts, done, failed = plot_points(cfg["plots"]), [], []
    for run in pd.date_range(last - pd.Timedelta(days=LOOKBACK_DAYS), last, freq="D"):
        if run.month not in cfg["months"] or gefs.run_complete(_run_path(run, archive), pts):
            continue
        try:
            rows, prov = gefs.extract_run(run.to_pydatetime(), pts)
            gefs.write_run(rows, prov, Path(archive), run.to_pydatetime())
            done.append(f"{run:%Y-%m-%d}")
        except Exception as exc:  # noqa: BLE001 - a missing or broken run is retried next time
            failed.append(f"{run:%Y-%m-%d}: {type(exc).__name__}: {str(exc)[:120]}")
    return {"runs_added": done, "failed": failed,
            "warnings": [warning("info", "gefs", f"GEFS run {f}; retried at the next fetch") for f in failed]}


def plot_days(run_rows: pd.DataFrame, plot: str, cfg: dict, run: pd.Timestamp) -> list[dict]:
    """Chance of a big snow day for each 24 h of one run at ``plot``."""
    d = run_rows[run_rows["point"] == plot]
    out = []
    for k, fit in enumerate(cfg["plots"][plot], start=1):
        w = d[(d.lead_h > 24 * (k - 1)) & (d.lead_h <= 24 * k)].groupby("member")["apcp_kgm2"].sum()
        over = int((w >= fit["mm"]).sum())
        out.append({"start_utc": (run + pd.Timedelta(days=k - 1)).isoformat(),
                    "end_utc": (run + pd.Timedelta(days=k)).isoformat(),
                    "chance": round(chance(over, len(w), fit), 3), "usual": fit["usual"],
                    "runs_over": over, "runs": len(w), "mark_mm": fit["mm"],
                    "water_mm": [round(float(w.quantile(q)), 1) for q in (0.1, 0.5, 0.9)]})
    return out


def build_storm_chance(out_dir: Path, now: pd.Timestamp | None = None, archive: Path = ARCHIVE,
                       config: Path = CONFIG) -> dict:
    """``web/data/storm_chance.json`` from the newest whole run. With no run recent enough (or outside the checked
    months) the file lists no plots, so the site never shows an old chance as today's."""
    from snowagent.ops.update import warning

    now = now or pd.Timestamp.now(tz="UTC")
    raw = Path(config).read_bytes()
    cfg = json.loads(raw)
    in_season = _latest_run(now).month in cfg["months"]
    run = next((r for r in pd.date_range(end=_latest_run(now), periods=LOOKBACK_DAYS + 1, freq="D")[::-1]
                if in_season and now - r <= MAX_RUN_AGE and gefs.run_complete(_run_path(r, archive), cfg["plots"])),
               None)
    rec = {"label": "Experimental decision support. Not an avalanche forecast.",
           "event": {"depth_rise_cm": cfg["event_cm"], "hours": 24},
           "generated_utc": now.isoformat(timespec="seconds"), "source": "NOAA GEFS 0.5 deg, 31 members",
           "config_hash": hashlib.sha256(raw).hexdigest(), "run_id": None, "forcing_hash": None, "plots": {}}
    if run is not None:
        f = _run_path(run, archive)
        rows = pd.read_csv(f)
        rec |= {"run_id": f"gefs_{run:%Y%m%dT%H}Z", "forcing_hash": hashlib.sha256(f.read_bytes()).hexdigest(),
                "plots": {p: plot_days(rows, p, cfg, run) for p in cfg["plots"]}}
    Path(out_dir).mkdir(parents=True, exist_ok=True)
    (Path(out_dir) / FILE).write_text(json.dumps(rec, indent=1))
    warnings = [warning("warning", "gefs", "No whole GEFS run from the last 36 h: the chance of a big snow day is "
                                           "not shown.")] if in_season and run is None else []
    return {"run_id": rec["run_id"], "plots": {p: [d["chance"] for d in v] for p, v in rec["plots"].items()},
            "warnings": warnings}
