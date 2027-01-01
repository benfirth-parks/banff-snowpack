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
from snowagent.infoex.terms import (
    MONTHS,
    date_in_name,
    grain_family,
    hazard_rating,
    problem_rank,
    season_of,
    split_tests,
)

MARK = re.compile(r"^\*{4}\s*(\w+)\s*\*{4}$")
SKIPPED = {"fieldSummary", "avalancheSummary", "locationStatus"}  # nothing the checks use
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
                 "tests": ["snowStabilityTests"], "layers": ["pwls"], "snow_profile": ["snowProfile"]},
    "snowpackDescription": {**PLACE, "layers": ["pwls"]},
    "weather": {**PLACE, "elev_m": ["elevation"], "hs_cm": ["hs", "hsManual"], "hn24_cm": ["hn24", "hn24Manual"],
                "tmax_c": ["tempMax"], "tmin_c": ["tempMin"]},
    "pwlAssessment": {**PLACE, "layer_id": ["pwlUUID"], "layer_name": ["pwl"], "grain": ["crystalType"],
                      "grain2": ["crystalType2"], "status": ["status"], "depth_min_cm": ["depthMin"],
                      "depth_max_cm": ["depthMax"]},
    "avProblems": {**PLACE, "problem": ["character"], "sensitivity": ["sensitivity"], "distribution": ["distribution"],
                   "layers": ["pwls"], **{b: [f"aspectElevation_{b}"] for b in BANDS}},
    "hazardRating": {**PLACE, **{f"{f}_{i}": [f"avProblem{i}_{c}"] for i in range(1, MAX_PROBLEMS + 1) for f, c in
                                 [("rec", "uuid"), ("problem", "character"), ("sensitivity", "sensitivity"),
                                  ("distribution", "distribution"), ("layers", "pwls"), *((b, f"aspectElevation_{b}") for b in BANDS)]}},
}
MEASURES = {"elev_m", "slab_cm", "hs_cm", "hn24_cm", "depth_min_cm", "depth_max_cm", "number"}
TEMPERATURES = {"tmax_c", "tmin_c"}
DATES = {"date_local", "date_occurred"}
SHOWN = {"pwlAssessment": ("layer_name", "layer_id"), "avalanche": ("layer_name",), "snowpack": ("tests", "layers", "snow_profile"),
         "snowpackDescription": ("layers",), "avProblems": ("layers",), "hazardRating": ("layers",)}
FULL_ID = re.compile(r"(?<![0-9a-z])(?:[0-9a-f]{8}(?:-[0-9a-f]{4}){3}-[0-9a-f]{12}|[0-9a-f]{32})(?![0-9a-z])", re.I)
KIND = {"snowpackDescription": "pwl", "avalanche": "avalanche", "snowpack": "test", "weather": "weather", "pwlAssessment": "pwl",
        "avProblems": "hazard", "hazardRating": "hazard"}


BAND_WORDS = {"Alp": {"alp", "alpine"}, "TL": {"tl", "tln", "treeline"}, "BTL": {"btl", "below"}}
RATING_WORDS = {"rating", "hazard", "danger"}
NOT_A_RATING = {"aspect", "elevation", "comment", "comments", "confidence", "trend", "tomorrow", "outlook", "forecast", "next", "uuid", "id"}


def _words(heading: str) -> list[str]:
    """``hazardRatingAlpine`` and ``Hazard rating (alpine)`` -> hazard, rating, alpine."""
    return [w.lower() for w in re.findall(r"[A-Z]+(?![a-z])|[A-Z]?[a-z]+|\d+", heading)]


def rating_columns(heads: list[str], extra=None) -> dict[str, list[str]]:
    """Band -> the hazardRating table's columns that hold that band's danger rating, found by their names (ADR-1026). The owner's own
    list under ``columns: hazard: rating_alp`` (``rating_tl``, ``rating_btl``) in settings.yaml comes first when given."""
    out: dict[str, list[str]] = {}
    for band, words in BAND_WORDS.items():
        own = [h for h in ((extra or {}).get("hazard") or {}).get(f"rating_{band.lower()}", []) if h in heads]
        if own:
            out[band] = own
            continue
        fit = []
        for h in heads:
            w = set(_words(h))
            if h.lower().startswith("avproblem") or w & NOT_A_RATING or not w & words:
                continue
            if band == "TL" and w & BAND_WORDS["BTL"]:
                continue
            fit.append((bool(w & RATING_WORDS), h))
        named = [h for r, h in fit if r]
        out[band] = named or [h for _, h in fit]
    return out


def size_columns(heads: list[str]) -> dict[int, list[str]]:
    """Problem number -> its columns that hold an expected size."""
    out: dict[int, list[str]] = {}
    for h in heads:
        m = re.match(r"avProblem(\d+)_(.+)$", h)
        if m and "size" in _words(m.group(2)) and 1 <= int(m.group(1)) <= MAX_PROBLEMS:
            out.setdefault(int(m.group(1)), []).append(h)
    return out


def is_download(path: Path) -> bool:
    """Whether the first line with anything on it (after a ``#`` line) opens a stacked table."""
    with open(path, encoding="utf-8-sig", errors="replace") as fh:
        for line in fh:
            s = line.strip().strip('",').strip()
            if s and not s.startswith("#"):
                return bool(MARK.match(s))
    return False


def parse_size(v) -> float | None:
    from snowagent.infoex.formats import parse_size as read

    return read(v)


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


def _read(path: Path, extra=None, found: dict | None = None) -> tuple[dict[str, list[dict]], dict[str, int]]:
    """(table -> records holding only the listed fields as text, table -> records whose cells do not line up). ``found`` takes the names
    of the rating and size columns of the hazardRating table, and of its other columns that were not read."""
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
                if name == "hazardRating":
                    rated, sized = rating_columns(heads, extra), size_columns(heads)
                    for band, cols in rated.items():
                        want.update({f"rating{j}|{band}": [heads.index(c)] for j, c in enumerate(cols)})
                    for i, cols in sized.items():
                        want.update({f"size{j}|{i}": [heads.index(c)] for j, c in enumerate(cols)})
                    if found is not None:
                        used = {c for cols in (*rated.values(), *sized.values()) for c in cols}
                        found.setdefault("rating", []).extend(c for cols in rated.values() for c in cols)
                        found.setdefault("size", []).extend(c for cols in sized.values() for c in cols)
                        found.setdefault("other", []).extend(h for h in heads if h and h not in used and not h.lower().startswith("avproblem"))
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
            sizes = [v for v in (parse_size(x) for k, x in r.items() if k.startswith("size") and k.endswith("|" + s[1:]) and s) if v is not None]
            for band in _bands(r, s) or [None]:
                used.add(band)
                out.append({**base, "rec": f"{pid}|{band}", "problem": r["problem" + s], "elev_band": band,
                            "likelihood_rank": problem_rank(r.get("sensitivity" + s), r.get("distribution" + s)),
                            "size": sum(sizes) / len(sizes) if sizes else None})
        if name == "hazardRating":
            out += [{**base, "rec": f"{r['rec']}|none|{b}", "problem": None, "elev_band": b, "likelihood_rank": None}
                    for b in BANDS.values() if b not in used]
    return out


def _ratings(recs: list[dict]) -> tuple[list[dict], int]:
    """One row per assessment and elevation band with a danger rating; also how many filled-in rating cells could not be read."""
    out, unread = [], 0
    for r in recs:
        if r.get("date_local") is None:
            continue
        for band in BANDS.values():
            cells = [v for k, v in r.items() if k.startswith("rating") and k.endswith("|" + band) and v is not None]
            got = [x for x in map(hazard_rating, cells) if x is not None]
            unread += len(cells) - len(got)
            if got:
                out.append({"rec": f"{r['rec']}|rating|{band}", "date_local": r["date_local"], "location": r["location"], "elev_band": band,
                            "rating": sum(got) / len(got)})
    return out, unread


def _tests(recs: list[dict]) -> tuple[list[dict], int]:
    """One row per stability test; also how many filled-in cells gave none."""
    out, unread = [], 0
    for r in recs:
        if not r.get("tests"):
            continue
        found = split_tests(r["tests"])
        unread += not found
        base = {k: v for k, v in r.items() if k not in ("tests", "layers", "snow_profile", "rec")}
        out += [{**base, **t, "rec": f"{r['rec']}|{i}"} for i, t in enumerate(found)]
    return out, unread


def _ref(text: str) -> tuple[str | None, str | None]:
    """(layer ID, name) from one entry; either may be missing."""
    m = FULL_ID.search(text)
    name = re.sub(r"^[\s:|/(\[\])\"'=-]+|[\s:|/(\[\"'=-]+$|\(\s*\)", "", FULL_ID.sub("", text)).strip()
    return (m.group(0).lower() if m else None), (name or None)


def layer_refs(cell) -> list[tuple[str | None, str | None]]:
    """(ID, name) of each weak layer in one cell, written as JSON or with ``;``, ``|``, line breaks or commas between them."""
    s = str(cell).strip()
    items: list = []
    if s[:1] in "[{":
        try:
            v = json.loads(s)
            items = v if isinstance(v, list) else [v]
        except ValueError:
            s = s.strip("[]")
    if not items:
        s = re.sub(r"(\d{1,2}),\s*((?:19|20)\d\d)", r"\1 \2", s)  # the comma in "Dec 10, 2025" does not part two names
        items = [x for x in (x.strip().strip("\"'") for x in re.split(r"[;|\n,]", s)) if x]
    refs = []
    for x in items:
        if isinstance(x, dict):
            vals = [str(v) for v in x.values() if isinstance(v, str) and v.strip()]
            lid = next((v for v in vals if FULL_ID.fullmatch(v.strip())), None)
            name = x.get("name") or next((v for v in vals if v != lid and date_in_name(v, "2000-2001")), None)
            refs.append((lid.strip().lower() if lid else None, str(name).strip() if name else None))
        else:
            refs.append(_ref(str(x)))
    if len(refs) % 2 == 0 and all(a[0] and not a[1] and b[1] and not b[0] for a, b in zip(refs[::2], refs[1::2], strict=True)):
        refs = [(a[0], b[1]) for a, b in zip(refs[::2], refs[1::2], strict=True)]  # "ID, name, ID, name"
    return list(dict.fromkeys(r for r in refs if any(r)))


def layer_names(cell) -> list[str]:
    """The weak layer names in one cell."""
    return list(dict.fromkeys(n for _, n in layer_refs(cell) if n))


def _layer_cells(r: dict) -> list[str]:
    return [v for k, v in r.items() if (k == "layers" or k.startswith("layers_")) and v]


def _mentions(name: str, recs: list[dict]) -> list[dict]:
    """One row per dated weak layer another table names. These stand in where the layer table itself has no names."""
    out = []
    for r in recs:
        if r.get("date_local") is None:
            continue
        cells = [r["layer_name"]] if name == "avalanche" and r.get("layer_name") else _layer_cells(r)
        for lid, n in dict.fromkeys(x for c in cells for x in layer_refs(c)):
            if date_in_name(n, season_of(r["date_local"])):
                out.append({"rec": f"{r['rec']}|{lid or ''}{n}", "date_local": r["date_local"], "location": r["location"],
                            "layer_name": n, "ref_id": lid, "mention": True})
    return out


def _shapes(name: str, recs: list[dict]) -> dict[str, dict[str, int]]:
    """How the cells of the layer and test columns are written, as counts only, so a gap can be described in words."""
    out = {}
    for f in SHOWN.get(name, ()):
        cells = [c for r in recs for c in (_layer_cells(r) if f == "layers" else [r.get(f)]) if c]
        out[f"{name} {COLUMNS[name].get(f, ['pwls'])[0]}"] = {
            "records": len(recs), "filled": len(cells),
            "with a date": sum(date_in_name(FULL_ID.sub(" ", c), "2000-2001") is not None for c in cells),
            "with an ID": sum(bool(FULL_ID.search(c)) for c in cells),
            "with an ID beside a date": 0 if f == "tests" else sum(
                any(i and date_in_name(n, "2000-2001") for i, n in layer_refs(c)) for c in cells),
            "written as a list": sum(c[:1] in "[{" for c in cells)}
    return out


def read_download(path: Path, extra=None) -> list:
    from snowagent.infoex import plotlike
    from snowagent.infoex.formats import Table

    found: dict[str, list[str]] = {}
    tables, odd = _read(path, extra, found)
    out = []
    for name, recs in tables.items():
        bad: dict[str, int] = {}
        shapes = _shapes(name, recs)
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
        named = _mentions(name, recs)
        if named and name != "snowpackDescription":
            out.append(Table("pwl", path.name, pd.DataFrame(named), [], {}))
        if name == "hazardRating":
            rated, unread = _ratings(recs)
            out.append(Table("rating", path.name, pd.DataFrame(rated), list(dict.fromkeys(found.get("other", []))), {"rating": unread} if unread else {},
                             used=list(dict.fromkeys(found.get("rating", []) + found.get("size", [])))))
        if name in ("hazardRating", "avProblems") and (graded := plotlike.assessments(name, recs)):
            out.append(Table(plotlike.KIND, path.name, pd.DataFrame(graded), [], {}))
        if name == "snowpackDescription":
            recs, bad = named, {}
        elif name == "snowpack":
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
                r["layer_id"] = r["layer_id"].strip().lower() if r["layer_id"] else None
                r["grain"] = r["grain"] if grain_family(r["grain"]) else second
        if odd.get(name):
            bad["records whose cells do not line up (skipped)"] = odd[name]
        if recs or bad or shapes:
            out.append(Table(KIND[name], path.name, pd.DataFrame(recs), [], bad, shapes))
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
