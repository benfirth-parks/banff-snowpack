"""The model's side of the checks: files the public pipeline already writes, read from one folder.

- ``weak_layers/<plot>_<season>.json``: weak layer tracker (ADR-194), daily layers with depths and named tracks.
- ``deep_slab/<plot>_<season>.json``: deep slab flags (ADR-246), one row of flags per day.
- ``signals/<name>.csv`` (optional): any other daily number with columns ``plot,date,value``, for example the
  instability graph's largest value below ski penetration.

None of these files contains InfoEx data; they can be built anywhere from public weather.
"""

from __future__ import annotations

import datetime as dt
import json
from dataclasses import dataclass, field
from pathlib import Path

import pandas as pd


@dataclass
class ModelData:
    trackers: dict[tuple[str, str], dict] = field(default_factory=dict)   # (plot, season) -> tracker file
    days: dict[tuple[str, dt.date], dict] = field(default_factory=dict)    # (plot, date) -> tracker day
    signals: pd.DataFrame = field(default_factory=lambda: pd.DataFrame(columns=["plot", "date", "signal", "value"]))
    traceability: list[dict] = field(default_factory=list)

    def plots_seasons(self) -> list[tuple[str, str]]:
        return sorted(self.trackers)


def _split(stem: str) -> tuple[str, str] | None:
    plot, _, season = stem.rpartition("_")
    return (plot, season) if plot and len(season) == 9 and season[4] == "-" else None


def deep_slab_total(day: dict, keys: list[str]) -> int | None:
    """Number of deep slab flags on for the day (the tool's own ``avalanches`` key left out)."""
    vals = [v for k, v in zip(keys, day.get("a") or [], strict=False) if k != "avalanches" and v is not None]
    return int(sum(vals)) if vals else None


def load(model_dir: Path, plots: list[str] | None = None) -> ModelData:
    md = ModelData()
    rows: list[dict] = []
    for f in sorted((model_dir / "weak_layers").glob("*.json")):
        key = _split(f.stem)
        if key is None or (plots and key[0] not in plots):
            continue
        tr = json.loads(f.read_text())
        md.trackers[key] = tr
        md.traceability.append({"file": f"weak_layers/{f.name}", "run_id": tr.get("run_id"),
                                "forcing_hash": tr.get("forcing_hash"), "engine": tr.get("engine"),
                                "profile_ids": [r.get("id") for r in tr.get("restarts") or []]})
        for day in tr.get("days", []):
            d = dt.date.fromisoformat(day["t"])
            md.days[(key[0], d)] = day
            buried = [x for x in day.get("layers", []) if x.get("weak") and x.get("status") != "at surface"]
            rows.append({"plot": key[0], "date": d, "signal": "weak_layers_buried", "value": float(len(buried))})
            deep = max((x["depth"] for x in buried), default=0.0)
            rows.append({"plot": key[0], "date": d, "signal": "deepest_weak_layer_cm", "value": float(deep)})
    for f in sorted((model_dir / "deep_slab").glob("*.json")):
        key = _split(f.stem)
        if key is None or (plots and key[0] not in plots):
            continue
        ds = json.loads(f.read_text())
        md.traceability.append({"file": f"deep_slab/{f.name}", "run_id": ds.get("run_id"),
                                "forcing_hash": ds.get("forcing_hash"), "genome_hash": ds.get("genome_hash"),
                                "profile_ids": ds.get("profile_ids")})
        keys = ds.get("keys") or []
        for day in ds.get("days", []):
            v = deep_slab_total(day, keys)
            if v is not None:
                rows.append({"plot": key[0], "date": dt.date.fromisoformat(day["t"]), "signal": "deep_slab_flags",
                             "value": float(v)})
    for f in sorted((model_dir / "signals").glob("*.csv")):
        s = pd.read_csv(f)
        if not {"plot", "date", "value"} <= set(s.columns):
            continue
        s = s[["plot", "date", "value"]].dropna()
        if plots:
            s = s[s["plot"].isin(plots)]
        s["date"] = pd.to_datetime(s["date"]).dt.date
        s["signal"] = f.stem
        rows.extend(s.to_dict("records"))
        md.traceability.append({"file": f"signals/{f.name}"})
    if rows:
        md.signals = pd.DataFrame(rows)
    return md


def layers_on(md: ModelData, plot: str, d: dt.date) -> list[dict] | None:
    day = md.days.get((plot, d))
    return None if day is None else day.get("layers", [])


def hs_on(md: ModelData, plot: str, d: dt.date) -> float | None:
    day = md.days.get((plot, d))
    return None if day is None else day.get("hs")
