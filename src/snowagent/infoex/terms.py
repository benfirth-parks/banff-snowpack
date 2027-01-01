"""Canadian observation codes and words read from InfoEx fields (OGRS / Conceptual Model of Avalanche Hazard)."""

from __future__ import annotations

import datetime as dt
import json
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
    """The date in a layer name such as ``Dec 9 SH``, ``9 December``, ``Feb 14/26 crust``, ``20251209`` or
    ``2025-12-09 SH``. A name without a year takes it from the winter it was reported in."""
    if name is None:
        return None
    s = str(name)
    found = [(int(y), int(m), int(d)) for y, m, d in
             re.findall(r"(?<!\d)((?:19|20)\d\d)[-/]?(\d{1,2})[-/]?(\d{1,2})(?!\d)", s)]
    words = [(y, m, d) for m, d, y in
             re.findall(r"\b([A-Za-z]{3})[a-z]*\.?\s*(\d{1,2})(?:st|nd|rd|th)?\b(?:,?\s*((?:19|20)\d\d)\b)?", s)]
    words += [(y, m, d) for d, m, y in
              re.findall(r"\b(\d{1,2})(?:st|nd|rd|th)?[\s-]*([A-Za-z]{3})[a-z]*\b\.?(?:,?[\s-]*((?:19|20)\d\d)\b)?", s)]
    y0 = int(season[:4])
    for y, m, d in words:
        if m.lower() in MONTHS:
            mon = MONTHS[m.lower()]
            found.append((int(y) if y else (y0 if mon >= 9 else y0 + 1), mon, int(d)))
    for y, mon, d in found:
        try:
            return dt.date(y, mon, d)
        except ValueError:
            continue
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


RATING = {"low": 1, "moderate": 2, "considerable": 3, "high": 4, "extreme": 5}


def hazard_rating(text) -> float | None:
    """A danger rating as 1 to 5 from a word (``Considerable``), a number (``3``) or both (``3 - Considerable``). A cell naming two
    levels takes their middle. ``No rating``, ``N/A`` and anything else give None."""
    if text is None:
        return None
    s = str(text).strip().lower()
    hit = [RATING[w] for w in re.findall("|".join(RATING), s)]
    if hit:
        return sum(hit) / len(hit)
    m = re.fullmatch(r"([1-5])(?:\.0)?", s)
    return float(m.group(1)) if m else None


SENSITIVITY = {"unreactive": 1, "stubborn": 2, "touchy": 4, "reactive": 3}
DISTRIBUTION = {"isolated": 1, "specific": 2, "widespread": 3}


def problem_rank(sensitivity, distribution) -> float | None:
    """A rank for how likely an avalanche problem is, from its sensitivity to triggers (1-4) plus its distribution
    (1-3). InfoEx's download has no likelihood column; this keeps the order only and is not the published likelihood
    scale. A cell naming two steps takes their middle."""
    ranks = []
    for text, scale in ((sensitivity, SENSITIVITY), (distribution, DISTRIBUTION)):
        hit = [scale[w] for w in re.findall("|".join(scale), str(text or "").lower())]
        if not hit:
            return None
        ranks.append(sum(hit) / len(hit))
    return sum(ranks)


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


def known_character(text) -> bool:
    return problem_kind(text) is not None or bool(re.search(r"dry|slab|sluff|unknown", str(text).lower()))


def natural(trigger) -> bool:
    return isinstance(trigger, str) and trigger.strip().upper().startswith("N")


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


_TEST = re.compile(r"(?<![A-Za-z])(ECT|PST|CT|DT|RB)(?:\s*(PV|[PNXEMHV])(?![A-Za-z]))?(?![A-Za-z])[\s,:]*(\d{1,3})?")


def _json_order(key: str) -> int:
    return 0 if "type" in key else 1 if "result" in key or "score" in key else 2


def split_tests(text) -> list[dict]:
    """The stability tests in one cell, written as observers do (``CTM 15 (SP) down 45 on SH``; ``ECTP12 @ 30 cm``) or as
    JSON. Only the code, score, fracture type, depth and grain family are returned, never the wording."""
    s = str(text)
    if s.lstrip()[:1] in "[{":
        try:
            items = json.loads(s)
            items = items if isinstance(items, list) else [items]
            s = "\n".join(" ".join(f"depth {v}" if "depth" in str(k).lower() else str(v) for k, v in
                                   sorted(x.items(), key=lambda kv: _json_order(str(kv[0]).lower())) if v is not None)
                          if isinstance(x, dict) else str(x) for x in items)
        except ValueError:
            pass
    starts = list(_TEST.finditer(s))
    out = []
    for m, nxt in zip(starts, [*starts[1:], None], strict=False):
        seg = s[m.end():nxt.start() if nxt else len(s)]
        kind, letter, num = m.group(1), m.group(2) or "", m.group(3) or ""
        end = " End" if kind == "PST" and re.search(r"\bend\b", seg, re.I) else ""
        frac = re.search(r"\b(SP|SC|SDN|PC|RP|RES|BRK|Q1)\b", seg)
        dep = re.search(r"(?:\bdown\b|\bdn\b|@|\bat\b|\bdepth\b|\u2193)\D{0,6}?(\d{1,3})(?!\d)", seg, re.I) \
            or re.search(r"(?<!\d)(\d{1,3})\s*cm\b", seg, re.I)
        out.append({"test_type": kind, "result": f"{kind}{letter}{num}{end}", "fracture": frac.group(1) if frac else None,
                    "depth_cm": float(dep.group(1)) if dep else None, "layer_grain": grain_family(seg)})
    return out
