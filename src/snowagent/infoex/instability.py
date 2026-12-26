"""Refit the instability measure's layer numbers on the owner's avalanche days (ADR-886). A separate version, called "vault refit".

The version fixed on 25 December 2026 for one test in July 2027 (ADR-882) is not touched: its learned Swiss numbers are only the starting point.
``infoex-instability-pack.npz`` (public) says what several hundred possible sets of layer numbers give on every day of ten past winters. The
records only decide how much each set counts, sets near the Swiss numbers starting ahead, and the refit is their weighted average. No model runs here.

Every winter is judged by a fit that never saw it, against plain weather and against the Swiss numbers. The answer is written in the vault and
shown only with ``--show``. Nothing leaves the vault, and there is no command to copy the refitted numbers out.

Research and decision support only. Not an avalanche forecast.
"""

from __future__ import annotations

import datetime as dt
import json
from collections.abc import Callable
from dataclasses import dataclass
from pathlib import Path

import numpy as np
import pandas as pd

from snowagent.infoex import exclude
from snowagent.infoex.breaks import THICK_CM, _given, is_persistent
from snowagent.infoex.guard import VaultError
from snowagent.infoex.settings import Settings
from snowagent.infoex.terms import problem_kind

FORMAT = 1
FILE = "infoex-instability-pack.npz"
LAST_WINTER = 2021   # 2021-22; anything later must not be in the file
LEAD_DAYS = 1        # the number of day d is matched to avalanches on d and d+1, as in the other checks
MIN_SIZE = 2.0
MIN_DAYS, MIN_WINTERS, MIN_PER_WINTER = 30, 5, 3
MARK = 0.02          # smallest gain that counts
RIDGE = 10.0         # as in the fixed version (sklearn's C = 0.1)
TRUST = 2.0          # how much the records count against the starting numbers; chosen on invented records only
START = 3.0          # head start of the Swiss numbers over the farthest set, on the same scale
DRAWS, SEED = 1000, 886
NOT_SCORED = -1
VERSIONS = ("weather", "swiss", "refit", "swiss_held", "refit_held")


@dataclass
class Pack:
    winter: np.ndarray   # first year of each day's winter
    doy: np.ndarray      # days since 15 September
    wx: np.ndarray
    number: np.ndarray   # sets x days; row 0 is the Swiss numbers
    held: np.ndarray     # the same at the held-back spots
    credit: np.ndarray   # sets x days x thickness steps, NaN where a day has no layer to compare
    bins_cm: np.ndarray
    close: np.ndarray    # 1 = the Swiss numbers, 0 = far from them
    sets: np.ndarray
    signs: list[str]
    ranges: np.ndarray

    @property
    def dates(self) -> list[dt.date]:
        return [dt.date(int(w), 9, 15) + dt.timedelta(days=int(d)) for w, d in zip(self.winter, self.doy, strict=True)]


def load(f: Path) -> Pack:
    if not f.is_file():
        raise VaultError(f"No instability file at {f}.")
    try:
        with np.load(f, allow_pickle=False) as z:
            d = {k: z[k] for k in z.files}
        if int(d["format"]) != FORMAT:
            raise VaultError("This instability file is for another version of the tools. Update them first.")
        win = d["days"][:, 0].astype(int)
        credit = np.where(d["credit"] == 255, np.nan, d["credit"] / 250.0).astype("f4")
        doy = d["days"][:, 1].astype(int)
        wx = np.column_stack([d["wx"], doy, (doy - 135.0) ** 2 / 1000])
        pack = Pack(win, doy, wx, d["number"].astype(float), d["held"].astype(float), credit, d["bins_cm"].astype(float), d["close"], d["sets"],
                    [str(s) for s in d["signs"]], d["ranges"])
    except (OSError, ValueError, KeyError, IndexError):
        raise VaultError(f"The instability file {f.name} could not be read.") from None
    if win.max() > LAST_WINTER:
        raise VaultError("The instability file holds winters that must stay out.")
    return pack


# ---------------------------------------------------------------------------------------------------------- the records

@dataclass
class Days:
    y: np.ndarray                       # per day of the pack: 1 avalanche day, 0 quiet day, -1 unknown
    slabs: list[tuple[int, float]]      # (day of the pack, slab thickness in cm) of each persistent avalanche


def _day(r: dict) -> dt.date | None:
    for k in ("date_occurred", "date_local"):
        if _given(r.get(k)):
            return r[k]
    return None


def observed(data: dict[str, pd.DataFrame], pack: Pack, st: Settings) -> Days:
    """Avalanche, quiet and unknown days. ``data`` has already passed the fatality list; the days on it become unknown here for the whole
    region, whatever place an entry names, so that a day with a record taken out never counts as quiet."""
    listed = [(e.first, e.last) for e in exclude.require_list(st)]
    yes, unsure, looked, slabs = set(), set(), set(), []
    index = {d: i for i, d in enumerate(pack.dates)}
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
            (yes if size is not None and size >= MIN_SIZE else unsure).add(d)
            cm = r.get("slab_cm")
            if _given(cm) and THICK_CM[0] <= float(cm) <= THICK_CM[1] and d in index:
                slabs.append((index[d], float(cm)))
        elif (size is None or size >= MIN_SIZE) and problem_kind(r["character"] if _given(r.get("character")) else None) is None:
            unsure.add(d)  # nobody wrote down what kind it was
    y = np.full(len(pack.winter), NOT_SCORED)
    for d, i in index.items():
        window = [d + dt.timedelta(days=k) for k in range(LEAD_DAYS + 1)]
        if any(a <= w <= b for w in window for a, b in listed):
            continue
        if any(w in yes for w in window):
            y[i] = 1
        elif not any(w in unsure for w in window) and all(w in looked for w in window):
            y[i] = 0
    return Days(y, slabs)


def usable(pack: Pack, obs: Days) -> np.ndarray:
    """Winters with enough avalanche days and at least one quiet day; refuses when there are too few to say anything."""
    win = [w for w in np.unique(pack.winter) if (obs.y[pack.winter == w] == 1).sum() >= MIN_PER_WINTER and (obs.y[pack.winter == w] == 0).any()]
    if len(win) < MIN_WINTERS or (obs.y == 1).sum() < MIN_DAYS:
        raise VaultError("Too few recorded persistent avalanche days in these winters to refit anything. This test ends here.")
    return np.array(win)


# --------------------------------------------------------------------------------------------------------------- the fit

def _logit(X: np.ndarray, y: np.ndarray) -> Callable[[np.ndarray], np.ndarray]:
    """Small ridge regression on standardised columns, the same as the fixed version's."""
    mu, sd = X.mean(0), X.std(0) + 1e-12
    Z = np.column_stack([np.ones(len(X)), (X - mu) / sd])
    pen = np.diag([1e-9, *[RIDGE] * X.shape[1]])
    b = np.zeros(Z.shape[1])
    for _ in range(50):
        p = 1 / (1 + np.exp(-np.clip(Z @ b, -30, 30)))
        step = np.linalg.solve(Z.T @ (Z * (p * (1 - p))[:, None]) + pen, Z.T @ (y - p) - pen @ b)
        b += step
        if np.abs(step).max() < 1e-7:
            break
    return lambda A: np.column_stack([np.ones(len(A)), (A - mu) / sd]) @ b


def _beyond_weather(pack: Pack, y: np.ndarray, use: np.ndarray) -> np.ndarray:
    """Per set: how clearly its number tells avalanche days apart once weather is known (score test, in standard errors)."""
    X = pack.wx[use]
    p = 1 / (1 + np.exp(-_logit(X, y[use].astype(float))(X)))
    w = p * (1 - p)
    Z = np.column_stack([np.ones(len(X)), (X - X.mean(0)) / (X.std(0) + 1e-12)])
    N = pack.number[:, use]
    N = N - (np.linalg.solve(Z.T @ (Z * w[:, None]) + 1e-6 * np.eye(Z.shape[1]), Z.T @ (N * w).T)).T @ Z.T
    return N @ (y[use] - p) / np.sqrt((N**2 * w).sum(1) + 1e-12)


def _steps(pack: Pack, slabs: list[tuple[int, float]]) -> tuple[np.ndarray, np.ndarray]:
    if not slabs:
        return np.zeros(0, int), np.zeros(0, int)
    day, cm = np.array([d for d, _ in slabs]), np.array([c for _, c in slabs])
    return day, np.abs(np.log(cm[:, None] / pack.bins_cm)).argmin(1)


def _right_layer(pack: Pack, slabs: list[tuple[int, float]]) -> np.ndarray:
    """Per set: how clearly it ranks the layer that broke above the others that day, less what it earns that day on the thicknesses of
    avalanches from other days (in standard errors, one value per day)."""
    day, step = _steps(pack, slabs)
    if len(day) < 10:
        return np.zeros(len(pack.number))
    share = np.bincount(step, minlength=len(pack.bins_cm)) / len(step)
    here = pack.credit[:, day]                      # sets x avalanches x steps; a step is known for every set or for none
    known = ~np.isnan(here[0])
    luck = np.nan_to_num(here) @ share / np.maximum(known @ share, 1e-9)
    got = here[:, np.arange(len(day)), step] - luck
    ok = ~np.isnan(got[0])
    days, at = np.unique(day[ok], return_inverse=True)
    if len(days) < 10:
        return np.zeros(len(pack.number))
    v = np.stack([np.bincount(at, g, len(days)) for g in got[:, ok]]) / np.bincount(at)
    return v.mean(1) / (v.std(1, ddof=1) / np.sqrt(len(days)) + 1e-9)


def weights(pack: Pack, y: np.ndarray, slabs: list[tuple[int, float]], use: np.ndarray, trust: float = TRUST, start: float = START) -> np.ndarray:
    """How much each set counts. ``use``: the days the fit may see."""
    z1 = _beyond_weather(pack, y, use & (y != NOT_SCORED))
    z2 = _right_layer(pack, [s for s in slabs if use[s[0]]])
    s = trust * 0.5 * (np.maximum(z1, 0) ** 2 + np.maximum(z2, 0) ** 2) + start * pack.close
    w = np.exp(s - s.max())
    return w / w.sum()


def _scaled(n: np.ndarray, use: np.ndarray) -> np.ndarray:
    return (n - n[:, use].mean(1, keepdims=True)) / (n[:, use].std(1, keepdims=True) + 1e-9)


# ------------------------------------------------------------------------------------------------------------- the judging

def moved(pack: Pack, obs: Days, winters: np.ndarray, step: int) -> Days:
    """Every winter's avalanche days put on another winter's calendar."""
    at = {(int(w), int(d)): i for i, (w, d) in enumerate(zip(pack.winter, pack.doy, strict=True))}
    y, slabs = np.full(len(obs.y), NOT_SCORED), []
    to = {int(w): int(winters[(k + step) % len(winters)]) for k, w in enumerate(winters)}
    for i, v in enumerate(obs.y):
        j = at.get((to.get(int(pack.winter[i])), int(pack.doy[i])))
        if j is not None:
            y[j] = v
    for i, cm in obs.slabs:
        j = at.get((to.get(int(pack.winter[i])), int(pack.doy[i])))
        if j is not None:
            slabs.append((j, cm))
    return Days(y, slabs)


def hidden(pack: Pack, obs: Days, winters: np.ndarray, teach: Days, trust: float = TRUST, start: float = START,
           versions: tuple[str, ...] = VERSIONS) -> dict[str, np.ndarray]:
    """What each version says on every winter with that winter hidden from its fit. The layer numbers are learned from ``teach`` (the records, or
    a wrong-winter control); how weather and the number are joined is always fitted on the records themselves."""
    out = {k: np.full(len(obs.y), np.nan) for k in versions}
    every = np.isin(pack.winter, winters)
    for w in winters:
        test = pack.winter == w
        train = every & ~test
        fit = train & (obs.y != NOT_SCORED)
        q = weights(pack, teach.y, teach.slabs, train, trust, start)
        for k in versions:
            n = pack.held if k.endswith("_held") else pack.number
            X = pack.wx if k == "weather" else np.column_stack([pack.wx, n[0] if k.startswith("swiss") else q @ _scaled(n, train)])
            out[k][test] = _logit(X[fit], obs.y[fit].astype(float))(X[test])
    return out


class Judge:
    """Chance that an avalanche day ranks above a quiet day of the same winter, kept per pair of weeks so that weeks can be redrawn."""

    def __init__(self, pack: Pack, obs: Days, winters: np.ndarray):
        self.sets = []
        for w in winters:
            i = np.flatnonzero((pack.winter == w) & (obs.y != NOT_SCORED))
            week = np.unique(pack.doy[i] // 7, return_inverse=True)[1]
            a, b = i[obs.y[i] == 1], i[obs.y[i] == 0]
            wa, wb = week[obs.y[i] == 1], week[obs.y[i] == 0]
            n = week.max() + 1
            self.sets.append((a, b, wa * n, wb, n))

    def wins(self, x: np.ndarray) -> list[np.ndarray]:
        out = []
        for a, b, wa, wb, n in self.sets:
            d = x[a][:, None] - x[b][None]
            out.append(np.bincount((wa[:, None] + wb[None]).ravel(), ((d > 0) + 0.5 * (d == 0)).ravel(), n * n).reshape(n, n))
        return out

    def pairs(self) -> list[np.ndarray]:
        return [np.bincount((wa[:, None] + wb[None]).ravel(), minlength=n * n).reshape(n, n).astype(float) for _, _, wa, wb, n in self.sets]

    def per_winter(self, x: np.ndarray) -> np.ndarray:
        return np.array([v.sum() / p.sum() for v, p in zip(self.wins(x), self.pairs(), strict=True)])

    def score(self, x: np.ndarray) -> float:
        k = np.sqrt([p.sum() for p in self.pairs()])
        return float((self.per_winter(x) * k).sum() / k.sum())

    def ranges(self, x: dict[str, np.ndarray], leads: list[tuple[str, str]], draws: int = DRAWS) -> list[list[float]]:
        """90% range of each lead, redrawing winters and the weeks inside them."""
        rng, P = np.random.default_rng(SEED), self.pairs()
        V = {k: self.wins(x[k]) for k in {n for p in leads for n in p}}
        got = {k: np.zeros(draws) for k in V}
        for t in range(draws):
            num, den = dict.fromkeys(V, 0.0), 0.0
            for w in rng.integers(len(P), size=len(P)):
                n = len(P[w])
                c = np.bincount(rng.integers(n, size=n), minlength=n).astype(float)
                m = c @ P[w] @ c
                if m <= 0:
                    continue
                den += np.sqrt(m)
                for k in V:
                    num[k] += np.sqrt(m) * (c @ V[k][w] @ c) / m
            for k in V:
                got[k][t] = num[k] / den if den else np.nan
        return [np.nanpercentile(got[a] - got[b], [5, 95]).tolist() for a, b in leads]


def judge(pack: Pack, obs: Days, trust: float = TRUST, start: float = START, draws: int = DRAWS, controls: bool = True) -> dict:
    winters = usable(pack, obs)
    J = Judge(pack, obs, winters)
    x = hidden(pack, obs, winters, obs, trust, start)
    s = {k: J.score(v) for k, v in x.items()}
    r = J.ranges(x, [("refit", "swiss"), ("refit", "weather"), ("swiss", "weather")], draws)
    ahead = int((J.per_winter(x["refit"]) > J.per_winter(x["swiss"])).sum())
    res = {"winters": len(winters), "avalanche_days": int((obs.y == 1).sum()), "quiet_days": int((obs.y == 0).sum()), "slabs": len(obs.slabs),
           "score": s, "over_swiss": s["refit"] - s["swiss"], "over_swiss_range": r[0], "over_weather": s["refit"] - s["weather"],
           "over_weather_range": r[1], "swiss_over_weather": s["swiss"] - s["weather"], "swiss_over_weather_range": r[2], "ahead": ahead,
           "held_over_swiss": s["refit_held"] - s["swiss_held"], "wrong": []}
    first = res["over_swiss"] >= MARK and r[0][0] > 0 and res["over_weather"] >= MARK and r[1][0] > 0 and ahead >= 0.6 * len(winters) \
        and res["held_over_swiss"] > 0
    if controls:
        for k in range(1, len(winters)):
            teach = moved(pack, obs, winters, k)
            res["wrong"].append(J.score(hidden(pack, obs, winters, teach, trust, start, ("refit",))["refit"]) - s["swiss"])
        first = first and len(res["wrong"]) >= 5 and res["over_swiss"] > max(res["wrong"])
    res["answer"] = "better" if first else "no better" if res["over_swiss"] <= 0 else "can't tell"
    return res


# ------------------------------------------------------------------------------------------------------------- the answer

ANSWER = {
    "better": "**Refitting on your avalanche days made the measure better** on winters it had not seen. It is a lead, not proof: a later winter has to confirm it.",
    "no better": "**Refitting on your avalanche days did not help.** The numbers learned from Swiss pits did as well or better on winters the fit had not seen.",
    "can't tell": "**Can't tell.** The refit came out a little ahead, but not by enough, or not steadily enough, to rule out luck.",
}
MEANS = {"slab_rho": "heavy slab above", "step_above": "layer softer than the slab", "step_below": "layer softer than what is under it",
         "hard": "soft layer", "ratio": "load against strength", "rc": "short critical crack", "dh": "depth hoar", "crust_below": "crust underneath"}


def words(res: dict, before: np.ndarray, after: np.ndarray, signs: list[str]) -> str:
    def lead(v: float, r: list[float]) -> str:
        return f"{v:+.3f} (90% range {r[0]:+.3f} to {r[1]:+.3f})"

    s, n = res["score"], len(signs)
    share = [g[:n] / g[:n].sum() for g in (before, after)]
    out = ["# Does the instability measure get better when it learns from your avalanche days?", "",
           "Research and decision support only, not an avalanche forecast. This answer stays in the vault. It is for you: nobody will ask for it.", "",
           ANSWER[res["answer"]], "",
           f"Used: {res['avalanche_days']} avalanche days and {res['quiet_days']} quiet days in {res['winters']} winters, and {res['slabs']} slab thicknesses.", "",
           "Score: how often an avalanche day ranks above a quiet day of the same winter (0.50 = coin toss, 1.00 = always).", "",
           "| Version | Score |", "|---|---|", f"| Plain weather | {s['weather']:.3f} |", f"| Weather + Swiss numbers | {s['swiss']:.3f} |",
           f"| Weather + refit on your records | {s['refit']:.3f} |", "",
           f"- Refit over Swiss: {lead(res['over_swiss'], res['over_swiss_range'])}. Needs {MARK:+.2f} with the range above zero.",
           f"- Refit over weather: {lead(res['over_weather'], res['over_weather_range'])}. Needs the same.",
           f"- Swiss over weather: {lead(res['swiss_over_weather'], res['swiss_over_weather_range'])}. For information.",
           f"- Refit ahead of Swiss in {res['ahead']} of {res['winters']} winters. Needs {int(np.ceil(0.6 * res['winters']))}.",
           f"- On 48 other spots: {res['held_over_swiss']:+.3f}. Needs to be above zero."]
    if res["wrong"]:
        out.append(f"- Learned from the wrong winters instead: {min(res['wrong']):+.3f} to {max(res['wrong']):+.3f}. The refit needs to beat all of these.")
    out += ["", "What counts in a dangerous layer, share of the total weight:", "", "| Sign | Swiss | Refit |", "|---|---|---|"]
    out += [f"| {MEANS.get(k, k)} | {share[0][i]:.0%} | {share[1][i]:.0%} |" for i, k in enumerate(signs)]
    return "\n".join([*out, "", "Fatality-related records were left out, and the days on your list were not counted either way.", ""])


def answer(file: Path, data: dict[str, pd.DataFrame], st: Settings, out: Path, say: Callable[[str], None]) -> Path:
    pack = load(file)
    obs = observed(data, pack, st)
    winters = usable(pack, obs)
    say("Judging the refit with each winter hidden in turn. This takes a minute or two.")
    res = judge(pack, obs)
    q = weights(pack, obs.y, obs.slabs, np.isin(pack.winter, winters))
    after = q @ pack.sets
    out.mkdir(parents=True, exist_ok=True)
    (out / "result.json").write_text(json.dumps({"version": "vault refit (not the version fixed for July 2027)", **res, "signs": pack.signs,
                                                 "average_set": after.tolist()}, indent=1))
    f = out / "answer.md"
    f.write_text(words(res, pack.sets[0], after, pack.signs))
    return f
