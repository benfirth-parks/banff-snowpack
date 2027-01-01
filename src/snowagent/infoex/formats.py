"""Read InfoEx CSV exports into plain tables with fixed column names (ADR-280).

InfoEx lets a subscriber download its own operation's tables as CSV files (one file per report table). The exact
column headings are not published, so each record type lists the headings it accepts (``ALIASES``) and the owner
can add his own in the vault's ``settings.yaml`` (``columns:``). Only the listed fields are ever loaded: observer
names, free-text comments and anything else in an export are skipped at read time (``usecols``), never held.

Dates stay as the local calendar date the observer recorded (``date_local``, Mountain time): every check works by
whole days and the model's daily profile is late morning local time (18 UTC), so no time-zone shift is needed.
"""

from __future__ import annotations

import csv
import re
from dataclasses import dataclass, field
from pathlib import Path

import pandas as pd

from snowagent.infoex import FAKE_MARKER
from snowagent.infoex.guard import VaultError


def norm(h: str) -> str:
    """Heading key: lower case, letters and digits only (``Elevation (m)`` -> ``elevationm``)."""
    return re.sub(r"[^a-z0-9]", "", str(h).lower())


COMMON = {
    "date": ["Date", "Obs Date", "Observation Date", "Date Observed"],
    "location": ["Location", "Location Name", "Loc", "Site"],
    "lat": ["Latitude", "Lat"],
    "lon": ["Longitude", "Lon", "Long"],
    "elev_m": ["Elevation", "Elevation (m)", "Elev", "Elev (m)"],
    "elev_band": ["Elevation Band", "Elev Band", "Band"],
    "aspect": ["Aspect"],
}

ALIASES: dict[str, dict[str, list[str]]] = {
    "avalanche": {
        "number": ["Number", "Num", "Count", "Number of Avalanches"],
        "size": ["Size", "Size Class", "Avalanche Size"],
        "trigger": ["Trigger", "Trigger Type", "Trigger Code"],
        "character": ["Character", "Avalanche Character", "Problem Type", "Avalanche Problem"],
        "slab_cm": ["Slab Thickness", "Slab Thickness (cm)", "Depth", "Avg Depth", "Avg Depth (cm)", "Slab Depth"],
        "layer_name": ["Weak Layer", "Weak Layer Name", "PWL", "Failure Layer", "Failure Layer Date"],
        "layer_grain": ["Weak Layer Grain", "Failure Layer Grain", "Weak Layer Grain Form", "Grain Form"],
    },
    "test": {
        "test_type": ["Test", "Test Type"],
        "result": ["Result", "Score", "Test Result"],
        "fracture": ["Fracture Character", "Fracture", "Shear Quality", "Fracture Type"],
        "depth_cm": ["Depth", "Test Depth", "Failure Depth", "Failure Depth (cm)", "Down", "Down (cm)"],
        "layer_name": ["Weak Layer", "Weak Layer Name", "PWL", "Failure Layer"],
        "layer_grain": ["Weak Layer Grain", "Failure Layer Grain", "Grain Form", "Grain"],
        "hs_cm": ["HS", "HS (cm)", "Height of Snow", "Snow Depth"],
    },
    "profile": {
        "profile_id": ["Profile ID", "Profile", "Profile Number", "Profile Id"],
        "hs_cm": ["HS", "HS (cm)", "Height of Snow", "Snow Depth"],
        "top_cm": ["Top", "Layer Top", "Top (cm)", "From", "Height Top"],
        "bottom_cm": ["Bottom", "Layer Bottom", "Bottom (cm)", "To", "Height Bottom"],
        "grain": ["Grain Form", "Grain Type", "Form", "Grain"],
        "grain_mm": ["Grain Size", "Grain Size (mm)", "Size (mm)", "E (mm)"],
        "hardness": ["Hardness", "Hand Hardness", "Hand Hardness Index"],
    },
    "pwl": {
        "layer_name": ["Layer Name", "PWL", "Persistent Weak Layer", "Weak Layer", "Name"],
        "burial_date": ["Burial Date", "Date Buried", "Buried"],
        "grain": ["Grain Form", "Grain Type", "Grain", "Layer Type"],
        "status": ["Status", "Activity", "Layer Status"],
        "depth_min_cm": ["Depth Min", "Min Depth", "Depth Min (cm)", "Depth From"],
        "depth_max_cm": ["Depth Max", "Max Depth", "Depth Max (cm)", "Depth To"],
    },
    "hazard": {
        "problem": ["Problem", "Avalanche Problem", "Problem Type", "Avalanche Character", "Character"],
        "likelihood": ["Likelihood", "Likelihood of Avalanches"],
        "size_min": ["Size Min", "Min Size", "Expected Size Min", "Size (min)"],
        "size_max": ["Size Max", "Max Size", "Expected Size Max", "Size (max)"],
        "rating": ["Hazard Rating", "Danger Rating", "Rating", "Hazard", "Danger"],
    },
    "weather": {
        "hs_cm": ["HS", "HS (cm)", "Height of Snow", "Snow Depth"],
        "hn24_cm": ["HN24", "HN24 (cm)", "New Snow 24h", "24 Hour Snow"],
        "tmax_c": ["Max Temp", "Tmax", "Max Temp (C)", "Maximum Temperature"],
        "tmin_c": ["Min Temp", "Tmin", "Min Temp (C)", "Minimum Temperature"],
    },
}

# Fields a file must have to be read as that record type (checked in this order: the first full match wins).
REQUIRED = {
    "pwl": ["layer_name", "status"],
    "hazard": ["date", "problem", "likelihood"],
    "test": ["date", "test_type", "result"],
    "profile": ["date", "top_cm", "bottom_cm", "grain"],
    "avalanche": ["date", "size", "trigger"],
    "weather": ["date", "hs_cm"],
}
NUMERIC = {"lat", "lon", "elev_m", "number", "slab_cm", "depth_cm", "hs_cm", "top_cm", "bottom_cm", "grain_mm",
           "depth_min_cm", "depth_max_cm", "size_min", "size_max", "hn24_cm", "tmax_c", "tmin_c"}
DATES = {"date", "burial_date"}
NUMBERS = NUMERIC | {"size", "number", "likelihood_rank", "slab_cm", "hs_cm", "hn24_cm", "depth_cm", "elev_m",
                     "depth_min_cm", "depth_max_cm", "tmax_c", "tmin_c"}


@dataclass(eq=False)  # tables hold frames, which have no single yes or no when compared
class Table:
    kind: str
    file: str
    frame: pd.DataFrame
    unknown_headings: list[str]
    bad_cells: dict[str, int]  # field -> count of cells that would not parse (values never kept)
    shapes: dict[str, dict[str, int]] = field(default_factory=dict)  # column -> how its cells are written, as counts
    used: list[str] = field(default_factory=list)  # headings found by their name rather than from a fixed list (names only)


def _field_map(kind: str, extra: dict[str, dict[str, list[str]]] | None) -> dict[str, list[str]]:
    fm = {k: list(v) for k, v in COMMON.items()}
    for k, v in ALIASES[kind].items():
        fm[k] = list(v)
    for k, v in ((extra or {}).get(kind) or {}).items():
        fm.setdefault(k, [])
        fm[k] = list(v) + fm[k]
    return fm


def match_headings(headings: list[str], kind: str, extra=None) -> dict[str, str]:
    """field -> heading, for the fields this file has (first alias found wins)."""
    keys = {norm(h): h for h in headings}
    out = {}
    for name, names in _field_map(kind, extra).items():
        for n in names:
            if norm(n) in keys and keys[norm(n)] not in out.values():
                out[name] = keys[norm(n)]
                break
    return out


def detect_kind(headings: list[str], name: str = "", extra=None) -> str | None:
    """The record type of a file from its headings; a file name word (``avalanche``, ``test``, ``profile``, ``pwl``,
    ``hazard``, ``weather``) decides between types the headings both fit."""
    fits = [k for k, req in REQUIRED.items() if set(req) <= set(match_headings(headings, k, extra))]
    if not fits:
        return None
    low = name.lower()
    for k in fits:
        words = {"pwl": ("pwl", "persistent", "weak_layer", "weaklayer"), "test": ("test", "stability")}.get(k, (k,))
        if any(w in low for w in words):
            return k
    return fits[0]


def _headings(path: Path) -> tuple[list[str], int]:
    """First non-comment row (the headings) and how many comment lines come before it."""
    with open(path, encoding="utf-8-sig", errors="replace", newline="") as fh:
        skip = 0
        for line in fh:
            if line.startswith("#") or not line.strip():
                skip += 1
                continue
            return next(csv.reader([line])), skip
    return [], skip


def parse_size(v) -> float | None:
    """Avalanche size class (``2``, ``2.5``, ``D2.5``, ``Size 3``) as a number, else None."""
    m = re.search(r"(\d(?:\.5)?)", str(v)) if v is not None else None
    return float(m.group(1)) if m else None


def read_table(path: Path, extra=None, kind: str | None = None) -> Table:
    heads, skip = _headings(path)
    kind = kind or detect_kind(heads, path.name, extra)
    if kind is None:
        raise VaultError(f"{path.name}: could not tell which InfoEx table this is from its headings. Add the "
                         "headings to `columns:` in settings.yaml (see `snowagent-infoex check`).")
    fmap = match_headings(heads, kind, extra)
    try:
        raw = pd.read_csv(path, skiprows=skip, usecols=list(fmap.values()), dtype=str, keep_default_na=False,
                          encoding="utf-8-sig", on_bad_lines="error")
    except Exception as e:  # pandas messages can quote cells: report the type only
        raise VaultError(f"{path.name}: the file could not be read as CSV ({type(e).__name__}).") from None
    df = pd.DataFrame({f: raw[h].str.strip() for f, h in fmap.items()})
    bad: dict[str, int] = {}
    for f in df.columns:
        blank = df[f] == ""
        if f in NUMERIC:
            col = df[f].str.replace(r"[^0-9.\-]", "", regex=True)
            if f == "size_min" or f == "size_max":
                num = df[f].map(parse_size)
            else:
                num = pd.to_numeric(col.where(col != "", None), errors="coerce")
            bad[f] = int((num.isna() & ~blank).sum())
            df[f] = num
        elif f in DATES:
            d = pd.to_datetime(df[f].where(~blank, None), errors="coerce", format="mixed")
            bad[f] = int((d.isna() & ~blank).sum())
            df[f] = d.dt.date
        else:
            df[f] = df[f].where(~blank, None)
    if kind == "avalanche":
        df["size"] = df["size"].map(parse_size)
        if "number" not in df:
            df["number"] = 1.0
        df["number"] = df["number"].fillna(1.0)
    bad = {k: v for k, v in bad.items() if v}
    df = df.rename(columns={"date": "date_local"})
    used = set(fmap.values())
    return Table(kind, path.name, df.reset_index(drop=True), [h for h in heads if h not in used], bad)


def read_folder(folder: Path, fake: bool, extra=None) -> list[Table]:
    from snowagent.infoex.download import is_download, read_download
    from snowagent.infoex.guard import check_fake_file

    out, unread = [], []
    for p in sorted(folder.glob("**/*.csv")):
        if fake:
            check_fake_file(p)
        try:
            out += read_download(p, extra) if is_download(p) else [read_table(p, extra)]
        except VaultError as e:  # one message for all files, not only the first
            unread.append(str(e))
    if unread:
        raise VaultError("\n".join(unread))
    return out


def combine(tables: list[Table]) -> dict[str, pd.DataFrame]:
    """All records per type. InfoEx's download gives each record an ID (``rec``): one that is in several files counts once."""
    out: dict[str, list[pd.DataFrame]] = {}
    for t in tables:
        if not t.frame.empty:
            out.setdefault(t.kind, []).append(t.frame)
    joined = {}
    for k, v in out.items():
        columns = list(dict.fromkeys(c for f in v for c in f.columns))
        df = pd.concat([f.dropna(axis=1, how="all") for f in v], ignore_index=True).reindex(columns=columns)
        for c in columns:  # a column missing from one winter's file is blank, not the word "nan"
            df[c] = pd.to_numeric(df[c]) if c in NUMBERS else df[c].astype(object).where(df[c].notna(), None)
        if "rec" in df:
            df = df[df["rec"].isna() | ~df["rec"].duplicated(keep="last")].drop(columns="rec").reset_index(drop=True)
        joined[k] = df
    return joined


def write_fake_csv(path: Path, rows: list[dict], headings: list[str]) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    with open(path, "w", newline="", encoding="utf-8") as fh:
        fh.write(FAKE_MARKER + "\n")
        w = csv.DictWriter(fh, fieldnames=headings)
        w.writeheader()
        for r in rows:
            w.writerow(r)
