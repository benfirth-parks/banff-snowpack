"""Evolve the settings of the SK38-CCL reading against the recorded avalanches, in the vault (ADR-1025).

Pit stability tests and public bulletins proved too blunt to hone the reading against (tests 21 and 22 of the SK38-CCL accuracy study).
The records say on which days a person triggered a persistent slab, which is what the reading claims to measure. A public file, made in the
cloud from public weather, holds the main model's snow columns at 48 start zones on every second day of each winter, and a plain weather
line. No model runs here. Twelve settings of the SK38-CCL calculation are evolved so that the region's reading ranks the avalanche days of
a winter above its quiet days, with winters hidden in groups, and the result is judged only on winters the evolution never saw, beside
today's reading, the weather line, and a chance check trained on another winter's avalanche days.

The answer and the evolved settings are written in the vault. Nothing leaves it: exporting the settings is a separate step that needs the
owner's own yes, under the export rules of ADR-835 (random start drawn here and never written, three significant figures, one export).
The run is made once; a second call shows the same answer.

Research and decision support only. Not an avalanche forecast.
"""

from __future__ import annotations

import datetime as dt
import hashlib
import json
import math
import secrets
import warnings
from concurrent.futures import ProcessPoolExecutor
from dataclasses import dataclass, field
from pathlib import Path

import numpy as np
import pandas as pd

from snowagent.infoex import exclude
from snowagent.infoex.breaks import _given, is_persistent
from snowagent.infoex.guard import VaultError
from snowagent.infoex.instability import LEAD_DAYS, _day
from snowagent.infoex.second_judge import MONTH, UNKNOWN, Judge
from snowagent.infoex.settings import Settings

FORMAT = 1
FOLDER = "sk38-evolve"
NAMES = ("strength facets", "strength depth hoar", "strength other", "strength by density", "grain facets", "grain depth hoar", "grain by age",
         "crack term power", "stiffness power", "skier load", "weight help", "strength by temperature")
X0 = np.array([0, 0, 0, 0, 0, 0, 0, -2.0, 5.13, 0, 0, 0.0])   # today's SK38-CCL
STEP = np.array([0.5, 0.5, 0.5, 0.5, 0.5, 0.5, 0.3, 0.5, 0.5, 0.4, 0.5, 0.3])
LOW, HIGH = X0 - 3 * STEP, X0 + 3 * STEP
COS, SIN = math.cos(math.radians(38.0)), math.sin(math.radians(38.0))
SKIER_LINE_N_M, CAP, STABLE = 1226.0, 5.0, 9.0
POP, KEEP, GENS = 24, 6, 30
HOLD = 0.03                     # what a move away from today's settings costs the search, per search step squared, averaged over the settings
MIN_WINTERS, MIN_YES, MIN_QUIET = 4, 5, 20
GROUPS = 5
HUMAN_SIZE, ANY_SIZE = 1.5, 2.0
MARK_OWN, MARK_WEATHER = 0.03, 0.02   # gain over today's reading; gain of weather + evolved over weather + today's reading
DRAWS = 2000
LINES = {"human": "a person triggered a persistent slab, size 1.5 or larger", "any": "any persistent slab of size 2 or larger ran"}


# ---------------------------------------------------------------------------------------------------------- the public file

@dataclass
class Columns:
    """Snow columns laid end to end, surface first. ``start``: where each column begins; ``day`` and ``zone``: its row and place in the
    day table; ``season_of_day`` and ``doy``: per day; ``weather``: the plain weather line's inputs per day."""
    a: dict[str, np.ndarray]
    start: np.ndarray
    kabs: np.ndarray
    day: np.ndarray
    zone: np.ndarray
    n_zones: int
    empty_day: np.ndarray
    empty_zone: np.ndarray
    seasons: list[str]
    season_of_day: np.ndarray
    doy: np.ndarray
    weather: np.ndarray
    table: tuple[float, np.ndarray, np.ndarray]
    today: np.ndarray
    pick: dict = field(default_factory=dict)

    @property
    def dates(self) -> list[dt.date]:
        return [dt.date(int(self.seasons[s][:4]), 9, 15) + dt.timedelta(days=int(d)) for s, d in zip(self.season_of_day, self.doy, strict=True)]


def only(c: Columns, winters: list[int]) -> Columns:
    """The same file with the columns of these winters alone, so that a search reads no more than it is scored on. Other days read as unknown."""
    keep = np.isin(c.season_of_day[c.day], winters)
    size = np.diff(np.append(c.start, len(c.a["dz"])))
    layers = np.repeat(keep, size)
    start = np.concatenate([[0], np.cumsum(size[keep])[:-1]]).astype(np.int64) if keep.any() else np.zeros(0, np.int64)
    empty = np.isin(c.season_of_day[c.empty_day], winters)
    return Columns({k: v[layers] for k, v in c.a.items()}, start, start + (c.kabs - c.start)[keep], c.day[keep], c.zone[keep], c.n_zones,
                   c.empty_day[empty], c.empty_zone[empty], c.seasons, c.season_of_day, c.doy, c.weather, c.table, c.today)


LAYER = ("dz", "lage", "tn", "s0", "g", "tau", "sig", "lrho", "rr", "ci", "pp", "sh", "none", "sunk", "cand")


def load(f: Path) -> tuple[Columns, str]:
    if not f.is_file():
        raise VaultError(f"No snow columns file at {f}.")
    try:
        with np.load(f, allow_pickle=False) as z:
            if int(z["format"]) != FORMAT:
                raise VaultError(f"The snow columns file {f.name} is from another version of the tools.")
            a = {k: z[k] for k in LAYER}
            c = Columns(a, z["start"].astype(np.int64), z["kabs"].astype(np.int64), z["day"].astype(np.int64), z["zone"].astype(np.int64), int(z["n_zones"]),
                        z["empty_day"].astype(np.int64), z["empty_zone"].astype(np.int64), [str(s) for s in z["seasons"]], z["season_of_day"].astype(np.int64),
                        z["doy"].astype(np.int64), z["weather"].astype(float), (float(z["peak"]), z["table_u"].astype(float), z["table_c"].astype(float)),
                        np.zeros(0))
    except (ValueError, KeyError, OSError):
        raise VaultError(f"The snow columns file {f.name} could not be read.") from None
    n = len(c.a["dz"])
    if any(len(v) != n for v in c.a.values()) or len(c.start) != len(c.day) or (len(c.start) and c.start[-1] >= n) or c.weather.shape[0] != len(c.doy) \
            or not np.isfinite(c.weather).all():
        raise VaultError(f"The snow columns file {f.name} is damaged.")
    c.today = readings(c, X0)
    return c, hashlib.sha256(f.read_bytes()).hexdigest()[:12]


def _index(c: Columns) -> dict:
    """Where the candidate layers are. Only they are read; the layers above them matter through the slab's stiffness alone."""
    if not c.pick:
        at = np.flatnonzero(c.a["cand"])
        size = np.diff(np.append(c.start, len(c.a["dz"])))
        col = np.repeat(np.arange(len(c.start)), size)[at]
        first = np.searchsorted(at, c.start)
        count = np.diff(np.append(first, len(at)))
        c.pick.update(at=at, col=col, first=np.minimum(first, max(len(at) - 1, 0)), none=count == 0, top=at == c.start[col],
                      a={k: v[at] for k, v in c.a.items()}, rr3=c.a["rr"].astype(float), dzc=c.a["dz"].astype(float) * COS)
    return c.pick


def readings(c: Columns, x: np.ndarray) -> np.ndarray:
    """The region's reading on each day: each zone's lowest value among its buried persistent layers, then the middle zone. No cut-off."""
    ix = _index(c)
    a, at, col = ix["a"], ix["at"], ix["col"]
    table = np.full((len(c.doy), c.n_zones), np.nan)
    table[c.empty_day, c.empty_zone] = STABLE
    if len(at):
        part = np.cbrt(5.07e9) * ix["rr3"] ** (x[8] / 3.0) * ix["dzc"]         # cube root of stiffness x thickness, every layer
        run = np.cumsum(part)
        before = np.concatenate([[0.0], run])[c.start]                           # the sum before each column begins
        above = run[at] - before[col] - part[at]
        above_k = (run[c.kabs] - before - part[c.kabs])[col]
        ci = a["ci"].astype(np.int64)
        sig, tau, rr = a["sig"].astype(float), a["tau"].astype(float), a["rr"].astype(float)
        strength0 = a["s0"] * np.exp(np.asarray(x[:3])[ci] + x[3] * a["lrho"] + x[11] * a["tn"])
        help_ = math.exp(x[10]) * (8.0e-5 * strength0 + np.where(a["pp"], 0.056 + 2.2e-5 * sig, 0.224))
        spare = strength0 + sig * np.where(a["sh"], 0.0, help_) - tau
        spare[a["none"]] = np.nan
        e = 5.07e9 * rr ** x[8]
        e3 = np.cbrt(e)
        grain = a["g"] * np.exp(np.array([x[4], x[5], 0.0])[ci] + x[6] * a["lage"])
        peak, tu, tc = c.table
        with np.errstate(all="ignore"):
            h_all, h_ski = above / e3, (above - above_k) / e3
            wf = 4.6e-9 * (rr * grain * 1e-3 / 0.00125) ** x[7]
            rc = np.sqrt(wf * h_all * e / (1 - 0.2 ** 2)) * (np.sqrt(tau ** 2 + 2 * sig * spare) - tau) / sig
            q = spare * math.pi * h_ski / (2.0 * SKIER_LINE_N_M * math.exp(x[9]) * peak)
            lsk = h_ski * np.interp(np.sqrt(np.clip(1.0 - q, 0.0, 1.0)), tu, tc) / np.sqrt(np.clip(q, 1e-12, None))
            val = np.where(q < 1.0, np.minimum(rc / lsk, CAP), CAP)
        val = np.where(a["sunk"] | ~np.isfinite(spare), np.nan, val)
        val = np.where(spare < 0, 0.0, val)
        val = np.where(ix["top"] | ~np.isfinite(val), STABLE, val)
        low = np.minimum.reduceat(val, ix["first"])
        table[c.day, c.zone] = np.where(ix["none"], STABLE, low)
    else:
        table[c.day, c.zone] = STABLE
    with warnings.catch_warnings():
        warnings.simplefilter("ignore", RuntimeWarning)          # a day with no column at all reads as unknown
        return np.nanmedian(table, axis=1)


# ------------------------------------------------------------------------------------------------------------- the records

def human(trigger) -> bool:
    """A person or their machine set it off: skier, rider, snowmobile, on foot; accidental, remote or a ski cut. Not natural, explosive or cornice."""
    if not isinstance(trigger, str):
        return False
    s = trigger.strip().lower()
    return s[:1] in ("s", "m") or any(w in s for w in ("human", "skier", "rider", "person", "foot"))


def avalanche_days(data: dict[str, pd.DataFrame], days: list[dt.date], st: Settings) -> dict[str, np.ndarray]:
    """Per line and day: 1 avalanche day, 0 quiet day, -1 unknown, as the second judge reads them (ADR-960): a day is matched to avalanches on it
    and the next day; a day whose window touches the fatality list is unknown; a day is quiet only when somebody looked and nothing persistent
    and nothing of unknown kind ran."""
    listed = [(e.first, e.last) for e in exclude.require_list(st)]
    ran: dict[str, set] = {k: set() for k in LINES}
    unsure, looked, anything = set(), set(), set()
    for df in data.values():
        if "date_local" in df:
            looked |= {d for d in df["date_local"] if _given(d)}
    for r in data.get("avalanche", pd.DataFrame()).to_dict("records"):
        d = _day(r)
        if d is None:
            continue
        looked.add(d)
        size = float(r["size"]) if _given(r.get("size")) else None
        if is_persistent(r):
            anything.add(d)
            if size is None:
                unsure.add(d)
                continue
            if size >= ANY_SIZE:
                ran["any"].add(d)
            if size >= HUMAN_SIZE and human(r.get("trigger")):
                ran["human"].add(d)
        elif not _given(r.get("character")) and (size is None or size >= HUMAN_SIZE):
            unsure.add(d)
    out = {k: np.full(len(days), UNKNOWN) for k in LINES}
    for i, d in enumerate(days):
        window = [d + dt.timedelta(days=k) for k in range(LEAD_DAYS + 1)]
        if any(a <= w <= b for w in window for a, b in listed):
            continue
        for k in LINES:
            if any(w in ran[k] for w in window):
                out[k][i] = 1
            elif all(w in looked and w not in unsure and w not in anything for w in window):
                out[k][i] = 0
    return out


# --------------------------------------------------------------------------------------------------------------- scoring

def _auc(x: np.ndarray, y: np.ndarray) -> float:
    a, b = x[y == 1], x[y == 0]
    if not len(a) or not len(b):
        return float("nan")
    d = a[:, None] - b[None]
    return float(((d > 0) + 0.5 * (d == 0)).mean())


def score(x: np.ndarray, y: np.ndarray, season: np.ndarray, winters) -> float:
    """How often an avalanche day ranks above a quiet day of the same winter, averaged over winters. ``x``: higher = less stable."""
    return float(np.nanmean([_auc(x[season == w], y[season == w]) for w in winters]))


def usable(y: np.ndarray, season: np.ndarray) -> list[int]:
    return [int(w) for w in np.unique(season) if (y[season == w] == 1).sum() >= MIN_YES and (y[season == w] == 0).sum() >= MIN_QUIET]


def evolve(c: Columns, y: np.ndarray, winters: list[int], seed: int, gens: int | None = None) -> tuple[list[np.ndarray], float]:
    """The best few settings found, best first, and the best one's score. The search is held close to today's settings (``HOLD``): on invented
    records a free search often ended below today's reading on winters it had not seen."""
    gens = GENS if gens is None else gens
    rng = np.random.default_rng(seed)
    c = only(c, winters)

    def fit(x):
        return score(-readings(c, x), y, c.season_of_day, winters) - HOLD * float(np.mean(((x - X0) / STEP) ** 2))

    pop = [X0.copy()] + [np.clip(X0 + rng.normal(0, 1, 12) * STEP, LOW, HIGH) for _ in range(POP - 1)]
    f = [fit(x) for x in pop]
    for n in range(gens):
        order = np.argsort(f)[::-1][:KEEP]
        best, bf = [pop[i] for i in order], [f[i] for i in order]
        width = 1.0 - 0.7 * n / max(gens - 1, 1)
        kids = []
        for _ in range(POP - KEEP):
            i, j = rng.choice(KEEP, 2, replace=False)
            kid = np.where(rng.random(12) < 0.5, best[i], best[j]) + rng.normal(0, 1, 12) * STEP * 0.35 * width * (rng.random(12) < 0.5)
            kids.append(np.clip(kid, LOW, HIGH))
        pop, f = best + kids, bf + [fit(x) for x in kids]
    order = np.argsort(f)[::-1][:KEEP]
    return [pop[i] for i in order], float(f[order[0]])


def together(c: Columns, best: list[np.ndarray], winters: list[int]) -> np.ndarray:
    """One number per day from the best few settings: each one's reading ranked inside its winter (1 = least stable), then averaged."""
    c = only(c, winters)
    return np.mean([_rank_in_winter(-readings(c, x), c.season_of_day) for x in best], axis=0)


def weather_line(c: Columns, y: np.ndarray, hidden: list[int], extra: np.ndarray | None = None) -> np.ndarray:
    """The plain weather line (optionally with a reading beside it), fitted on the days of the other winters: a ridge fit of avalanche day or not."""
    feats = c.weather if extra is None else np.column_stack([c.weather, extra])
    train = ~np.isin(c.season_of_day, hidden) & (y != UNKNOWN)
    mu, sd = feats[train].mean(0), feats[train].std(0) + 1e-9
    z = (feats - mu) / sd
    a = np.column_stack([z[train], np.ones(train.sum())])
    w = np.linalg.solve(a.T @ a + 1.0 * np.eye(a.shape[1]), a.T @ (y[train] == 1).astype(float))
    return np.column_stack([z, np.ones(len(z))]) @ w


def _rank_in_winter(v: np.ndarray, season: np.ndarray) -> np.ndarray:
    out = np.full(len(v), np.nan)
    for w in np.unique(season):
        m = (season == w) & np.isfinite(v)
        out[m] = np.argsort(np.argsort(v[m])) / max(m.sum() - 1, 1)
    return out


def _job(args) -> tuple[list[int], np.ndarray, np.ndarray, list[float]]:
    c, y, y_chance, hidden, winters, seed, gens = args
    train = [w for w in winters if w not in hidden]
    best, _ = evolve(c, y, train, seed, gens)
    luck, _ = evolve(c, y_chance, train, seed + 1, gens)
    return hidden, together(c, best, hidden), together(c, luck, hidden), [float(v) for v in best[0]]


def chance_labels(c: Columns, y: np.ndarray, winters: list[int]) -> np.ndarray:
    """Each winter given the next usable winter's avalanche days, by day of winter."""
    out = np.full(len(y), UNKNOWN)
    for i, w in enumerate(winters):
        other = winters[(i + 1) % len(winters)]
        at = {int(d): int(v) for d, v in zip(c.doy[c.season_of_day == other], y[c.season_of_day == other], strict=True)}
        m = np.flatnonzero(c.season_of_day == w)
        out[m] = [at.get(int(d), UNKNOWN) for d in c.doy[m]]
    return out


def judge(c: Columns, y: np.ndarray, seed: int, gens: int | None = None, workers: int = 1) -> dict:
    """Evolve with groups of winters hidden in turn and score the hidden winters only."""
    winters = usable(y, c.season_of_day)
    res = {"avalanche_days": int((y == 1).sum()), "quiet_days": int((y == 0).sum()), "winters": [c.seasons[w] for w in winters]}
    if len(winters) < MIN_WINTERS:
        return res | {"answer": "too few records"}
    groups = [winters[k::min(GROUPS, len(winters))] for k in range(min(GROUPS, len(winters)))]
    y_chance = chance_labels(c, y, winters)
    jobs = [(c, y, y_chance, g, winters, seed + 10 * k, gens) for k, g in enumerate(groups)]
    if workers > 1:
        with ProcessPoolExecutor(workers) as pool:
            done = list(pool.map(_job, jobs))
    else:
        done = [_job(j) for j in jobs]
    n = len(y)
    today_rank = _rank_in_winter(-c.today, c.season_of_day)
    evolved, chance, wx, wx_ev, wx_td, wx_ch = (np.full(n, np.nan) for _ in range(6))
    settings = []
    for hidden, ev, ch, x in done:
        m = np.isin(c.season_of_day, hidden)
        evolved[m], chance[m] = ev[m], ch[m]
        wx[m] = weather_line(c, y, hidden)[m]
        wx_ev[m] = weather_line(c, y, hidden, np.where(m, ev, today_rank))[m]   # fitted with today's reading beside weather, read with the evolved one
        wx_td[m] = weather_line(c, y, hidden, today_rank)[m]
        wx_ch[m] = weather_line(c, y, hidden, np.where(m, ch, today_rank))[m]
        settings.append(x)
    lines = {"today": -c.today, "evolved": evolved, "chance": chance, "weather": wx, "weather + evolved": wx_ev, "weather + today": wx_td,
             "weather + chance": wx_ch}
    per = {k: {c.seasons[w]: _auc(v[c.season_of_day == w], y[c.season_of_day == w]) for w in winters} for k, v in lines.items()}
    mean = {k: float(np.mean(list(v.values()))) for k, v in per.items()}

    def gain(a: str, b: str) -> dict:
        draws = []
        for k, w in enumerate(winters):
            m = c.season_of_day == w
            draws.append(Judge(y[m], c.doy[m]).redrawn(lines[a][m], lines[b][m], MONTH, DRAWS, seed=1025 + k))
        low, high = np.nanpercentile(np.nanmean(draws, 0), [5, 95])
        return {"gain": mean[a] - mean[b], "range": [float(low), float(high)], "winters_ahead": int(sum(per[a][s] > per[b][s] for s in per[a]))}

    own, adds, luck = gain("evolved", "today"), gain("weather + evolved", "weather + today"), gain("weather + evolved", "weather + chance")
    passed = own["gain"] >= MARK_OWN and own["range"][0] > 0 and adds["gain"] >= MARK_WEATHER and adds["range"][0] > 0 and luck["range"][0] > 0
    failed = own["range"][1] < MARK_OWN or adds["range"][1] < MARK_WEATHER
    return res | {"answer": "yes" if passed else "no" if failed else "can't tell", "scores": mean, "by_winter": per, "over_today": own,
                  "adds_beside_weather": adds, "over_chance_beside_weather": luck, "chance_adds_beside_weather": gain("weather + chance", "weather + today"), "chance_over_today": gain("chance", "today"), "today_adds_to_weather": gain("weather + today", "weather"),
                  "spread": [float(v) for v in (np.std(settings, 0) / STEP)]}


# ------------------------------------------------------------------------------------------------------------- the answer

ANSWER = {
    "yes": "Yes. An evolved SK38-CCL picked out your avalanche days better than today's reading on winters it never saw, and added to weather.",
    "no": "No. Evolving the settings did not give a reading that beats today's and adds to weather on winters it never saw.",
    "can't tell": "Can't tell. The recorded avalanches did not settle it either way.",
    "too few records": f"Too few records: fewer than {MIN_WINTERS} winters with at least {MIN_YES} avalanche days and {MIN_QUIET} quiet days.",
}


def _pm(g: dict) -> str:
    return f"{g['gain']:+.3f} ({g['range'][0]:+.3f} to {g['range'][1]:+.3f})"


def words(res: dict[str, dict], lead: str, name: str, today: dt.date) -> str:
    r = res[lead]
    out = ["# Can SK38-CCL be evolved to pick out your avalanche days?", "",
           "Research and decision support only, not an avalanche forecast. This answer stays in the vault. It is for you: nobody will ask for it.", "",
           f"**{ANSWER[r['answer']]}**", "", f"Avalanche day here: {LINES[lead]}, that day or the next. "
           f"{r['avalanche_days']} avalanche days and {r['quiet_days']} quiet days in {len(r['winters'])} winters that had enough of both.", ""]
    if "scores" in r:
        s = r["scores"]
        out += ["Score: how often an avalanche day ranks above a quiet day of the same winter (0.50 = coin toss, 1.00 = always). Every number is from winters "
                "the evolution did not see.", "", "| Reading | Score |", "|---|---|",
                f"| Today's SK38-CCL | {s['today']:.3f} |", f"| Evolved SK38-CCL | {s['evolved']:.3f} |", f"| Weather alone | {s['weather']:.3f} |",
                f"| Weather + today's SK38-CCL | {s['weather + today']:.3f} |", f"| Weather + evolved SK38-CCL | {s['weather + evolved']:.3f} |",
                f"| Chance check (evolved on another winter's avalanche days) | {s['chance']:.3f} |",
                f"| Weather + the chance check | {s['weather + chance']:.3f} |", "",
                f"- Evolved over today's: {_pm(r['over_today'])}, ahead in {r['over_today']['winters_ahead']} of {len(r['winters'])} winters. "
                f"Needed: {MARK_OWN:+.2f} with the range above zero.",
                f"- Weather + evolved over weather + today's: {_pm(r['adds_beside_weather'])}. Needed: {MARK_WEATHER:+.2f} with the range above zero.",
                f"- Chance check: weather + evolved over weather + the chance version: {_pm(r['over_chance_beside_weather'])}. Needed: the range above zero. "
                f"(The chance version over today's reading, for information: {_pm(r['chance_over_today'])}.)",
                f"- For information, weather + today's reading over weather: {_pm(r['today_adds_to_weather'])}.",
                f"- How far the groups' evolved settings disagree, in search steps (under 1 is steady): {' '.join(f'{v:.1f}' for v in r['spread'])}."]
    other = next(k for k in LINES if k != lead)
    if "scores" in res.get(other, {}):
        o = res[other]
        out += ["", f"Beside it, for information, with an avalanche day meaning {LINES[other]}: evolved over today's {_pm(o['over_today'])}, "
                f"weather + evolved over weather + today's {_pm(o['adds_beside_weather'])}, answer: {o['answer']}."]
    out += ["", "- The marks were set on 1 January 2027, before any real record was read.",
            "- On invented records this tool never said yes where nothing was planted, and it confirmed gains of about 0.07 and more. "
            "A no or a can't tell does not rule out a smaller gain.",
            "- The evolved settings are in settings.json in this folder. They stay in the vault unless you decide to export them; that is a separate step.",
            "- Records also show where people looked and did control work, so a quiet day is only as quiet as the looking was.",
            "- Fatality-related records were left out, and the days on your list were not counted either way.",
            f"- Snow columns file {name}. Run once, on {today}.", ""]
    return "\n".join(out)


def existing(root: Path, st: Settings) -> Path | None:
    f, r = root / FOLDER / "answer.md", root / FOLDER / "result.json"
    if not (f.is_file() and r.is_file()):
        return None
    try:
        return f if json.loads(r.read_text())["list"] == exclude.list_hash(st) else None
    except (ValueError, KeyError):
        return None


def answer(root: Path, data: dict[str, pd.DataFrame], st: Settings, file: Path, workers: int = 1, gens: int | None = None,
           seed: int | None = None) -> Path:
    c, name = load(file)
    ys = avalanche_days(data, c.dates, st)
    seed = secrets.randbits(32) if seed is None else seed   # drawn here, never written
    lead = "human" if len(usable(ys["human"], c.season_of_day)) >= MIN_WINTERS else "any"
    res = {k: judge(c, ys[k], seed + (0 if k == lead else 7), gens, workers) for k in (lead, *(k for k in LINES if k != lead))}
    out = root / FOLDER
    out.mkdir(parents=True, exist_ok=True)
    today = dt.date.today()
    if "scores" in res[lead]:
        x = evolve(c, ys[lead], usable(ys[lead], c.season_of_day), seed + 99, gens)[0][0]
        (out / "settings.json").write_text(json.dumps({"line": lead, "names": NAMES, "start": X0.tolist(),
                                                       "evolved": [float(f"{v:.3g}") for v in x], "columns": name}, indent=1))
    (out / "answer.md").write_text(words(res, lead, name, today))
    (out / "result.json").write_text(json.dumps({"columns": name, "list": exclude.list_hash(st), "read": str(today), "lead": lead, "lines": res}, indent=1))
    return out / "answer.md"


def export(root: Path, out: Path) -> Path:
    """Copy the evolved settings out of the vault, once, and only after a "yes". Twelve rounded numbers: no record, score, count or date."""
    folder = root / FOLDER
    try:
        res, kept = json.loads((folder / "result.json").read_text()), json.loads((folder / "settings.json").read_text())
    except (OSError, ValueError):
        raise VaultError("There is nothing to export: run sk38-evolve first.") from None
    if res["lines"][res["lead"]].get("answer") != "yes":
        raise VaultError("Nothing is exported: the answer was not yes, so the evolved settings are not shown to be better than today's.")
    if (folder / "exported.json").is_file():
        raise VaultError("The settings were exported once already. They are exported once only.")
    values = [float(f"{float(v):.3g}") for v in kept["evolved"]]
    if len(values) != len(NAMES) or not all(math.isfinite(v) and lo <= v <= hi for v, lo, hi in zip(values, LOW, HIGH, strict=True)):
        raise VaultError("The stored settings are not twelve values inside the search's limits; nothing is exported.")
    out.write_text(json.dumps({"format": FORMAT, "what": "SK38-CCL settings evolved in the vault (ADR-1025)", "names": list(NAMES), "start": X0.tolist(),
                               "evolved": values, "columns": kept["columns"]}, indent=1) + "\n")
    (folder / "exported.json").write_text(json.dumps({"on": str(dt.date.today())}) + "\n")
    return out
