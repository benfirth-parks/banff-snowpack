"""Private reports for the owner (ADR-898): where the model's layers sit at the wrong depth, its worst winters, the layers it misses.

``snowagent-infoex reports`` writes plain text to ``<vault>/reports/<time>/`` and nowhere else. There is no export. No model runs here:
the site model's past winters on weather alone come ready made from public weather (``scripts/build_infoex_reports_file.py``).

A recorded layer's depth is compared with the depth of the model's snow surface of the burial date, not with the model's weak
layer of that name: facets grow upwards, so the top of a followed weak layer is not the surface the crews dated. Winters from
2023-24 on are not read: they are the locked check winters and the blind test.
"""

from __future__ import annotations

import datetime as dt
import gzip
import json
import os
import subprocess
import sys
import traceback
from collections import Counter, defaultdict
from collections.abc import Callable
from dataclasses import dataclass, field
from pathlib import Path
from statistics import median

import numpy as np
import pandas as pd

from snowagent.infoex import layerlink
from snowagent.infoex.checks import _covered, infoex_layers
from snowagent.infoex.guard import VaultError
from snowagent.infoex.match import place
from snowagent.infoex.settings import Settings
from snowagent.infoex.terms import date_in_name, grain_family, persistent, season_of, test_outcome
from snowagent.infoex.train import LAST_OPEN

MODEL_FILE = Path(__file__).with_name("site_winters.json.gz")
WEAK = ("FC", "DH", "SH")
TOL_DAYS = 3        # burial dates this close are the same layer
FAR_DAYS = 10       # ... and this close is the same layer with the date off
OFF_CM, OFF_SHARE = 10.0, 0.1  # a depth is right within 10 cm or a tenth of the recorded depth, whichever is more
EARLY_DAYS = 21     # a gap already there this soon after burial came from the first storms on the layer
HS_DAYS = 2         # a recorded snow depth this close in time says how deep the snow was
SHIFTS = 60         # random moves of the dates, for what luck alone would find
SHUFFLES = 2000
SEED = 898
MIN_LAYERS = 4      # fewer layers in a winter than this say little
WORDS = {"FC": "facets", "DH": "depth hoar", "SH": "surface hoar", "CR": "crust", None: "type not given"}
LABEL = "Private: built from InfoEx records. Keep it in the vault. Decision support research, not an avalanche forecast."


# ------------------------------------------------------------------------------------------------------- the model's side

@dataclass
class Winter:
    """One plot-winter of the site model."""
    mode: str
    days: dict[dt.date, int]
    marks: list[list[float]]
    hs: dict[dt.date, float]
    tracks: list[dict]
    daily: dict[dt.date, list[float]]

    def depth(self, burial: dt.date, day: dt.date) -> float | None:
        """How deep (cm) the snow surface of ``burial`` lies on ``day``."""
        i, j = self.days.get(day), self.days.get(burial)
        return None if i is None or j is None or j > i else self.marks[i][j]

    def weak_on(self, day: dt.date) -> list[dict]:
        """The buried weak layers of a day, as ``checks._covered`` reads them."""
        return [{"depth": t["days"][day][0], "dz": t["days"][day][1]} for t in self.tracks
                if t["weak"] and day in t["days"] and t["days"][day][0] >= 2.0]


def load_model(path: Path = MODEL_FILE) -> dict[tuple[str, str], Winter]:
    day = dt.date.fromisoformat
    try:
        with gzip.open(path, "rt") as fh:
            data = json.load(fh)
    except (OSError, ValueError):
        raise VaultError(f"{path.name} is missing or damaged. Update the tools again.") from None
    if data.get("format") != 1 or any(r["season"] > LAST_OPEN for r in data["runs"]):
        raise VaultError(f"{path.name} does not fit this version of the tools. Update them first.")
    return {(r["plot"], r["season"]): Winter(
        r["weather"], {day(d): i for i, d in enumerate(r["days"])}, r["marks"], {day(k): v for k, v in r["hs"].items()},
        [{**t, "buried": day(t["buried"]), "days": {day(k): v for k, v in t["days"].items()}} for t in r["tracks"]],
        {day(k): v for k, v in r["daily"].items()}) for r in data["runs"]}


# ------------------------------------------------------------------------------------------------------ the records' side

@dataclass
class Layer:
    """One recorded weak layer, with every entry about it from any area."""
    season: str
    burial: dt.date
    family: str | None
    plots: set[str] = field(default_factory=set)
    depths: dict[dt.date, tuple[float, float]] = field(default_factory=dict)  # day -> shallowest and deepest recorded, cm
    last_active: dt.date | None = None
    inferred: bool = False  # its date was worked out from the days it was in use
    avalanches: int = 0     # size 2 or bigger that name it

    @property
    def name(self) -> str:
        return f"{self.burial:%b} {self.burial.day} {WORDS[self.family]}"

    @property
    def active_days(self) -> int:
        return 0 if self.last_active is None else max(0, (self.last_active - self.burial).days)


@dataclass
class Records:
    layers: list[Layer]
    basal: int
    tests: list[dict]     # persistent failures at a plot, with a depth
    snow: dict[str, dict[dt.date, float]]  # plot -> day -> recorded snow depth, cm
    undated: int = 0      # layers of the layer table that no date could be found for


def _num(v) -> float | None:
    return None if v is None or pd.isna(v) else float(v)


def gather(data: dict[str, pd.DataFrame], st: Settings, model: dict) -> Records:
    """The records the reports use, past the fatality list, for plot-winters the model file has."""
    layers: dict[tuple, Layer] = {}
    basal = set()
    lay = infoex_layers(data["pwl"]) if "pwl" in data else pd.DataFrame()
    for r in place(lay, st, region_wide=True).to_dict("records") if not lay.empty else []:
        if (r["plot"], r["season"]) not in model:
            continue
        if r["basal"]:  # "basal facets" have no burial date to compare
            basal.add((r["season"], r["key"]))
            continue
        fam = r["family"] if isinstance(r["family"], str) else None
        x = layers.setdefault((r["season"], r["burial"], fam), Layer(r["season"], r["burial"], fam))
        x.plots.add(r["plot"])
        x.inferred |= r["joined"] == "days"
        last = r.get("last_active")
        if last is not None and not pd.isna(last):
            x.last_active = last if x.last_active is None else max(x.last_active, last)
        for d, _, lo, hi in r["history"]:
            cm = [v for v in (lo, hi) if v is not None and 0 < v < 600]
            if cm and d > r["burial"] and max(cm) >= 5:
                a, b = x.depths.get(d, (min(cm), max(cm)))
                x.depths[d] = (min(a, *cm), max(b, *cm))
    by_date = defaultdict(list)
    for x in layers.values():
        by_date[(x.season, x.burial)].append(x)
    for r in data["avalanche"].to_dict("records") if "avalanche" in data else []:
        size, d = _num(r.get("size")), r.get("date_local")
        if size is None or size < 2 or d is None or pd.isna(d) or r.get("layer_name") is None or pd.isna(r["layer_name"]):
            continue
        b = date_in_name(r["layer_name"], season_of(d))
        fam = grain_family(r["layer_name"])
        here = by_date.get((season_of(d), b), [])
        for x in [x for x in here if fam is None or x.family == fam][:1] or here[:1]:
            x.avalanches += 1
    snow: dict = defaultdict(lambda: defaultdict(list))
    tests = []
    for kind in ("weather", "test"):
        if kind not in data or "hs_cm" not in data[kind]:
            continue
        for r in place(data[kind], st).to_dict("records"):
            if (hs := _num(r["hs_cm"])) is not None and hs > 0 and (r["plot"], r["season"]) in model:
                snow[r["plot"]][r["date_local"]].append(hs)
    for r in place(data["test"], st).to_dict("records") if "test" in data else []:
        z = _num(r.get("depth_cm"))
        if (r["plot"], r["season"]) in model and z and persistent(r.get("layer_grain")) \
                and test_outcome(r.get("test_type"), r.get("result"), r.get("fracture"))[0]:
            tests.append({"plot": r["plot"], "season": r["season"], "day": r["date_local"], "depth": z, "hs": _num(r.get("hs_cm"))})
    out = sorted(layers.values(), key=lambda x: (x.burial, str(x.family)))
    return Records(out, len(basal), tests, {p: {d: float(median(v)) for d, v in days.items()} for p, days in snow.items()},
                   layerlink.join(data["pwl"])[1]["none"] if "pwl" in data else 0)


# --------------------------------------------------------------------------------------------------- 1. depth of the layers

REASONS_DEPTH = {
    "date": "the layer's date: moved by up to 3 days, it fits",
    "total": "the whole snowpack: the model's total snow depth was off, and the layer moved with it",
    "early": "the first storms on it: the gap was there within 3 weeks of burial",
    "later": "later on: it started right, then snowfall or settling pulled it off",
    "unknown": "can't tell: too few entries for this layer",
}


def _apart(a: tuple[float, float], b: tuple[float, float]) -> float:
    """Distance between two ranges, 0 when they touch."""
    return max(0.0, a[0] - b[1], b[0] - a[1])


def _snow_near(snow: dict[dt.date, float], day: dt.date) -> float | None:
    v = [(abs(k), snow[day + dt.timedelta(days=k)]) for k in range(-HS_DAYS, HS_DAYS + 1) if day + dt.timedelta(days=k) in snow]
    return min(v)[1] if v else None


def depth_rows(layer: Layer, model: dict, rec: Records) -> list[dict]:
    """One row per day the layer has a recorded depth."""
    out = []
    for d, seen in sorted(layer.depths.items()):
        here, near, scaled = [], [], []
        for p in sorted(layer.plots):
            w = model[(p, layer.season)]
            z = w.depth(layer.burial, d)
            if z is None:
                continue
            here.append(z)
            near += [v for k in range(-TOL_DAYS, TOL_DAYS + 1) if (v := w.depth(layer.burial + dt.timedelta(days=k), d)) is not None]
            hs = _snow_near(rec.snow.get(p, {}), d)
            if hs and w.hs.get(d, 0) > 0:
                scaled.append(z * hs / w.hs[d])
        if not here:
            continue
        mid = sum(seen) / 2
        ok = max(OFF_CM, OFF_SHARE * mid)
        out.append({"day": d, "age": (d - layer.burial).days, "seen": seen, "model": (min(here), max(here)),
                    "gap": float(np.mean(here)) - mid, "off": _apart((min(here), max(here)), seen) > ok,
                    "date_fits": _apart((min(near), max(near)), seen) <= ok,
                    "scaled_fits": _apart((min(scaled), max(scaled)), seen) <= ok if scaled else None})
    return out


def _most(v: list[bool]) -> bool:
    return bool(v) and 2 * sum(v) > len(v)


def depth_reason(rows: list[dict]) -> str:
    """Why a layer sits wrong: the simplest reason that explains most of the days it was off."""
    off = [r for r in rows if r["off"]]
    if _most([r["date_fits"] for r in off]):
        return "date"
    if _most([r["scaled_fits"] for r in off if r["scaled_fits"] is not None]):
        return "total"
    early = [r["off"] for r in rows if r["age"] <= EARLY_DAYS]
    if _most(early):
        return "early"
    return "later" if early else "unknown"


def judge_depths(model: dict, rec: Records) -> list[dict]:
    out = []
    for x in rec.layers:
        rows = depth_rows(x, model, rec)
        if rows:
            wrong = 2 * sum(r["off"] for r in rows) >= len(rows)
            worst = max(rows, key=lambda r: abs(r["gap"]))
            out.append({"layer": x, "rows": rows, "wrong": wrong, "gap": float(median(r["gap"] for r in rows)), "worst": worst,
                        "seen": float(median(sum(r["seen"]) / 2 for r in rows)), "age": float(median(r["age"] for r in rows)),
                        "mode": _mode(model, x), "reason": depth_reason(rows) if wrong else None})
    return out


def _mode(model: dict, x: Layer) -> str:
    """``station`` when most of the layer's plots ran on station weather that winter."""
    return "station" if _most([model[(p, x.season)].mode != "era5" for p in x.plots]) else "reanalysis"


def judge_tests(model: dict, rec: Records) -> list[dict]:
    """Persistent test failures at the plots against the model's nearest weak layer that day."""
    out = []
    for t in rec.tests:
        w = model[(t["plot"], t["season"])]
        weak, hs = w.weak_on(t["day"]), w.hs.get(t["day"])
        if t["day"] not in w.days or not hs:
            continue

        def gap(z, weak=weak):  # signed: the model's nearest weak layer minus the failure, 0 inside a layer
            g = [0.0 if x["depth"] <= z <= x["depth"] + x["dz"] else x["depth"] - z if z < x["depth"] else x["depth"] + x["dz"] - z for x in weak]
            return min(g, key=abs) if g else None

        k = hs / t["hs"] if t["hs"] else None
        out.append({**t, "gap": gap(t["depth"]), "hit": bool(weak) and abs(gap(t["depth"])) <= OFF_CM, "luck": _covered(weak, hs, OFF_CM),
                    "scaled_hit": None if k is None else bool(weak) and abs(gap(t["depth"] * k)) <= OFF_CM})
    return out


# ------------------------------------------------------------------------------------------------------ 3. missed layers

REASONS_MISSED = {
    "type": "formed on that date, but as another type (for example a crust instead of facets)",
    "date": f"formed, but dated {TOL_DAYS + 1} to {FAR_DAYS} days off",
    "depth": "weak snow was at the recorded depth, under another date",
    "snow": "no snow fell on it in the model, so it was never buried",
    "nothing": "buried on time, but nothing weak formed",
}


def _fits(family: str | None, t: dict) -> bool:
    return t["kind"] == "CR" if family == "CR" else t["weak"] and t["kind"] in WEAK


def look(x: Layer, model: dict, move: int = 0) -> str:
    """``found`` or why not, for a layer at any of its plots. ``move`` shifts its date, to see what luck finds."""
    burial = x.burial + dt.timedelta(days=move)
    winters = [model[(p, x.season)] for p in sorted(x.plots)]
    tracks = [(abs((t["buried"] - burial).days), _fits(x.family, t)) for w in winters for t in w.tracks if not t["basal"]]
    if any(n <= TOL_DAYS and fit for n, fit in tracks):
        return "found"
    if any(n <= TOL_DAYS for n, _ in tracks):
        return "type"
    if any(n <= FAR_DAYS and fit for n, fit in tracks):
        return "date"
    if x.family != "CR":
        hits = [any(_apart((z["depth"], z["depth"] + z["dz"]), seen) <= OFF_CM for w in winters for z in w.weak_on(d))
                for d, seen in x.depths.items()]
        if _most(hits):
            return "depth"
    later = [w.depth(burial, burial + dt.timedelta(days=5)) for w in winters]
    if all(v is not None and v < 2.0 for v in later):
        return "snow"
    return "nothing"


def judge_layers(model: dict, rec: Records) -> list[dict]:
    """Every recorded layer: found or why not, and how often a moved date would have been found."""
    rng = np.random.default_rng(SEED)
    out = []
    for x in rec.layers:
        if not any(model[(p, x.season)].days.get(x.burial) is not None for p in x.plots):
            continue  # dated outside the model's winter
        moves = [int(s) for s in rng.integers(TOL_DAYS * 2 + 1, 46, SHIFTS) * rng.choice([-1, 1], SHIFTS)]
        by_luck = [look(x, model, m) for m in moves]
        out.append({"layer": x, "is": look(x, model), "luck": by_luck.count("found") / SHIFTS, "luck_why": Counter(by_luck), "before": _before(x, model)})
    return out


def _before(x: Layer, model: dict) -> tuple[float, float, float] | None:
    """The model's weather in the ten days up to burial: dry days, mean air temperature, mean wind, averaged over the plots."""
    rows = []
    for p in x.plots:
        daily = model[(p, x.season)].daily
        d = [daily[k] for i in range(10) if (k := x.burial - dt.timedelta(days=i)) in daily]
        if len(d) == 10:
            rows.append((sum(v[2] < 1.0 for v in d), float(np.mean([v[0] for v in d])), float(np.mean([v[3] for v in d]))))
    return tuple(float(v) for v in np.mean(rows, axis=0)) if rows else None


# ------------------------------------------------------------------------------------------------------ 2. the worst winters

def snow_errors(model: dict, rec: Records) -> dict[tuple[str, str], float]:
    """Model minus recorded snow depth, as a share of the recorded, for each plot-winter with 10 or more recorded days of 30 cm or more."""
    out = {}
    for (p, s), w in model.items():
        pairs = [(w.hs[d], v) for d, v in rec.snow.get(p, {}).items() if v >= 30 and d in w.hs and season_of(d) == s]
        if len(pairs) >= 10:
            out[(p, s)] = sum(a for a, _ in pairs) / sum(b for _, b in pairs) - 1
    return out


def by_luck(groups: dict[str, list[float]], seed: int = SEED) -> float | None:
    """How often winters would differ this much if every value were dealt to a random winter; None with too little to go on."""
    groups = {k: v for k, v in groups.items() if v}
    vals = np.concatenate([np.asarray(v, float) for v in groups.values()]) if groups else np.zeros(0)
    if len(groups) < 3 or len(vals) < 10 or np.ptp(vals) == 0:
        return None
    label = np.repeat(np.arange(len(groups)), [len(v) for v in groups.values()])
    n = np.bincount(label)

    def spread(v):
        return float((np.bincount(label, v) ** 2 / n).sum())

    rng, real = np.random.default_rng(seed), spread(vals)
    return (1 + sum(spread(rng.permutation(vals)) >= real - 1e-9 for _ in range(SHUFFLES))) / (1 + SHUFFLES)


def judge_winters(model: dict, depths: list[dict], layers: list[dict], tests: list[dict], snow: dict) -> list[dict]:
    """One row per winter, worst first: the average place over the measures it has enough records for."""
    rows = []
    for s in sorted({k[1] for k in model}):
        lay = [x for x in layers if x["layer"].season == s and x["layer"].family != "CR"]
        dep = [x for x in depths if x["layer"].season == s]
        tst = [x for x in tests if x["season"] == s]
        hs = [v for (_, k), v in snow.items() if k == s]
        wx = [w for (_, k), w in model.items() if k == s]
        cold = [v[0] for w in wx for d, v in w.daily.items() if d.month in (12, 1, 2)]
        rows.append({"season": s, "layers": len(lay), "found": sum(x["is"] == "found" for x in lay), "luck": sum(x["luck"] for x in lay),
                     "depths": len(dep), "wrong": sum(x["wrong"] for x in dep), "gap": float(median(x["gap"] for x in dep)) if dep else None,
                     "tests": len(tst), "hits": sum(x["hit"] for x in tst), "test_luck": sum(x["luck"] for x in tst),
                     "snow": float(np.mean(hs)) if hs else None, "snow_abs": float(np.mean(np.abs(hs))) if hs else None,
                     "station": sum(w.mode != "era5" for w in wx), "plots": len(wx), "cold": float(np.mean(cold)) if cold else None})
    measures = [lambda r: (r["luck"] - r["found"]) / r["layers"] if r["layers"] >= MIN_LAYERS else None,
                lambda r: r["wrong"] / r["depths"] if r["depths"] >= MIN_LAYERS else None,
                lambda r: r["snow_abs"]]
    for m in measures:
        have = sorted((r for r in rows if m(r) is not None), key=m)
        vals = [m(r) for r in have]
        for r in have:  # 0 best to 1 worst, equal winters share a place
            v = m(r)
            r.setdefault("places", []).append((sum(o < v for o in vals) + 0.5 * (vals.count(v) - 1)) / max(1, len(vals) - 1))
    for r in rows:
        r["place"] = float(np.mean(r["places"])) if len(r.get("places", [])) >= 2 else None
    return sorted(rows, key=lambda r: (r["place"] is None, -(r["place"] or 0), r["season"]))


# ---------------------------------------------------------------------------------------------------------------- the text

def _pct(k: float, n: float) -> str:
    return "-" if not n else f"{100 * k / n:.0f}%"


def _way(gap: float) -> str:
    return "0 cm" if round(gap) == 0 else f"{abs(gap):.0f} cm too {'deep' if gap > 0 else 'shallow'}"


def _signed(v: float | None, unit: str) -> str:
    return "-" if v is None else f"{round(v):+d}{unit}" if round(v) else f"0{unit}"


def table(head: list[str], rows: list[list]) -> list[str]:
    cells = [[str(c) for c in r] for r in [head, *rows]]
    wide = [max(len(r[i]) for r in cells) for i in range(len(head))]
    text = ["  ".join(c.ljust(w) for c, w in zip(r, wide, strict=True)).rstrip() for r in cells]
    return ["", text[0], "  ".join("-" * w for w in wide), *text[1:], ""]


def _span(v: tuple[float, float]) -> str:
    return f"{v[0]:.0f}" if round(v[0]) == round(v[1]) else f"{v[0]:.0f}-{v[1]:.0f}"


def text_depths(depths: list[dict], tests: list[dict]) -> tuple[str, list[str]]:
    wrong = [x for x in depths if x["wrong"]]
    out = ["1. LAYERS AT THE WRONG DEPTH", "",
           "How deep the surface of a layer's burial date lies in the model, against the depth in your records.",
           "Right means within 10 cm of the recorded range, or a tenth of the depth if that is more. A layer counts",
           "as wrong when it was off on at least half of its days. Records for the whole area are compared with the",
           "range over your plots, so a gap smaller than the difference between your plots does not show here. The snow",
           "depth column in report 2 is the better check for a winter that is too deep or too shallow all over."]
    if not depths:
        head = "No recorded layer has both a date and a depth, so layer depths can't be judged."
        out += ["", head]
    else:
        deep = sum(x["gap"] > 0 for x in wrong)
        head = f"{len(wrong)} of {len(depths)} dated layers sat at the wrong depth ({deep} too deep, {len(wrong) - deep} too shallow)."
        out += ["", f"ANSWER: {head}", f"Over all {len(depths)} layers the middle gap is {_way(median(x['gap'] for x in depths))}."]
        if len(depths) < 10:
            out.append("That is a small number of layers: read it as examples, not as a pattern.")
    if wrong:
        n = Counter((x["reason"], x["gap"] > 0) for x in wrong)
        out += ["", "WHY (the simplest reason that explains most of the days a layer was off)"]
        out += table(["Too deep", "Too shallow", "Reason"], [[n[(r, True)], n[(r, False)], t] for r, t in REASONS_DEPTH.items()])
        out += ["The snowpack reason needs a recorded snow depth at a plot within 2 days; without one it can't show up."]
    if depths:
        groups = [("Station weather at the plots", lambda x: x["mode"] == "station"), ("Reanalysis weather (older winters)", lambda x: x["mode"] != "station"),
                  ("Recorded less than 50 cm deep", lambda x: x["seen"] < 50), ("50 to 100 cm", lambda x: 50 <= x["seen"] < 100),
                  ("100 cm or deeper", lambda x: x["seen"] >= 100), ("Up to 3 weeks after burial", lambda x: x["age"] <= EARLY_DAYS),
                  ("Older than 3 weeks", lambda x: x["age"] > EARLY_DAYS)]
        rows = [[t, len(g), _pct(sum(x["wrong"] for x in g), len(g)), _way(median(x["gap"] for x in g))]
                for t, f in groups if (g := [x for x in depths if f(x)])]
        out += ["", "WHERE IT GOES WRONG", *table(["Layers", "How many", "Wrong", "Middle gap"], rows)]
    if wrong:
        out += ["", "EVERY LAYER AT THE WRONG DEPTH, biggest gap first (the day it was furthest off)"]
        rows = []
        for x in sorted(wrong, key=lambda x: -abs(x["worst"]["gap"])):
            w = x["worst"]
            rows.append([x["layer"].season, x["layer"].name + ("*" if x["layer"].inferred else ""), f"{w['day']:%b} {w['day'].day}", _span(w["seen"]),
                         _span(w["model"]), _way(w["gap"]), {"date": "layer's date", "total": "whole snowpack", "early": "first storms",
                                                              "later": "later on", "unknown": "can't tell"}[x["reason"]]])
        out += table(["Winter", "Layer", "Day", "Recorded cm", "Model cm", "Model is", "Why"], rows)
        if any(x["layer"].inferred for x in wrong):
            out.append("* Its date was worked out from the days it was in use, so check the date first.")
    if tests:
        hit, luck = sum(t["hit"] for t in tests), sum(t["luck"] for t in tests)
        sc = [t["scaled_hit"] for t in tests if t["scaled_hit"] is not None]
        out += ["", "STABILITY TESTS AT YOUR PLOTS (failures on facets, depth hoar or surface hoar)",
                f"The model had a weak layer within 10 cm of {hit} of {len(tests)} failures ({_pct(hit, len(tests))}). Its weak layers cover",
                f"enough of the snowpack that luck alone would give about {_pct(luck, len(tests))}."]
        if sc:
            out.append(f"Where the test also gave the snow depth, stretching to match it gives {sum(sc)} of {len(sc)} ({_pct(sum(sc), len(sc))}).")
        miss = sorted((t for t in tests if not t["hit"]), key=lambda t: (t["gap"] is not None, -abs(t["gap"] or 0)))
        if miss:
            out += table(["Winter", "Day", "Plot", "Failure cm", "Model's nearest weak layer"],
                         [[t["season"], f"{t['day']:%b} {t['day'].day}", t["plot"].replace("_", " "), f"{t['depth']:.0f}",
                           "none that day" if t["gap"] is None else f"{abs(t['gap']):.0f} cm {'below' if t['gap'] > 0 else 'above'} it"] for t in miss[:30]])
            if len(miss) > 30:
                out.append(f"The {len(miss) - 30} smallest misses are left out.")
    return "\n".join(out), [head]


def _chance(p: float | None) -> str:
    if p is None:
        return "too few records to tell"
    odds = "less than once" if p < 0.01 else f"about {100 * p:.0f} times"
    return f"luck alone would do this {odds} in 100, so " + ("some winters really are harder" if p <= 0.05 / 3 else "don't read much into the order")


def text_winters(rows: list[dict], depths: list[dict], layers: list[dict], snow: dict) -> tuple[str, list[str]]:
    ranked = [r for r in rows if r["place"] is not None]
    out = ["2. THE WINTERS IT HANDLES WORST", "",
           "Worst first, by the average place over three measures: recorded weak layers found (less what luck would find),",
           "layers at the wrong depth, and total snow depth. A winter needs enough records for two of the three."]
    if ranked:
        head = f"Worst: {', '.join(r['season'] for r in ranked[:3])}." + (f" Best: {ranked[-1]['season']}." if len(ranked) > 3 else "")
        out += ["", f"ANSWER: {head}"]
    else:
        head = "No winter has enough records to rank."
        out += ["", head]
    out += table(["Winter", "Weak layers found", "By luck", "Wrong depth", "Middle gap", "Snow depth", "Tests hit", "By luck", "Station plots", "Dec-Feb"],
                 [[r["season"] + ("" if r["place"] is not None else " (not ranked)"), f"{r['found']} of {r['layers']}", _pct(r["luck"], r["layers"]),
                   f"{r['wrong']} of {r['depths']}", _signed(r["gap"], " cm"), _signed(None if r["snow"] is None else 100 * r["snow"], "%"),
                   f"{r['hits']} of {r['tests']}", _pct(r["test_luck"], r["tests"]), f"{r['station']} of {r['plots']}",
                   "-" if r["cold"] is None else f"{r['cold']:.0f} C"] for r in rows])
    out += ["Plus means the model was too deep. Station plots: how many plots had station weather; the others ran on",
            "reanalysis, a coarse weather model of the past. Dec-Feb: mean air temperature at the plots."]
    lay = defaultdict(list)
    for x in layers:
        if x["layer"].family != "CR":
            lay[x["layer"].season].append(float(x["is"] == "found") - x["luck"])  # the model has more layers to hit in some winters
    dep = defaultdict(list)
    for x in depths:
        dep[x["layer"].season].append(float(x["wrong"]))
    hs = defaultdict(list)
    for (_, s), v in snow.items():
        hs[s].append(abs(v))
    p = {"Weak layers found": by_luck(lay), "Wrong depth": by_luck(dep), "Snow depth": by_luck(hs)}
    out += ["", "COULD THE DIFFERENCES BETWEEN WINTERS BE LUCK?", *[f"  {k}: {_chance(v)}." for k, v in p.items()]]
    modes = {"station": [r for r in rows if 2 * r["station"] > r["plots"]], "reanalysis": [r for r in rows if 2 * r["station"] <= r["plots"]]}
    out += ["", "STATION WEATHER OR REANALYSIS?"]
    for k, g in modes.items():
        n, d = sum(r["layers"] for r in g), sum(r["depths"] for r in g)
        out.append(f"  {len(g)} winters mostly on {k}: weak layers found {_pct(sum(r['found'] for r in g), n)} (luck {_pct(sum(r['luck'] for r in g), n)}), "
                   f"wrong depth {_pct(sum(r['wrong'] for r in g), d)}.")
    worst = {"Weak layers found": lambda r: (r["luck"] - r["found"]) / r["layers"] if r["layers"] >= MIN_LAYERS else None,
             "Wrong depth": lambda r: r["wrong"] / r["depths"] if r["depths"] >= MIN_LAYERS else None, "Snow depth": lambda r: r["snow_abs"]}
    real = [k for k, v in p.items() if v is not None and v <= 0.05 / len(p)]  # three questions are asked at once
    said = [f"{k.lower()} (worst {max((r for r in rows if worst[k](r) is not None), key=worst[k])['season']})" for k in real]
    note = "" if not ranked else f"Bigger than luck: {', '.join(said)}." if said else "But the differences between winters could all be luck."
    if note:
        out += ["", note]
    return "\n".join(out), [f"{head} {note}".strip()]


def text_missed(layers: list[dict], basal: int, undated: int = 0) -> tuple[str, list[str]]:
    weak, crust = ([x for x in layers if (x["layer"].family == "CR") == c] for c in (False, True))
    miss = [x for x in weak if x["is"] != "found"]
    out = ["3. LAYERS IT MISSES", "",
           "A recorded weak layer is found when the model buried facets, depth hoar or surface hoar within 3 days of its",
           "date at any of your plots. Luck is how often the same layers are found with their dates moved at random."]
    if not weak:
        head = "No dated weak layer could be placed at a plot, so missed layers can't be judged."
        out += ["", head]
    else:
        luck = sum(x["luck"] for x in weak)
        head = f"{len(miss)} of {len(weak)} recorded weak layers are missing from the model ({_pct(len(miss), len(weak))}; random dates: {_pct(len(weak) - luck, len(weak))})."
        out += ["", f"ANSWER: {head}"]
        if len(weak) - len(miss) <= luck + 1.64 * (sum(x["luck"] * (1 - x["luck"]) for x in weak) ** 0.5):
            out.append("That is no better than random dates would do, so a found layer here means little.")
    if miss:
        n, by = Counter(x["is"] for x in miss), Counter()
        for x in weak:
            by.update(x["luck_why"])
        total = sum(v for k, v in by.items() if k != "found")
        out += ["", "WHY THEY ARE MISSING", *table(["Layers", "Share", "Random dates", "What the model did"],
                                                   [[n[r], _pct(n[r], len(miss)), _pct(by[r], total), t] for r, t in REASONS_MISSED.items()]),
                "Random dates: the same reasons when the dates are moved at random. A reason only means something where its",
                "share is clearly higher."]
        clear = [t for r, t in REASONS_MISSED.items() if total and n[r] >= 3
                 and n[r] - len(miss) * by[r] / total > 2 * (len(miss) * by[r] / total * (1 - by[r] / total)) ** 0.5]
        out.append(f"Clearly higher here: {'; '.join(clear)}." if clear else "None is clearly higher here, so the reasons don't point to one fault.")
        kinds = [(WORDS[f], [x for x in weak if x["layer"].family == f]) for f in ("SH", "FC", "DH", None)]
        months = [(dt.date(2000, m, 1).strftime("buried in %B"), [x for x in weak if x["layer"].burial.month == m]) for m in (10, 11, 12, 1, 2, 3, 4)]
        active = [("active 30 days or longer", [x for x in weak if x["layer"].active_days >= 30]), ("named by a size 2+ avalanche", [x for x in weak if x["layer"].avalanches])]
        out += ["", "WHICH ONES", *table(["Layers", "Recorded", "Missing", "Random dates"], [
            [t, len(g), f"{sum(x['is'] != 'found' for x in g)} ({_pct(sum(x['is'] != 'found' for x in g), len(g))})",
             _pct(sum(1 - x["luck"] for x in g), len(g))] for t, g in kinds + months + active if g])]
        out += ["", "WEATHER THE MODEL SAW IN THE 10 DAYS BEFORE BURIAL"]
        for t, g in (("found", [x for x in weak if x["is"] == "found"]), ("missing", miss)):
            b = [x["before"] for x in g if x["before"]]
            if b:
                dry, ta, wind = np.mean(b, axis=0)
                out.append(f"  Layers {t}: {dry:.1f} dry days, {ta:.0f} C, wind {wind:.1f} m/s on average.")
        out += ["", "EVERY MISSING LAYER, longest active first"]
        short = {"type": "another type", "date": "date off", "depth": "other date, same depth", "snow": "never buried", "nothing": "nothing weak formed"}
        out += table(["Winter", "Layer", "Active days", "Size 2+ avalanches", "What the model did", "Dry days before"],
                     [[x["layer"].season, x["layer"].name + ("*" if x["layer"].inferred else ""), x["layer"].active_days, x["layer"].avalanches, short[x["is"]],
                       "-" if not x["before"] else f"{x['before'][0]:.0f} of 10"] for x in sorted(miss, key=lambda x: (-x["layer"].active_days, x["layer"].burial))])
        if any(x["layer"].inferred for x in miss):
            out.append("* Its date was worked out from the days it was in use, so check the date first.")
    if crust:
        k = sum(x["is"] != "found" for x in crust)
        out += ["", f"CRUSTS (not counted above): {k} of {len(crust)} missing ({_pct(k, len(crust))}; random dates: "
                f"{_pct(sum(1 - x['luck'] for x in crust), len(crust))})."]
        out += table(["Winter", "Crust"], [[x["layer"].season, x["layer"].name] for x in crust if x["is"] != "found"]) if k else []
    if basal:
        out += ["", f"Set aside: {basal} layers at the ground, which have no burial date to compare."]
    if undated:
        out += ["", f"Not used: {undated} layers of the layer table (any winter) that no burial date could be found for."]
    return "\n".join(out), [head]


CAUTIONS = """HOW FAR TO TRUST THIS
- The model is run at your plots on weather alone, without any pit. Your records can come from anywhere in the area,
  so part of every gap is real difference in the snow, not a model mistake.
- Crews name a layer by date, and two crews can differ by several days.
- The model can hold a layer nobody recorded. That is not counted against it here.
- Winters 2023-24 and later are left out: they are kept unseen for testing. Records on your fatality list are left out."""


def build(data: dict[str, pd.DataFrame], st: Settings, model: dict, say: Callable[[str], None] = lambda s: None) -> dict[str, str]:
    """The reports by file name. A report that fails says so in its own place and does not stop the others."""
    rec = gather(data, st, model)
    depths, tests, layers, snow = judge_depths(model, rec), judge_tests(model, rec), judge_layers(model, rec), snow_errors(model, rec)
    parts: dict[str, tuple[str, Callable]] = {
        "1-wrong-depth.txt": ("layers at the wrong depth", lambda: text_depths(depths, tests)),
        "2-worst-winters.txt": ("worst winters", lambda: text_winters(judge_winters(model, depths, layers, tests, snow), depths, layers, snow)),
        "3-missed-layers.txt": ("missed layers", lambda: text_missed(layers, rec.basal, rec.undated))}
    out, heads = {}, []
    for name, (title, make) in parts.items():
        try:
            text, head = make()
        except Exception as e:  # noqa: BLE001 - the message could quote a record: its type only
            say(f"The report on {title} could not be written ({type(e).__name__}). The others are fine.")
            continue
        out[name] = f"{text}\n\n{CAUTIONS}\n\n{LABEL}\n"
        heads += head
    first = ["YOUR PRIVATE INFOEX REPORTS", "", *[f"{i}. {h}" for i, h in enumerate(heads, 1)], "", CAUTIONS, "", LABEL]
    return {"0-summary.txt": "\n".join(first) + "\n", **out}


def write(root: Path, texts: dict[str, str], folder: str = "reports") -> Path:
    """A new folder in the vault for each run."""
    stamp = dt.datetime.now().strftime("%Y-%m-%d_%H%M%S")
    out, k = root / folder / stamp, 1
    while out.exists():
        k += 1
        out = root / folder / f"{stamp}-{k}"
    out.mkdir(parents=True)
    for name, text in texts.items():
        (out / name).write_text(text, encoding="utf-8")
    return out


def show(folder: Path) -> None:
    """Page through the reports. ``less`` clears them off the screen when it is closed, and keeps no history file."""
    texts = [p.read_text(encoding="utf-8") for p in sorted(folder.glob("*.txt"))]
    body = ("\n" + "=" * 100 + "\n\n").join(texts)
    if not sys.stdout.isatty():
        print(body)
        return
    env = {k: v for k, v in os.environ.items() if k not in ("LESS", "LESSOPEN", "LESSCLOSE")} | {"LESSHISTFILE": "-", "LESSSECURE": "1"}
    subprocess.run(["less", "-S", "-P", "Space or arrows to move, q to finish"], input=body.encode(), env=env, check=False)


def where(e: Exception) -> str:
    """An error's type and its last line in these tools: enough to fix it, without the message, which could quote a record."""
    here = [f for f in traceback.extract_tb(e.__traceback__) if "infoex" in f.filename]
    return type(e).__name__ + (f" at {Path(here[-1].filename).name} line {here[-1].lineno}" if here else "")
