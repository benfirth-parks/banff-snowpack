"""SK38-CCL through the season and through the snowpack (ADR-1025): the reading of ADR-1001, kept for every day and
every layer at the study plots and at the regional map's named spots, for the page's season picture and day profile.

Nothing is calculated here that the map does not already show: ``lab.services.sk38_ccl.column_sk38_ccl`` on the
model's own column, unchanged. This module only keeps it day by day and writes the page's files:

- ``research-data/sk38/<plot>_<season>.json`` from the main model's run of a study plot (``ops.main_model``), and
  ``research-data/sk38/index.json``. The live season's file and the index are written by the daily update and are
  not in git; past winters are a snapshot kept in git (ADR-1025 addendum: ``git add -f`` after
  ``snowagent update main-model --season <year>``), so a fresh container still has them;
- ``research-data/region/live/sk38/<spot id>.json`` and its ``index.json`` from the daily run of the map's named
  spots (``ops.region_live``).

A day is ``[date, snow depth cm, layers, forecast 0/1]`` and a layer ``[thickness cm, grain, SK38-CCL or null]``,
bottom to top. Neighbouring model elements of the same grain and the same reading (to two decimals) are written as
one layer; nothing else is merged, so the lowest value of a day is the column's own.

Research only. The reading is not shown to add to the weather record on past winters (ADR-1022 audit) and its
published cut-offs do not fit this model, so the page shows the number and makes no stable/unstable call.
"""

from __future__ import annotations

import json
import re
from pathlib import Path

import numpy as np

VERSION = "sk38-series-1"
LABEL = ("Research only, not yet shown to work here. SK38-CCL is a published skier-triggering number worked out on "
         "the model's own layers for a 38 degree slope. On past winters it sorted days no better than the weather "
         "record alone. Not an avalanche forecast, danger rating or likelihood.")
DAY_HOUR = 18  # the day's profile: 18 UTC, late morning local, as the weak layer tracker
_SAFE = re.compile(r"[^A-Za-z0-9_.-]")


def column_layers(col) -> list[list]:
    """The column's layers bottom first, ``[cm, grain, SK38-CCL or None]``: its elements, with neighbours of the same
    grain and reading written as one."""
    from snowagent.lab.services.sk38_ccl import column_sk38_ccl

    n = len(col)
    if n == 0:
        return []
    v = column_sk38_ccl(col)[::-1]  # bottom first, as the column
    out: list[list] = []
    for k in range(n):
        cm = float(col.dz[k]) * 100.0
        if cm <= 0:
            continue
        x = None if not np.isfinite(v[k]) else round(float(v[k]), 2)
        g = str(col.cls[k])
        if out and out[-1][1] == g and out[-1][2] == x:
            out[-1][0] += cm
        else:
            out.append([cm, g, x])
    for layer in out:
        layer[0] = round(layer[0], 1)
    return out


def lowest(layers: list) -> list | None:
    """``[lowest SK38-CCL, depth cm of that layer's top below the surface, its grain]``, or None without a value."""
    total = sum(float(x[0]) for x in layers)
    best, top = None, 0.0
    for cm, g, v in layers:  # bottom first
        top += float(cm)
        if v is not None and (best is None or v <= best[0]):  # of equal readings, the shallower
            best = [v, round(total - top, 1), g]
    return best


def day(date: str, hs_cm: float, layers: list, forecast: bool = False) -> list:
    return [date, round(float(hs_cm), 1), layers, int(bool(forecast))]


def _trace(run: dict) -> dict:
    return {k: run.get(k) for k in ("run_id", "genome_hash", "forcing_hash", "engine") if run.get(k) is not None}


def write_plot(out: Path, plot: str, season: str, run: dict, days: list[list]) -> str:
    """One study plot and season's file, with the run's traceability (run id, model, weather hash, pits used)."""
    out.mkdir(parents=True, exist_ok=True)
    name = f"{plot}_{season}.json"
    (out / name).write_text(json.dumps(
        {"version": VERSION, "kind": "plot", "site": plot, "season": season, **_trace(run),
         "model": run.get("name"), "profile_ids": (run.get("restarts") or {}).get("profile_ids", []),
         "restarts": [p["t"][:10] for p in (run.get("restarts") or {}).get("pits", [])],
         "mode": run.get("mode"), "days": days}, separators=(",", ":")))
    return name


def write_index(out: Path, site_names: dict[str, str]) -> dict:
    """``index.json`` for the page from the plot files present in ``out``."""
    files: dict[str, dict[str, str]] = {}
    for f in sorted(out.glob("*_*-*.json")):
        plot, season = f.stem.rsplit("_", 1)
        files.setdefault(plot, {})[season] = f.name
    index = {"version": VERSION, "label": LABEL, "sites": {p: site_names.get(p, p) for p in files}, "files": files}
    out.mkdir(parents=True, exist_ok=True)
    (out / "index.json").write_text(json.dumps(index, indent=1))
    return index


def write_map(out: Path, recs: list[dict], days: dict[str, list[list]], run: dict) -> dict:
    """One file per named map spot (``days``: spot id -> its days) and the spots' ``index.json``, in ``out``
    (``region/live/sk38``). Files of spots no longer run are removed."""
    out.mkdir(parents=True, exist_ok=True)
    spots, keep = [], {"index.json"}
    for r in recs:
        d = days.get(r["id"])
        if not d:
            continue
        name = _SAFE.sub("_", str(r["id"])) + ".json"
        keep.add(name)
        (out / name).write_text(json.dumps(
            {"version": VERSION, "kind": "map", "site": r["id"], "name": r.get("name"), "season": run.get("season"),
             "run_id": run.get("run_id"), "forcing_hash": r.get("forcing_hash"), "engine": run.get("engine"),
             "model": (run.get("model") or {}).get("name"), "genome_hash": (run.get("model") or {}).get("genome_hash"),
             "profile_ids": [], "days": d}, separators=(",", ":")))
        spots.append({"id": r["id"], "name": r.get("name"), "kind": r.get("kind"), "role": r.get("role"),
                      "elev": None if r.get("elev_m") is None else int(round(float(r["elev_m"]))),
                      "aspect": r.get("aspect"), "steep": r.get("steep"), "file": name})
    for f in out.glob("*.json"):
        if f.name not in keep:
            f.unlink()
    index = {"version": VERSION, "label": LABEL, "season": run.get("season"), "run_id": run.get("run_id"),
             "built_utc": run.get("built_utc"), "spots": spots}
    (out / "index.json").write_text(json.dumps(index, separators=(",", ":")))
    return index
