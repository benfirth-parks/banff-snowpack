"""Train the snowpack model against the vault's records as well as the pits, on the owner's own computer (ADR-790).

The owner runs ``snowagent-infoex train`` in his own terminal. Everything about the records stays in the vault: the
scores against them are written to ``<vault>/training/`` and never shown. ``train-export`` copies out the trained model
settings and nothing else. No record is a model input: the records only help to choose between versions.

Everything public comes from a training pack (``scripts/build_infoex_training_pack.py``): the starting models, the pit
cases of the open winters, and each plot-winter's weather. For each start, two trainings with the same random draws:
``P`` picks versions on the pits alone, ``I`` on the pits plus the records. Comparing them shows what the records add.
"""

from __future__ import annotations

import datetime as dt
import hashlib
import json
import os
import time
from collections import defaultdict
from collections.abc import Callable
from concurrent.futures import ProcessPoolExecutor
from dataclasses import dataclass
from functools import partial
from pathlib import Path

import numpy as np
import pandas as pd

from snowagent.infoex.checks import infoex_layers
from snowagent.infoex.guard import Stopped, VaultError
from snowagent.infoex.match import place
from snowagent.infoex.settings import Settings

ARMS = ("P", "I")
WEIGHT = 0.25        # of the InfoEx score (0-100) beside the pit score (0-100)
PIT_FLOOR = 0.5      # a version this far below its start on the pits cannot be picked
LAYER_SHARE = 0.7    # weak layers; the rest is snow depth
TOL_DAYS = 3         # burial dates this close are the same layer
LAST_OPEN = "2022-2023"  # 2023-26 are the locked check winters, 2026-27 the blind test: never trained on
WEAK = ("FC", "DH", "SH")
PACK_FILE = "pack.json"


@dataclass
class Observed:
    """What the training needs of the records: held in memory by the main process only."""
    layers: dict[tuple[str, str], list[tuple[dt.date, str | None]]]  # (plot, winter) -> burial date and grain family
    depth: dict[tuple[str, str], dict[dt.date, float]]                # (plot, winter) -> day -> cm

    def winters(self) -> set[str]:
        return {s for _, s in (*self.layers, *self.depth)}


def observed(data: dict[str, pd.DataFrame], st: Settings, join: bool = False) -> Observed:
    """Weak layers and snow depths at the plots, open winters only. ``data`` has already passed the fatality list.
    ``join`` dates unnamed layers (ADR-795); it is off here so that trainings started before it stay valid."""
    layers: dict = defaultdict(list)
    lay = infoex_layers(data["pwl"], join) if "pwl" in data else pd.DataFrame()
    if not lay.empty:
        for r in place(lay, st, region_wide=True).to_dict("records"):
            if r["season"] <= LAST_OPEN and not r["basal"] and r["family"] != "CR":
                item = (r["burial"], r["family"])
                if item not in layers[(r["plot"], r["season"])]:
                    layers[(r["plot"], r["season"])].append(item)
    depth: dict = defaultdict(dict)
    if "weather" in data and "hs_cm" in data["weather"]:
        for r in place(data["weather"], st).to_dict("records"):
            if r["season"] <= LAST_OPEN and r["hs_cm"] is not None and not pd.isna(r["hs_cm"]):
                depth[(r["plot"], r["season"])][r["date_local"]] = float(r["hs_cm"])
    return Observed(dict(layers), dict(depth))


# ---------------------------------------------------------------------------------------- score against the records

def layer_f(pairs: list[tuple[list, list]]) -> float | None:
    """Balance (F score, 0-1) of recorded layers the model has and model layers the records name, over plot-winters
    ``(recorded, model)`` of (burial date, grain). Another weak grain type on the right date is half a find."""
    got = seen = backed = made = 0.0
    for obs, mod in pairs:
        for d, fam in obs:
            near = [k for b, k in mod if abs((b - d).days) <= TOL_DAYS]
            got += 0.0 if not near else 1.0 if fam is None or fam in near else 0.5
        seen += len(obs)
        backed += sum(any(abs((b - d).days) <= TOL_DAYS for d, _ in obs) for b, _ in mod)
        made += len(mod)
    if not seen:
        return None
    r, p = got / seen, backed / made if made else 0.0
    return 0.0 if r + p == 0 else 2 * r * p / (r + p)


def depth_fit(rows: list[tuple[str, float, float]]) -> float | None:
    """1 minus the relative depth error (0-1), after one ratio per plot; rows of (plot, recorded, model) in cm."""
    if not rows:
        return None
    df = pd.DataFrame(rows, columns=["plot", "obs", "mod"])
    vals = []
    for _, g in df.groupby("plot"):
        if g["obs"].sum() <= 0:
            continue
        k = g["obs"].sum() / g["mod"].sum() if g["mod"].sum() > 0 else 0.0
        vals.append((max(0.0, 1.0 - float((k * g["mod"] - g["obs"]).abs().sum() / g["obs"].sum())), len(g)))
    return float(np.average([v for v, _ in vals], weights=[n for _, n in vals])) if vals else None


def record_parts(runs: dict[tuple[str, str], dict], obs: Observed, winters: set[str]) -> dict[str, float | None]:
    """The two parts (0-1) for one version: ``runs`` is (plot, winter) -> its layers and daily depths."""
    keys = [k for k in runs if k[1] in winters]
    return {"layers": layer_f([(obs.layers[k], runs[k]["layers"]) for k in keys if obs.layers.get(k)]),
            "depth": depth_fit([(k[0], z, runs[k]["hs"][d]) for k in keys for d, z in obs.depth.get(k, {}).items() if d in runs[k]["hs"]])}


def record_score(runs: dict[tuple[str, str], dict], obs: Observed, winters: set[str]) -> float | None:
    """0-100 for one version."""
    p = record_parts(runs, obs, winters)
    parts = [(v, w) for v, w in ((p["layers"], LAYER_SHARE), (p["depth"], 1 - LAYER_SHARE)) if v is not None]
    return 100.0 * sum(v * w for v, w in parts) / sum(w for _, w in parts) if parts else None


# ------------------------------------------------------------------------------------------------ model runs (workers)

_W: dict = {}


def _worker(pack: str) -> None:
    """Workers get model settings and public files, never a record."""
    import signal
    import warnings

    from snowagent.lab.settings import load_lab_config

    warnings.filterwarnings("ignore")
    try:
        signal.signal(signal.SIGINT, signal.SIG_IGN)  # Ctrl-C is answered once, by the main process
    except ValueError:  # not the main thread (tests)
        pass
    _W.update(pack=Path(pack), seasons={}, weights=load_lab_config(Path(pack) / "lab.yaml").scoring_weights)


def _genome(d: dict):
    from snowagent.lab.schemas.genome import AgentFamily, AgentGenome

    return AgentGenome.model_construct(schema_version=d["schema_version"], family=AgentFamily(d["family"]),
                                       genes=d["genes"], label=None, origin="file", parents=[])


def _case_scores(task: tuple[str, str, list[dict]]) -> list[float]:
    """The pit score of each version on one weather-only pit case."""
    from snowagent.lab.agents.process import ProcessAgent
    from snowagent.lab.benchmark.loader import load_visible_case, read_manifest
    from snowagent.lab.competition import scoring
    from snowagent.lab.competition.runner import stamp_prediction, without_pits
    from snowagent.lab.competition.truth import scoring_truth

    case, fix, genomes = task
    os.environ["SNOWAGENT_HARDFIX"] = str(_W["pack"] / "starts" / fix)
    d = _W["pack"] / "cases" / case  # read again each round: all cases in memory would take 7 GB in every worker
    m = read_manifest(d)
    vis, truth = without_pits(load_visible_case(d)), scoring_truth(d, m).truth_profile
    out = []
    for g in genomes:
        s = scoring.score_case(stamp_prediction(ProcessAgent(_genome(g)).predict(vis, 21), m), truth, m.target_scope)
        s.pop("status", None)
        out.append(float(scoring.case_composite(s, _W["weights"])))
    return out


def load_season(f: Path) -> dict:
    from snowagent.lab.agents.column import Forcing

    with np.load(f, allow_pickle=False) as z:
        wx = Forcing(**{k: z[k] if k in z.files else None for k in ("t", "ta", "rh", "vw", "sw", "lw", "psum", "measured", "hs", "dw")})
        start = pd.Timestamp(str(z["start"]))
    return {"wx": wx, "times": start + pd.to_timedelta(np.round(wx.t).astype(int), unit="h")}


def season_run(season: dict, code: str, genome) -> dict:
    """One weather-only winter: the buried weak layers (burial date, grain), the daily snow depth, and each layer's days."""
    from snowagent.lab.agents import fastcol
    from snowagent.ops.main_model import model_parts, site_rows
    from snowagent.web.weak_layers import DAY_HOUR, track_season

    g, new_ext, _ = model_parts(genome)
    look = {**g, "proc_sw_hardfix": "off"}  # three quarters of the time, and it changes hardness only, which is not used here
    wx, times = season["wx"], season["times"]

    def ext():  # as step_season: the calendar settings need the date of hour 0
        e = new_ext()
        e.doy = float(min(times[0].dayofyear, 365))
        return e

    noon = np.flatnonzero(times.hour == DAY_HOUR)
    depth, cols = fastcol.run_at(wx, None, g, ext, code, float(wx.t[-1]), noon)
    now, marks = [], np.full((len(noon), len(noon)), np.nan, np.float32)
    for col, i in cols:
        ts, n = times[i], int(np.searchsorted(noon, i))
        # the snow younger than an old surface lies above it (a merged element carries its snow's mean age)
        above = np.concatenate([[0.0], np.cumsum(col.dz[::-1])]) * 100.0
        marks[n, : n + 1] = above[np.searchsorted(np.maximum.accumulate(col.age[::-1]), wx.t[i] - wx.t[noon[: n + 1]])]
        now.append({"t": ts.strftime("%Y-%m-%dT%H"), "hs": round(col.hs * 100, 1),
                    "L": site_rows(col, look, None, (wx, float(wx.t[i]), code, ts.dayofyear + ts.hour / 24.0))})
    hs = pd.Series(depth, index=times)
    season_log = track_season(now)
    tracks = season_log["tracks"]
    when = [dt.date.fromisoformat(d) for d in season_log["dates"]]
    days: dict[int, dict] = {t["id"]: {} for t in tracks}
    for d, day in zip(when, season_log["days"], strict=True):
        for x in day["layers"]:
            if x["id"] in days:
                days[x["id"]][d] = (x["depth"], x["dz"], x["hard"], x["sk38"])
    daily = hs.resample("D").mean().dropna() * 100.0
    return {"layers": [(dt.date.fromisoformat(t["buried"]), t["kind"]) for t in tracks
                       if t["weak"] and not t["basal"] and t["kind"] in WEAK],
            "hs": {d.date(): float(v) for d, v in daily.items()},
            # every followed layer and what it was on each day it was there: depth to its top (cm), thickness (cm),
            # hand hardness (without the hardness fit), skier index
            "tracks": [{"buried": dt.date.fromisoformat(t["buried"]), "kind": t["kind"], "basal": t["basal"], "weak": t["weak"],
                        "days": days[t["id"]]} for t in tracks],
            # how deep (cm) the snow surface of each earlier day sits: row = day, column = the day it was the surface
            "marks": {"days": [d.date() for d in times[noon]], "cm": marks}}


def _season_runs(task: tuple[str, str, str, list[dict]]) -> list[dict]:
    name, code, fix, genomes = task
    os.environ["SNOWAGENT_HARDFIX"] = str(_W["pack"] / "starts" / fix)
    if name not in _W["seasons"]:
        _W["seasons"][name] = load_season(_W["pack"] / "seasons" / f"{name}.npz")
    return [season_run(_W["seasons"][name], code, _genome(g)) for g in genomes]


# ------------------------------------------------------------------------------------------------------------ the loop

def load_pack(folder: Path) -> dict:
    f = folder / PACK_FILE
    if not f.is_file():
        raise VaultError(f"No training pack in {folder} (no {PACK_FILE}).")
    pack = json.loads(f.read_text())
    if pack.get("format") != 1:
        raise VaultError("This training pack is for another version of the tools. Update them first.")
    late = sorted({s for s in [*(c["season"] for c in pack["cases"]), *(s["season"] for s in pack["seasons"])] if s > LAST_OPEN})
    if late:
        raise VaultError(f"The training pack holds winters that must stay out: {', '.join(late)}.")
    return pack


def pack_id(folder: Path) -> str:
    return hashlib.sha256((folder / PACK_FILE).read_bytes()).hexdigest()[:12]


def objective(arm: str, pit: float, rec: float | None, start_pit: float, weight: float = WEIGHT) -> float:
    if pit < start_pit - PIT_FLOOR:
        return float("-inf")
    return pit + weight * rec if arm != "P" and rec is not None else pit


def _save(f: Path, obj: dict) -> None:
    f.parent.mkdir(parents=True, exist_ok=True)
    tmp = f.with_suffix(".part")
    tmp.write_text(json.dumps(obj))
    tmp.replace(f)


def _spec(folder: Path, free: list[str]):
    from snowagent.lab.settings import load_lab_config

    return load_lab_config(folder / "lab.yaml").genome.trimmed_spec({"process_settle": free})


def _plain(g) -> dict:
    return {"schema_version": g.schema_version, "family": g.family.value, "genes": g.genes}


def start_genome(folder: Path, group: str, spec):
    from snowagent.lab.genome import make_genome

    d = json.loads((folder / "starts" / f"{group}.json").read_text())
    return make_genome(d["family"], d["genes"], spec)


def pit_table(pool, pack: dict, group: str, genomes: list[dict]) -> tuple[list[str], np.ndarray]:
    """The winter of each pit this start may see, and its score (0-1): a row per pit, a column per version."""
    hidden = set(pack["groups"][group])
    cases = [c for c in pack["cases"] if c["season"] not in hidden]
    rows = list(pool.map(_case_scores, [(c["id"], f"fix-{group}.json", genomes) for c in cases], chunksize=4))
    return [c["season"] for c in cases], np.array(rows)


def pit_scores(pool, pack: dict, group: str, genomes: list[dict]) -> list[float]:
    """Mean pit score (0-100) of each version on the pits this start may see."""
    return [float(p) for p in 100.0 * np.mean(pit_table(pool, pack, group, genomes)[1], axis=0)]


def start_runs(pool, pack: dict, group: str, genome: dict) -> dict[tuple[str, str], dict]:
    """One version's weather-only winters, without the winters hidden from this start."""
    seasons = [s for s in pack["seasons"] if s["season"] not in set(pack["groups"][group])]
    runs = pool.map(_season_runs, [(s["name"], s["code"], f"fix-{group}.json", [genome]) for s in seasons])
    return {(s["plot"], s["season"]): r[0] for s, r in zip(seasons, runs, strict=True)}


def train_one(pool, folder: Path, pack: dict, group: str, seed: int, arm: str, obs: Observed | None, state_file: Path,
              say: Callable[[str], None], score: Callable = record_score, weight: float = WEIGHT, way: str | None = None) -> dict:
    """One training, resumed from its last finished round. The state file (in the vault) is the only record of scores.
    ``score`` is the score against the records (as ``record_score``) and ``weight`` its share beside the pits. ``way``
    names another way for the records to steer (``ways.WAYS``); without one, nothing differs from the first training."""
    from snowagent.infoex import ways
    from snowagent.lab.genome import make_genome
    from snowagent.lab.training.evolve import children

    how = ways.WAYS[way] if way else None
    spec = _spec(folder, [k for k in pack["free"] if how is None or how.free is None or k in how.free])
    hidden = set(pack["groups"][group])
    seasons = [s for s in pack["seasons"] if s["season"] not in hidden]
    winters = {s["season"] for s in seasons}
    fix = f"fix-{group}.json"

    keys = [(s["plot"], s["season"]) for s in seasons]
    if how and how.by_pits:
        score = partial(score, shares=ways.pit_weights(pack["cases"], keys, hidden))

    def evaluate(genomes: list[dict]) -> list[dict]:
        """What each version earns: ``pit``, ``rec``, and what its way of using the records also needs."""
        years, table = pit_table(pool, pack, group, genomes)
        rows = [{"g": g, "pit": float(p), "rec": None} for g, p in zip(genomes, 100.0 * np.mean(table, axis=0), strict=True)]
        if arm == "P" or obs is None:
            return rows
        runs = list(pool.map(_season_runs, [(s["name"], s["code"], fix, genomes) for s in seasons]))
        have = sorted(winters & obs.winters())
        for i, x in enumerate(rows):
            mine = {k: r[i] for k, r in zip(keys, runs, strict=True)}
            x["rec"] = score(mine, obs, winters)
            if how and how.rule == "ties":
                x["pit_w"] = {w: [100.0 * float(sum(col)), len(col)] for w in sorted(set(years))
                              for col in ([v for v, y in zip(table[:, i], years, strict=True) if y == w],)}
            if how and how.halves:  # one score for each round's winters, as survivors are ranked again in later rounds
                x["by_round"] = [score(mine, obs, ways.half(have, seed, r, pack["rounds"])) for r in range(1, pack["rounds"] + 1)]
        return rows

    def keep(rows: list[dict], start_pit: float, r: int) -> list[dict]:
        if how is None or arm == "P" or obs is None:
            return sorted(rows, key=lambda x: -objective(arm, x["pit"], x["rec"], start_pit, weight))[: pack["survivors"]]  # ties keep the older one
        if how.halves:
            rows = [x | {"rec": x["by_round"][r - 1]} for x in rows]
        return ways.survivors(how.rule, rows, start_pit, r, pack["rounds"], weight, pack["survivors"])

    if state_file.is_file():
        state = json.loads(state_file.read_text())
    else:
        g = start_genome(folder, group, spec)
        first = evaluate([_plain(g)])
        state = {"round": 0, "start_pit": first[0]["pit"], "pool": first, "seen": [g.genome_hash]}
        _save(state_file, state)
    for r in range(state["round"] + 1, pack["rounds"] + 1):
        t0 = time.time()
        best = [make_genome(x["g"]["family"], x["g"]["genes"], spec) for x in state["pool"][: pack["survivors"]]]
        kids = [k for k, _ in children(best, pack["population"] - len(best), r, seed, pack["mutation_strength"],
                                       pack["crossover_share"], spec, set(state["seen"]))]
        rows = state["pool"][: pack["survivors"]] + evaluate([_plain(k) for k in kids])
        state |= {"round": r, "pool": keep(rows, state["start_pit"], r), "seen": state["seen"] + [k.genome_hash for k in kids]}
        _save(state_file, state)
        say(f"  round {r} of {pack['rounds']} done ({time.time() - t0:.0f} s)")
    return state


def plan(pack: dict) -> list[tuple[str, int, str]]:
    """Every training, both sides of a start next to each other, all groups before a second random start."""
    return [(g, s, a) for s in pack["seeds"] for g in sorted(pack["groups"]) for a in ARMS]


def _name(g: str, s: int, a: str) -> str:
    return f"{g}-{s}-{a}"


def run(folder: Path, vault_root: Path, obs: Observed, inputs: str, workers: int, say: Callable[[str], None]) -> Path:
    """All trainings; returns the folder in the vault. Repeating the command carries on where it stopped."""
    pack = load_pack(folder)
    out = vault_root / "training" / f"{pack_id(folder)}-{inputs}"
    todo = plan(pack)
    say(f"{len(todo)} trainings of {pack['rounds']} rounds, {workers} at a time on this computer.")
    pool = ProcessPoolExecutor(workers, initializer=_worker, initargs=(str(folder),))
    try:
        for i, (g, s, a) in enumerate(todo, 1):
            f = out / f"{_name(g, s, a)}.json"
            if f.is_file() and json.loads(f.read_text())["round"] >= pack["rounds"]:
                say(f"Training {i} of {len(todo)}: already finished")
                continue
            say(f"Training {i} of {len(todo)}")
            train_one(pool, folder, pack, g, s, a, obs, f, say)
    except KeyboardInterrupt:
        raise Stopped("Stopped. The same command carries on from the last finished round.") from None
    finally:
        pool.shutdown(wait=True, cancel_futures=True)
    return out


def export(out: Path, folder: Path) -> dict:
    """The trained settings and nothing else: no score, no count, nothing about the records."""
    pack = load_pack(folder)
    runs = {}
    for g, s, a in plan(pack):
        f = out / f"{_name(g, s, a)}.json"
        if not f.is_file() or (st := json.loads(f.read_text()))["round"] < pack["rounds"]:
            raise VaultError("The training is not finished. Run `snowagent-infoex train` again: it carries on where it stopped.")
        runs[_name(g, s, a)] = {k: st["pool"][0]["g"][k] for k in ("schema_version", "family", "genes")}
    return {"what": "Trained snowpack model settings. No InfoEx record, score or count is in this file.",
            "pack": pack_id(folder), "runs": runs}
