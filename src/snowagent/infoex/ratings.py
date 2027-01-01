"""Our instability readings against the operation's own hazard ratings, in the vault, once (ADR-1026).

The public bulletin is a blunt ruler and every free one has been used. The operation's own assessments are finer: a danger rating per
elevation band, written twice a day, and for each avalanche problem its sensitivity, distribution and expected size. A public file, made in
the cloud from public weather, holds three readings for every second day of the winters 2012-13 to 2025-26 (SK38-CCL across the alpine
start zones, the locked persistent and deep slab measure, a size reading) and the inputs of a fuller weather line. No model runs here.

For each reading the question is whether it helps weather put a winter's days in the order the forecasters rated them. The weather line is
fitted on the other winters only. A chance version uses the reading of the next winter on the same day of winter. The answer is written in
the vault, is read once, and is shown only with ``--show``. Nothing leaves the vault.

2026-27 is not read: the readings file stops in April 2026 and a file that goes further is refused.

Research and decision support only. Not an avalanche forecast.
"""

from __future__ import annotations

import datetime as dt
import hashlib
import json
import zipfile
from dataclasses import dataclass
from pathlib import Path

import numpy as np
import pandas as pd

from snowagent.infoex import exclude
from snowagent.infoex.guard import VaultError
from snowagent.infoex.settings import Settings
from snowagent.infoex.terms import hazard_rating, likelihood, problem_kind

FORMAT = 1
FOLDER = "hazard-ratings"
READINGS = {"sk38": "SK38-CCL across the alpine start zones", "slab": "Persistent and deep slab measure", "size": "Size reading (depth of the weakest layer)"}
RULERS = {"rating": "alpine hazard rating", "likelihood": "persistent problem: how likely (sensitivity and distribution)",
          "size": "persistent problem: expected size"}
LEAD = "rating"
LAST_SEASON = "2025-2026"      # 2026-27 is the blind test winter
LATER = ("2022-2023", "2023-2024", "2024-2025", "2025-2026")   # winters whose public bulletins the readings' designs never saw
LATER_NEED = 2
MIN_DAYS, MIN_WINTERS = 20, 4
MARK = 0.02
MIN_WEATHER = 0.60             # ratings that weather cannot order at all were probably not read properly
AHEAD = 2 / 3                  # share of the winters in which weather + reading must beat weather
DRAWS, SEED, BLOCK = 2000, 1026, 28
RIDGE = 1.0


# ---------------------------------------------------------------------------------------------------------- the public file

@dataclass
class Readings:
    seasons: list[str]
    season_of_day: np.ndarray
    doy: np.ndarray            # days since 15 September
    weather: np.ndarray        # days x inputs of the fuller weather line
    values: dict[str, np.ndarray]

    @property
    def dates(self) -> list[dt.date]:
        return [dt.date(int(self.seasons[s][:4]), 9, 15) + dt.timedelta(days=int(d)) for s, d in zip(self.season_of_day, self.doy, strict=True)]


def load(f: Path) -> tuple[Readings, str]:
    if not f.is_file():
        raise VaultError(f"No readings file at {f}.")
    try:
        with np.load(f, allow_pickle=False) as z:
            if int(z["format"]) != FORMAT:
                raise VaultError(f"The readings file {f.name} is from another version of the tools.")
            r = Readings([str(s) for s in z["seasons"]], z["season_of_day"].astype(np.int64), z["doy"].astype(np.int64), z["weather"].astype(float),
                         {k: z[k].astype(float) for k in READINGS})
    except (ValueError, KeyError, OSError, EOFError, zipfile.BadZipFile):
        raise VaultError(f"The readings file {f.name} could not be read.") from None
    n = len(r.doy)
    if r.weather.ndim != 2 or len(r.weather) != n or len(r.season_of_day) != n or any(v.shape != (n,) or not np.isfinite(v).all() for v in r.values.values()) \
            or not np.isfinite(r.weather).all() or (n and not 0 <= r.season_of_day.min() <= r.season_of_day.max() < len(r.seasons)):
        raise VaultError(f"The readings file {f.name} is damaged.")
    if any(s > LAST_SEASON for s in r.seasons):
        raise VaultError("This readings file goes past the winter 2025-26. The winter 2026-27 is not read by this check.")
    return r, hashlib.sha256(f.read_bytes()).hexdigest()[:12]


# ------------------------------------------------------------------------------------------------------------- the records

def _alpine(band) -> bool:
    return isinstance(band, str) and band.strip().lower().startswith("alp")


def _given(v) -> bool:
    return v is not None and not (isinstance(v, float) and np.isnan(v))


def rated_days(data: dict[str, pd.DataFrame], days: list[dt.date], st: Settings) -> dict[str, np.ndarray]:
    """Per ruler and day: the forecasters' value, or nan when unknown. ``data`` has passed the fatality list; a listed day is unknown on
    every ruler, whatever place the entry names.

    rating: the day's alpine danger ratings averaged (morning and afternoon, every area). Files with no band at all count as one band.
    likelihood: the highest rank among the day's persistent and deep persistent problems in the alpine; a day assessed without one is 0;
    a winter that names no problem at all is unknown. size: the largest expected size among those problems; unknown without one."""
    listed = [(e.first, e.last) for e in exclude.require_list(st)]
    rate: dict[dt.date, list[float]] = {}
    plain: dict[dt.date, list[float]] = {}
    frames = [data.get("rating", pd.DataFrame()), data.get("hazard", pd.DataFrame())]
    for df in frames:
        if "rating" not in df:
            continue
        for r in df.to_dict("records"):
            v = r["rating"] if isinstance(r["rating"], (int, float)) else hazard_rating(r["rating"])
            if not _given(v) or not _given(r.get("date_local")):
                continue
            band = r.get("elev_band")
            (rate if _alpine(band) else plain if not _given(band) else {}).setdefault(r["date_local"], []).append(float(v))
    rate = rate or plain
    lik: dict[dt.date, list[float]] = {}
    size: dict[dt.date, list[float]] = {}
    assessed, unsure, named = set(), set(), set()
    for r in frames[1].to_dict("records") if "problem" in frames[1] else []:
        d, band = r.get("date_local"), r.get("elev_band")
        if not _given(d):
            continue
        assessed.add(d)
        kind = problem_kind(r["problem"]) if _given(r.get("problem")) else None
        if kind is not None:
            named.add(dt.date(d.year if d.month >= 9 else d.year - 1, 9, 1))
        if kind not in ("persistent", "deep persistent") or not (_alpine(band) or not _given(band)):
            continue
        v = likelihood(r["likelihood"]) if _given(r.get("likelihood")) else None
        v = v if v is not None else r.get("likelihood_rank")
        (lik.setdefault(d, []).append(float(v)) if _given(v) else unsure.add(d))
        s = [float(r[k]) for k in ("size", "size_min", "size_max") if _given(r.get(k))]
        if s:
            size.setdefault(d, []).append(sum(s) / len(s))
    out = {k: np.full(len(days), np.nan) for k in RULERS}
    for i, d in enumerate(days):
        if any(a <= d <= b for a, b in listed):
            continue
        if d in rate:
            out["rating"][i] = float(np.mean(rate[d]))
        if d in lik:
            out["likelihood"][i] = max(lik[d])
        elif d in assessed and d not in unsure and dt.date(d.year if d.month >= 9 else d.year - 1, 9, 1) in named:
            out["likelihood"][i] = 0.0
        if d in size:
            out["size"][i] = max(size[d])
    return out


# --------------------------------------------------------------------------------------------------------------- scoring

class Ordered:
    """One winter: over every pair of days rated differently, how often the day rated higher has the higher reading."""

    def __init__(self, y: np.ndarray, doy: np.ndarray):
        self.known = np.isfinite(y)
        v = np.where(self.known, y, -np.inf)
        self.pairs = ((v[:, None] > v[None]) & self.known[None]).astype(float)
        self.doy = doy
        self.levels = len(np.unique(y[self.known]))

    @property
    def enough(self) -> bool:
        return int(self.known.sum()) >= MIN_DAYS and self.levels >= 2

    @staticmethod
    def _wins(x: np.ndarray) -> np.ndarray:
        d = x[:, None] - x[None]
        return (d > 0) + 0.5 * (d == 0)

    def score(self, x: np.ndarray) -> float:
        return float((self.pairs * self._wins(x)).sum() / self.pairs.sum())

    def redrawn(self, ours: np.ndarray, base: np.ndarray, draws: int = DRAWS, seed: int = SEED) -> np.ndarray:
        """The gain of ``ours`` over ``base`` with 28-day blocks of days redrawn; a draw with no pair left is nan."""
        blocks, at = np.unique(self.doy[self.known] // BLOCK, return_inverse=True)
        n = len(blocks)
        times = np.random.default_rng(seed).multinomial(n, np.full(n, 1 / n), size=draws).astype(float)
        t = np.zeros((draws, len(self.doy)))
        t[:, self.known] = times[:, at]
        diff = self.pairs * (self._wins(ours) - self._wins(base))
        total = ((t @ self.pairs) * t).sum(1)
        return np.where(total > 0, ((t @ diff) * t).sum(1) / np.maximum(total, 1), np.nan)


def rank_in_winter(v: np.ndarray, season: np.ndarray) -> np.ndarray:
    out = np.zeros(len(v))
    for w in np.unique(season):
        m = season == w
        out[m] = np.argsort(np.argsort(v[m], kind="stable"), kind="stable") / max(m.sum() - 1, 1)
    return out


def weather_line(weather: np.ndarray, y: np.ndarray, season: np.ndarray, hidden: int, extra: np.ndarray | None = None) -> np.ndarray:
    """A ridge fit of the forecasters' value on the weather inputs (optionally with a reading beside them), on the days of the other winters."""
    feats = weather if extra is None else np.column_stack([weather, extra])
    train = (season != hidden) & np.isfinite(y)
    mu, sd = feats[train].mean(0), feats[train].std(0) + 1e-9
    z = (feats - mu) / sd
    a = np.column_stack([z[train], np.ones(train.sum())])
    w = np.linalg.solve(a.T @ a + RIDGE * np.eye(a.shape[1]), a.T @ y[train])
    return np.column_stack([z, np.ones(len(z))]) @ w


def other_winter(v: np.ndarray, season: np.ndarray, doy: np.ndarray, winters: list[int]) -> np.ndarray:
    """Each winter given the next counted winter's reading, by day of winter."""
    out = v.copy()
    for i, w in enumerate(winters):
        o = season == winters[(i + 1) % len(winters)]
        out[season == w] = np.interp(doy[season == w], doy[o], v[o])
    return out


def verdict(gain: float, low: float, high: float, chance: float, later: float | None, weather: float = 1.0, ahead: float = 1.0) -> str:
    """The rule of the test card of 1 January 2027 with its one revision (note 2): the last two conditions."""
    if gain >= MARK and low > 0 and chance < gain / 2 and later is not None and later > 0 and weather >= MIN_WEATHER and ahead >= AHEAD - 1e-9:
        return "yes"
    return "no" if high < MARK else "can't tell"


def judge(r: Readings, x: np.ndarray, y: np.ndarray, draws: int = DRAWS) -> dict:
    """One reading on one ruler: does weather + reading order the days of hidden winters better than weather alone?"""
    season = r.season_of_day
    ord_ = {int(w): Ordered(y[season == w], r.doy[season == w]) for w in np.unique(season)}
    winters = [w for w, o in ord_.items() if o.enough]
    res = {"rated_days": int(np.isfinite(y).sum()), "winters": [r.seasons[w] for w in winters]}
    if len(winters) < MIN_WINTERS:
        return res | {"answer": "too few records"}
    use = np.isin(season, winters)
    y = np.where(use, y, np.nan)
    rank, chance = rank_in_winter(x, season), rank_in_winter(other_winter(x, season, r.doy, winters), season)
    per, redrawn = [], []
    for k, w in enumerate(winters):
        m, o = season == w, ord_[w]
        base = weather_line(r.weather, y, season, w)[m]
        with_ = weather_line(r.weather, y, season, w, rank)[m]
        luck = weather_line(r.weather, y, season, w, chance)[m]
        row = {"season": r.seasons[w], "alone": o.score(x[m]), "weather": o.score(base), "with": o.score(with_), "chance": o.score(luck)}
        per.append(row)
        redrawn.append(o.redrawn(with_, base, draws, seed=SEED + k))
    mean = {k: float(np.mean([p[k] for p in per])) for k in ("alone", "weather", "with", "chance")}
    gain = mean["with"] - mean["weather"]
    low, high = np.nanpercentile(np.nanmean(redrawn, 0), [5, 95])
    late = [p["with"] - p["weather"] for p in per if p["season"] in LATER]
    later = float(np.mean(late)) if len(late) >= LATER_NEED else None
    luck = mean["chance"] - mean["weather"]
    ahead = int(sum(p["with"] > p["weather"] for p in per))
    return res | {"answer": verdict(gain, float(low), float(high), luck, later, mean["weather"], ahead / len(per)), "scores": mean, "gain": gain, "range": [float(low), float(high)],
                  "chance_gain": luck, "later_gain": later, "later_winters": len(late),
                  "winters_ahead": ahead, "by_winter": per}


# ------------------------------------------------------------------------------------------------------------- the answer

ANSWER = {
    "yes": "Yes: it helped weather put the days in the order your forecasters rated them.",
    "no": "No: it added nothing useful to weather.",
    "can't tell": "Can't tell: the ratings did not settle it either way.",
    "too few records": f"Too few records: fewer than {MIN_WINTERS} winters with {MIN_DAYS} rated days and two different ratings.",
}


def words(res: dict[str, dict[str, dict]], name: str, today: dt.date) -> str:
    out = ["# Do our readings follow your own hazard ratings (2012-13 to 2025-26)?", "",
           "Research and decision support only, not an avalanche forecast. This answer stays in the vault. It is for you: nobody will ask for it.", "",
           "One answer for each reading, judged on the alpine hazard rating:", ""]
    out += [f"- **{READINGS[k]}. {ANSWER[res[LEAD][k]['answer']]}**" for k in READINGS]
    out += ["", "Score: inside one winter, over every pair of days you rated differently, how often the day rated higher also had the higher reading "
            "(0.50 = coin toss, 1.00 = always). The weather line is fitted on the other winters only.", ""]
    for ruler, title in RULERS.items():
        rows, weak = res[ruler], False
        first = next(iter(rows.values()))
        out += [f"## Ruler: {title}" + (" (this one carries the answers)" if ruler == LEAD else " (for information)"), "",
                f"{first['rated_days']} days with a value, {len(first['winters'])} winters counted.", ""]
        if "scores" not in first:
            out += ["Too few records on this ruler.", ""]
            continue
        out += ["| Reading | Alone | Weather | Weather + reading | Gain | 90% range | Chance version gains | Later winters gain | Winters ahead | Answer |",
                "|---|---|---|---|---|---|---|---|---|---|"]
        for k, r in rows.items():
            s = r["scores"]
            later = "too few" if r["later_gain"] is None else f"{r['later_gain']:+.3f}"
            weak = weak or s["weather"] < MIN_WEATHER
            out.append(f"| {READINGS[k]} | {s['alone']:.3f} | {s['weather']:.3f} | {s['with']:.3f} | {r['gain']:+.3f} | {r['range'][0]:+.3f} to {r['range'][1]:+.3f} "
                       f"| {r['chance_gain']:+.3f} | {later} | {r['winters_ahead']} of {len(r['winters'])} | {r['answer'] if ruler == LEAD else 'not judged'} |")
        out.append("")
        if weak and ruler == LEAD:
            out += [f"**Weather alone scored under {MIN_WEATHER:.2f} on this ruler. Ratings normally follow weather, so the rating columns may not have been read properly: "
                    "check them with `--columns` before trusting anything on this page.**", ""]
    out += [f"- Yes needs a gain of {MARK:+.2f} or more, a range above zero, a chance version that gains less than half as much, a gain above zero in the "
            f"winters 2022-23 to 2025-26 by themselves, weather + reading ahead in at least two thirds of the winters, and a weather line that itself scores {MIN_WEATHER:.2f} or more. No needs a range that stays under {MARK:+.2f}. These marks were set on 1 January 2027, before any real record was read.",
            "- The chance version is the same reading taken from the next winter on the same day of winter.",
            "- \"Alone\" is the reading by itself. A reading can score well alone and still add nothing, because weather already says the same.",
            "- The winter 2026-27 was not read. The July 2027 tests do not change because of this answer.",
            "- A rating is the forecasters' judgement, not a count of avalanches. This shows agreement with them, not that either side is right.",
            "- Fatality-related records were left out, and the days on your list were not counted.",
            f"- Readings file {name}. Read once, on {today}.", ""]
    return "\n".join(out)


def existing(root: Path, st: Settings) -> Path | None:
    """The answer already read, unless the fatality list has changed since: that answer must go and be made again."""
    f, r = root / FOLDER / "answer.md", root / FOLDER / "result.json"
    if not (f.is_file() and r.is_file()):
        return None
    try:
        return f if json.loads(r.read_text())["list"] == exclude.list_hash(st) else None
    except (ValueError, KeyError):
        return None


def answer(root: Path, data: dict[str, pd.DataFrame], st: Settings, file: Path) -> Path:
    r, name = load(file)
    ys = rated_days(data, r.dates, st)
    res = {ruler: {k: judge(r, x, ys[ruler]) for k, x in r.values.items()} for ruler in RULERS}
    out = root / FOLDER
    out.mkdir(parents=True, exist_ok=True)
    today = dt.date.today()
    (out / "answer.md").write_text(words(res, name, today))
    (out / "result.json").write_text(json.dumps({"readings": name, "list": exclude.list_hash(st), "read": str(today), "rulers": res}, indent=1))
    return out / "answer.md"
