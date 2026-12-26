"""The regional map's numbers kept as issued, one record per daily run (ADR-470).

The live map files (``web/research-data/region/live``) are git-ignored and rewritten every day, and each run redoes the
season with that day's station-matched snowfall (ADR-242), so an old day cannot be rebuilt fairly later. Each full run
therefore leaves a write-once record in ``archive/region_live/<season>/issued/<nowcast hour>.json.gz``:

- the whole run header (``index.json``: run id, config and forcing hashes, model, settings with the day's matched
  snowfall factors, station check, spots that failed);
- per spot: its place and weather sources, the nowcast (depth that day, layers, most unstable layer, persistent-slab
  signal, day surfaces) and every forecast step (depth, layers, most unstable layer, persistent-slab signal).

The past weekly profiles and the season's depth curve are left out: they are reruns, and each day has its own record.
Check only: nothing trains or tunes on these records.
"""

from __future__ import annotations

import gzip
import itertools
import json
import os
from pathlib import Path

import pandas as pd

FORMAT = "region-issued-1"
FOLDER = "issued"
_DROP = ("profiles", "forecast", "hs_cm_daily", "hs_obs_cm_daily", "surfaces", "pmax", "ps_signal", "deep_slab", "instability")


def pack_layers(layers: list) -> dict:
    """``[[cm, grain, P], ...]`` (bottom to top) by column, grain names run-length coded; nothing is rounded."""
    return {"cm": [x[0] for x in layers],
            "g": [[g, sum(1 for _ in run)] for g, run in itertools.groupby(x[1] for x in layers)],
            "p": [x[2] for x in layers]}


def unpack_layers(d: dict) -> list:
    grains = [g for g, n in d["g"] for _ in range(n)]
    return [[cm, g, p] for cm, g, p in zip(d["cm"], grains, d["p"], strict=True)]


def record(index: dict, spots: list[dict], kept: dict) -> dict:
    """The issued record of one run; ``kept`` says when and from where it was kept."""
    out = {}
    for s in spots:
        k = s["nowcast_end"]
        day = k[:10]
        now = {"t": k, "hs_cm_day": (s.get("hs_cm_daily") or {}).get(day),
               "layers": pack_layers((s.get("profiles") or {}).get(k) or []),
               "pmax": (s.get("pmax") or {}).get(k), "ps": (s.get("ps_signal") or {}).get(k)}
        if (s.get("surfaces") or {}).get(k) is not None:
            now["surfaces"] = s["surfaces"][k]
        rec = {a: v for a, v in s.items() if a not in _DROP and a != "id"} | {
            "nowcast": now,
            "forecast": {h: f | {"layers": pack_layers(f["layers"])} for h, f in (s.get("forecast") or {}).items()}}
        if "hs_obs_cm_daily" in s:  # a station check spot: what its (scaled) sensor read that day
            rec["hs_obs_cm_day"] = s["hs_obs_cm_daily"].get(day)
        out[s["id"]] = rec
    return {"format": FORMAT, "kept": kept, "run": index, "spots": out}


def keep(index: dict, spots: list[dict], archive: Path, kept: dict | None = None) -> Path | None:
    """Write the run's record once. An existing file for the same nowcast hour is never rewritten; returns the file
    written, or None (already kept, or no nowcast)."""
    end, season = index.get("nowcast_end"), index.get("season")
    if not end or not season:
        return None
    dest = Path(archive) / season / FOLDER / f"{end}.json.gz"
    if dest.exists():
        return None
    rec = record(index, spots, kept or {"by": "daily build",
                                        "utc": pd.Timestamp.now(tz="UTC").isoformat(timespec="seconds")})
    dest.parent.mkdir(parents=True, exist_ok=True)
    tmp = dest.with_name(f".{dest.name}.tmp")
    tmp.write_bytes(gzip.compress(json.dumps(rec, separators=(",", ":")).encode(), mtime=0))
    os.replace(tmp, dest)
    return dest


def load(archive: Path, season: str, first_of_day: bool = True) -> list[dict]:
    """The season's records in time order with their layers unpacked. ``first_of_day``: only the first run of each
    UTC day, the one that counts when the map is scored (ADR-470)."""
    out, days = [], set()
    for f in sorted((Path(archive) / season / FOLDER).glob("*.json.gz")):
        rec = json.loads(gzip.decompress(f.read_bytes()))
        day = rec["run"]["nowcast_end"][:10]
        if first_of_day and day in days:
            continue
        days.add(day)
        for s in rec["spots"].values():
            for p in (s["nowcast"], *s["forecast"].values()):
                p["layers"] = unpack_layers(p["layers"])
        out.append(rec)
    return out
