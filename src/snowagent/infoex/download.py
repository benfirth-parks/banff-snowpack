"""Read InfoEx's own data download (``operationData.csv``): several tables stacked in one file (ADR-785).

Each table starts with a line such as ``****avalanche****``, then its column names, then its records. The columns differ
from winter to winter, so every field lists the columns it can come from and the first one filled in is used. The names
here come from the owner reading him the headings of his files; no record was seen. How cells are written is not known,
so the readers below accept the common styles and ``snowagent-infoex check`` counts what they could not read.

Only the columns listed here are kept. Comments, observers, and the wording of a stability test are never stored.
"""

from __future__ import annotations

import csv
import datetime as dt
import json
import re
from collections import Counter
from pathlib import Path

import pandas as pd

from snowagent.infoex.guard import VaultError
from snowagent.infoex.terms import MONTHS, grain_family, problem_rank, split_tests

MARK = re.compile(r"^\*{4}\s*(\w+)\s*\*{4}$")
SKIPPED = {"fieldSummary", "avalancheSummary", "snowpackDescription", "locationStatus"}  # nothing the checks use
BANDS = {"Alpine": "Alp", "Treeline": "TL", "BelowTreeline": "BTL"}
MAX_PROBLEMS = 9
PLACE = {"rec": ["uuid"], "date_local": ["obDate"], "location": ["locations"]}

# table -> field -> columns, best first
COLUMNS: dict[str, dict[str, list[str]]] = {
    "avalanche": {**PLACE, "date_occurred": ["occurrenceFrom"], "exact": ["exactLocations"],
                  "elev_m": ["elevation", "elevationAvg", "elevationMax", "elevationMin"], "number": ["num"],
                  "size": ["size", "sizeMax", "sizeMin"], "trigger": ["trigger"], "character": ["character"],
                  "slab_cm": ["depth", "depthAvg", "depthMax", "depthMin"], "layer_name": ["pwls"],
                  "layer_grain": ["grainForm", "failurePlane"]},
    "snowpack": {**PLACE, "exact": ["exactLocations"], "elev_m": ["elevation"], "hs_cm": ["hs"],
                 "tests": ["snowStabilityTests"]},
    "weather": {**PLACE, "elev_m": ["elevation"], "hs_cm": ["hs", "hsManual"], "hn24_cm": ["hn24", "hn24Manual"],
                "tmax_c": ["tempMax"], "tmin_c": ["tempMin"]},
    "pwlAssessment": {**PLACE, "layer_id": ["pwlUUID"], "layer_name": ["pwl"], "grain": ["crystalType"],
                      "grain2": ["crystalType2"], "status": ["status"], "depth_min_cm": ["depthMin"],
                      "depth_max_cm": ["depthMax"]},
    "avProblems": {**PLACE, "problem": ["character"], "sensitivity": ["sensitivity"], "distribution": ["distribution"],
                   **{b: [f"aspectElevation_{b}"] for b in BANDS}},
    "hazardRating": {**PLACE, **{f"{f}_{i}": [f"avProblem{i}_{c}"] for i in range(1, MAX_PROBLEMS + 1) for f, c in
                                 [("rec", "uuid"), ("problem", "character"), ("sensitivity", "sensitivity"),
                                  ("distribution", "distribution"), *((b, f"aspectElevation_{b}") for b in BANDS)]}},
}
MEASURES = {"elev_m", "slab_cm", "hs_cm", "hn24_cm", "depth_min_cm", "depth_max_cm", "number"}
TEMPERATURES = {"tmax_c", "tmin_c"}
DATES = {"date_local", "date_occurred"}
KIND = {"avalanche": "avalanche", "snowpack": "test", "weather": "weather", "pwlAssessment": "pwl",
        "avProblems": "hazard", "hazardRating": "hazard"}


def is_download(path: Path) -> bool:
    """Whether the first line with anything on it (after a ``#`` line) opens a stacked table."""
    with open(path, encoding="utf-8-sig", errors="replace") as fh:
        for line in fh:
            s = line.strip().strip('",').strip()
            if s and not s.startswith("#"):
                return bool(MARK.match(s))
    return False


def filled(v) -> bool:
    return v is not None and re.sub(r"[\s\[\]{}\"',;-]", "", str(v)).lower() not in ("", "null", "none", "na", "nan")


def parse_date(text) -> dt.date | None:
    """A date written year first or with the month as a word. 03/04/2020 could be two days, so it is not read."""
    s = str(text or "").strip()
    m = re.match(r"((?:19|20)\d\d)[-/.]?(\d{1,2})[-/.]?(\d{1,2})(?!\d)", s)
    if m:
        y, mon, day = (int(x) for x in m.groups())
    else:
        w = re.search(r"([A-Za-z]{3})[a-z]*\.?\s+(\d{1,2}),?\s+((?:19|20)\d\d)", s)
        v = re.search(r"(\d{1,2})[\s-]+([A-Za-z]{3})[a-z]*\.?,?[\s-]+((?:19|20)\d\d)", s)
        if w and w.group(1).lower() in MONTHS:
            y, mon, day = int(w.group(3)), MONTHS[w.group(1).lower()], int(w.group(2))
        elif v and v.group(2).lower() in MONTHS:
            y, mon, day = int(v.group(3)), MONTHS[v.group(2).lower()], int(v.group(1))
        else:
            return None
    try:
        return dt.date(y, mon, day)
    except ValueError:
        return None


def measure(text) -> float | None:
    """A length or count; a range such as ``30-60`` gives its middle."""
    nums = [float(x) for x in re.findall(r"\d+(?:\.\d+)?", re.sub(r"(?<=\d),(?=\d{3}\b)", "", str(text)))]
    return sum(nums) / len(nums) if len(nums) in (1, 2) else None


def temperature(text) -> float | None:
    m = re.search(r"-?\d+(?:\.\d+)?", str(text).replace("\u2212", "-"))
    return float(m.group(0)) if m else None


def _read(path: Path) -> tuple[dict[str, list[dict]], dict[str, int]]:
    """(table -> records holding only the listed fields as text, table -> records whose cells do not line up)."""
    tables: dict[str, list[dict]] = {}
    odd: dict[str, int] = {}
    name = None
    want: dict[str, list[int]] | None = None
    width = 0
    csv.field_size_limit(2**31 - 1)
    with open(path, encoding="utf-8-sig", errors="replace", newline="") as fh:
        for row in csv.reader(fh):
            cells = [c for c in row if c.strip()]
            if not cells:
                continue
            m = MARK.match(cells[0].strip()) if len(cells) == 1 else None
            if m:
                name, want = m.group(1), None
                if name not in COLUMNS and name not in SKIPPED:
                    odd.setdefault(f"unknown table {name}", 0)
                continue
            if any("****" in c and re.search(r"^\*{4}\w+\*{4}\s*$", c, re.M) for c in cells):
                raise VaultError(f"{path.name}: a quote mark in a comment is not closed, so two tables run together.")
            if name not in COLUMNS:
                continue
            if want is None:
                heads = [h.strip() for h in row]
                if "uuid" not in heads:
                    raise VaultError(f"{path.name}: the {name} table does not start with its column names.")
                width = len(heads)
                want = {f: [heads.index(c) for c in cols if c in heads] for f, cols in COLUMNS[name].items()}
                tables.setdefault(name, [])
                continue
            if len(row) > width and any(c.strip() for c in row[width:]):
                odd[name] = odd.get(name, 0) + 1
                continue
            tables[name].append({f: next((row[i].strip() for i in idx if i < len(row) and filled(row[i])), None)
                                 for f, idx in want.items()})
    return tables, odd


def _place(r: dict) -> str | None:
    """The broad and the exact location together, so either can be mapped to a plot."""
    names = [x for x in (r.get("location"), r.get("exact")) if x]
    return "; ".join(dict.fromkeys(names)) or None


def _bands(r: dict, suffix: str = "") -> list[str]:
    return [short for b, short in BANDS.items() if r.get(b + suffix)]


def _hazard(name: str, recs: list[dict]) -> list[dict]:
    """One row per problem and elevation band; an assessment also gives a row without a problem for every other band,
    because a day assessed without a persistent problem counts too."""
    out = []
    for r in recs:
        base = {"date_local": r["date_local"], "location": r["location"]}
        nums = [""] if name == "avProblems" else [f"_{i}" for i in range(1, MAX_PROBLEMS + 1)]
        used = set()
        for s in nums:
            if not r.get("problem" + s):
                continue
            pid = r.get("rec" + s) or f"{r['rec']}{s}"
            for band in _bands(r, s) or [None]:
                used.add(band)
                out.append({**base, "rec": f"{pid}|{band}", "problem": r["problem" + s], "elev_band": band,
                            "likelihood_rank": problem_rank(r.get("sensitivity" + s), r.get("distribution" + s))})
        if name == "hazardRating":
            out += [{**base, "rec": f"{r['rec']}|none|{b}", "problem": None, "elev_band": b, "likelihood_rank": None}
                    for b in BANDS.values() if b not in used]
    return out


def _tests(recs: list[dict]) -> tuple[list[dict], int]:
    """One row per stability test; also how many filled-in cells gave none."""
    out, unread = [], 0
    for r in recs:
        if not r.get("tests"):
            continue
        found = split_tests(r["tests"])
        unread += not found
        base = {k: v for k, v in r.items() if k not in ("tests", "rec")}
        out += [{**base, **t, "rec": f"{r['rec']}|{i}"} for i, t in enumerate(found)]
    return out, unread


def read_download(path: Path) -> list:
    from snowagent.infoex.formats import Table, parse_size

    tables, odd = _read(path)
    out = []
    for name, recs in tables.items():
        bad: dict[str, int] = {}
        for r in recs:
            r["location"] = _place(r)
            r.pop("exact", None)
            for f in list(r):
                if r[f] is None:
                    continue
                if f in DATES or f in MEASURES or f in TEMPERATURES or (f == "size" and name == "avalanche"):
                    read = parse_date if f in DATES else temperature if f in TEMPERATURES else parse_size if f == "size" else measure
                    r[f] = read(r[f])
                    if r[f] is None and f not in ("number", "date_occurred"):
                        bad[f] = bad.get(f, 0) + 1
        if name == "snowpack":
            recs, unread = _tests(recs)
            if unread:
                bad["snowStabilityTests"] = unread
        elif name in ("hazardRating", "avProblems"):
            recs = _hazard(name, recs)
        elif name == "avalanche":
            for r in recs:
                r["number"] = 1.0 if r["number"] is None else r["number"]
        elif name == "pwlAssessment":
            for r in recs:
                second = r.pop("grain2")
                r["grain"] = r["grain"] if grain_family(r["grain"]) else second
        if odd.get(name):
            bad["records whose cells do not line up (skipped)"] = odd[name]
        if recs or bad:
            out.append(Table(KIND[name], path.name, pd.DataFrame(recs), [], bad))
    return out


def location_names(cell) -> list[str]:
    """The names a location cell may hold: the whole cell first, then its parts. A list may be written as JSON or
    with ``;``, ``|``, line breaks or commas; a comma can also belong to a name, so the whole is always kept."""
    s = str(cell).strip()
    if s[:1] == "[":
        try:
            vals = json.loads(s)
            return [str(v.get("name", "")) if isinstance(v, dict) else str(v) for v in vals]
        except (ValueError, AttributeError):
            s = s.strip("[]")
    out = [s]
    for part in re.split(r"[;|\n]", s):
        out += [part, *part.split(",")]
    return list(dict.fromkeys(p for p in (x.strip().strip("\"'").strip() for x in out) if p))


def count_names(cells: list) -> list[tuple[str, int]]:
    """Single place names in these cells, most used first. A comma splits a cell only when one of its parts is also a
    place of its own somewhere, since a name may hold a comma."""
    def parts(c) -> list[str]:
        s = str(c).strip()
        return location_names(s) if s[:1] == "[" else [x.strip() for x in re.split(r"[;|\n]", s) if x.strip()]

    split = [parts(c) for c in cells]
    single = {x for p in split for x in p if "," not in x}
    n: Counter[str] = Counter()
    for p in split:
        for x in p:
            bits = [b.strip() for b in x.split(",") if b.strip()]
            n.update(bits if len(bits) > 1 and any(b in single for b in bits) else [x])
    return sorted(n.items(), key=lambda kv: (-kv[1], kv[0]))
