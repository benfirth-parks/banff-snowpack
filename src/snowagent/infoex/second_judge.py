"""The locked instability measure against the test winter's recorded avalanches, once, beside plain weather (ADR-960).

A second judge beside the July 2027 bulletin test (ADR-882), whose numbers and marks do not change. A public file, made after the season from
public weather, holds what the locked measure says on each day of 2026-27, with and without our buried-layer number. The records only say on
which days a persistent or deep slab of size 2 or larger ran. No model runs here. The answer is written in the vault, is read once, and is
shown only with ``--show``. Nothing leaves the vault.

``--earlier`` (ADR-961) is a separate check on 2022-23 to 2025-26, open now: the same rules, each winter judged by itself and the gains averaged.
The two checks have their own files, folders and single look, and neither reads the other's winters.

Research and decision support only. Not an avalanche forecast.
"""

from __future__ import annotations

import datetime as dt
import hashlib
import json
from dataclasses import dataclass
from pathlib import Path

import numpy as np
import pandas as pd

from snowagent.infoex import exclude
from snowagent.infoex.breaks import _given, is_persistent
from snowagent.infoex.guard import VaultError
from snowagent.infoex.instability import LEAD_DAYS, MIN_SIZE, _day
from snowagent.infoex.settings import Settings
from snowagent.infoex.spring import WINTER
from snowagent.infoex.terms import problem_kind, season_of

FORMAT = 1
PARTS = ("persistent", "deep")
LINES = (*PARTS, "either")
LEAD = "persistent"            # the line that carries the answer; the others are shown beside it
UNKNOWN = -1
MIN_WINTERS = 3                # of the four earlier ones
MARK = 0.02                    # smallest gain that counts, as in the bulletin test
MIN_YES, MIN_QUIET = 5, 20
DRAWS, SEED = 2000, 960
MONTH = 28                     # days redrawn together, so that one long avalanche cycle counts about once


@dataclass(frozen=True)
class Check:
    folder: str
    seasons: tuple[str, ...]
    need: int       # winters with enough avalanche days
    odds: str


JULY = Check("second-judge", (WINTER,), 1,
             "On invented winters with about 20 avalanche days, a real gain the size seen on public bulletins got 'yes' about 3 times in 10, a wrong 'no' "
             "1 time in 20, and otherwise 'can't tell'. A useless number got 'yes' at most about 1 time in 20.")
EARLIER = Check("second-judge-earlier", ("2022-2023", "2023-2024", "2024-2025", "2025-2026"), MIN_WINTERS,
                "On invented winters with about 20 avalanche days each, a real gain the size seen on public bulletins got 'yes' about 3 times in 4, and otherwise "
                "'can't tell'. With about 8 days each it got 'yes' about half the time. A useless number got 'yes' at most about 1 time in 14.")


class Judge:
    """How often an avalanche day ranks above a quiet day of the same winter, and its range with blocks of neighbouring days redrawn."""

    def __init__(self, y: np.ndarray, doy: np.ndarray):
        self.a, self.b = np.flatnonzero(y == 1), np.flatnonzero(y == 0)
        self.doy = doy
        self.known = np.flatnonzero(y != UNKNOWN)

    @property
    def enough(self) -> bool:
        return len(self.a) >= MIN_YES and len(self.b) >= MIN_QUIET

    def _wins(self, x: np.ndarray) -> np.ndarray:
        d = x[self.a][:, None] - x[self.b][None]
        return (d > 0) + 0.5 * (d == 0)

    def score(self, x: np.ndarray) -> float:
        return float(self._wins(x).mean())

    def redrawn(self, ours: np.ndarray, weather: np.ndarray, days: int, draws: int = DRAWS, seed: int = SEED) -> np.ndarray:
        """The gain in each redrawn winter; a draw without an avalanche day or a quiet day is left out."""
        blocks, at = np.unique(self.doy[self.known] // days, return_inverse=True)
        n = len(blocks)
        times = np.random.default_rng(seed).multinomial(n, np.full(n, 1 / n), size=draws).astype(float)
        of = np.zeros(len(self.doy), int)
        of[self.known] = at
        wa, wb = times[:, of[self.a]], times[:, of[self.b]]
        total = wa.sum(1) * wb.sum(1)
        got = ((wa @ (self._wins(ours) - self._wins(weather))) * wb).sum(1)
        return np.where(total > 0, got / np.maximum(total, 1), np.nan)


# ---------------------------------------------------------------------------------------------------------- the public file

@dataclass
class Winter:
    """What the locked measure says on each day of a winter. ``scores``: line -> (weather, weather + ours, the same with other winters' numbers)."""
    season: str
    days: list[dt.date]
    scores: dict[str, tuple[np.ndarray, np.ndarray, np.ndarray]]


def load(f: Path, check: Check = JULY) -> tuple[list[Winter], str]:
    """(the check's winters, the file's fingerprint)."""
    if not f.is_file():
        raise VaultError(f"No readings file at {f}.")
    try:
        d = json.loads(f.read_text())
        seasons = tuple(x["season"] for x in d["winters"]) if d.get("format") == FORMAT else ()
        rows = [([dt.date.fromisoformat(x) for x in w["days"]],
                 {p: tuple(np.array(w["parts"][p][k], float) for k in ("weather", "ours", "wrong")) for p in PARTS}) for w in d["winters"]]
    except (ValueError, KeyError, TypeError, AttributeError):
        raise VaultError(f"The readings file {f.name} could not be read.") from None
    if seasons != check.seasons:
        raise VaultError(f"This readings file is not for the {check.seasons[0]}{' to ' + check.seasons[-1] if len(check.seasons) > 1 else ''} check.")
    out = []
    for season, (days, s) in zip(seasons, rows, strict=True):
        if len(set(days)) != len(days) or {season_of(x) for x in days} != {season} or \
                any(a.shape != (len(days),) or b.shape != a.shape or w.shape[1:] != a.shape or not all(np.isfinite(v).all() for v in (a, b, w))
                    for a, b, w in s.values()):
            raise VaultError(f"The readings file {f.name} is damaged.")
        s["either"] = tuple((a + b) / 2 for a, b in zip(s["persistent"], s["deep"], strict=True))
        out.append(Winter(season, days, s))
    return out, hashlib.sha256(f.read_bytes()).hexdigest()[:12]


# ------------------------------------------------------------------------------------------------------------- the records

def avalanche_days(data: dict[str, pd.DataFrame], days: list[dt.date], st: Settings) -> dict[str, np.ndarray]:
    """Per line and day: 1 avalanche day, 0 quiet day, -1 unknown. ``data`` has already passed the fatality list; any day whose window touches the
    list is unknown for the whole region, whatever place an entry names, so that a day with a record taken out never counts as quiet."""
    listed = [(e.first, e.last) for e in exclude.require_list(st)]
    ran: dict[str, set] = {k: set() for k in LINES}
    unsure, looked = set(), set()
    for df in data.values():
        if "date_local" in df:
            looked |= {d for d in df["date_local"] if _given(d)}
    for r in data.get("avalanche", pd.DataFrame()).to_dict("records"):
        d = _day(r)
        if d is None:
            continue
        looked.add(d)
        size = float(r["size"]) if _given(r.get("size")) else None
        kind = problem_kind(r["character"]) if _given(r.get("character")) else None
        if is_persistent(r):
            if size is None or size < MIN_SIZE:
                unsure.add(d)
            else:
                ran["either"].add(d)
                if kind == "deep persistent":
                    ran["deep"].add(d)
                elif kind == "persistent":
                    ran["persistent"].add(d)
        elif kind is None and (size is None or size >= MIN_SIZE):
            unsure.add(d)  # nobody wrote down what kind it was
    out = {k: np.full(len(days), UNKNOWN) for k in LINES}
    for i, d in enumerate(days):
        window = [d + dt.timedelta(days=k) for k in range(LEAD_DAYS + 1)]
        if any(a <= w <= b for w in window for a, b in listed):
            continue
        quiet = all(w in looked and w not in unsure and w not in ran["either"] for w in window)
        for k in LINES:
            if any(w in ran[k] for w in window):
                out[k][i] = 1
            elif quiet:
                out[k][i] = 0
    return out


# ------------------------------------------------------------------------------------------------------------- the answer

def verdict(gain: float, low: float, high: float) -> str:
    """The rule chosen on invented winters before any real record: a useless number gets "yes" about 5 times in 100 at most."""
    return "yes" if gain >= MARK and low > 0 else "no" if high < MARK else "can't tell"


def judge(winters: list[Winter], ys: list[np.ndarray], line: str, need: int = 1) -> dict:
    """One line over the check's winters: the average of the gains inside each winter that has enough days."""
    used, per, redrawn, wrong = [], [], [], []
    for k, (w, y) in enumerate(zip(winters, ys, strict=True)):
        start = dt.date(int(w.season[:4]), 9, 15)
        j = Judge(y, np.array([(d - start).days for d in w.days]))
        row = {"season": w.season, "avalanche_days": len(j.a), "quiet_days": len(j.b), "unknown_days": int((y == UNKNOWN).sum()), "counts": j.enough}
        if j.enough:
            weather, ours, other = w.scores[line]
            a, b = j.score(weather), j.score(ours)
            row |= {"weather": a, "ours": b, "gain": b - a}
            redrawn.append(j.redrawn(ours, weather, MONTH, seed=SEED + k))
            wrong.append([j.score(x) for x in other])
            used.append(row)
        per.append(row)
    res = {"avalanche_days": sum(r["avalanche_days"] for r in per), "quiet_days": sum(r["quiet_days"] for r in per), "winters": per}
    if len(used) < need:
        return res | {"answer": "too few records"}
    mean = {k: float(np.mean([r[k] for r in used])) for k in ("weather", "ours", "gain")}
    low, high = np.nanpercentile(np.mean(redrawn, 0), [5, 95])
    return res | mean | {"answer": verdict(mean["gain"], low, high), "range": [float(low), float(high)]} | (
        {"wrong_winters_as_good": int(sum(x >= mean["ours"] for x in wrong[0])), "wrong_winters": len(wrong[0])} if len(winters) == 1 else {})


ANSWER = {
    "yes": "Yes. With our buried-layer number, the measure picked out your avalanche days better than weather alone.",
    "no": "No. Our buried-layer number added nothing useful to weather on your avalanche days.",
    "can't tell": "Can't tell. The recorded avalanches did not settle it either way.",
    "too few records": "Too few recorded avalanche days to answer.",
}
NAMES = {"persistent": "Persistent slab", "deep": "Deep persistent slab", "either": "Either kind"}


def words(res: dict[str, dict], name: str, today: dt.date, check: Check = JULY) -> str:
    many = len(check.seasons) > 1
    span = f"{check.seasons[0]} to {check.seasons[-1]}" if many else check.seasons[0]
    out = [f"# Did the instability measure pick out your avalanche days ({span})?", "",
           "Research and decision support only, not an avalanche forecast. This answer stays in the vault. It is for you: nobody will ask for it.", "",
           f"**{ANSWER[res[LEAD]['answer']]}**", "", "That is for persistent slab, the part that counts here. The other two lines are for information.", "",
           "Score: how often an avalanche day ranks above a quiet day of the same winter (0.50 = coin toss, 1.00 = always).", "",
           "| | Avalanche days | Quiet days | Weather | Weather + ours | Gain | 90% range | Answer |", "|---|---|---|---|---|---|---|---|"]
    for k in LINES:
        r = res[k]
        n = f"| {NAMES[k]} | {r['avalanche_days']} | {r['quiet_days']} "
        out.append(n + ("| | | | " if "gain" not in r else f"| {r['weather']:.3f} | {r['ours']:.3f} | {r['gain']:+.3f} | {r['range'][0]:+.3f} to {r['range'][1]:+.3f} ")
                   + f"| {r['answer']} |")
    lead = res[LEAD]
    if many:
        out += ["", "Persistent slab, winter by winter (for information, one winter alone settles nothing):", "", "| Winter | Avalanche days | Gain |", "|---|---|---|"]
        out += [f"| {r['season']} | {r['avalanche_days']} | " + (f"{r['gain']:+.3f} |" if r["counts"] else "too few days, not counted |") for r in lead["winters"]]
    out += ["", f"- Yes needs a gain of {MARK:+.2f} and a range above zero. No needs a range that stays under {MARK:+.2f}. These marks were set in December 2026."]
    if "wrong_winters" in lead:
        out.append(f"- With our number taken from another winter instead, {lead['wrong_winters_as_good']} of {lead['wrong_winters']} did as well or better. "
                   "For information only.")
    if many:
        out.append("- These winters' public bulletins were already used to check the measure, so this is a second witness on the same winters, not new ones.")
    out += [f"- {check.odds}", "- The measure and the July 2027 tests do not change because of this answer.",
            "- Records also show where people looked and did control work." + ("" if many else " The measure has been on the site since 26 December 2026."),
            "- Fatality-related records were left out, and the days on your list were not counted either way.",
            f"- Readings file {name}. Read once, on {today}.", ""]
    return "\n".join(out)


def existing(root: Path, st: Settings, check: Check = JULY) -> Path | None:
    """The answer already read, unless the fatality list has changed since: that answer must go and be made again."""
    f, r = root / check.folder / "answer.md", root / check.folder / "result.json"
    if not (f.is_file() and r.is_file()):
        return None
    try:
        return f if json.loads(r.read_text())["list"] == exclude.list_hash(st) else None
    except (ValueError, KeyError):
        return None


def answer(root: Path, data: dict[str, pd.DataFrame], st: Settings, file: Path, check: Check = JULY) -> Path:
    winters, name = load(file, check)
    ys = [avalanche_days(data, w.days, st) for w in winters]
    res = {k: judge(winters, [y[k] for y in ys], k, check.need) for k in LINES}
    out = root / check.folder
    out.mkdir(parents=True, exist_ok=True)
    today = dt.date.today()
    (out / "answer.md").write_text(words(res, name, today, check))
    (out / "result.json").write_text(json.dumps({"seasons": check.seasons, "readings": name, "list": exclude.list_hash(st), "read": str(today), "lines": res}, indent=1))
    return out / "answer.md"
