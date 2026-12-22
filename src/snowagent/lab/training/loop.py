"""The local training loop, ``snowagent lab train`` (owner, 2026-10-05; ADR-066, ADR-067).

"One training round should be taking the historical weather forecasts and weather actuals before every observed pit
for all seasons. The two top agents then get mutated to create a new set of agents we can have compete against each
other." So:

- Round 1 scores the initial population (the five family defaults, or genome files) on every training case of the
  case set (split mode ``all`` by default: every season; a ``loso_<season>`` set in the promotion check, training
  split only).
- Each later round keeps the top ``survivors`` (default 2) unchanged and fills the population with mutations of each
  survivor and crossovers of the survivors (``evolve.children``). Agents are ranked by the leaderboard composite
  (the frozen scoring weights; the loop never changes them), ties broken by the mean case composite, then fewer
  failures, then the genome hash.
- Every round logs the train-vs-held-out composite gap of the top two on the monitor season (the milestone-3 hook,
  ``runner.heldout_gap``) and flags it when it widens ``gap_flag_rounds`` rounds in a row. In split mode ``all`` the
  monitor season is ALSO training data: the gap is a warning signal only. The proof is the leave-one-season-out
  check (``loso``, ADR-068).

Layout under ``<data root>/outputs/training/<run_id>/``: ``run.json`` (the plan; a resume uses it unchanged),
``status.json`` (live progress for the UI), ``train.log``, ``genomes/<genome hash>.json`` and ``rounds/rNN/``
(``round.json``, ``population.json`` with each genome's lineage, ``leaderboard.json``, ``scores.parquet``), then
``summary.json``. A round is written to a temporary directory and renamed into place (atomic), then recorded in the
run registry as an ``evolution`` run ``<run_id>-rNN``; a resume re-records a committed round the registry lacks.
The same seed gives the same populations and scores; a killed run resumes at the first uncommitted round, whose
finished (genome, case) pairs come from the cache.
"""

from __future__ import annotations

import hashlib
import json
import os
import shutil
import time
from collections.abc import Callable
from dataclasses import dataclass, field, replace
from datetime import UTC, datetime
from pathlib import Path

import numpy as np
import pandas as pd

from snowagent.lab import LAB_DISCLAIMER, events
from snowagent.lab.agents.physics import engine_physics, physics_keys
from snowagent.lab.agents.segments import SegmentStore
from snowagent.lab.competition import scoring
from snowagent.lab.competition.runner import (
    EngineSpec,
    build_leaderboard,
    case_set_hash,
    heldout_gap,
    leaderboard,
    select_cases,
)
from snowagent.lab.genome import NAMED_MODELS, default_genome, default_genomes, named_genome, upgrade_genome
from snowagent.lab.schemas.genome import STANDARD_FAMILIES, AgentFamily, AgentGenome, GenomeSpec, default_spec
from snowagent.lab.schemas.run import RunKind, RunManifest, ScoringWeights
from snowagent.lab.settings import LabConfig, season_bounds
from snowagent.lab.storage.paths import LabPaths
from snowagent.lab.storage.provenance import git_commit, new_run_id, software_version
from snowagent.lab.storage.registry import RunRegistry
from snowagent.lab.training import area_check, periods
from snowagent.lab.training.cache import ENGINE_FAMILIES, TrainingCache, engine_stamp
from snowagent.lab.training.estimate import (
    child_families,
    estimate_child_rounds,
    estimate_pairs,
    fmt_s,
    guess_note,
    load_timings,
    save_timings,
)
from snowagent.lab.training.evaluate import (
    CaseRef,
    EvalContext,
    build_library,
    case_refs,
    evaluate_population,
)
from snowagent.lab.training.evolve import children, family_slot_children, initial_records
from snowagent.lab.training.screen import screen_sample, screen_threshold

TRAINING_VERSION = "lab-training-1"
GAP_NOTE = ("warning signal only: the monitor season is also training data (split mode all; in a check-loso fold, "
            "one of the training seasons); the evidence that "
            "an evolved agent generalises is `snowagent lab check-loso`")


# ADR-083 (owner, 2026-10-06): a new run locks the 3 most recent seasons of its cases (2023-24 to 2025-26 on the data of
# 2026-10-06): they never train or select agents and analogues never draw on them; each round's leaders are scored on
# them after selection. `--locked-seasons 0` trains on every season. Kept here rather than in config/lab.yaml so that
# the setting, like every training option, stays outside the prediction cache's code hash (ADR-080).
LOCKED_SEASONS = 3
# ADR-243 (audit 2026-12-19): the locked test winters are named, so adding a season to the case sets can never quietly
# move them (with the newest three chosen by date, adding 2026-27 would have made 2023-24 a training winter), and
# the live blind-test winter and anything later never enter a training run or a check (owner 2026-12-11: no training
# on 2026-27 pits until the season ends). Moving either is an owner decision: edit here, with an ADR.
LOCKED_TEST_WINTERS = ("2023-2024", "2024-2025", "2025-2026")
BLIND_FROM = "2026-2027"


def drop_blind(cases: list) -> list:
    """ADR-243: the cases of a training run or check without the blind-test winter (``BLIND_FROM``) and later."""
    return [c for c in cases if c[1].season < BLIND_FROM]
# ADR-087: new runs choose survivors by the composite less a penalty for uneven results across winters and plots
SELECTION = "consistent"
CONSISTENCY_K = 0.5  # penalty per unit of spread (standard deviation of season-plot residuals)
CONSISTENCY_MIN_CASES = 3  # a season-plot group needs this many scored cases to count
# ADR-089: new runs also subtract a small penalty for drifting from the family's standard settings, so a change has to
# pay for itself: per unit of drift (one gene moved across its whole allowed range, or one choice changed)
DRIFT_K = 0.002
DRIFT_K_MAX = 0.05
# ADR-131/132: new runs keep one challenger alive. ADR-132 ("highest"): the last survivor slot goes to the agent with
# the highest raw composite when the ranking left it out and it beats the round's best on that composite. ADR-131
# (True, runs started 2026-11-20 13:29 to ADR-132) only acted when no other survivor beat the best at all, so a
# near-copy of standard SNOWPACK 0.0006 ahead held the slot for a whole run
CHALLENGER_SLOT = "highest"
# ADR-094 (owner, 2026-10-09): new runs stop on their own once the best locked-winter score has not improved by more
# than STOP_MIN_GAIN for STOP_WHEN_FLAT rounds in a row (the 50-round run gained nothing that could be seen after
# round 8); the run then finishes normally with the rounds done. ADR-227 (outside audit, owner go 2026-12-13): off
# by default, because the stop watched the locked test winters and so let them steer training; recent runs set 0 by
# hand. A run can still ask for it with --stop-when-flat N
STOP_WHEN_FLAT = 0
LOCKED_REFERENCE = "snowpack-era5-fix"  # ADR-118: the best standard SNOWPACK, the bar of a run without SNOWPACK agents
STOP_MIN_GAIN = 0.001  # 0.1 points out of 100
# ADR-134: new runs with SNOWPACK agents also start from the best standard SNOWPACK and measure against it: it joins
# round 1, the drift penalty and the evenness yardstick count from its settings, and the reports and the promotion
# check compare with it (before, they all used plain SNOWPACK, so the drift penalty pulled agents away from the
# three fixes the best standard already has, and the reports credited the agents with those fixes' gains)
STANDARD = LOCKED_REFERENCE


class TrainingStopped(RuntimeError):
    """A stop was requested (``stop`` file in the run directory); resume with ``--resume``."""


@dataclass
class TrainOptions:
    rounds: int = 10
    population: int = 10
    survivors: int = 2
    mutation_strength: float = 0.2
    crossover_share: float = 0.25
    seed: int = 0
    plots: list[str] | None = None
    case_types: list[str] | None = None
    case_set: str = "all"
    splits: list[str] | None = None  # the promotion check trains on ["training"] of a loso case set
    initial: list[AgentGenome] | None = None  # default: the five family defaults
    monitor_season: str | None = None  # None: the default rule (``default_monitor_season``)
    gap_flag_rounds: int = 3
    gap_tolerance: float = 0.0
    max_redraws: int = 100
    engine: EngineSpec = field(default_factory=lambda: EngineSpec(kind="auto"))
    screen_cases: int | None = None  # ADR-072: new physics genomes first on a stratified sample of K cases
    family_slots: bool = False  # ADR-073: one slot per family for a mutant of that family's best agent
    weather_sources: list[str] | None = None  # ADR-076: station, mixed, era5_only (default: every case)
    locked_seasons: int = 0  # ADR-083: the N most recent seasons never train or select; scored each round
    seeded_from: list[dict] | None = None  # ADR-085: earlier runs' agents in the initial population, with the
    # seasons each was trained or selected on
    selection: str = "composite"  # ADR-087: "consistent" ranks by composite less K x season-plot spread
    drift_penalty: float = 0.0  # ADR-089: ranks by composite less this x the drift from standard settings
    stop_when_flat: int = 0  # ADR-094: stop after this many rounds without a locked-winter gain (0 = off)
    challenger_slot: bool | str = False  # ADR-131 True / ADR-132 "highest": the last survivor slot keeps a challenger
    standard: str | None = None  # ADR-134: the standard model a run with SNOWPACK agents starts from and is measured
    # against (a ``NAMED_MODELS`` SNOWPACK name); None: plain SNOWPACK, as before
    focus: float = 0.0  # ADR-135: > 0 aims survivor selection at next-pit forecasts, spring pits and crusts
    early_focus: float = 0.0  # ADR-224: > 0 makes pits dug in November and December weigh 1 + this in selection
    false_alarm_k: float = 0.0  # ADR-293: > 0 ranks by composite less this x false weak layers per case
    period: str | None = None  # ADR-136: keep only the cases of this part of the winter (``periods.PERIODS``)
    trim: bool = False  # ADR-123: evolve only each family's short list of genes (config genome.trimmed)
    trimmed_genes: dict[str, list[str]] | None = None  # the lists themselves, once resolved (a run's plan holds them)
    area_check: str | None = None  # ADR-117: also score each round's tested agents on this area ("jasper")
    area_config: str | None = None  # its lab config (default: config/<area file> of the checkout)
    area_data_root: str | None = None  # its data root (default: beside the run's data root)
    held_out_genes: list[str] | None = None  # ADR-138: per-plot genes of plots left out (never mutated)
    train_area: str | None = None  # ADR-138: also TRAIN on this area's pits ("jasper"), its locked winters tested
    exclude_seasons: list[str] | None = None  # ADR-125: seasons whose cases and pits a run never uses (the winter
    # test keeps the locked test winters out of every fold this way)

    @classmethod
    def from_config(cls, cfg: LabConfig, **over) -> TrainOptions:
        t = cfg.training
        base = {"rounds": t.rounds, "population": t.population, "survivors": t.survivors,
                "mutation_strength": t.mutation_strength, "crossover_share": t.crossover_share,
                "monitor_season": t.monitor_season, "gap_flag_rounds": t.gap_flag_rounds,
                "gap_tolerance": t.gap_tolerance, "max_redraws": t.max_redraws,
                "locked_seasons": LOCKED_SEASONS, "selection": SELECTION,
                "drift_penalty": DRIFT_K, "stop_when_flat": STOP_WHEN_FLAT, "challenger_slot": CHALLENGER_SLOT,
                "standard": STANDARD}
        return cls(**(base | {k: v for k, v in over.items() if v is not None}))

    def validate(self) -> None:
        if self.rounds < 1:
            raise ValueError("--rounds must be at least 1")
        if not 1 <= self.survivors < self.population:
            raise ValueError("--survivors must be at least 1 and smaller than --population")
        if not 0 < self.mutation_strength <= 1:
            raise ValueError("--mutation-strength must be in (0, 1]")
        if not 0 <= self.crossover_share <= 1:
            raise ValueError("--crossover-share must be in [0, 1]")
        if self.locked_seasons < 0:
            raise ValueError("--locked-seasons must be 0 or more")
        if self.selection not in ("composite", "consistent"):
            raise ValueError("--selection must be composite or consistent")
        if self.stop_when_flat < 0:
            raise ValueError("--stop-when-flat must be 0 or more")
        if not 0 <= self.focus <= FOCUS_MAX:
            raise ValueError(f"--focus must be in [0, {FOCUS_MAX}]")
        if not 0 <= self.early_focus <= FOCUS_MAX:
            raise ValueError(f"--early-focus must be in [0, {FOCUS_MAX}]")
        if not 0 <= self.false_alarm_k <= FALSE_ALARM_K_MAX:
            raise ValueError(f"--false-alarm-k must be in [0, {FALSE_ALARM_K_MAX}]")
        if not 0 <= self.drift_penalty <= DRIFT_K_MAX:
            raise ValueError(f"--drift-penalty must be in [0, {DRIFT_K_MAX}]")
        if self.standard is not None and (self.standard not in NAMED_MODELS
                                          or NAMED_MODELS[self.standard][0] != AgentFamily.snowpack):
            raise ValueError(f"--standard must be a standard SNOWPACK model: "
                             f"{', '.join(k for k, v in NAMED_MODELS.items() if v[0] == AgentFamily.snowpack)}")
        if self.screen_cases is not None and self.screen_cases < 1:
            raise ValueError("--screen-cases must be at least 1")
        if self.period is not None and self.period not in periods.PERIODS:
            raise ValueError(f"--period must be one of {', '.join(periods.PERIODS)}")
        if self.area_check is not None and self.area_check not in area_check.AREAS:
            raise ValueError(f"--area-check must be one of {', '.join(area_check.AREAS)}")
        if self.train_area is not None and self.train_area not in area_check.AREAS:
            raise ValueError(f"--train-area must be one of {', '.join(area_check.AREAS)}")
        if self.train_area is not None and self.train_area == self.area_check:
            raise ValueError("an area cannot be both trained on (--train-area) and a score-only check (--area-check)")
        if self.family_slots and self.population - self.survivors < len(slot_families(self.initial)):
            raise ValueError(f"--family-slots needs at least {len(slot_families(self.initial))} children per round "
                             f"(--population minus --survivors)")


@dataclass
class TrainingResult:
    run_id: str
    run_dir: Path
    rounds: list[dict]
    summary: dict
    resumed_rounds: int = 0


# --------------------------------------------------------------------------------------------- helpers


def default_monitor_season(manifests, now: datetime | None = None, season_start: str = "09-15") -> str | None:
    """The most recent completed season (its 15 Sep end has passed) whose cases cover every plot that has cases in
    the selection; else the most recent completed season; None without one."""
    now = pd.Timestamp(now or datetime.now(UTC))
    plots_all = {str(m.site_code) for m in manifests}
    by_season: dict[str, set[str]] = {}
    for m in manifests:
        by_season.setdefault(m.season, set()).add(str(m.site_code))
    done = sorted((s for s in by_season if season_bounds(s, season_start)[1] <= now), reverse=True)
    for s in done:
        if by_season[s] == plots_all:
            return s
    return done[0] if done else None


def group_means(df: pd.DataFrame, min_cases: int = CONSISTENCY_MIN_CASES) -> pd.DataFrame:
    """Mean case composite per agent, season and plot, for groups with at least ``min_cases`` scored cases."""
    d = df[df["status"] == "ok"] if "status" in df else df
    if d.empty or "composite" not in d:
        return pd.DataFrame(columns=["agent_id", "season", "site_code", "mean", "size"])
    g = d.groupby(["agent_id", "season", "site_code"])["composite"].agg(["mean", "size"]).reset_index()
    return g[g["size"] >= min_cases]


def reference_means(df: pd.DataFrame, agent_id: str) -> dict[tuple[str, str], float]:
    """(season, plot) -> one agent's group mean: the yardstick of ``spreads`` (standard SNOWPACK's, ADR-087)."""
    g = group_means(df[df["agent_id"] == agent_id])
    return {(r.season, r.site_code): float(r.mean) for r in g.itertuples()}


def spreads(df: pd.DataFrame, ref: dict[tuple[str, str], float] | None = None) -> dict[str, float]:
    """ADR-087: agent id -> how unevenly it does across winters and plots: the standard deviation, over the
    season-plot groups, of its group mean less the yardstick's (``ref``: standard SNOWPACK's group means, so a hard
    winter counts against no one; without one, the mean of the agents ranked). 0 with fewer than two groups."""
    g = group_means(df)
    if g.empty:
        return {}
    if ref:
        g = g[[k in ref for k in zip(g["season"], g["site_code"], strict=True)]].copy()
        g["res"] = g["mean"] - [ref[k] for k in zip(g["season"], g["site_code"], strict=True)]
    else:
        g = g.copy()
        g["res"] = g["mean"] - g.groupby(["season", "site_code"])["mean"].transform("mean")
    return {a: (float(x.std(ddof=0)) if len(x) >= 2 else 0.0) for a, x in g.groupby("agent_id")["res"]}


def _yardstick(run_dir: Path, df: pd.DataFrame, standard: AgentGenome | None = None
               ) -> dict[tuple[str, str], float] | None:
    """Standard SNOWPACK's season-plot means from round 1 (every initial agent is scored there; ``df`` when round 1 is
    the one being ranked); None when it was not in the run (``spreads`` then uses the agents' mean). ``standard``
    (ADR-134): the run's standard model instead of plain SNOWPACK."""
    sp = (standard or default_genome(AgentFamily.snowpack)).agent_id
    f = round_dir(run_dir, 1) / "scores.parquet"
    src = pd.read_parquet(f) if f.is_file() else df
    return reference_means(src, sp) or None


def drift(genome: AgentGenome, spec: GenomeSpec | None = None, standard: AgentGenome | None = None) -> float:
    """ADR-089: how far an agent's settings are from its family's standard ones. Per gene |value - default| /
    (max - min), a changed choice 1, summed over the family's genes (a gene the genome lacks counts 0; fixed
    switches, ADR-128, count 0). ``standard`` (ADR-134): for an agent of its family, distances count from its
    settings instead of the family defaults."""
    spec = (spec or default_spec()).for_version(genome.schema_version)
    base = standard.genes if standard is not None and standard.family == genome.family else {}
    total = 0.0
    for name, (_block, gs) in spec.family_genes(genome.family).items():
        if gs.fixed:  # ADR-128: a run-level switch is not a drift from the standard settings
            continue
        ref = base.get(name, gs.default)
        v = genome.genes.get(name, gs.default)
        if gs.kind == "choice":
            total += float(v != ref)
        else:
            total += abs(float(v) - float(ref)) / (float(gs.max) - float(gs.min))
    return total


FOCUS_MAX = 3.0
FOCUS_CRUST_K = 0.05
SPRING_MONTHS = (3, 4, 5, 6)
EARLY_MONTHS = (11, 12)  # ADR-224: the early season, when this winter's first pits found depth hoar at the base


def focus_weights(df: pd.DataFrame, focus: float, early: float = 0.0) -> pd.Series:
    """ADR-135: a case's weight in the focused selection: 1, plus ``focus`` for a next-pit forecast, for a pit dug in
    March to June and for a pit with a crust in it (so up to 1 + 3 x focus). ADR-224: plus ``early`` for a pit dug in
    November or December."""
    month = pd.to_numeric(df["case_id"].str.extract(r"_\d{4}(\d{2})\d{2}T")[0], errors="coerce")
    crust = pd.to_numeric(df.get("wl_crust_observed", pd.Series(0, index=df.index)), errors="coerce").fillna(0) > 0
    return (1.0 + focus * ((df["case_type"] == "next_pit").astype(float) + month.isin(SPRING_MONTHS).astype(float)
                           + crust.astype(float))
            + early * month.isin(EARLY_MONTHS).astype(float))


def focus_score(scored: pd.DataFrame, failures: int, weights: ScoringWeights, focus: float,
                early: float = 0.0) -> float:
    """ADR-135: the leaderboard composite with the focus-weighted mean case composite, plus a crust term (scaled by
    ``focus``, so none with ``early`` alone, ADR-224)."""
    comp = scored["composite"].astype(float)
    ok = comp.notna()
    w = focus_weights(scored, focus, early)[ok]
    mean_w = float((comp[ok] * w).sum() / w.sum())
    out = scoring.leaderboard_composite(mean_w, scoring.robustness(comp.tolist(), failures), weights)
    if "wl_crust_observed" in scored:
        obs = float(pd.to_numeric(scored["wl_crust_observed"], errors="coerce").fillna(0).sum())
        found = float(pd.to_numeric(scored.get("wl_crust_found"), errors="coerce").fillna(0).sum())
        if obs > 0:
            out += FOCUS_CRUST_K * focus * found / obs
    return out


FALSE_ALARM_K_MAX = 0.2
FALSE_ALARM_COLS = tuple(f"wl_{c.value}_false" for c in scoring.PERSISTENT)


def false_alarms_per_case(scored: pd.DataFrame) -> float:
    """ADR-293: mean count of forecast persistent weak layers (surface hoar, facets, depth hoar) the pit has none of
    nearby, over the scored cases with a pit profile (the ``wl_<class>_false`` keys of ``scoring.concern_by_class``)."""
    cols = [c for c in FALSE_ALARM_COLS if c in scored]
    if not cols:
        return 0.0
    has = scored[cols].notna().any(axis=1)
    if not has.any():
        return 0.0
    return float(scored.loc[has, cols].apply(pd.to_numeric, errors="coerce").fillna(0).sum(axis=1).mean())


def rank_agents(df: pd.DataFrame, weights: ScoringWeights, genomes: list[AgentGenome],
                selection: str = "composite", ref: dict[tuple[str, str], float] | None = None,
                drift_k: float = 0.0, spec: GenomeSpec | None = None, standard: AgentGenome | None = None,
                focus: float = 0.0, early_focus: float = 0.0, false_alarm_k: float = 0.0) -> list[dict]:
    """Leaderboard rows in rank order: composite (unrounded) high first, then mean case composite, then fewer
    failures, then genome hash; an agent with nothing scored (skipped) is last. ``selection`` "consistent"
    (ADR-087) ranks by the composite less ``CONSISTENCY_K`` times the agent's season-plot spread instead; the rows
    then carry ``spread`` and ``selection_score``. ``drift_k`` > 0 (ADR-089) also subtracts ``drift_k`` times the
    agent's drift from its family's standard settings (``standard``, ADR-134: from that model's for its family); the
    rows then carry ``drift`` and ``selection_score``. ``focus`` > 0 (ADR-135) ranks by ``focus_score`` instead of
    the composite before those penalties: next-pit cases, spring pits and pits with a crust weigh ``1 + focus`` each
    in the mean case composite, plus ``FOCUS_CRUST_K x focus`` times the share of the pits' crusts found; the rows
    then carry ``focus_score`` and ``selection_score``. ``early_focus`` > 0 (ADR-224) does the same with pits dug in
    November and December weighing ``1 + early_focus`` (no crust term on its own). ``false_alarm_k`` > 0 (ADR-293)
    also subtracts ``false_alarm_k`` times the agent's mean false persistent weak layers per case; the rows then carry
    ``false_alarms`` and ``selection_score``. The composite itself, the reports and the locked-winter scores are
    unchanged."""
    focused = focus > 0 or early_focus > 0
    board = {r["agent_id"]: r for r in leaderboard(df, weights)}
    spread = spreads(df, ref) if selection == "consistent" else {}
    drifts = {g.agent_id: drift(g, spec, standard) for g in genomes} if drift_k > 0 else {}
    keyed = []
    for g in genomes:
        d = df[df["agent_id"] == g.agent_id]
        scored = d[d["status"] != "skipped"]
        comp = scored["composite"].astype(float) if "composite" in scored else pd.Series(dtype=float)
        failures = int((scored["status"] != "ok").sum())
        if comp.notna().any():
            mean_c = float(comp.mean())
            exact = scoring.leaderboard_composite(mean_c, scoring.robustness(comp.tolist(), failures), weights)
            base = focus_score(scored, failures, weights, focus, early_focus) if focused else exact
            sel = base - CONSISTENCY_K * spread.get(g.agent_id, 0.0) if selection == "consistent" else base
            sel -= drift_k * drifts.get(g.agent_id, 0.0)
            fa = false_alarms_per_case(scored) if false_alarm_k > 0 else 0.0
            sel -= false_alarm_k * fa
            key = (0, -sel, -exact, -mean_c, failures, g.genome_hash)
        else:
            exact, sel, fa, key = None, None, None, (1, 0.0, 0.0, 0.0, failures, g.genome_hash)
        row = dict(board.get(g.agent_id) or {"agent_id": g.agent_id, "family": g.family.value, "label":
                                             g.display_name, "composite": None, "scored": 0})
        row |= {"genome_hash": g.genome_hash, "composite_exact": exact, "label": g.display_name}
        if selection == "consistent":
            row |= {"spread": spread.get(g.agent_id), "selection_score": sel}
        if drift_k > 0:
            row |= {"drift": drifts[g.agent_id], "selection_score": sel}
        if focused:
            row |= {"focus_score": base if exact is not None else None, "selection_score": sel}
        if false_alarm_k > 0:
            row |= {"false_alarms": fa, "selection_score": sel}
        keyed.append((key, row))
    keyed.sort(key=lambda x: x[0])
    return [r | {"rank": i + 1} for i, (_k, r) in enumerate(keyed)]


def survivor_rows(ranked: list[dict], n: int, challenger: bool | str | None = False) -> list[dict]:
    """The next round's survivors: the first ``n`` ranked rows. ``challenger`` "highest" (ADR-132): when the agent
    with the highest raw composite is not among them and beats the round's best (row 1) on that composite, it takes
    the last slot. ``challenger`` True (ADR-131, kept for the runs that recorded it): only when no other survivor beats
    the best, the first agent in rank order that does. Either way the best stays the one the ranking chose."""
    rows = [r for r in ranked if r.get("composite_exact") is not None]
    top = rows[:n]
    if not challenger or n < 2 or len(top) < 2:
        return top
    bar = top[0]["composite_exact"]
    if challenger == "highest":
        champ = max(rows, key=lambda r: r["composite_exact"])  # first of equals: the better-ranked one
        if champ["composite_exact"] > bar and all(champ is not r for r in top):
            return top[:-1] + [champ]
        return top
    if any(r["composite_exact"] > bar for r in top[1:]):
        return top
    better = next((r for r in rows[n:] if r["composite_exact"] > bar), None)
    return top if better is None else top[:-1] + [better]


def gap_record(df: pd.DataFrame, monitor: str | None, weights: ScoringWeights, top: list[dict],
               previous: list[dict], k: int, tol: float) -> dict:
    """Train-vs-held-out composite gap of the top agents on the monitor season; widening streak and flag."""
    rec: dict = {"monitor_season": monitor, "agents": {}, "gap": None, "widening": False, "streak": 0,
                 "flag": False, "note": GAP_NOTE}
    if monitor is None or monitor not in set(df["season"]):
        rec["note"] = "no monitor season in the selected cases: gap not computed"
        return rec
    gaps = heldout_gap(df, monitor, weights)
    vals = []
    for r in top:
        g = gaps.get(r["agent_id"])
        if g is not None:
            rec["agents"][r["agent_id"]] = g
            if g["gap"] is not None:
                vals.append(g["gap"])
    rec["gap"] = round(sum(vals) / len(vals), 4) if vals else None
    prev = next((p for p in reversed(previous) if p.get("gap") is not None), None)
    if rec["gap"] is not None and prev is not None and rec["gap"] > prev["gap"] + tol:
        rec["widening"] = True
        rec["streak"] = prev.get("streak", 0) + 1
    rec["flag"] = rec["streak"] >= k
    return rec


def _atomic_json(path: Path, obj) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    tmp = path.with_name(f".{path.name}.tmp")
    tmp.write_text(json.dumps(obj, indent=1, default=str))
    os.replace(tmp, path)


def training_root(paths: LabPaths) -> Path:
    return paths.outputs / "training"


def round_dir(run_dir: Path, r: int) -> Path:
    return run_dir / "rounds" / f"r{r:02d}"


def committed_rounds(run_dir: Path) -> list[int]:
    d = run_dir / "rounds"
    if not d.is_dir():
        return []
    return sorted(int(p.name[1:]) for p in d.iterdir() if p.name.startswith("r") and (p / "round.json").is_file())


def load_round(run_dir: Path, r: int) -> dict:
    d = round_dir(run_dir, r)
    return {"round": json.loads((d / "round.json").read_text()),
            "population": json.loads((d / "population.json").read_text()),
            "leaderboard": json.loads((d / "leaderboard.json").read_text())}


# --------------------------------------------------------------------------------------------- the run


class _Run:
    def __init__(self, paths: LabPaths, run_id: str, log: Callable[[str], None]) -> None:
        self.paths = paths
        self.run_id = run_id
        self.dir = training_root(paths) / run_id
        self._log = log
        self.status: dict = {}

    def log(self, msg: str) -> None:
        line = f"{datetime.now(UTC):%Y-%m-%dT%H:%M:%SZ} {msg}"
        self.dir.mkdir(parents=True, exist_ok=True)
        with open(self.dir / "train.log", "a") as fh:
            fh.write(line + "\n")
        self._log(msg)

    def set_status(self, **kw) -> None:
        self.status |= kw | {"updated_at": datetime.now(UTC).isoformat(), "pid": os.getpid()}
        _atomic_json(self.dir / "status.json", self.status)

    def check_stop(self) -> None:
        if (self.dir / "stop").exists():
            raise TrainingStopped(f"stop requested for {self.run_id}")


def uses_standard(opts: TrainOptions, initial: list[AgentGenome]) -> bool:
    """ADR-134: a run measures against its standard model only when it has SNOWPACK agents to start from it."""
    return bool(opts.standard) and any(g.family == AgentFamily.snowpack for g in initial)


def run_standard(plan: dict, spec: GenomeSpec | None = None) -> AgentGenome | None:
    """ADR-134: the standard model a run starts from and is measured against; None for a run without one (plain
    SNOWPACK, as before)."""
    return named_genome(plan["standard"], spec) if plan.get("standard") else None


def standard_label(plan: dict) -> str:
    """The label of the agent a run's reports and checks compare with: its standard model, or plain SNOWPACK."""
    return plan.get("standard") or "snowpack-default"


def _plan(opts: TrainOptions, cfg: LabConfig, refs: list[CaseRef], cases, initial: list[AgentGenome],
          monitor: str | None, locked: tuple[list[str], list[str]] = ([], []), area: dict | None = None) -> dict:
    return {"training_version": TRAINING_VERSION, "scoring_version": scoring.SCORING_VERSION,
            "case_set": opts.case_set, "splits": opts.splits, "plots": opts.plots, "case_types": opts.case_types,
            "split_mode": sorted({(m.split_mode.value if m.split_mode else "all") for _, m in cases})[0],
            "case_ids": [r.case_id for r in refs], "case_set_hash": case_set_hash(cases),
            "seasons": sorted({r.manifest.season for r in refs}), "rounds": opts.rounds,
            "population": opts.population, "survivors": opts.survivors,
            "mutation_strength": opts.mutation_strength, "crossover_share": opts.crossover_share, "seed": opts.seed,
            "max_redraws": opts.max_redraws, "initial": [g.model_dump(mode="json") for g in initial],
            "monitor_season": monitor, "gap_flag_rounds": opts.gap_flag_rounds, "gap_tolerance": opts.gap_tolerance,
            "engine": opts.engine.__dict__, "config_hash": cfg.config_hash(),
            "scoring_weights": cfg.scoring_weights.model_dump()} | _extensions(opts, refs, locked, area) \
        | ({"standard": opts.standard} if uses_standard(opts, initial) else {})


def _extensions(opts: TrainOptions, refs: list[CaseRef], locked: tuple[list[str], list[str]] = ([], []),
                area: dict | None = None) -> dict:
    """Milestone-5 options, in the plan only when used (the owner's default plan keeps its milestone-4 form)."""
    out: dict = {}
    if opts.screen_cases:
        out["screen_cases"] = opts.screen_cases
        out["screen_case_ids"] = screen_sample(refs, opts.screen_cases, opts.seed)
    if opts.family_slots:
        out["family_slots"] = True
    if opts.weather_sources:
        out["weather_sources"] = opts.weather_sources
    if locked[0]:
        out["locked_seasons"], out["locked_case_ids"] = locked
        if opts.initial and not any(g.family == AgentFamily.snowpack for g in opts.initial):
            # ADR-118: a run without SNOWPACK agents (the column model) still shows the best standard SNOWPACK on
            # the locked winters in round 1, as the bar; it is never in the population
            out["locked_reference"] = LOCKED_REFERENCE
    if opts.seeded_from:
        out["seeded_from"] = opts.seeded_from
        seen = {s for x in opts.seeded_from for s in x.get("seasons", [])}
        out["seeded_saw_locked"] = sorted(seen & set(locked[0]))  # ADR-085: these locked winters are not unseen
    if opts.selection != "composite":
        out["selection"] = opts.selection  # ADR-087; a plan without the key (older runs) selects on composite
    from snowagent.lab.training.published import train_weight

    if train_weight():
        out["train_published"] = train_weight()  # ADR-345: the published measure's share of the training composite
    if opts.focus:
        out["focus"] = opts.focus  # ADR-135; a plan without the key (older runs) selects without it
    if opts.early_focus:
        out["early_focus"] = opts.early_focus  # ADR-224; a plan without the key (older runs) selects without it
    if opts.false_alarm_k:
        out["false_alarm_k"] = opts.false_alarm_k  # ADR-293; a plan without the key (older runs) selects without it
    if opts.period:
        out["period"] = opts.period  # ADR-136; a plan without the key (older runs) uses every case
    if opts.drift_penalty:
        out["drift_penalty"] = opts.drift_penalty  # ADR-089; a plan without the key (older runs) has none
    if opts.challenger_slot:
        out["challenger_slot"] = opts.challenger_slot  # ADR-131/132; a plan without the key keeps the plain order
    if opts.stop_when_flat and opts.locked_seasons:
        out["stop_when_flat"] = opts.stop_when_flat  # ADR-094: needs locked winters to watch
    if opts.train_area and "train_area" in (area or {}):
        out["train_area"] = area["train_area"]  # ADR-138: lab, config, data root, training and locked case ids
    if area and area.get("area_check"):
        out["area_check"] = area["area_check"]  # ADR-117: lab, config, data root and case ids of the out-of-area check
    if opts.trimmed_genes:
        out["trimmed_genes"] = opts.trimmed_genes  # ADR-123: the only genes this run's mutations change
    if opts.exclude_seasons:
        out["excluded_seasons"] = sorted(opts.exclude_seasons)  # ADR-125; a plan without the key excludes none
    if opts.held_out_genes:
        out["held_out_genes"] = opts.held_out_genes  # ADR-138: genes of plots left out, never mutated
    return out


def seed_genomes(paths: LabPaths, run_id: str, top: int, round_no: int | None = None, spec=None
                 ) -> tuple[list[AgentGenome], list[dict]]:
    """ADR-085: the ``top`` best evolved agents of a committed round of an earlier run (default its last round),
    family defaults skipped, with a record of where each came from and the seasons it was trained or selected on
    (the source run's training seasons and, through its own seeds, theirs)."""
    from snowagent.lab.genome import load_genome

    run_dir = training_root(paths) / run_id
    rounds = committed_rounds(run_dir)
    if not rounds:
        raise ValueError(f"training run {run_id} has no committed round to take agents from")
    r = round_no or rounds[-1]
    if r not in rounds:
        raise ValueError(f"round {r} of {run_id} is not committed")
    plan = json.loads((run_dir / "run.json").read_text())["plan"]
    seasons = sorted(set(plan["seasons"]) | {s for x in plan.get("seeded_from") or [] for s in x.get("seasons", [])})
    genomes, recs = [], []
    for x in load_round(run_dir, r)["leaderboard"]["ranked"]:
        if len(genomes) >= top:
            break
        if x["label"].endswith("-default"):
            continue  # a family default is in the initial population already
        genomes.append(load_genome(run_dir / "genomes" / f"{x['genome_hash']}.json", spec))
        recs.append({"run_id": run_id, "round": r, "rank": x["rank"], "agent_id": x["agent_id"], "label": x["label"],
                     "genome_hash": x["genome_hash"], "seasons": seasons})
    if not genomes:
        raise ValueError(f"round {r} of {run_id} has no evolved agent to take")
    return genomes, recs


def lab_locked_winters(cases: list, n: int | None = None) -> list[str]:
    """ADR-271: the lab's locked test winters for a check: the ``n`` (default ``LOCKED_SEASONS``) most recent winters
    of ``cases`` once the blind winter and later are dropped, so a built 2026-27 never pushes 2023-24 out of them.
    Refuses a set that would differ from ``LOCKED_TEST_WINTERS`` while all of those are present (an owner decision)."""
    n = LOCKED_SEASONS if n is None else n
    kept = drop_blind(cases)
    locked = split_locked(kept, n)[2]
    have = {m.season for _, m in kept}
    if n == LOCKED_SEASONS and set(LOCKED_TEST_WINTERS) <= have and sorted(locked) != sorted(LOCKED_TEST_WINTERS):
        raise ValueError(f"the locked test winters would be {', '.join(locked)} instead of "
                         f"{', '.join(LOCKED_TEST_WINTERS)}: moving them is an owner decision (training.loop)")
    return locked


def split_locked(cases: list, n: int, seasons: list[str] | None = None) -> tuple[list, list, list[str]]:
    """ADR-083: (training cases, locked cases, locked seasons). ``seasons`` (a resume) names the locked seasons;
    otherwise they are the ``n`` most recent seasons of the selection, and none when fewer than ``n + 2`` seasons
    would remain to train on (a small selection, e.g. a quick check, trains on all of its cases)."""
    have = sorted({m.season for _, m in cases})
    if seasons is None:
        seasons = have[-n:] if n and len(have) >= n + 2 else []
    lock = set(seasons)
    return [c for c in cases if c[1].season not in lock], [c for c in cases if c[1].season in lock], list(seasons)


def _opts_from_plan(plan: dict, engine_override: EngineSpec | None = None) -> TrainOptions:
    engine = engine_override or EngineSpec(**plan["engine"])
    if plan["engine"].get("hide_pits") and not engine.hide_pits:  # ADR-173: the mode belongs to the run, not the caller
        from dataclasses import replace

        engine = replace(engine, hide_pits=True)
    return TrainOptions(rounds=plan["rounds"], population=plan["population"], survivors=plan["survivors"],
                        mutation_strength=plan["mutation_strength"], crossover_share=plan["crossover_share"],
                        seed=plan["seed"], plots=plan["plots"], case_types=plan["case_types"],
                        case_set=plan["case_set"], splits=plan["splits"],
                        initial=[AgentGenome.model_validate(g) for g in plan["initial"]],
                        monitor_season=plan["monitor_season"], gap_flag_rounds=plan["gap_flag_rounds"],
                        gap_tolerance=plan["gap_tolerance"], max_redraws=plan["max_redraws"],
                        engine=engine,
                        screen_cases=plan.get("screen_cases"), family_slots=bool(plan.get("family_slots")),
                        weather_sources=plan.get("weather_sources"),
                        locked_seasons=len(plan.get("locked_seasons") or []),
                        seeded_from=plan.get("seeded_from"),
                        selection=plan.get("selection", "composite"),
                        drift_penalty=float(plan.get("drift_penalty") or 0.0),
                        focus=float(plan.get("focus") or 0.0),
                        early_focus=float(plan.get("early_focus") or 0.0),
                        false_alarm_k=float(plan.get("false_alarm_k") or 0.0),
                        period=plan.get("period"),
                        stop_when_flat=int(plan.get("stop_when_flat") or 0),
                        challenger_slot=plan.get("challenger_slot") or False,
                        standard=plan.get("standard"),
                        area_check=(plan.get("area_check") or {}).get("lab"),
                        train_area=(plan.get("train_area") or {}).get("lab"),
                        held_out_genes=plan.get("held_out_genes"),
                        trim=bool(plan.get("trimmed_genes")), trimmed_genes=plan.get("trimmed_genes"),
                        exclude_seasons=plan.get("excluded_seasons"))


def prepare(paths: LabPaths, cfg: LabConfig, opts: TrainOptions, run_id: str | None = None,
            resume: bool = False) -> tuple[str, dict, list[CaseRef], list[CaseRef]]:
    """Resolve the run id and plan (a resume takes the stored plan), the training cases and the locked test cases
    (ADR-083: never trained or selected on)."""
    opts.validate()
    if resume:
        run_id = run_id or latest_unfinished(paths)
        if run_id is None:
            raise ValueError("no unfinished training run to resume (name one with --run-id)")
        f = training_root(paths) / run_id / "run.json"
        if not f.is_file():
            raise ValueError(f"no training run {run_id} to resume")
        plan = json.loads(f.read_text())["plan"]
        opts = _opts_from_plan(plan)
    cases = drop_blind(select_cases(paths, opts.case_set, opts.splits, opts.plots, opts.case_types,
                                    weather_sources=opts.weather_sources))
    if opts.exclude_seasons:  # ADR-125: never trained, selected or locked on
        cases = [c for c in cases if c[1].season not in set(opts.exclude_seasons)]
    cases = periods.filter_cases(cases, opts.period)  # ADR-136: one part of the winter, training and locked alike
    if not cases:
        raise ValueError(f"no scorable training case in case set {opts.case_set!r} with these filters")
    modes = {(m.split_mode.value if m.split_mode else "all") for _, m in cases}
    if len(modes) > 1:
        raise ValueError(f"cases of several split modes {sorted(modes)}")
    cases, locked_cases, locked = split_locked(cases, opts.locked_seasons,
                                               (plan.get("locked_seasons") or []) if resume else None)
    have = {m.season for _, m in [*cases, *locked_cases]}
    if not resume and opts.locked_seasons == LOCKED_SEASONS and set(LOCKED_TEST_WINTERS) <= have \
            and sorted(locked) != sorted(LOCKED_TEST_WINTERS):  # ADR-243: never a quiet move of the locked winters
        raise ValueError(f"the locked test winters would be {', '.join(locked)} instead of "
                         f"{', '.join(LOCKED_TEST_WINTERS)}: moving them is an owner decision (training.loop)")
    refs, locked_refs = case_refs(cases), case_refs(locked_cases)
    if resume:
        if case_set_hash(cases) != plan["case_set_hash"] or \
                sorted(r.case_id for r in locked_refs) != sorted(plan.get("locked_case_ids") or []):
            raise ValueError(f"the cases of run {run_id} changed since it started (rebuilt?): start a new run")
        return run_id, plan, refs, locked_refs
    initial = list(opts.initial or default_genomes(cfg.genome))
    if uses_standard(opts, initial):  # ADR-134: the standard to beat starts in round 1, beside plain SNOWPACK
        std = named_genome(opts.standard, cfg.genome)
        if std.genome_hash not in {g.genome_hash for g in initial}:
            initial.append(std)
    hashes = [g.genome_hash for g in initial]
    if len(set(hashes)) != len(hashes):
        raise ValueError("two initial genomes are identical (same genome hash)")
    if opts.trim or opts.trimmed_genes:
        opts = replace(opts, trim=True, trimmed_genes=opts.trimmed_genes or trimmed_lists(cfg.genome, initial))
    wrong = area_genes_off_area(cfg, opts.trimmed_genes, opts.train_area)
    if wrong:  # ADR-172: an area gene moves only where its area's pits judge it
        raise ValueError(f"--genes: {', '.join(wrong)} serve another area's plot: start with --train-area for it")
    held = held_out_plot_genes(cfg, opts.plots, initial)
    if held:  # ADR-138: a plot left out of training keeps its own genes at their starting values
        free = {f: [n for n in (opts.trimmed_genes or {}).get(f) or all_free_genes(cfg.genome, f)
                    if n not in set(held)] for f in sorted({g.family.value for g in initial})}
        opts = replace(opts, trim=bool(opts.trim), trimmed_genes=free, held_out_genes=held)
    if len(initial) < opts.survivors:
        # ADR-118: a small starting set (one family's default, such as the column model alone) is filled to the
        # population with seeded mutants of it, so round 1 has agents to choose survivors from
        initial = fill_initial(initial, opts.population, opts.seed, opts.mutation_strength,
                               cfg.genome.trimmed_spec(opts.trimmed_genes))
    seasons = {m.season for _, m in cases}
    monitor = opts.monitor_season or default_monitor_season([m for _, m in cases], season_start=cfg.season_start)
    if opts.monitor_season and opts.monitor_season not in seasons:
        raise ValueError(f"monitor season {opts.monitor_season} has no selected training case")
    area: dict = {}
    for key, role in ((opts.area_check, "area_check"), (opts.train_area, "train_area")):
        if not key:
            continue
        # ADR-117 / ADR-138: the area's cases are fixed in the plan when the run starts
        cpath, aroot = area_check.resolve(key, paths.root, opts.area_config and Path(opts.area_config),
                                          opts.area_data_root and Path(opts.area_data_root))
        a = area_check.load_area(key, cpath, aroot)
        a = replace(a, refs=[r for r in a.refs if r.manifest.season < BLIND_FROM])  # ADR-271: never the blind winter
        if opts.period:  # ADR-136: the area check scores the same part of the winter
            a = replace(a, refs=periods.filter_refs(a.refs, opts.period))
        if not a.refs:
            raise ValueError(f"no {a.name} cases in {aroot}: prepare them first (Start a run page, or "
                             f"`snowagent lab prepare-area {key}`), or start without it")
        if a.cfg.scoring_weights.model_dump() != cfg.scoring_weights.model_dump():
            raise ValueError(f"{a.name} is scored with other weights than this lab: its config must extend this one")
        barred_note: dict = {}
        if role == "train_area":
            # ADR-244: the area never trains on a winter this run must not see: the blind winter and later, the
            # run's excluded winters, and the winters its case set holds out (a check-loso fold's held-out winter)
            barred = area_barred_seasons(paths, opts)
            kept = [r for r in a.refs if area_season_ok(r.manifest.season, barred)]
            if len(kept) < len(a.refs):
                barred_note = {"excluded_seasons": sorted({r.manifest.season for r in a.refs
                                                           if not area_season_ok(r.manifest.season, barred)})}
                a = replace(a, refs=kept)
            if not a.refs:
                raise ValueError(f"no {a.name} cases left once the winters this run must not see are left out")
        entry = area_check.plan_entry(a) | barred_note
        if role == "train_area":  # its locked winters are this run's locked winters, tested after selection
            lock = set(locked)
            entry = entry | {"case_ids": sorted(r.case_id for r in a.refs if r.manifest.season not in lock),
                             "locked_case_ids": sorted(r.case_id for r in a.refs if r.manifest.season in lock),
                             "note": area_check.TRAIN_NOTE}
        area[role] = entry
    plan = _plan(opts, cfg, refs, cases, initial, monitor, (locked, sorted(r.case_id for r in locked_refs)), area)
    plan_hash = hashlib.sha256(json.dumps(plan, sort_keys=True).encode()).hexdigest()
    run_id = run_id or new_run_id("training", salt=plan_hash)
    f = training_root(paths) / run_id / "run.json"
    if f.is_file():
        old = json.loads(f.read_text())
        if old["plan_hash"] != plan_hash:
            raise ValueError(f"training run {run_id} exists with another plan; use --resume to continue it, or "
                             "start a new run")
    return run_id, plan, refs, locked_refs


def area_barred_seasons(paths: LabPaths, opts: TrainOptions) -> set[str]:
    """ADR-244: winters a training area's pits must not train in (besides the blind winter and later, which
    ``area_season_ok`` bars): the run's excluded winters, and every winter of the run's case set with a case outside
    the selected splits (in a check-loso fold, the held-out winters)."""
    barred = set(opts.exclude_seasons or ())
    if opts.splits:
        chosen = {m.case_id for _, m in select_cases(paths, opts.case_set, opts.splits)}
        barred |= {m.season for _, m in select_cases(paths, opts.case_set) if m.case_id not in chosen}
    return barred


def area_season_ok(season: str, barred: set[str]) -> bool:
    """ADR-244: may a training area's pit of this winter train? Never the blind winter or later, nor a barred one."""
    return season < BLIND_FROM and season not in barred


def latest_unfinished(paths: LabPaths) -> str | None:
    root = training_root(paths)
    runs = sorted((d for d in root.iterdir() if (d / "run.json").is_file() and not (d / "summary.json").is_file()),
                  key=lambda d: d.stat().st_mtime, reverse=True) if root.is_dir() else []
    return runs[0].name if runs else None


def _manifest(run_id: str, plan: dict, created: datetime, refs: list[CaseRef], genomes: list[AgentGenome],
              df: pd.DataFrame, counts: dict, outputs: list[str], runtime_s: float, cfg: LabConfig,
              warnings: list[str]) -> RunManifest:
    profile_ids = set()
    for r in refs:
        profile_ids.update(r.manifest.visible_profile_ids)
        if r.manifest.target_profile_id:
            profile_ids.add(r.manifest.target_profile_id)
    versions = sorted({v for v in df.get("snowpack_version", pd.Series(dtype=object)).dropna().unique()})
    errors = int((df["status"] == "error").sum()) if len(df) else 0
    return RunManifest(
        run_id=run_id, kind=RunKind.evolution, status="ok" if not errors else "partial", created_at=created,
        finished_at=datetime.now(UTC), config_hash=cfg.config_hash(), data_hash=plan["case_set_hash"],
        software_version=software_version(), git_commit=git_commit(Path(__file__).parent),
        snowpack_version=versions[0] if len(versions) == 1 else ("; ".join(versions) or None), seed=plan["seed"],
        scoring_weights=ScoringWeights.model_validate(plan["scoring_weights"]),  # the run's own (ADR-129)
        splits={plan["split_mode"]: plan["seasons"]}, case_ids=plan["case_ids"],
        agent_ids=[g.agent_id for g in genomes], genome_hashes={g.agent_id: g.genome_hash for g in genomes},
        case_set_hash=plan["case_set_hash"], profile_ids_used=sorted(profile_ids), outputs=outputs,
        counts=counts | {"errors": errors}, warnings=warnings, runtime_s=round(runtime_s, 1))


def _record(paths: LabPaths, m: RunManifest) -> None:
    reg = RunRegistry(paths.registry)
    if reg.get(m.run_id) is None:
        reg.record(m)


def _population(run: _Run, plan: dict, r: int, spec) -> tuple[list[AgentGenome], list[dict], list[str]]:
    """Round r's genomes, their lineage records and roles."""
    if r == 1:
        init = [AgentGenome.model_validate(g) for g in plan["initial"]]
        return init, initial_records(init, spec), ["initial"] * len(init)
    prev = load_round(run.dir, r - 1)
    by_hash = {AgentGenome.model_validate(p["genome"]).genome_hash: p for p in prev["population"]}
    ranked = [row for row in prev["leaderboard"]["ranked"] if row.get("composite_exact") is not None]
    keep = [by_hash[row["genome_hash"]] for row in survivor_rows(ranked, plan["survivors"],
                                                                 plan.get("challenger_slot"))]
    survivors = [AgentGenome.model_validate(p["genome"]) for p in keep]
    # a run started under an earlier genome schema (a resumed run, or a promotion check of an older run) breeds from
    # its parents with the genes added since at their defaults (ADR-096); survivors themselves stay as they were
    parents = [upgrade_genome(g, spec) for g in survivors]
    seen = set()
    for i in range(1, r):
        seen.update(AgentGenome.model_validate(p["genome"]).genome_hash for p in load_round(run.dir, i)["population"])
    n_fam = len(slot_families(plan["initial"])) if plan.get("family_slots") else 0
    kids = children(parents, plan["population"] - len(survivors) - n_fam, r, plan["seed"],
                    plan["mutation_strength"], plan["crossover_share"], spec, seen, plan["max_redraws"])
    fam_kids: list[tuple[AgentGenome, dict]] = []
    if n_fam:
        fam_kids = family_slot_children([upgrade_genome(g, spec) for g in family_bests(run.dir, r, plan, spec)],
                                        r, plan["seed"],
                                        plan["mutation_strength"], spec, seen | {g.genome_hash for g, _ in kids}
                                        | {s.genome_hash for s in survivors}, plan["max_redraws"])
    genomes = survivors + [g for g, _ in kids] + [g for g, _ in fam_kids]
    return genomes, [p["lineage"] for p in keep] + [rec for _, rec in kids] + [rec for _, rec in fam_kids], \
        ["survivor"] * len(survivors) + ["child"] * len(kids) + ["family_slot"] * len(fam_kids)


def family_bests(run_dir: Path, r: int, plan: dict, spec) -> list[AgentGenome]:
    """Each family's best fully scored agent in rounds 1..r-1 (composite, then genome hash); a family never scored
    (no engine) keeps its initial genome, else its default."""
    best: dict[str, tuple[tuple, AgentGenome]] = {}
    for i in range(1, r):
        rd = load_round(run_dir, i)
        pop = {AgentGenome.model_validate(p["genome"]).genome_hash: AgentGenome.model_validate(p["genome"])
               for p in rd["population"]}
        for row in rd["leaderboard"]["ranked"]:
            if row.get("composite_exact") is None or row["genome_hash"] not in pop:
                continue
            g = pop[row["genome_hash"]]
            key = (-row["composite_exact"], g.genome_hash)
            if g.family.value not in best or key < best[g.family.value][0]:
                best[g.family.value] = (key, g)
    initial = {AgentGenome.model_validate(x).family.value: AgentGenome.model_validate(x) for x in plan["initial"]}
    return [best[f.value][1] if f.value in best else initial.get(f.value) or default_genome(f, spec)
            for f in slot_families(plan["initial"])]


def _sites(refs: list[CaseRef]) -> list[str]:
    return sorted({str(r.manifest.site_code) for r in refs})


def physics_seen(run_dir: Path, rounds: list[int], sites: list[str]) -> set[tuple[str, str]]:
    """(site, physics key) of every genome fully scored in the given committed rounds."""
    out: set[tuple[str, str]] = set()
    for i in rounds:
        rd = load_round(run_dir, i)
        scored = {row["genome_hash"] for row in rd["leaderboard"]["ranked"]}
        for p in rd["population"]:
            g = AgentGenome.model_validate(p["genome"])
            if g.genome_hash in scored and g.family in ENGINE_FAMILIES:
                out.update((s, k) for s, k in physics_keys(g.genes, sites).items())
    return out


def new_physics(g: AgentGenome, sites: list[str], seen: set[tuple[str, str]]) -> bool:
    """An engine-family genome whose physics (at any plot of the cases) has not been fully scored in the run."""
    return g.family in ENGINE_FAMILIES and any((s, k) not in seen for s, k in physics_keys(g.genes, sites).items())


def case_work(refs: list[CaseRef], genomes: list[AgentGenome], ctx: EvalContext) -> list[tuple[list, int]]:
    """Per case the uncached genomes and the engine runs they need (one per physics not cached, ADR-070). A
    profile made by other prediction code or another engine is not cached: it will be run again (ADR-126). With
    the engine switched off (``--engine none``) SNOWPACK is skipped, so there is no engine run to count."""
    out = []
    stamp = engine_stamp(ctx.engine_id)
    for ref in refs:
        todo = [g for g in genomes if not ctx.cache.has(ctx.key(g, ref))]
        site = str(ref.manifest.site_code)
        keys = {engine_physics(g.genes, site).key for g in todo if g.family in ENGINE_FAMILIES} \
            if ctx.engine.kind != "none" else set()
        out.append((todo, sum(ctx.cache.engine_cached_for(ref.case_hash, k, stamp) is not True for k in keys)))
    return out


def screen_round(run: _Run, plan: dict, r: int, genomes: list[AgentGenome], roles: list[str], refs: list[CaseRef],
                 ctx: EvalContext, workers: int, weights: ScoringWeights, seen: set[tuple[str, str]],
                 progress=None) -> tuple[list[AgentGenome], list[str], dict, pd.DataFrame | None]:
    """ADR-072: new physics children on the plan's sample first; those not beating the worst survivor there are
    screened out. Returns the genomes to score on all cases, the updated roles, the screen record and its scores."""
    sites = _sites(refs)
    ids = set(plan["screen_case_ids"])
    sample = [x for x in refs if x.case_id in ids]
    surv = [g for g, role in zip(genomes, roles, strict=True) if role == "survivor"]
    new = [g for g, role in zip(genomes, roles, strict=True) if role != "survivor" and new_physics(g, sites, seen)]
    rec: dict = {"sample_cases": len(sample), "candidates": len(new), "threshold": None, "agents": [],
                 "passed": 0, "screened_out": 0}
    if not new or not surv:
        return genomes, roles, rec, None
    res = evaluate_population(sample, surv + new, ctx, workers, progress)
    ranked = rank_agents(res.scores, weights, surv + new)
    thr = screen_threshold(ranked, {g.genome_hash for g in surv})
    by = {row["genome_hash"]: row for row in ranked}
    out_hashes = set()
    for g in new:
        c = by[g.genome_hash].get("composite_exact")
        ok = thr is None or (c is not None and c > thr)
        if not ok:
            out_hashes.add(g.genome_hash)
        rec["agents"].append({"agent_id": g.agent_id, "label": g.display_name, "family": g.family.value,
                              "sample_composite": c, "passed": ok})
    rec |= {"threshold": thr, "passed": len(new) - len(out_hashes), "screened_out": len(out_hashes),
            "eval": res.summary(), "survivors_on_sample": {g.agent_id: by[g.genome_hash].get("composite_exact")
                                                           for g in surv}}
    roles = ["screened_out" if g.genome_hash in out_hashes else role for g, role in zip(genomes, roles, strict=True)]
    return [g for g in genomes if g.genome_hash not in out_hashes], roles, rec, res.scores


def check_engine_patches(engine: EngineSpec, spec: GenomeSpec) -> None:
    """ADR-092: before round 1, refuse a SNOWPACK engine built without this repository's patches when evolution may
    set the genes that need them (an unpatched engine would ignore them silently, hours into the run)."""
    if engine.kind != "auto":
        return
    from snowagent.engine import snowpack as sp
    from snowagent.errors import EngineUnavailable
    from snowagent.lab.agents.physics import INI_KEYS, PATCHED_KEYS, engine_patches, physics_block

    need = {PATCHED_KEYS[INI_KEYS[g][1]] for g in physics_block(spec) if g in INI_KEYS and INI_KEYS[g][1] in PATCHED_KEYS}
    if not need:
        return
    try:
        eng = sp.find_engine(engine.binary)
    except EngineUnavailable:
        return  # no engine at all: the agents report it case by case, as before
    missing = need - engine_patches(eng.binary)
    if missing:
        raise ValueError("the SNOWPACK engine was built without this repository's patches "
                         f"({', '.join(sorted(missing))}), which the weak-layer settings need: rebuild it with "
                         "bash scripts/build_snowpack.sh, then start again")


def run_training(paths: LabPaths, cfg: LabConfig, opts: TrainOptions | None = None, *, workers: int = 1,
                 run_id: str | None = None, resume: bool = False, log: Callable[[str], None] = print,
                 progress: Callable[[int, int], None] | None = None, engine: EngineSpec | None = None,
                 estimate_only: bool = False) -> TrainingResult:
    """Run (or resume) a training run; see the module doc. ``engine`` overrides the stored engine on a resume
    (e.g. another binary path); ``estimate_only`` prints the estimate and returns before round 1."""
    t_start = time.time()
    opts = opts or TrainOptions.from_config(cfg)
    run_id, plan, refs, locked_refs = prepare(paths, cfg, opts, run_id, resume)
    if engine is not None:
        plan = plan | {"engine": engine.__dict__}
    run = _Run(paths, run_id, log)
    if resume and not estimate_only:
        (run.dir / "stop").unlink(missing_ok=True)  # a resume clears an earlier stop request (ADR-077)
    plan_hash = hashlib.sha256(json.dumps({k: v for k, v in plan.items()}, sort_keys=True).encode()).hexdigest()
    run_json = run.dir / "run.json"
    if run_json.is_file():
        meta = json.loads(run_json.read_text())
        created = datetime.fromisoformat(meta["created_at"])
    else:
        created = datetime.now(UTC)
        meta = {"run_id": run_id, "plan_hash": plan_hash, "created_at": created.isoformat(), "plan": plan,
                "label": LAB_DISCLAIMER}
    engine_spec = EngineSpec(**plan["engine"])
    if not estimate_only:
        check_engine_patches(engine_spec, cfg.genome)
    # A run keeps the weights it started with (ADR-129, like its scoring version, ADR-088): a resume after the lab's
    # weights changed ranks, selects and stops exactly as it began.
    weights = ScoringWeights.model_validate(plan["scoring_weights"])
    if weights.model_dump() != cfg.scoring_weights.model_dump():
        log("this run keeps the scoring weights it started with, not the lab's current ones (ADR-129)")
    lib = build_library(paths, plan["case_set"], TrainingCache(paths.outputs / "cache"), workers,
                        exclude_seasons=[*(plan.get("locked_seasons") or ()), *(plan.get("excluded_seasons") or ())])
    ctx = EvalContext(paths=paths, case_set=plan["case_set"], seed=plan["seed"], weights=weights,
                      config_hash=cfg.config_hash(), engine=engine_spec, library_file=lib,
                      scoring_version=plan.get("scoring_version"))  # a run keeps its scoring version (ADR-088)
    area, actx = _area_context(plan, weights, engine_spec, lib, log)
    tarea, tctx = _area_context(plan, weights, engine_spec, lib, log, role="train_area")
    tlocked = _area_locked(plan, tarea)
    timings = load_timings(paths, ctx.cache.timings)
    done = committed_rounds(run.dir)
    spec = cfg.genome.trimmed_spec(plan.get("trimmed_genes"))  # ADR-123: a trimmed run mutates only its short lists
    # estimate before starting (an estimate-only call writes nothing)
    emit = log if estimate_only else run.log
    if not done or estimate_only:
        first, _rec, _roles = (_population(run, plan, 1, spec) if not done else ([], [], []))
        if first:
            from snowagent.lab.training import calibrate as cal

            work = case_work(refs, first, ctx)
            physics = any(blk == "snowpack_physics" for f in ENGINE_FAMILIES for blk in spec.families[f])
            kids = child_families(plan["initial"], bool(plan.get("family_slots")))
            families = sorted({g.family.value for g in first} | set(kids or []))

            def estimate_at(timings) -> tuple:
                est = estimate_pairs(work, timings, workers, len(first) * len(refs))
                lo, hi = estimate_child_rounds(len(refs), plan["population"] - plan["survivors"], timings, workers,
                                               physics=physics, screen_cases=plan.get("screen_cases"),
                                               families=kids)
                return est, lo, hi

            est, lo, hi = estimate_at(timings)
            # ADR-126: a family this computer has never timed, or timed only by runs smaller than one round of
            # this one, is timed on a few of the run's training cases before the estimate relies on a number from
            # another machine or from other cases (not for a run of under a minute, and not beside another
            # training run that is going)
            timed, busy = {}, None
            enough = (plan["population"] - plan["survivors"]) * len(refs)
            todo = cal.can_time(timings, families, enough)
            if todo and est.wall_s + (plan["rounds"] - 1) * hi >= cal.WORTH_S:
                going = cal.run_going(paths)
                if going:  # its workers have the cores: a timing beside it would measure a busy computer
                    busy = {"run_id": going, "families": todo}
                    emit(cal.busy_note(going, todo))
                else:
                    timed = cal.calibrate(paths, cfg, timings, families, refs, workers, spec=spec,
                                          seed=plan["seed"], strength=plan["mutation_strength"], enough=enough,
                                          log=emit)
                    if timed:
                        est, lo, hi = estimate_at(timings)
            later_engine = physics and (kids is None or bool({f.value for f in ENGINE_FAMILIES} & set(kids)))
            guessed = timings.guessed(families, bool(est.engine_runs) or later_engine)
            total_lo, total_hi = est.wall_s + (plan["rounds"] - 1) * lo, est.wall_s + (plan["rounds"] - 1) * hi
            msg = (f"estimate ({timings.source} timings, {workers} workers): round 1 {fmt_s(est.wall_s)} "
                   f"({est.uncached_pairs} of {est.pairs} agent-case pairs to run, {est.engine_runs} SNOWPACK engine "
                   f"runs)")
            if plan["rounds"] > 1:
                msg += (f"; rounds 2-{plan['rounds']} about {fmt_s(lo)}-{fmt_s(hi)} each (depends on the survivors' "
                        f"families and on how many children carry new SNOWPACK physics, each needing one engine run "
                        f"per case{', screened on ' + str(plan['screen_cases']) + ' cases first' if plan.get('screen_cases') else ''}); total about "
                        + (fmt_s(total_lo) if fmt_s(total_lo) == fmt_s(total_hi) else
                           f"{fmt_s(total_lo)}-{fmt_s(total_hi)}"))
            emit(msg)
            if guessed:
                emit(guess_note(guessed))
            if est.snowpack_dominates:
                emit(f"warning: SNOWPACK-family agents are {est.snowpack_share:.0%} of the estimated cost of "
                        f"round 1 (about {fmt_s(timings.engine)} per engine run); each engine profile is cached "
                        "by its case and physics genes after its first run, so output-only children and reruns do not "
                        "pay it again; a child with new physics genes does (see --screen-cases)")
            meta["estimate"] = {"round1": est.to_dict(), "later_round_s": [round(lo, 1), round(hi, 1)],
                                "total_s": [round(total_lo, 1), round(total_hi, 1)], "workers": workers,
                                "timings": timings.source, "guessed": guessed, "timed_here": timed,
                                "busy": busy}
            if estimate_only:
                return TrainingResult(run_id, run.dir, [], {"estimate": meta["estimate"]}, len(done))
    _atomic_json(run_json, meta)
    log(f"training run {run_id}: {len(refs)} cases of case set {plan['case_set']} (seasons {plan['seasons'][0]} "
        f"to {plan['seasons'][-1]}), {plan['rounds']} rounds, population {plan['population']}, survivors {plan['survivors']}, seed {plan['seed']}"
        f" -> {run.dir}  [{LAB_DISCLAIMER}]")
    # registry repair for rounds committed before a kill
    for r in done:
        info = json.loads((round_dir(run.dir, r) / "manifest.json").read_text())
        _record(paths, RunManifest.model_validate(info))
    resumed = len(done)
    if resumed:
        run.log(f"resuming after round {done[-1]} ({resumed} rounds committed)")
    run.set_status(state="running", run_id=run_id, rounds=plan["rounds"], round=done[-1] if done else 0,
                   phase="starting", done=0, total=len(refs), started_at=run.status.get("started_at")
                   or datetime.now(UTC).isoformat())
    events.emit(run.dir, "run_started", kind="training", run_id=run_id, rounds=plan["rounds"],
                population=plan["population"], survivors=plan["survivors"], cases=len(refs),
                monitor_season=plan["monitor_season"], resumed_rounds=len(done))
    gaps = [load_round(run.dir, r)["round"]["gap"] for r in done]
    yardstick = None  # ADR-087: standard SNOWPACK's season-plot means, read once
    std = run_standard(plan, cfg.genome)  # ADR-134: the run's standard model (None: plain SNOWPACK)
    rounds_info = [load_round(run.dir, r)["round"] for r in done]
    sites = _sites(refs)
    seen_phys = physics_seen(run.dir, done, sites)
    early = None
    f_sum = run.dir / "summary.json"
    prior_summary = json.loads(f_sum.read_text()) if f_sum.is_file() else None
    if prior_summary and prior_summary.get("stopped_early") and done:  # ADR-094: it already stopped on its own
        early = prior_summary["stopped_early"]
    try:
        for r in range(len(done) + 1, plan["rounds"] + 1):
            if early:
                break
            run.check_stop()
            t0 = time.time()
            genomes, lineage, roles = _population(run, plan, r, spec)
            for g in genomes:
                f = run.dir / "genomes" / f"{g.genome_hash}.json"
                if not f.is_file():
                    f.parent.mkdir(parents=True, exist_ok=True)
                    f.write_text(g.model_dump_json(indent=1))
            events.emit(run.dir, "round_started", round=r, agents=[
                {"agent_id": g.agent_id, "label": g.display_name, "family": g.family.value,
                 "genome_hash": g.genome_hash, "role": role, "operator": rec.get("operator"),
                 "parents": rec.get("parents"), "changed_genes": rec.get("changed_genes"),
                 "changed_vs_default": rec.get("changed_vs_default")}
                for g, rec, role in zip(genomes, lineage, roles, strict=True)])
            work = case_work(refs, genomes, ctx)
            est = estimate_pairs(work, timings, workers, len(genomes) * len(refs))
            run.log(f"round {r}/{plan['rounds']}: {len(genomes)} agents ({roles.count('survivor')} survivors), "
                    f"{est.uncached_pairs} of {est.pairs} pairs to run, estimate {fmt_s(est.wall_s)}")
            started = datetime.now(UTC).isoformat()
            # ``step_started_at``: when the step the done/total counter belongs to began. A round that screens
            # new physics counts the screen's cases, then the full scoring from 0, and the time left is each
            # step's own pace (``services.training.time_left``)
            run.set_status(round=r, phase="evaluating", done=0, total=est.cases_with_work,
                           estimate_s=round(est.wall_s, 1), round_started_at=started, step_started_at=started)

            def _progress(d: int, n: int, _r=r) -> None:
                if d == n or d % 10 == 0:
                    run.set_status(done=d, total=n)
                if progress:
                    progress(d, n)
                run.check_stop()

            screen, screen_df, all_genomes, all_roles = None, None, genomes, roles
            if plan.get("screen_cases") and r > 1:
                run.set_status(phase="screening", done=0, step_started_at=datetime.now(UTC).isoformat())
                genomes, all_roles, screen, screen_df = screen_round(run, plan, r, all_genomes, roles, refs, ctx,
                                                                     workers, weights, seen_phys, _progress)
                if screen.get("eval"):
                    run.log(f"round {r} screen: {screen['candidates']} new-physics children on {screen['sample_cases']} "
                            f"cases, threshold {screen['threshold']:.4f} (worst survivor there); passed "
                            f"{screen['passed']}, screened out {screen['screened_out']}, "
                            f"{fmt_s(screen['eval']['wall_s'])}")
                if screen.get("eval"):
                    events.emit(run.dir, "screen", round=r, threshold=screen["threshold"],
                                sample_cases=screen["sample_cases"], agents=screen["agents"])
                run.set_status(phase="evaluating", done=0, step_started_at=datetime.now(UTC).isoformat())
            by_hash = {g.genome_hash: g for g in genomes}

            def _feed(ref, rows, cached, _r=r, _by=by_hash) -> None:  # the Arena feed (ADR-078)
                for row in rows:
                    events.emit(run.dir, "case_scored", **events.score_event(
                        row, round=_r, cached=cached, pit_time=events.pit_time(ref.case_id),
                        key=ctx.key(_by[row["genome_hash"]], ref)))

            res = evaluate_population(refs, genomes, ctx, workers, _progress,
                                      on_case=_feed if events.enabled() else None,
                                      events=(str(run.dir), r) if events.enabled() else None)
            tres = None
            if tarea is not None:  # ADR-138: the training area's pits are training cases too
                run.set_status(phase=f"evaluating on {tarea.name}", done=0,
                               step_started_at=datetime.now(UTC).isoformat())
                tres = evaluate_population(tarea.refs, genomes, tctx, workers, _progress)
                timings.update(tres.worker_stats)
            timings.update(res.worker_stats)
            save_timings(timings, ctx.cache.timings)
            n_new_phys = sum(new_physics(g, sites, seen_phys) for g in genomes)
            seen_phys |= {(s, k) for g in genomes if g.family in ENGINE_FAMILIES
                          for s, k in physics_keys(g.genes, sites).items()}
            df = res.scores if tres is None else pd.concat([res.scores, tres.scores], ignore_index=True)
            if plan.get("selection") == "consistent" and yardstick is None:
                yardstick = _yardstick(run.dir, df, std)
            ranked = rank_agents(df, weights, genomes, plan.get("selection", "composite"), yardstick,
                                 float(plan.get("drift_penalty") or 0.0), spec, std,
                                 focus=float(plan.get("focus") or 0.0),
                                 early_focus=float(plan.get("early_focus") or 0.0),
                                 false_alarm_k=float(plan.get("false_alarm_k") or 0.0))
            top = survivor_rows(ranked, plan["survivors"], plan.get("challenger_slot"))
            g_rec = gap_record(df, plan["monitor_season"], weights, ranked[:2], gaps, plan["gap_flag_rounds"],
                               plan["gap_tolerance"])
            gaps.append(g_rec)
            best = ranked[0]
            info = {"round": r, "run_id": run_id, "agents": [g.agent_id for g in all_genomes], "roles": all_roles,
                    "best": {k: best.get(k) for k in ("agent_id", "label", "family", "genome_hash", "composite",
                                                      "composite_exact", "case_composite", "robustness")},
                    "survivors_next": [t["agent_id"] for t in top], "eval": res.summary(),
                    "estimate_s": round(est.wall_s, 1), "wall_s": round(time.time() - t0, 1), "gap": g_rec,
                    "committed_at": datetime.now(UTC).isoformat(), "label": LAB_DISCLAIMER}
            if screen is not None:
                info["screen"] = screen
            if tres is not None:
                info["train_area"] = {"lab": tarea.key, "name": tarea.name, "cases": len(tarea.refs),
                                      "missing_cases": tarea.missing, "eval": tres.summary()}
            info["new_physics_scored"] = n_new_phys
            locked_df = area_df = None
            tested = genomes if r == 1 else [by_hash[t["genome_hash"]] for t in top]
            if locked_refs:  # ADR-083: scored after selection, so these scores can never steer it
                run.set_status(phase="testing on locked winters")
                ref = named_genome(plan["locked_reference"], cfg.genome) if plan.get("locked_reference") else None
                locked_tested = tested + [ref] if r == 1 and ref is not None else tested
                lres = evaluate_population(locked_refs, locked_tested, ctx, workers, _progress)
                locked_df = lres.scores
                if tlocked:  # ADR-138: the training area's locked winters belong to the same locked test
                    run.set_status(phase=f"testing on locked winters ({tarea.name})")
                    tl = evaluate_population(tlocked, locked_tested, tctx, workers, _progress)
                    locked_df = pd.concat([locked_df, tl.scores], ignore_index=True)
                info["locked_test"] = locked_record(locked_df, weights, locked_tested, plan["locked_seasons"], lres,
                                                    ref.agent_id if ref is not None else None)
                run.log(f"round {r} locked test ({', '.join(plan['locked_seasons'])}, {len(locked_refs)} cases): "
                        + ", ".join(f"{a['label']} {a['composite']:.4f}" for a in info["locked_test"]["agents"]
                                    if a.get("composite") is not None))
                info["wall_s"] = round(time.time() - t0, 1)  # genomes scored on all cases with physics new to the run
            if area is not None:  # ADR-117: same agents, pits outside the training area; never steers selection
                run.set_status(phase=f"testing on {area.name}")
                ares = evaluate_population(area.refs, tested, actx, workers, _progress)
                area_df = ares.scores
                info["area_check"] = locked_record(area_df, weights, tested, area.seasons, ares) | {
                    "lab": area.key, "name": area.name, "missing_cases": area.missing, "note": area_check.NOTE}
                run.log(f"round {r} {area.name} check ({len(area.refs)} cases): "
                        + ", ".join(f"{a['label']} {a['composite']:.4f}" for a in info["area_check"]["agents"]
                                    if a.get("composite") is not None))
                info["wall_s"] = round(time.time() - t0, 1)
            lb = build_leaderboard(df, weights) | {"ranked": ranked}
            manifest = _manifest(f"{run_id}-r{r:02d}", plan, datetime.fromisoformat(run.status["round_started_at"]),
                                 refs, genomes, df, {"round": r, "cases": len(refs), "agents": len(genomes),
                                                     "pairs": res.pairs, "cache_hits": res.hits,
                                                     "engine_runs": res.engine_runs},
                                 [str(round_dir(run.dir, r))], time.time() - t0, cfg,
                                 ["gap widened " + str(g_rec["streak"]) + " rounds in a row"] if g_rec["flag"] else [])
            tmp = run.dir / "rounds" / f".r{r:02d}.tmp"
            if tmp.exists():
                shutil.rmtree(tmp)
            tmp.mkdir(parents=True)
            df.to_parquet(tmp / "scores.parquet", index=False)
            if screen_df is not None:
                screen_df.to_parquet(tmp / "screen_scores.parquet", index=False)
            if locked_df is not None:
                locked_df.to_parquet(tmp / "locked_scores.parquet", index=False)
            if area_df is not None:
                area_df.to_parquet(tmp / "area_scores.parquet", index=False)
            (tmp / "population.json").write_text(json.dumps(
                [{"genome": g.model_dump(mode="json"), "lineage": rec, "role": role}
                 for g, rec, role in zip(all_genomes, lineage, all_roles, strict=True)], indent=1))
            (tmp / "leaderboard.json").write_text(json.dumps(lb, indent=1, default=str))
            (tmp / "manifest.json").write_text(manifest.model_dump_json(indent=1))
            (tmp / "round.json").write_text(json.dumps(info, indent=1, default=str))
            os.replace(tmp, round_dir(run.dir, r))
            _record(paths, manifest)
            freed = SegmentStore(ctx.cache.segments_root).clear()  # ADR-071: states live for one round
            for c in (actx, tctx):
                if c is not None:
                    freed += SegmentStore(c.cache.segments_root).clear()
            if freed:
                run.log(f"round {r}: restart store emptied ({freed / 1e6:.0f} MB)")
            rounds_info.append(info)
            gap_txt = f"gap {g_rec['gap']:+.3f} on {g_rec['monitor_season']}" if g_rec["gap"] is not None \
                else "gap n/a"
            seg = res.summary()
            seg_txt = (f", restart segments reused {seg['segments_reused']} of "
                       f"{seg['segments_reused'] + seg['segments_run']}" if seg["segments_run"] + seg["segments_reused"]
                       else "")
            run.log(f"round {r} committed: best {best['label']} composite {best['composite']:.4f}; "
                    f"next survivors {', '.join(t['label'] for t in top)}; {gap_txt}; cache hit rate "
                    f"{res.hit_rate:.0%}, {res.engine_runs} engine runs{seg_txt}, {fmt_s(time.time() - t0)}")
            events.emit(run.dir, "round_committed", round=r, best=info["best"], survivors_next=info["survivors_next"],
                        gap=g_rec, wall_s=info["wall_s"], ranked=[
                            {k: x.get(k) for k in ("rank", "agent_id", "label", "family", "genome_hash", "composite")}
                            for x in ranked])
            if g_rec["flag"]:
                run.log(f"FLAG round {r}: the train-vs-held-out gap of the top two on {g_rec['monitor_season']} widened "
                        f"{g_rec['streak']} rounds in a row ({GAP_NOTE})")
            n_flat = int(plan.get("stop_when_flat") or 0)
            flat = flat_rounds(rounds_info, STOP_MIN_GAIN) if n_flat else 0
            if n_flat and r < plan["rounds"] and flat >= n_flat:
                early = {"round": r, "flat_rounds": flat, "rule": f"no locked-winter gain above "
                         f"{STOP_MIN_GAIN} in {n_flat} rounds", "best_locked": max(
                             x for x in map(locked_best, rounds_info) if x is not None)}
                run.log(f"stopping after round {r}: the best locked-winter score has not improved for {n_flat} "
                        "rounds (ADR-094)")
                break
    except TrainingStopped as exc:
        run.set_status(state="stopped", phase="stopped", message=str(exc))
        run.log(f"stopped: {exc}; resume with --resume --run-id {run_id}")
        raise
    except BaseException as exc:
        run.set_status(state="failed", phase="failed", message=f"{type(exc).__name__}: {exc}"[:500])
        raise
    summary = finish(run, plan, cfg, refs, rounds_info, created, time.time() - t_start, resumed, early)
    events.emit(run.dir, "run_finished", kind="training", run_id=run_id, winner=summary.get("winner", {}).get("label"))
    return TrainingResult(run_id, run.dir, rounds_info, summary, resumed)


def _area_context(plan: dict, weights: ScoringWeights, engine: EngineSpec, library: Path | None,
                  log: Callable[[str], None], role: str = "area_check"
                  ) -> tuple[area_check.Area | None, EvalContext | None]:
    """ADR-117: the out-of-area check of a plan (its stored cases) and its evaluation context: the area lab's own
    cache and config hash, the run's seed, weights, scoring version, engine and analogue library. A resume on a
    machine without the area's cases skips the check and says so."""
    a = plan.get(role)
    if not a:
        return None, None
    area = area_check.load_area(a["lab"], Path(a["config"]), Path(a["data_root"]), a["case_ids"])
    if not area.refs:
        if role == "train_area":  # ADR-138: training cases cannot be skipped quietly
            raise ValueError(f"{a['name']}: none of its {len(a['case_ids'])} training cases found in "
                             f"{a['data_root']}: prepare them (`snowagent lab prepare-area {a['lab']}`) first")
        log(f"{a['name']} check skipped: none of its {len(a['case_ids'])} cases found in {a['data_root']}")
        return None, None
    if role == "train_area" and area.missing:
        raise ValueError(f"{a['name']}: {area.missing} of its {len(a['case_ids'])} training cases are missing "
                         "(rebuilt?): start a new run")
    if area.missing:
        log(f"{a['name']} check: {area.missing} of its {len(a['case_ids'])} cases are missing (rebuilt?); "
            f"scoring the other {len(area.refs)}")
    ctx = EvalContext(paths=area.paths, case_set=a["case_set"], seed=plan["seed"], weights=weights,
                      config_hash=area.cfg.config_hash(), engine=engine, library_file=library,
                      scoring_version=plan.get("scoring_version"))
    return area, ctx


def _area_locked(plan: dict, area: area_check.Area | None) -> list[CaseRef]:
    """ADR-138: the training area's locked-winter cases (tested after selection with the run's own locked test)."""
    ids = (plan.get("train_area") or {}).get("locked_case_ids") or []
    if area is None or not ids:
        return []
    return area_check.load_area(area.key, area.config_path, area.paths.root, ids).refs


def area_summary(rounds_info: list[dict], standard: str = "snowpack-default") -> dict | None:
    """ADR-117: the out-of-area scores of a run: standard SNOWPACK's (round 1 tests every initial agent; ``standard``,
    ADR-134: the label of the run's standard model) and each round's best agent's (the agent ranked first by
    selection), or None without the check."""
    rows, inc, meta = [], None, None
    for info in rounds_info:
        ac = info.get("area_check")
        if not ac:
            continue
        meta = meta or {k: ac.get(k) for k in ("lab", "name", "seasons", "cases")}
        by_id = {x["agent_id"]: x for x in ac["agents"]}
        if inc is None:
            inc = next((x for x in ac["agents"] if x["label"] == standard), None) or next(
                (x for x in ac["agents"] if x["label"] == "snowpack-default"), None)
        best = by_id.get(info["best"]["agent_id"], {})
        rows.append({"round": info["round"], "label": info["best"]["label"], "composite": best.get("composite")})
    if meta is None:
        return None
    return meta | {"incumbent": inc and {"label": inc["label"], "composite": inc.get("composite")},
                   "best_per_round": rows, "note": area_check.NOTE}


def locked_best(info: dict) -> float | None:
    """The best locked-winter composite among a round's tested agents (None when it has no locked test)."""
    xs = [a["composite"] for a in (info.get("locked_test") or {}).get("agents", [])
          if a.get("composite") is not None and not a.get("reference")]  # ADR-118: the bar is not the run's own
    return max(xs) if xs else None


def flat_rounds(rounds_info: list[dict], min_gain: float = STOP_MIN_GAIN) -> int:
    """ADR-094: rounds in a row, up to the last, whose best locked-winter score did not beat the best before them by
    more than ``min_gain`` (round 1 sets the mark; standard SNOWPACK is among its tested agents)."""
    best, flat = None, 0
    for info in rounds_info:
        x = locked_best(info)
        if x is None:
            continue
        if best is None or x > best + min_gain:
            best, flat = x, 0
        else:
            flat += 1
    return flat


def locked_record(df: pd.DataFrame, weights, tested: list[AgentGenome], seasons: list[str], res,
                  reference_id: str | None = None) -> dict:
    """A round's locked-test record: each tested agent's composite and components on the locked seasons;
    ``reference_id``: the standard SNOWPACK shown as the bar in a run without SNOWPACK agents (ADR-118)."""
    board = {x["agent_id"]: x for x in build_leaderboard(df, weights)["overall"]}
    agents = []
    for g in tested:
        x = board.get(g.agent_id, {})
        agents.append({"agent_id": g.agent_id, "label": g.display_name, "family": g.family.value,
                       "genome_hash": g.genome_hash, "default": g.origin == "default",
                       "reference": g.agent_id == reference_id}
                      | {k: x.get(k) for k in ("composite", "case_composite", "snow_depth", "layer_structure",
                                               "critical_layers", "uncertainty", "robustness", "scored",
                                               "failures", "depth_mae_m")})
    return {"seasons": list(seasons), "cases": int(df["case_id"].nunique()) if len(df) else 0, "agents": agents,
            "eval": res.summary(), "note": "scored after selection: never used to choose agents"}


def finish(run: _Run, plan: dict, cfg: LabConfig, refs: list[CaseRef], rounds_info: list[dict], created: datetime,
           wall_s: float, resumed: int, early: dict | None = None) -> dict:
    """``early``: the run stopped on its own before its planned rounds (ADR-094); its last round is the winner's."""
    n = int(early["round"]) if early else plan["rounds"]
    last = load_round(run.dir, n)
    winner_row = last["leaderboard"]["ranked"][0]
    pop = {AgentGenome.model_validate(p["genome"]).genome_hash: p for p in last["population"]}
    win = pop[winner_row["genome_hash"]]
    evals = [i["eval"] for i in rounds_info] + [i["screen"]["eval"] for i in rounds_info
                                                if i.get("screen", {}).get("eval")]
    pairs = sum(e["pairs"] for e in evals)
    hits = sum(e["cache_hits"] for e in evals)
    prior = json.loads((run.dir / "summary.json").read_text()) if (run.dir / "summary.json").is_file() else {}
    summary = {
        "run_id": run.run_id, "label": LAB_DISCLAIMER, "rounds": n, "rounds_planned": plan["rounds"],
        "stopped_early": early, "cases": len(refs),
        "case_set": plan["case_set"], "seed": plan["seed"],
        "best_per_round": [{"round": i["round"], "agent_id": i["best"]["agent_id"], "label": i["best"]["label"],
                            "family": i["best"]["family"], "composite": i["best"]["composite"]} for i in rounds_info],
        "winner": {"agent_id": winner_row["agent_id"], "label": winner_row["label"], "family": winner_row["family"],
                   "genome_hash": winner_row["genome_hash"], "composite": winner_row["composite"],
                   "changed_vs_default": win["lineage"]["changed_vs_default"], "genome": win["genome"],
                   "reference": f"{run.run_id}/{n}/1"},
        "gap_trace": [{"round": i["round"], "gap": i["gap"]["gap"], "flag": i["gap"]["flag"],
                       "streak": i["gap"]["streak"]} for i in rounds_info],
        "monitor_season": plan["monitor_season"], "gap_note": GAP_NOTE,
        "flags": [i["round"] for i in rounds_info if i["gap"]["flag"]],
        "cache": {"pairs": pairs, "hits": hits, "hit_rate": round(hits / pairs, 4) if pairs else 0.0,
                  "engine_runs": sum(e["engine_runs"] for e in evals),
                  "engine_cache_hits": sum(e.get("engine_cache_hits", 0) for e in evals),
                  "engine_s": round(sum(e.get("engine_s", 0.0) or 0.0 for e in evals), 1),
                  "segments_run": sum(e.get("segments_run", 0) for e in evals),
                  "segments_reused": sum(e.get("segments_reused", 0) for e in evals)},
        "screen": {"rounds": [i["round"] for i in rounds_info if i.get("screen")],
                   "candidates": sum(i.get("screen", {}).get("candidates", 0) for i in rounds_info),
                   "screened_out": sum(i.get("screen", {}).get("screened_out", 0) for i in rounds_info)}
        if plan.get("screen_cases") else None,
        "wall_s_this_invocation": round(wall_s, 1), "round_wall_s": [i["wall_s"] for i in rounds_info],
        "wall_s_rounds_total": round(sum(i["wall_s"] for i in rounds_info), 1), "resumed_rounds": resumed,
        "area_check": area_summary(rounds_info, standard_label(plan)),
        "finished_at": prior.get("finished_at") or datetime.now(UTC).isoformat()}
    _atomic_json(run.dir / "summary.json", summary)
    genomes = [AgentGenome.model_validate(p["genome"]) for p in last["population"]]
    df = pd.read_parquet(round_dir(run.dir, n) / "scores.parquet")
    _record(run.paths, _manifest(run.run_id, plan, created, refs, genomes, df,
                                 {"rounds": n, "cases": len(refs), "pairs": pairs, "cache_hits": hits},
                                 [str(run.dir / "summary.json")], summary["wall_s_rounds_total"], cfg,
                                 [f"gap flagged in rounds {summary['flags']}"] if summary["flags"] else []))
    run.set_status(state="finished", phase="finished", round=n, finished_at=summary["finished_at"],
                   **({"message": f"stopped on its own after round {n}: the locked-winter score stopped improving"}
                      if early else {}))
    run.log(f"finished: winner {summary['winner']['label']} ({summary['winner']['family']}) composite "
            f"{summary['winner']['composite']}; cache hit rate {summary['cache']['hit_rate']:.0%}")
    return summary


def list_training_runs(paths: LabPaths) -> list[str]:
    root = training_root(paths)
    if not root.is_dir():
        return []
    return [d.name for d in sorted((d for d in root.iterdir() if (d / "run.json").is_file()),
                                   key=lambda d: json.loads((d / "run.json").read_text())["created_at"],
                                   reverse=True)]


def trimmed_lists(spec: GenomeSpec, initial: list[AgentGenome]) -> dict[str, list[str]]:
    """ADR-123: the short gene list of every family in the initial population, from the configuration
    (``genome.trimmed``). A family without one is an error: a trimmed run trims every family it starts with."""
    fams = sorted({g.family for g in initial}, key=lambda f: f.value)
    missing = [f.value for f in fams if not spec.trimmed.get(f)]
    if missing:
        raise ValueError(f"--trim: the configuration has no trimmed gene list for {', '.join(missing)} "
                         "(genome.trimmed)")
    return {f.value: list(spec.trimmed[f]) for f in fams}


def held_out_plot_genes(cfg: LabConfig, plots: list[str] | None, initial: list[AgentGenome]) -> list[str]:
    """ADR-138: the per-plot genes (named with the plot's code: ``snow_mult_simp``, ``sp_ta_offset_simp_k``) of the
    configured plots a run leaves out with ``--plots``, in the families it starts with. Selection never sees those
    plots, so mutation would move their genes at random; they keep their starting values instead."""
    if not plots:
        return []
    code = lambda x: str(getattr(x, "value", x)).lower()  # noqa: E731
    out = {code(s) for s in cfg.sites} - {code(p) for p in plots}
    names: set[str] = set()
    for f in {g.family for g in initial}:
        for n, (_b, gs) in cfg.genome.family_genes(f).items():
            if not gs.fixed and out & set(n.split("_")):
                names.add(n)
    return sorted(names)


def area_genes_off_area(cfg: LabConfig, lists: dict | None, train_area: str | None) -> list[str]:
    """ADR-172: the area genes (e.g. ``snow_mult_park``, area ``jasper``) a run's free-gene lists name while it does
    not train on their area: selection would never see them, so they would only drift."""
    named = {g for genes in (lists or {}).values() for g in genes}
    return sorted(n for blk in cfg.genome.blocks.values() for n, gs in blk.items()
                  if gs.area and n in named and gs.area != train_area)


def all_free_genes(spec: GenomeSpec, family: str) -> list[str]:
    """Every gene of a family that mutation may change (fixed switches left out, ADR-128)."""
    return [n for n, (_b, gs) in spec.family_genes(AgentFamily(family)).items() if not gs.fixed]


def slot_families(initial: list | None) -> list[AgentFamily]:
    """ADR-073/115: the families that get a family slot: the standard five, plus any other family in the initial
    population (the opt-in column family). A plan's ``initial`` holds genomes or their JSON."""
    fams = list(STANDARD_FAMILIES)
    for g in initial or []:
        f = g.family if isinstance(g, AgentGenome) else AgentGenome.model_validate(g).family
        if f not in fams:
            fams.append(f)
    return fams


def fill_initial(initial: list[AgentGenome], population: int, seed: int, strength: float, spec: GenomeSpec
                 ) -> list[AgentGenome]:
    """``initial`` plus seeded mutants of it (in turn) up to ``population`` (ADR-118), labelled ``start-mNN``."""
    from snowagent.lab.genome import mutate

    rng = np.random.default_rng([seed, 0, 115])
    out, seen = list(initial), {g.genome_hash for g in initial}
    k = 0
    while len(out) < population and k < 100 * population:
        parent = initial[k % len(initial)]
        k += 1
        cand = mutate(parent, strength, rng, spec)
        if cand.genome_hash in seen:
            continue
        seen.add(cand.genome_hash)
        out.append(cand.model_copy(update={"label": f"start-m{len(out):02d}-{cand.family.value}"}))
    return out
