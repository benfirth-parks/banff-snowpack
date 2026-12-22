"""Canadian observation codes and words read from InfoEx fields (OGRS / Conceptual Model of Avalanche Hazard)."""

from __future__ import annotations

import datetime as dt
import re

MONTHS = {m: i for i, m in enumerate(
    ["jan", "feb", "mar", "apr", "may", "jun", "jul", "aug", "sep", "oct", "nov", "dec"], start=1)}
LIKELIHOOD = {"unlikely": 1, "possible": 2, "likely": 3, "very likely": 4, "almost certain": 5}
PERSISTENT_GRAINS = ("FC", "DH", "SH")


def season_of(d: dt.date) -> str:
    """Winter label ``YYYY-YYYY`` (a season starts 1 September)."""
    y = d.year if d.month >= 9 else d.year - 1
    return f"{y}-{y + 1}"


def grain_family(text) -> str | None:
    """FC, DH, SH or CR from a grain code (``FCxr``, ``SHsu``, ``MFcr``, ``IFrc``) or a word in a layer name
    (``Dec 9 surface hoar``, ``Nov 19 crust``), else None. A crust/facet combination counts as facets."""
    if text is None:
        return None
    s = str(text)
    low = s.lower()
    if re.search(r"\bDH", s) or "depth hoar" in low:
        return "DH"
    if re.search(r"\bSH", s) or "surface hoar" in low or re.search(r"\bhoar\b", low):
        return "SH"
    if re.search(r"\bFC", s) or "facet" in low:
        return "FC"
    if re.search(r"MFcr|IFrc|IFsc|\bIF\b|\bCR\b", s) or "crust" in low or re.search(r"\bice\b", low):
        return "CR"
    return None


def persistent(text) -> bool:
    return grain_family(text) in PERSISTENT_GRAINS


def date_in_name(name, season: str) -> dt.date | None:
    """The date in a layer name such as ``Dec 9 SH``, ``Feb 14/26 crust`` or ``2025-12-09 SH``."""
    if name is None:
        return None
    s = str(name)
    m = re.search(r"(\d{4})-(\d{1,2})-(\d{1,2})", s)
    if m:
        try:
            return dt.date(int(m.group(1)), int(m.group(2)), int(m.group(3)))
        except ValueError:
            return None
    m = re.search(r"\b([A-Za-z]{3})[a-z]*\.?\s*(\d{1,2})\b", s)
    if not m or m.group(1).lower() not in MONTHS:
        return None
    mon, day = MONTHS[m.group(1).lower()], int(m.group(2))
    y0 = int(season[:4])
    year = y0 if mon >= 9 else y0 + 1
    try:
        return dt.date(year, mon, day)
    except ValueError:
        return None


def likelihood(text) -> int | None:
    if text is None:
        return None
    s = re.sub(r"[^a-z ]", " ", str(text).lower()).strip()
    s = re.sub(r"\s+", " ", s)
    if s in LIKELIHOOD:
        return LIKELIHOOD[s]
    m = re.fullmatch(r"\s*([1-5])\s*", str(text))
    return int(m.group(1)) if m else None


def problem_kind(text) -> str | None:
    """storm, wind, persistent, deep persistent, wet, loose, cornice or glide from a problem/character label."""
    if text is None:
        return None
    s = str(text).lower()
    if "deep" in s:
        return "deep persistent"
    if "persist" in s:
        return "persistent"
    for word, kind in (("storm", "storm"), ("wind", "wind"), ("wet slab", "wet"), ("wet", "wet"),
                       ("loose", "loose"), ("cornice", "cornice"), ("glide", "glide")):
        if word in s:
            return kind
    return None


def natural(trigger) -> bool:
    return trigger is not None and str(trigger).strip().upper().startswith("N")


def test_outcome(test_type, result, fracture=None) -> tuple[bool, bool]:
    """(failed, reactive) for one stability test. Reactive: ECT propagation (ECTP, ECTPV), PST "End" (crack to the
    column end), or a CT/DT/RB failure with sudden fracture character (SP, SC, PC, RP, Q1). Failed: any fracture
    (ECTN counts, ECTX/CTN/NF do not)."""
    t = f"{test_type or ''} {result or ''}".upper().replace(" ", "")
    f = str(fracture or "").upper()
    if "ECT" in t:
        if "ECTX" in t:
            return False, False
        return True, ("ECTP" in t)
    if "PST" in t:
        return True, ("END" in t)
    if re.search(r"CTN|DTN|RB7|NOFRACTURE|\bNF\b", t) or t.endswith("N"):
        return False, False
    failed = bool(re.search(r"\d", t)) or "CTV" in t
    reactive = failed and bool(re.search(r"\b(SP|SC|PC|RP|Q1|SDN|SDNSP)\b", f) or re.search(r"SP|SC|Q1", f))
    return failed, reactive
