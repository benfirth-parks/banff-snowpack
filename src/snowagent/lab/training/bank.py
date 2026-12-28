"""One training of the stored model bank's recipe (ADR-950), so the Mac queue can add models to the bank.

The bank holds models trained the same way with different hidden winters and seeds; an idea is judged by switching it
on in all of them. A model belongs there only if it was made by exactly this recipe, so nothing of it is an option:
``config/model_bank/recipe.json`` holds the start genome, the genes that evolve, the ones the lab keeps fixed but the
recipe frees, and four blocks of hidden winters, with a start hardness fix per block fitted without them.

Four guards: the plan is checked before round 1 (no hidden, locked or blind winter trains, in either area); the start
genome's round-1 score must equal the bank's, so a computer with other pits or weather is caught; no hidden winter is
ever scored here; and the winner's hardness fix is refitted without them. Research and decision support only."""

from __future__ import annotations

import contextlib
import json
import os
import re
import shutil
import subprocess
import sys
from collections.abc import Callable, Iterator
from datetime import UTC, datetime
from pathlib import Path

from snowagent.lab.competition.runner import EngineSpec, select_cases
from snowagent.lab.schemas.genome import FREE_GENES_ENV, AgentGenome
from snowagent.lab.settings import LabConfig, load_lab_config
from snowagent.lab.storage.paths import LabPaths
from snowagent.lab.training import loop
from snowagent.lab.training.loso import build_missing

REPO = Path(__file__).resolve().parents[4]
BANK_DIR = REPO / "config" / "model_bank"
RUN_ID = re.compile(r"^[A-Za-z0-9][A-Za-z0-9._-]{0,79}$")
SCORE_TOL = 1e-6  # the start genome's score may differ this much between computers (rounding), not more


def load_recipe(bank_dir: Path = BANK_DIR) -> dict:
    return json.loads((bank_dir / "recipe.json").read_text())


@contextlib.contextmanager
def bank_environment(freed: list[str], hardness_fix: Path) -> Iterator[None]:
    """The recipe's freed genes and the block's start hardness fix, for this process and the workers it starts."""
    new = {FREE_GENES_ENV: ",".join(freed), "SNOWAGENT_HARDFIX": str(Path(hardness_fix).resolve())}
    old = {k: os.environ.get(k) for k in new}
    os.environ.update(new)
    try:
        yield
    finally:
        for k, v in old.items():
            if v is None:
                os.environ.pop(k, None)
            else:
                os.environ[k] = v


def season_of(case_id: str) -> str:
    """The winter of a case, from the date in its id: independent of the manifests that chose the cases."""
    day = next((x for x in case_id.split("_") if re.match(r"^\d{8}", x)), None)
    if day is None:
        raise ValueError(f"no date in case id {case_id!r}")
    y = int(day[:4]) - (int(day[4:6]) < 8)
    return f"{y}-{y + 1}"


def check_plan(plan: dict, hidden: list[str], log: Callable[[str], None] = print) -> dict[str, int]:
    """Refuse a plan that trains on a hidden, locked or blind winter, or without the second area's pits. Returns the
    training cases per area."""
    if not (plan.get("train_area") or {}).get("case_ids"):
        raise ValueError("leak check: no Parker Ridge pits in this plan, so it is not the bank's recipe")
    never = set(hidden) | set(loop.LOCKED_TEST_WINTERS)
    counts = {}
    for area, ids in (("banff", plan["case_ids"]), ("parker", plan["train_area"]["case_ids"])):
        bad = [c for c in ids if season_of(c) in never or season_of(c) >= loop.blind_from()]
        log(f"leak check {area}: {len(ids)} training cases, {len(bad)} from hidden, locked or blind winters")
        if bad or not ids:
            raise ValueError(f"leak check failed for {area}: {bad[:5] or 'no cases'}")
        counts[area] = len(ids)
    return counts


def bank_options(cfg: LabConfig, recipe: dict, hidden: list[str], locked: list[str], seed: int) -> loop.TrainOptions:
    """The recipe as training options. The hidden winters are also excluded by name: the case set already leaves
    their Banff pits out, and this keeps their Parker Ridge pits out too."""
    start = AgentGenome.model_validate(recipe["start"], context={"spec": cfg.genome})
    return loop.TrainOptions.from_config(
        cfg, rounds=recipe["rounds"], population=recipe["population"], survivors=recipe["survivors"], seed=seed,
        case_types=recipe["case_types"], case_set=f"loso_{'+'.join(sorted(hidden))}", splits=["training"],
        initial=[start], engine=EngineSpec(kind="auto", hide_pits=True), locked_seasons=0, stop_when_flat=0,
        trim=True, trimmed_genes={start.family.value: list(recipe["evolve"])}, train_area=recipe["train_area"],
        area_config=str(REPO / recipe["area_config"]), exclude_seasons=sorted({*hidden, *locked}))


def check_start_score(run_dir: Path, start_hash: str, expected: float | None) -> float:
    """The start genome's round-1 score, refused when it is not the bank's: then the pits, weather or model code here
    are not the bank's, and its models could not be compared."""
    rows = loop.load_round(run_dir, 1)["leaderboard"]["ranked"]
    row = next(x for x in rows if x["genome_hash"] == start_hash)
    score = float(row.get("composite_exact") or row["composite"])
    if expected is not None and abs(score - expected) > SCORE_TOL:
        raise ValueError(f"the start model scores {score:.6f} here and {expected:.6f} in the bank: this computer's "
                         "pits, weather or model code differ, so the result does not belong in the bank")
    return score


def refit_hardness(winner: Path, out: Path, hidden: list[str], freed: list[str], workers: int) -> dict:
    """The winner's own hardness fix, fitted without the hidden winters (scripts/fit_hardness_fix.py)."""
    script = str(REPO / "scripts" / "fit_hardness_fix.py")
    table, tmp = out.with_suffix(".parquet"), out.with_suffix(".tmp")
    skip = [x for s in hidden for x in ("--exclude-season", s)]
    env = os.environ | {"SNOWAGENT_HARDFIT_GENOME": str(winner.resolve()), FREE_GENES_ENV: ",".join(freed)}
    for args in (["table", str(table), "--workers", str(workers), *skip], ["fit", str(table), "--out", str(tmp), *skip]):
        if subprocess.run([sys.executable, script, *args], env=env).returncode != 0:
            raise RuntimeError(f"the hardness fix's {args[0]} step failed")
    fix = json.loads(tmp.read_text())
    never = set(hidden) | set(loop.LOCKED_TEST_WINTERS)
    if set(fix["seasons"]) & never or any(s >= loop.blind_from() for s in fix["seasons"]):
        raise RuntimeError("the hardness fix was fitted on a hidden, locked or blind winter")
    os.replace(tmp, out)
    table.unlink(missing_ok=True)
    return fix


def train_bank(paths: LabPaths, config: Path, block: str, seed: int, run_id: str, *, workers: int = 1,
               log: Callable[[str], None] = print, bank_dir: Path = BANK_DIR,
               refit: Callable[..., dict] = refit_hardness) -> dict:
    """Train one model of the bank and return its record (also ``done.json``). The same ``run_id`` resumes it."""
    recipe = load_recipe(bank_dir)
    block = str(block)
    if block not in recipe["hidden_winters"]:
        raise ValueError(f"block {block!r}: must be one of {', '.join(recipe['hidden_winters'])}")
    if not RUN_ID.match(run_id):
        raise ValueError(f"run id {run_id!r} must be 1-80 letters, digits, '.', '_' or '-'")
    hidden = sorted(recipe["hidden_winters"][block])
    out = paths.outputs / "bank_train" / run_id
    run_dir = loop.training_root(paths) / run_id
    job = {"run_id": run_id, "block": block, "seed": int(seed), "hidden": hidden}
    if (out / "job.json").is_file():
        if (old := json.loads((out / "job.json").read_text())) != job:
            raise ValueError(f"{run_id} is already block {old['block']} seed {old['seed']}: give a new --run-id")
    elif run_dir.exists():
        raise ValueError(f"training run {run_id} exists and is not a model bank training: give a new --run-id")
    if (out / "done.json").is_file():
        log(f"{run_id}: done earlier")
        return json.loads((out / "done.json").read_text())
    out.mkdir(parents=True, exist_ok=True)
    (out / "job.json").write_text(json.dumps(job, indent=1))

    with bank_environment(recipe["freed"], bank_dir / f"start_fix_{block}.json"):
        cfg = load_lab_config(config)
        locked = loop.lab_locked_winters(select_cases(paths, "all"))
        opts = bank_options(cfg, recipe, hidden, locked, int(seed))
        build_missing(paths, cfg, ["+".join(hidden)], Path(".").resolve(), workers, log)
        resume = (run_dir / "run.json").is_file()
        _, plan, _, _ = loop.prepare(paths, cfg, opts, run_id, resume)
        counts = check_plan(plan, hidden, log)
        res = loop.run_training(paths, cfg, opts, workers=workers, run_id=run_id, resume=resume, log=log)
        done_rounds = loop.committed_rounds(res.run_dir)
        if not done_rounds or done_rounds[-1] != recipe["rounds"]:  # a stop request: the same command continues it
            raise RuntimeError(f"stopped after {len(done_rounds)} of {recipe['rounds']} rounds")
        start_score = check_start_score(res.run_dir, opts.initial[0].genome_hash,
                                        (recipe.get("start_scores") or {}).get(block))
        top = loop.load_round(res.run_dir, recipe["rounds"])["leaderboard"]["ranked"][0]
        winner = out / "winner.json"
        shutil.copy(res.run_dir / "genomes" / f"{top['genome_hash']}.json", winner)
        log("fitting the winner's hardness fix without the hidden winters")
        refit(winner, out / "winner-fix.json", hidden, recipe["freed"], workers)
    done = job | {"winner": top["genome_hash"], "winner_label": top.get("label"),
                  "training_score": float(top.get("composite_exact") or top["composite"]), "start_score": start_score,
                  "training_cases": counts, "finished_utc": datetime.now(UTC).isoformat(timespec="seconds"),
                  "note": "training score is in sample; no hidden winter was scored. Research and decision support "
                          "only, not an avalanche forecast."}
    (out / "done.json").write_text(json.dumps(done, indent=1))
    return done
