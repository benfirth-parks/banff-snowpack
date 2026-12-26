"""Which mistakes does the site model keep repeating? A fixed list, checked in the vault for the owner alone (ADR-900).

``snowagent-infoex patterns`` compares the recorded layers with the site model's past winters on weather alone (the public file of the
private reports, ADR-898) and says which of the patterns in ``PATTERNS`` stand out from luck. The list was written before any record was
compared. The answer is written to ``<vault>/patterns/<time>/`` and shown on his screen. Nothing is copied out: he may pass on up to three
letters, or none.

Records cover the whole area and the model three plots, so one layer proves nothing. A pattern counts only when it repeats across winters.
Unrecorded layers are never held against the model.
"""

from __future__ import annotations

import datetime as dt
from collections import defaultdict
from collections.abc import Callable
from dataclasses import dataclass

import numpy as np
import pandas as pd

from snowagent.infoex import reports as R
from snowagent.infoex.settings import Settings

MIN_LAYERS, MIN_WINTERS = 8, 5
SAME_WAY = 2 / 3        # share of winters that must lean the same way
FALSE_SHARE = 0.10      # chance of one or more false patterns over the whole list
SHUFFLES = 4000
SEED = 900
EARLY, LATE = (12, 15), (2, 15)  # month and day
MILD_C, COLD_C = -2.0, -12.0
ACTIVE_DAYS = 30        # a layer active this long should still be in the model
LOST_DAYS = 7           # the model's layer went this long before the last active entry
LOST_OK = 0.25          # crews and the model may differ on this share of layers without a pattern
DEPTH_OK = 0.10         # ... and by this share of the depth
START_DAYS, LATER_DAYS = 21, 35

PATTERNS = {
    "A": "It misses weak layers buried before 15 December more than later ones.",
    "B": "It misses weak layers buried from 15 February on more than earlier ones.",
    "C": "It misses crusts more than weak layers.",
    "D": "It misses weak layers buried after mild weather more than others.",
    "E": "It misses weak layers buried after cold weather more than others.",
    "F": "It loses weak layers while they are still recorded as active.",
    "G": "It puts layers too deep from the start.",
    "H": "It puts layers too shallow from the start.",
    "I": "It lets layers sink too deep over time.",
    "J": "It lets layers sink too little over time.",
}
LABEL = R.LABEL


@dataclass
class Finding:
    layers: int
    winters: int
    same_way: float = 0.0
    p: float | None = None  # None: too few records
    size: float = 0.0
    stands_out: bool = False


# ------------------------------------------------------------------------------------------------------- one row per layer

def _order(d: dt.date) -> tuple[int, int]:
    """Month and day in winter order (September first)."""
    return ((d.month - 9) % 12, d.day)


def _before(d: dt.date, md: tuple[int, int]) -> bool:
    return _order(d) < ((md[0] - 9) % 12, md[1])


def _same_date(d: dt.date, season: str, other: str) -> dt.date:
    y = d.year + int(other[:4]) - int(season[:4])
    return dt.date(y, 2, 28) if (d.month, d.day) == (2, 29) else dt.date(y, d.month, d.day)


def _held(x: R.Layer, model: dict, season: str, burial: dt.date) -> bool:
    return any(abs((t["buried"] - burial).days) <= R.TOL_DAYS and R._fits(x.family, t)
               for p in x.plots if (p, season) in model for t in model[(p, season)].tracks if not t["basal"])


def _weather(x: R.Layer, model: dict) -> tuple[float, float] | None:
    """Mean and warmest daily mean air temperature in the ten days up to burial, averaged over the plots."""
    rows = []
    for p in sorted(x.plots):
        daily = model[(p, x.season)].daily
        v = [daily[k][0] for i in range(10) if (k := x.burial - dt.timedelta(days=i)) in daily]
        if len(v) == 10:
            rows.append((np.mean(v), max(v)))
    return tuple(float(v) for v in np.mean(rows, axis=0)) if rows else None


def _model_days(x: R.Layer, model: dict, season: str, burial: dt.date) -> int | None:
    """How long the model keeps this layer weak (longest over its plots), None when it never had it."""
    ends = [(max(t["days"]) - burial).days for p in x.plots if (p, season) in model for t in model[(p, season)].tracks
            if t["days"] and not t["basal"] and abs((t["buried"] - burial).days) <= R.TOL_DAYS and R._fits(x.family, t)]
    return max(ends) if ends else None


def _depth_ratios(x: R.Layer, model: dict) -> tuple[float | None, float | None]:
    """Log of model over recorded depth: in the first 3 weeks, and how much it changed after 5 weeks."""
    first, later = [], []
    for d, seen in x.depths.items():
        z = [v for p in x.plots if (v := model[(p, x.season)].depth(x.burial, d)) is not None]
        mid, age = sum(seen) / 2, (d - x.burial).days
        if not z or np.mean(z) < 3 or mid < 3:
            continue
        r = float(np.log(np.mean(z) / mid))
        if age <= START_DAYS:
            first.append(r)
        elif age >= LATER_DAYS:
            later.append(r)
    a, b = (float(np.median(v)) if v else None for v in (first, later))
    return a, None if a is None or b is None else b - a


def rows(rec: R.Records, model: dict) -> list[dict]:
    winters = sorted({s for _, s in model})
    out = []
    for x in rec.layers:
        if not any(x.burial in model[(p, x.season)].days for p in x.plots):
            continue
        others = [_held(x, model, s, _same_date(x.burial, x.season, s)) for s in winters if s != x.season]
        wx = _weather(x, model)
        start, sink = _depth_ratios(x, model)
        active, kept = x.active_days, _model_days(x, model, x.season, x.burial)
        ends = [e for s in winters if s != x.season and (e := _model_days(x, model, s, _same_date(x.burial, x.season, s))) is not None]
        out.append({
            "season": x.season, "family": x.family, "found": float(_held(x, model, x.season, x.burial)), "luck": float(np.mean(others)),
            "early": _before(x.burial, EARLY), "late": not _before(x.burial, LATE),
            "mild": None if wx is None else wx[1] > MILD_C, "cold": None if wx is None else wx[0] < COLD_C,
            "lost": None if kept is None or active < ACTIVE_DAYS else float(kept < active - LOST_DAYS),
            "lost_luck": float(np.mean([e < active - LOST_DAYS for e in ends])) if ends else None,
            "start": start, "sink": sink})
    return out


# ------------------------------------------------------------------------------------------------------------- the statistics

def _skill(found: np.ndarray, luck: np.ndarray) -> float:
    """Share found beyond luck, of what luck leaves to find."""
    return float((found - luck).sum() / max(1e-9, (1 - luck).sum()))


def _missed(data: list[dict], flag: Callable[[dict], bool | None]) -> Finding:
    """Is the flagged group missed more than the rest? Labels are shuffled within winters, so a hard winter can't pass for a pattern."""
    by: dict[str, list] = defaultdict(list)
    for r in data:
        if (f := flag(r)) is not None:
            by[r["season"]].append((bool(f), r["found"] - r["luck"], 1 - r["luck"]))
    sets = [np.array(v, float) for v in by.values() if 0 < sum(f for f, *_ in v) < len(v)]  # winters with both kinds
    n = int(sum(v[:, 0].sum() for v in sets))
    out = Finding(n, len(sets))
    if n < MIN_LAYERS or len(sets) < MIN_WINTERS:
        return out

    def worse(mask, v):  # a row per shuffle
        got, room = v[:, 1], np.maximum(v[:, 2], 1e-9)
        return ((1 - mask) @ got) / ((1 - mask) @ room) - (mask @ got) / (mask @ room)

    lean = np.array([worse(v[:, 0], v) for v in sets])
    out.same_way = float(np.mean((lean > 1e-9) + 0.5 * (np.abs(lean) <= 1e-9)))
    v = np.concatenate(sets)
    out.size = float(worse(v[:, 0], v))
    rng = np.random.default_rng(SEED)
    mixed = np.hstack([(rng.random((SHUFFLES, len(w))).argsort(axis=1) < w[:, 0].sum()).astype(float) for w in sets])
    out.p = (1 + int((worse(mixed, v) >= out.size - 1e-9).sum())) / (1 + SHUFFLES)
    return out


def _beyond_luck(long: list[dict], skill: float) -> list[dict]:
    """``lost`` with the layers the model only holds by chance taken out: a chance match ends on any day, which says nothing."""
    out = []
    for r in long:
        chance = r["luck"] * (1 - skill)
        a = chance / max(1e-9, skill + chance) if r["lost_luck"] is not None else 0.0
        out.append({"season": r["season"], "gone": r["lost"] - a * (r["lost_luck"] or 0.0) + a * LOST_OK})
    return out


def _level(data: list[dict], key: str, margin: float, sign: float = 1.0) -> Finding:
    """Is the mean over winters beyond ``margin``? Winters' signs are flipped at random, each winter counting by its layers."""
    by: dict[str, list] = defaultdict(list)
    for r in data:
        if r[key] is not None:
            by[r["season"]].append(sign * r[key] - margin)
    n = sum(map(len, by.values()))
    out = Finding(n, len(by))
    if n < MIN_LAYERS or len(by) < MIN_WINTERS:
        return out
    tot = np.array([sum(v) for v in by.values()])
    out.same_way = float(np.mean(tot > 0))
    out.size = float(tot.sum() / n + margin)
    flips = np.random.default_rng(SEED).choice([-1.0, 1.0], (SHUFFLES, len(tot)))
    out.p = (1 + int((flips @ tot >= tot.sum() - 1e-9).sum())) / (1 + SHUFFLES)
    return out


def judge(data: list[dict]) -> dict[str, Finding]:
    weak = [r for r in data if r["family"] in ("FC", "DH", None)]
    both = weak + [r for r in data if r["family"] == "CR"]
    long = [r for r in weak if r["lost"] is not None]
    deep = [r for r in data if r["start"] is not None]

    skill = min(1.0, max(0.0, _skill(np.array([r["found"] for r in weak]), np.array([r["luck"] for r in weak])))) if weak else 0.0

    ask = {
        "A": lambda: _missed(weak, lambda r: r["early"]), "B": lambda: _missed(weak, lambda r: r["late"]),
        "C": lambda: _missed(both, lambda r: r["family"] == "CR"), "D": lambda: _missed(weak, lambda r: r["mild"]),
        "E": lambda: _missed(weak, lambda r: r["cold"]), "F": lambda: _level(_beyond_luck(long, skill), "gone", LOST_OK),
        "G": lambda: _level(deep, "start", DEPTH_OK), "H": lambda: _level(deep, "start", DEPTH_OK, -1.0),
        "I": lambda: _level(deep, "sink", DEPTH_OK), "J": lambda: _level(deep, "sink", DEPTH_OK, -1.0)}
    out = {k: ask[k]() for k in PATTERNS}
    left = len(out)
    for f in sorted((f for f in out.values() if f.p is not None), key=lambda f: f.p):  # Holm: stop at the first that fails
        if f.p > FALSE_SHARE / left:
            break
        left -= 1
        f.stands_out = f.same_way >= SAME_WAY - 1e-9
    return out


# ---------------------------------------------------------------------------------------------------------------- the answer

def text(found: dict[str, Finding]) -> str:
    on = [k for k, f in sorted(found.items(), key=lambda kv: kv[1].p or 1.0) if f.stands_out]
    out = ["WHAT THE MODEL KEEPS GETTING WRONG", "",
           "Ten possible mistakes, written down before any record was compared. A pattern stands out when it repeats across",
           "winters more than luck would. Compared: the site model on weather alone, 2012-13 to 2022-23, three Banff plots.", ""]
    out.append(f"ANSWER: {'these stand out, strongest first: ' + ', '.join(on) + '.' if on else 'none stands out.'}")
    if not on:
        out.append("That is a real answer: there is nothing to pass on.")
    rows = []
    for k, f in found.items():
        far = {"A": "missed more", "F": "lost early", "G": "too deep", "H": "too shallow", "I": "too deep", "J": "too shallow"}
        size = "-" if f.p is None else f"{max(0.0, 100 * f.size):.0f}% {far.get(k, 'missed more')}"
        luck = "-" if f.p is None else "under 1 in 100" if f.p < 0.01 else f"{100 * f.p:.0f} in 100"
        rows.append([k, "too few records" if f.p is None else "STANDS OUT" if f.stands_out else "no", f.layers, f.winters, size, luck, PATTERNS[k]])
    out += R.table(["", "Result", "Layers", "Winters", "Size", "By luck", "The model's mistake"], rows)
    out += ["By luck: how often luck alone would look this strong. With ten questions at once, a single 5 in 100 means little.",
            "", "WHAT YOU CAN PASS ON",
            "Up to three of the letters marked STANDS OUT, or \"none\", and nothing else on this page. You don't have to pass on any.",
            "", "HOW FAR TO TRUST IT",
            "- A pattern is a clue. Crews record some layers more carefully than others, which can look like a fault of the model.",
            "- F can also mean that crews keep a layer on their list after it has healed.",
            "- G or H can also mean that the records come from places with thinner or deeper snow than your plots.",
            "- A rule made from it is tested on pits, and only the pits decide.",
            "- Winters 2023-24 and later and the records on your fatality list are left out.", "", LABEL]
    return "\n".join(out) + "\n"


def build(data: dict[str, pd.DataFrame], st: Settings, model: dict) -> str:
    return text(judge(rows(R.gather(data, st, model), model)))
