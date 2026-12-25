"""Is too little new snow or too much settling to blame when a buried layer sits at the wrong depth? (twelfth list 32, ADR-862)

Compares one stored model with the vault's records in three steps: its 24-hour new snow with the measured 24-hour snow, its
depth above each dated weak layer in the first week with the recorded depth, and how that gap changes later. The answer is
written in the vault and nothing leaves it. The rules for reading it were fixed before any record was compared.
"""

from __future__ import annotations

import datetime as dt
import json
import os
from collections import defaultdict
from concurrent.futures import ProcessPoolExecutor
from pathlib import Path

import numpy as np
import pandas as pd

from snowagent.infoex import train as T
from snowagent.infoex.checks import infoex_layers
from snowagent.infoex.guard import Stopped, VaultError
from snowagent.infoex.match import place
from snowagent.infoex.settings import Settings

WEEK, LATER = (3, 10), (21, 60)  # days after burial
MIN_DEPTH_CM = 5.0
MIN_LAYERS, MIN_WINTERS = 10, 5
WRONG = 0.10
DRAWS, SEED = 2000, 862


def load_model(f: Path) -> dict:
    try:
        g = json.loads(f.read_text())["genome"]
        return {k: g[k] for k in ("schema_version", "family", "genes")}
    except (OSError, ValueError, KeyError, TypeError):
        raise VaultError(f"No stored model at {f}.") from None


def _season(task: tuple[str, str, dict]) -> dict:
    name, code, genome = task
    r = T.season_run(T.load_season(T._W["pack"] / "seasons" / f"{name}.npz"), code, T._genome(genome))
    return {"marks": r["marks"]}


def model_depth(run: dict, day: dt.date, surface: dt.date) -> float | None:
    """How deep (cm) the snow surface of ``surface`` sits on ``day`` in the model."""
    days = run["marks"]["days"]
    i, j = (day - days[0]).days, (surface - days[0]).days
    return float(run["marks"]["cm"][i, j]) if 0 <= j <= i < len(days) else None


def new_snow(wx: pd.DataFrame, runs: dict, st: Settings) -> list[tuple[str, float, float]]:
    """(winter, measured, model) sums of 24-hour new snow per plot-winter, over the days with a measurement."""
    if wx.empty or "hn24_cm" not in wx:
        return []
    got: dict[tuple, dict] = defaultdict(lambda: defaultdict(list))
    for r in place(wx, st).to_dict("records"):
        if (r["plot"], r["season"]) in runs and r["hn24_cm"] is not None and not pd.isna(r["hn24_cm"]):
            got[(r["plot"], r["season"])][r["date_local"]].append(float(r["hn24_cm"]))
    out = []
    for k, by_day in got.items():
        rows = [(np.mean(v), m) for d, v in by_day.items() if (m := model_depth(runs[k], d, d - dt.timedelta(days=1))) is not None]
        if rows:
            out.append((k[1], float(sum(a for a, _ in rows)), float(sum(b for _, b in rows))))
    return out


def layer_gaps(pwl: pd.DataFrame, runs: dict, st: Settings) -> tuple[list, list]:
    """(winter, log of model over recorded depth) per layer in its first week, and the change of that later."""
    lay = infoex_layers(pwl, True)
    if lay.empty:
        return [], []
    logs: dict[tuple, dict[str, list]] = defaultdict(lambda: {"week": [], "later": []})
    for r in place(lay, st, region_wide=True).to_dict("records"):
        run = runs.get((r["plot"], r["season"]))
        if run is None or r["basal"]:
            continue
        for d, _, lo, hi in r["history"]:
            z = [x for x in (lo, hi) if x is not None]
            m = model_depth(run, d, r["burial"])
            part = next((p for p, (a, b) in (("week", WEEK), ("later", LATER)) if a <= (d - r["burial"]).days <= b), None)
            if part and z and m is not None and np.mean(z) >= MIN_DEPTH_CM:
                logs[(r["season"], r["burial"], r["family"])][part].append(np.log(max(m, 1.0) / np.mean(z)))
    week = [(k[0], float(np.mean(v["week"]))) for k, v in logs.items() if v["week"]]
    later = [(k[0], float(np.mean(v["later"]) - np.mean(v["week"]))) for k, v in logs.items() if v["week"] and v["later"]]
    return week, later


def _range(rows: list[tuple], stat) -> dict | None:
    """The gap (0.1 = the model has 10% more) with its 90% range from resampling whole winters."""
    winters = sorted({r[0] for r in rows})
    if len(winters) < MIN_WINTERS:
        return None
    by = {w: [r for r in rows if r[0] == w] for w in winters}
    rng = np.random.default_rng(SEED)
    vals = [stat([r for w in rng.choice(winters, len(winters)) for r in by[w]]) for _ in range(DRAWS)]
    lo, hi = np.percentile(vals, [5, 95])
    gap = stat(rows)
    return {"gap": gap, "lo": float(lo), "hi": float(hi), "n": len(rows), "winters": len(winters),
            "wrong": abs(gap) >= WRONG and (lo > 0 or hi < 0)}


def read(snow: list, week: list, later: list) -> dict[str, dict | None]:
    def ratio(rows):
        a = sum(r[1] for r in rows)
        return sum(r[2] for r in rows) / a - 1.0 if a > 0 else 0.0

    def depth(rows):
        return float(np.exp(np.mean([r[1] for r in rows])) - 1.0)

    return {"snow": _range(snow, ratio) if sum(r[1] for r in snow) > 0 else None,
            "week": _range(week, depth) if len(week) >= MIN_LAYERS else None,
            "later": _range(later, depth) if len(later) >= MIN_LAYERS else None}


def words(res: dict[str, dict | None]) -> str:
    def line(name: str, r: dict | None, unit: str) -> str:
        if r is None:
            return f"- {name}: too few records to say."
        side = "more" if r["gap"] >= 0 else "less"
        return (f"- {name}: the model has {abs(r['gap']):.0%} {side} (90% range {r['lo']:+.0%} to {r['hi']:+.0%}; {r['n']} {unit}, "
                f"{r['winters']} winters). {'Counts as wrong.' if r['wrong'] else 'Not clearly wrong.'}")

    snow, week, later = res["snow"], res["week"], res["later"]
    out = ["# Is new snow or settling to blame when layers sit at the wrong depth?", "",
           "Research and decision support only, not an avalanche forecast. This answer stays in the vault.", "",
           line("24-hour new snow", snow, "plot-winters"),
           line("Snow above a layer, 3 to 10 days after burial", week, "layers"),
           line("Change in that gap by 21 to 60 days", later, "layers"), "", "What it means:"]
    said = []
    if snow and snow["wrong"]:
        said.append(f"- The model's new snow is too {'deep' if snow['gap'] > 0 else 'shallow'}.")
    if week and week["wrong"]:
        if snow and not snow["wrong"]:
            said.append("- Layers sit wrong within a week although new snow matches the boards. Most likely the layers were measured "
                        "where it snows more or less than at our plots.")
        elif snow is None:
            said.append("- Layers sit wrong within a week. Without board readings this can be new snow or a different site.")
        else:
            said.append("- Layers are already wrong within a week, " + ("in the same direction as the new snow." if
                        (week["gap"] > 0) == (snow["gap"] > 0) else "but the other way from the new snow, so the site or early settling plays a part."))
    if later and later["wrong"]:
        said.append(f"- The gap grows later: the model's snow settles too {'little' if later['gap'] > 0 else 'much'} after the first week.")
    if not said:
        said.append("- No part is clearly wrong." if snow and week and later else "- No clear answer from the parts that could be read.")
    return "\n".join([*out, *said, ""])


def run(ctx) -> Path:
    """The test for ``run-all``: writes ``answer.md`` in the vault."""
    genome = load_model(ctx.file("model"))
    pack = T.load_pack(ctx.pack)
    os.environ.pop("SNOWAGENT_HARDFIX", None)  # the stored model's own hardness correction; depths do not depend on it
    ctx.say(f"  one model over {len(pack['seasons'])} plot-winters")
    pool = ProcessPoolExecutor(ctx.workers, initializer=T._worker, initargs=(str(ctx.pack),))
    try:
        res = list(pool.map(_season, [(s["name"], s["code"], genome) for s in pack["seasons"]]))
    except KeyboardInterrupt:
        raise Stopped("Stopped.") from None
    finally:
        pool.shutdown(wait=True, cancel_futures=True)
    runs = {(s["plot"], s["season"]): r for s, r in zip(pack["seasons"], res, strict=True)}
    week, later = layer_gaps(ctx.data.get("pwl", pd.DataFrame()), runs, ctx.settings)
    out = ctx.out / "answer.md"
    out.parent.mkdir(parents=True, exist_ok=True)
    out.write_text(words(read(new_snow(ctx.data.get("weather", pd.DataFrame()), runs, ctx.settings), week, later)))
    return out


def check(pack: Path, files: Path, opts: dict) -> None:
    T.load_pack(pack)
    load_model(files / opts.get("model", ""))
