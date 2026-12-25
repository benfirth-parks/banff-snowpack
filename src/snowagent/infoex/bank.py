"""Does a good score against the records go with a good score on hidden pits? (ADR-795)

Scores about 100 stored models against the vault's weak layers and snow depths, on the owner's own computer, and compares
their order with their order on pits none of them trained on. If the two do not move together, picking versions on the
records cannot help. The answer is written in the vault and shown only with ``--show``.

The models file (``scripts/build_infoex_model_bank.py``) is public: settings, and pit scores on each model's hidden winters.
Models are compared only within a group that hid the same winters, because pits of different winters are not equally hard.
"""

from __future__ import annotations

import hashlib
import json
import tempfile
from collections import defaultdict
from collections.abc import Callable
from concurrent.futures import ProcessPoolExecutor, as_completed
from pathlib import Path

import numpy as np

from snowagent.infoex import train as T
from snowagent.infoex.guard import Stopped, VaultError

FORMAT = 1
SEED = 795
DRAWS = 2000
MARK = 0.25  # smallest rank match worth using, set before any score was seen
MIN_PER_PART = 5


def load_models(f: Path) -> dict:
    if not f.is_file():
        raise VaultError(f"No models file at {f}.")
    bank = json.loads(f.read_text())
    if bank.get("format") != FORMAT:
        raise VaultError("This models file is for another version of the tools. Update them first.")
    late = sorted({s for m in bank["models"] for s in m["hidden"] if s > T.LAST_OPEN})
    if late:
        raise VaultError(f"The models file has pit scores from winters that must stay out: {', '.join(late)}.")
    return bank


def _start(pack: str, fixes: str) -> None:
    T._worker(pack)
    T._W["fixes"] = Path(fixes)


def _model_runs(task: tuple[dict, list[dict]]) -> tuple[str, list[dict]]:
    """One model over every plot-winter: its weak layers and daily depths. Workers never get a record."""
    import os

    m, seasons = task
    os.environ["SNOWAGENT_HARDFIX"] = str(T._W["fixes"] / f"{m['fix']}.json")
    out = []
    for s in seasons:
        if s["name"] not in T._W["seasons"]:
            T._W["seasons"][s["name"]] = T.load_season(T._W["pack"] / "seasons" / f"{s['name']}.npz")
        r = T.season_run(T._W["seasons"][s["name"]], s["code"], T._genome(m["genome"]))
        out.append({"key": [s["plot"], s["season"]], "layers": [[b.isoformat(), k] for b, k in r["layers"]],
                    "hs": {d.isoformat(): round(v, 1) for d, v in r["hs"].items()}})
    return m["id"], out


def _runs(rows: list[dict]) -> dict:
    import datetime as dt

    day = dt.date.fromisoformat
    return {tuple(r["key"]): {"layers": [(day(b), k) for b, k in r["layers"]], "hs": {day(d): v for d, v in r["hs"].items()}}
            for r in rows}


def run_models(folder: Path, bank: dict, out: Path, workers: int, say: Callable[[str], None]) -> dict[str, dict]:
    """Model id -> its runs. Finished models are kept in ``out``, so the same command carries on where it stopped."""
    pack = T.load_pack(folder)
    out.mkdir(parents=True, exist_ok=True)
    todo = [m for m in bank["models"] if not (out / f"{m['id']}.json").is_file()]
    say(f"{len(bank['models'])} models over {len(pack['seasons'])} plot-winters, {workers} at a time on this computer.")
    with tempfile.TemporaryDirectory() as tmp:  # public files only
        for k, v in bank["fixes"].items():
            (Path(tmp) / f"{k}.json").write_text(json.dumps(v))
        pool = ProcessPoolExecutor(workers, initializer=_start, initargs=(str(folder), tmp))
        try:
            jobs = [pool.submit(_model_runs, (m, pack["seasons"])) for m in todo]
            for i, j in enumerate(as_completed(jobs), len(bank["models"]) - len(todo) + 1):
                mid, rows = j.result()
                T._save(out / f"{mid}.json", {"runs": rows})
                if i % 10 == 0 or i == len(bank["models"]):
                    say(f"  {i} of {len(bank['models'])} models done")
        except KeyboardInterrupt:
            raise Stopped("Stopped. The same command carries on from the last finished model.") from None
        finally:
            pool.shutdown(wait=True, cancel_futures=True)
    return {m["id"]: _runs(json.loads((out / f"{m['id']}.json").read_text())["runs"]) for m in bank["models"]}


# ----------------------------------------------------------------------------------------------------- the comparison

def _ranks(x: np.ndarray) -> np.ndarray:
    _, inv, n = np.unique(x, return_inverse=True, return_counts=True)
    return (np.cumsum(n) - (n + 1) / 2)[inv]


def rank_match(groups: list[tuple[np.ndarray, np.ndarray]]) -> float | None:
    """Rank correlation inside groups, pooled: each side's ranks are centred and scaled in its own group first."""
    a, b = [], []
    for x, y in groups:
        if len(x) >= MIN_PER_PART:
            a.append((_ranks(x) - (len(x) - 1) / 2) / len(x))
            b.append((_ranks(y) - (len(y) - 1) / 2) / len(y))
    if not a:
        return None
    u, v = np.concatenate(a), np.concatenate(b)
    d = float(np.sqrt((u @ u) * (v @ v)))
    return None if d == 0 else float(u @ v) / d


def compare(rows: list[dict], x: str, y: str = "pits") -> dict:
    """How far the order by ``x`` matches the order by ``y``, with a 90% range and the chance of as much from shuffling."""
    by = defaultdict(list)
    for r in rows:
        if r.get(x) is not None and r.get(y) is not None:
            by[r["group"]].append((r[x], r[y]))
    g = [tuple(np.array(v, float).T) for v in by.values() if len(v) >= MIN_PER_PART]
    r = rank_match(g)
    if r is None:
        return {"n": sum(len(a) for a, _ in g), "groups": len(g), "match": None}
    rng = np.random.default_rng(SEED)
    boot, null = [], []
    for _ in range(DRAWS):
        pick = [rng.integers(0, len(a), len(a)) for a, _ in g]
        b = rank_match([(a[i], c[i]) for (a, c), i in zip(g, pick, strict=True)])
        if b is not None:
            boot.append(b)
        null.append(rank_match([(a, rng.permutation(c)) for a, c in g]) or 0.0)
    lo, hi = np.percentile(boot, [5, 95])
    return {"n": sum(len(a) for a, _ in g), "groups": len(g), "match": round(r, 3), "range_90": [round(float(lo), 3), round(float(hi), 3)],
            "chance": round((1 + sum(v >= r for v in null)) / (1 + len(null)), 3)}


def verdict(c: dict) -> str:
    if c["match"] is None:
        return "no answer"
    if c["match"] >= MARK and c["chance"] <= 0.05:
        return "yes"
    return "no" if c["range_90"][1] < MARK else "can't tell"


def score_models(bank: dict, runs: dict[str, dict], obs: T.Observed) -> list[dict]:
    """One row per model. ``open``: the winters it could train on, as a training would use the records. ``hidden``: the rest."""
    rows = []
    for m in bank["models"]:
        r, hid = runs[m["id"]], set(m["hidden"])
        every = {k[1] for k in r}
        row = {"id": m["id"], "group": m["group"], "family": m["family"], **{k: m[k] for k in ("pits", "half_a", "half_b")}}
        for name, w in (("open", every - hid), ("hidden", every & hid)):
            p = T.record_parts(r, obs, w)
            row |= {f"{name}_layers": p["layers"], f"{name}_depth": p["depth"], name: T.record_score(r, obs, w)}
        rows.append(row)
    return rows


def summary(rows: list[dict]) -> dict:
    res = {k: compare(rows, k) for k in ("open", "open_layers", "open_depth", "hidden", "hidden_layers", "hidden_depth")}
    res["pits_against_pits"] = compare(rows, "half_a", "half_b")
    return {"mark": MARK, "answer": verdict(res["open"]), "comparisons": res}


ANSWER = {
    "yes": "**Yes.** Models that fit your records better also tend to do better on hidden pits. Picking on the records can help.",
    "no": "**No.** A better fit to your records does not go with a better score on hidden pits. Picking on the records this way won't help.",
    "can't tell": "**Can't tell.** Any link is too weak or too uncertain to see with these models.",
    "no answer": "**No answer.** Too few records could be matched to compare the models."}
LINES = [("open", "Records, winters open to training (**decides**)"), ("open_layers", "- weak layers only"), ("open_depth", "- snow depth only"),
         ("hidden", "Records, the hidden winters themselves"), ("hidden_layers", "- weak layers only"), ("hidden_depth", "- snow depth only"),
         ("pits_against_pits", "Yardstick: half the hidden pits against the other half")]


def markdown(s: dict) -> str:
    out = ["# Does fitting the records go with fitting hidden pits?", "", "Research and decision support only, not an avalanche forecast.",
           "", ANSWER[s["answer"]], "",
           "A match of 1 means the same order of models, 0 means no link. \"Chance\" is how often shuffled models match as well.", "",
           "| Compared with the hidden pits | Match | 90% range | Chance | Models |", "|---|---|---|---|---|"]
    for k, name in LINES:
        c = s["comparisons"][k]
        out.append(f"| {name} | " + ("not enough records | | " if c["match"] is None else
                   f"{c['match']:+.2f} | {c['range_90'][0]:+.2f} to {c['range_90'][1]:+.2f} | {c['chance']:.0%} ") + f"| {c['n']} |")
    out += ["", f"Yes needs a match of at least {s['mark']:.2f} and a chance of 5% or less. No needs the whole range below {s['mark']:.2f}.",
            "Models trained alike are not independent, so the ranges are somewhat too narrow.", ""]
    return "\n".join(out)


def write(out: Path, rows: list[dict], s: dict) -> Path:
    import csv

    out.mkdir(parents=True, exist_ok=True)
    (out / "summary.json").write_text(json.dumps(s, indent=1))
    (out / "summary.md").write_text(markdown(s))
    with open(out / "models.csv", "w", newline="", encoding="utf-8") as fh:
        w = csv.DictWriter(fh, fieldnames=list(rows[0]))
        w.writeheader()
        w.writerows(rows)
    return out / "summary.md"


def answer(folder: Path, models: Path, obs: T.Observed, runs_dir: Path, out: Path, workers: int, say: Callable[[str], None]) -> Path:
    """The whole test; returns the summary's place in the vault and says nothing about it. ``folder`` is the training pack."""
    bank = load_models(models)
    mid = hashlib.sha256(models.read_bytes()).hexdigest()[:12]
    rows = score_models(bank, run_models(folder, bank, runs_dir / mid, workers, say), obs)
    return write(out / mid, rows, summary(rows))
