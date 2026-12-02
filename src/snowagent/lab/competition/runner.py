"""Competition runner (ADR-065): every agent predicts every case, each prediction is scored, a leaderboard is made.

Layout under ``<data root>/outputs/competitions/<run_id>/``:

- ``run.json``: the plan (case ids and case-set hash, genome hashes, seed, scoring weights and version, engine
  mode, config hash). Resuming a run with another plan is refused.
- ``genomes/<agent_id>.json``; ``library.json`` (harness side: analogue entries with their seasons).
- ``cases/<case_id>.json``: per agent the stamped prediction, status, runtime and scores; written atomically when
  the case is finished, so an interrupted run resumes at the first unfinished case.
- ``scores.parquet`` (one row per case and agent) and ``leaderboard.json`` (overall and by forecast source, plot
  and case type).

Cases run in parallel (one process per case; the agents of a case share one engine profile). Seeds per case and
agent come from the run seed, the case key and the genome hash, so a rerun reproduces every prediction. The run
manifest goes to the run registry when the run finishes. ``heldout_gap`` is the anti-memorisation hook of the
evolution loop: train-vs-held-out composite of each agent for a named season.
"""

from __future__ import annotations

import hashlib
import json
import math
import os
import time
import traceback
from collections.abc import Callable, Iterable
from concurrent.futures import ProcessPoolExecutor, as_completed
from dataclasses import dataclass, field
from datetime import UTC, datetime
from pathlib import Path

import numpy as np
import pandas as pd

from snowagent.lab.agents import AgentUnavailable, make_agent
from snowagent.lab.agents.common import insufficient, stamp_prediction
from snowagent.lab.agents.snowpack import (
    EngineResult,
    FakeEngine,
    FixedEngineResult,
    UnavailableEngine,
    VisiblePackageEngine,
)
from snowagent.lab.benchmark.loader import case_dirs, load_visible_case, read_manifest
from snowagent.lab.competition import scoring
from snowagent.lab.competition.incumbent import site_run_check
from snowagent.lab.competition.library import SeasonEntry, library_entry, library_for
from snowagent.lab.competition.truth import scorable, scoring_truth
from snowagent.lab.schemas.benchmark import CaseManifest, VisibleBenchmarkCase
from snowagent.lab.schemas.genome import AgentFamily, AgentGenome
from snowagent.lab.schemas.run import RunKind, RunManifest, ScoringWeights
from snowagent.lab.storage.paths import LabPaths
from snowagent.lab.storage.provenance import git_commit, new_run_id, sha256_file, software_version
from snowagent.lab.storage.registry import RunRegistry

RUNNER_VERSION = "lab-competition-1"
GROUPS = {"forecast_source": "by_forecast_source", "weather_source": "by_weather_source", "site_code": "by_site",
          "case_type": "by_case_type"}


# --------------------------------------------------------------------------------------------- engine backends


@dataclass
class EngineSpec:
    """How SNOWPACK profiles are produced: ``auto`` (reuse a qualifying site run, else run the binary from the
    visible package), ``none`` (no engine: SNOWPACK skipped, hybrid falls back), ``fake`` (tests, dry runs)."""

    kind: str = "auto"
    binary: str | None = None
    work_dir: str | None = None
    source_root: str | None = None  # the checkout whose web/data site runs may be reused (read only)
    segments: bool = True  # training: share restart states between cases (ADR-071); results are identical either way
    # ADR-124, tests of the pit reset; the defaults are the adopted run and leave plans and restart keys as they were
    pit_reset: str = "layers"  # how visible pits reset the run (snowpack.PIT_RESETS)
    sensor_trust: float | None = None  # reset depth between the snow depth sensor (0) and the pit (1)
    learn_precip_cm: float | None = None  # learn the winter's snowfall error from its pits (prior, cm of snow)
    # ADR-173: pits-hidden mode, every agent sees the case without its visible pits and pit observations (a forecast
    # for terrain nobody dug a pit on); False leaves plans and keys as they were
    hide_pits: bool = False

    def __post_init__(self) -> None:
        if self.hide_pits:
            self.segments = False  # shared restart states assume the pits a case shows

    @property
    def adopted_reset(self) -> bool:
        return (self.pit_reset == "layers" and self.sensor_trust is None and self.learn_precip_cm is None
                and not self.hide_pits)

    def plan(self) -> dict:
        plan = {"kind": self.kind,
                "site_run_reuse": bool(self.source_root) and self.kind == "auto" and self.adopted_reset}
        if self.pit_reset != "layers":
            plan["pit_reset"] = self.pit_reset
        for k in ("sensor_trust", "learn_precip_cm"):
            if getattr(self, k) is not None:
                plan[k] = getattr(self, k)
        if self.hide_pits:
            plan["hide_pits"] = True
        return plan


def without_pits(case: VisibleBenchmarkCase) -> VisibleBenchmarkCase:
    """The case as an agent sees it in pits-hidden mode (ADR-173): no visible pit and no pit observation."""
    return case.model_copy(update={"permitted_pits": [], "permitted_observations": []})


def visible_case(case_dir: Path, engine: dict) -> VisibleBenchmarkCase:
    """``load_visible_case``, with the pits taken out when the run's engine spec says so (ADR-173)."""
    case = load_visible_case(case_dir)
    return without_pits(case) if engine.get("hide_pits") else case


class CachingBackend:
    """One engine profile per case and physics (ADR-070) for every agent of the case (SNOWPACK and hybrid): agents
    with the same physics genes share it. ``runtime_s`` is the total engine time of the case; ``charged_s`` grows
    by each run's time when it happens, so the harness can tell which agent paid for it."""

    def __init__(self, inner) -> None:
        self.inner = inner
        self.results: dict[str, EngineResult | BaseException] = {}
        self.runtimes: dict[str, float] = {}
        self.charged_s = 0.0

    @property
    def runtime_s(self) -> float | None:
        return round(sum(self.runtimes.values()), 3) if self.runtimes else None

    @property
    def result(self) -> EngineResult | None:  # the incumbent's profile (milestone-3 callers)
        r = self.results.get("default")
        return r if isinstance(r, EngineResult) else None

    def simulate(self, case: VisibleBenchmarkCase, physics=None) -> EngineResult:
        key = physics.key if physics is not None else "default"
        if key not in self.results:
            t0 = time.perf_counter()
            try:
                self.results[key] = self.inner.simulate(case, physics)
            except Exception as exc:
                self.results[key] = exc
            dt = time.perf_counter() - t0
            self.runtimes[key] = round(dt, 3)
            self.charged_s += dt
        r = self.results[key]
        if isinstance(r, BaseException):
            raise r
        return r


def make_backend(spec: EngineSpec, manifest: CaseManifest, plot_id: str, segments=None
                 ) -> tuple[CachingBackend, dict]:
    prov: dict = {"kind": spec.kind}
    if spec.kind == "fake":
        inner = FakeEngine()
    elif spec.kind == "none":
        inner = UnavailableEngine("engine disabled for this run (--engine none)")
    else:
        inner = None
        if spec.source_root and spec.adopted_reset:  # site runs hold the adopted reset only
            res, check = site_run_check(Path(spec.source_root), manifest, plot_id)
            prov["site_run"] = check
            if res is not None:
                inner = FixedEngineResult(res)
                prov["source"] = "site_run_reuse"
        engine = VisiblePackageEngine(work_dir=Path(spec.work_dir) if spec.work_dir else None, binary=spec.binary,
                                      segments=segments, pit_reset=spec.pit_reset, sensor_trust=spec.sensor_trust,
                                      learn_precip_cm=spec.learn_precip_cm)
        if inner is None:
            inner = engine
            prov["source"] = "engine_run"
        else:
            inner.fallback = engine  # a reused site run holds the incumbent's physics only
    return CachingBackend(inner), prov


# --------------------------------------------------------------------------------------------- one case


def case_seed(seed: int, case_key: str, genome_hash: str) -> int:
    return int(hashlib.sha256(f"{seed}:{case_key}:{genome_hash}".encode()).hexdigest()[:8], 16)


def _row_base(m: CaseManifest, g: AgentGenome) -> dict:
    return {"case_id": m.case_id, "agent_id": g.agent_id, "family": g.family.value, "label": g.label,
            "genome_hash": g.genome_hash, "site_code": str(getattr(m.site_code, "value", m.site_code)), "season": m.season, "split": m.split.value, "case_type": m.case_type.value,
            "forecast_source": m.forecast_source.value if m.forecast_source else None,
            "weather_source": m.weather_source.value if m.weather_source else None,
            "target_scope": m.target_scope.value, "horizon_h": m.horizon_hours}


def predict_and_score(case_dir: Path, m: CaseManifest, case: VisibleBenchmarkCase, genomes: list[AgentGenome],
                      library, backend, seed: int, weights: ScoringWeights,
                      on_agent: Callable[[AgentGenome, dict, dict | None], None] | None = None
                      ) -> tuple[list[dict], dict[str, dict], bool]:
    """Every genome's agent on one loaded case, each prediction stamped and (for a scorable case) scored.
    Returns the score rows, the stamped predictions by agent id and whether the truth was read. ``on_agent`` is
    called per genome with its finished row and prediction (the training cache stores them there)."""
    rows, preds = [], {}
    for g in genomes:
        row = _row_base(m, g)
        t0 = time.perf_counter()
        charged0 = getattr(backend, "charged_s", 0.0)
        try:
            agent = make_agent(g, library if g.family == AgentFamily.analogue else None, backend)
            pred = agent.predict(case, case_seed(seed, case.case_key, g.genome_hash))
            row["status"] = pred.status
            row["reason"] = pred.insufficient_data_reason
        except AgentUnavailable as exc:
            row |= {"status": "skipped", "reason": str(exc)[:300], "runtime_s": round(time.perf_counter() - t0, 3)}
            rows.append(row)
            continue
        except Exception as exc:  # an agent bug is a failed case for that agent, not a failed competition
            pred = insufficient(case, g, f"agent error: {type(exc).__name__}: {exc}"[:300],
                                {"traceback": traceback.format_exc()[-1500:]})
            row |= {"status": "error", "reason": pred.insufficient_data_reason}
        row["runtime_s"] = round(time.perf_counter() - t0, 3)
        row["engine_s"] = round(getattr(backend, "charged_s", 0.0) - charged0, 3)  # engine runs this agent paid for
        pred = stamp_prediction(pred, m)
        preds[g.agent_id] = pred.model_dump(mode="json")
        meta = pred.model_metadata
        for k in ("snowpack_version", "engine_source", "profile_lag_h", "structure_from", "physics_key"):
            if k in meta:
                row[k] = meta[k]
        rows.append(row)
    truth_used = score_rows(case_dir, m, [(row, preds.get(row["agent_id"])) for row in rows], weights)
    if on_agent is not None:
        by_id = {g.agent_id: g for g in genomes}
        for row in rows:
            on_agent(by_id[row["agent_id"]], row, preds.get(row["agent_id"]))
    return rows, preds, truth_used


def score_rows(case_dir: Path, m: CaseManifest, pairs: list[tuple[dict, dict | None]],
               weights: ScoringWeights) -> bool:
    """Score each (row, stamped prediction) pair of one case in place, replacing any earlier score fields of the row
    (``scoring.SCORE_KEYS``): the same function scores a fresh prediction and re-scores a stored one under the
    current scoring version (ADR-074). Truth is read only for a scorable case (``truth.scorable``: the scoring
    splits of the case set's mode, never sealed test); skipped rows are left unscored. Returns whether the truth
    was read."""
    if not scorable(m):
        return False
    from snowagent.lab.schemas.prediction import SnowpackPrediction

    truth = scoring_truth(case_dir, m).truth_profile
    for row, pred in pairs:
        if row["status"] == "skipped" or pred is None:
            continue
        for k in scoring.SCORE_KEYS:
            row.pop(k, None)
        s = scoring.score_case(SnowpackPrediction.model_validate(pred), truth, m.target_scope)
        s.pop("status", None)
        row |= s
        row["composite"] = scoring.case_composite(s, weights)
    return True


def run_case(task: dict) -> list[dict]:
    """Every agent on one case, then scoring; writes ``cases/<case_id>.json`` and returns the score rows."""
    case_dir = Path(task["case_dir"])
    m = read_manifest(case_dir)
    case = visible_case(case_dir, task["engine"])
    genomes = [AgentGenome.model_validate(g) for g in task["genomes"]]
    entries = [SeasonEntry.model_validate(e) for e in task.get("library") or []]
    library = library_for(entries, m.season) if entries else None
    spec = EngineSpec(**task["engine"])
    backend, prov = make_backend(spec, m, case.site.plot_id if case.site else "")
    weights = ScoringWeights.model_validate(task["weights"])
    rows, preds, truth_used = predict_and_score(case_dir, m, case, genomes, library, backend, task["seed"], weights)
    out = {"case_id": m.case_id, "case_key": m.case_key, "season": m.season, "split": m.split.value,
           "truth_used": truth_used, "target_profile_id": m.target_profile_id if truth_used else None,
           "visible_profile_ids": m.visible_profile_ids, "engine": prov | {"runtime_s": backend.runtime_s},
           "rows": rows, "predictions": preds}
    dst = Path(task["run_dir"]) / "cases" / f"{m.case_id}.json"
    tmp = dst.with_suffix(".tmp")
    tmp.write_text(json.dumps(out, default=_json_default))
    os.replace(tmp, dst)
    return rows


def _json_default(o):
    if isinstance(o, np.generic):
        return o.item()
    if isinstance(o, datetime):
        return o.isoformat()
    raise TypeError(f"not JSON serialisable: {type(o)}")


# --------------------------------------------------------------------------------------------- leaderboard


def _f(x) -> float | None:
    return None if x is None or (isinstance(x, float) and math.isnan(x)) else round(float(x), 4)


def leaderboard(df: pd.DataFrame, weights: ScoringWeights) -> list[dict]:
    """One row per agent, best composite first. Components are means over scored cases (NaN where a case cannot
    verify one); robustness and the composite are computed on the leaderboard (``scoring``)."""
    out = []
    if df.empty:
        return out
    for aid, d in df.groupby("agent_id", sort=False):
        scored = d[d["status"] != "skipped"]
        comp = scored["composite"].astype(float) if "composite" in scored else pd.Series(dtype=float)
        failures = int((scored["status"] != "ok").sum())
        mean_c = float(comp.mean()) if comp.notna().any() else math.nan
        rob = scoring.robustness(comp.tolist(), failures) if len(comp) else math.nan
        row = {"agent_id": aid, "family": d["family"].iloc[0], "label": d["label"].iloc[0], "cases": len(d),
               "scored": len(scored), "skipped": int((d["status"] == "skipped").sum()), "failures": failures,
               "composite": _f(scoring.leaderboard_composite(mean_c, rob, weights)) if len(comp) else None,
               "case_composite": _f(mean_c), "robustness": _f(rob)}
        for k in scoring.COMPONENTS:
            row[k] = _f(scored[k].astype(float).mean()) if k in scored and scored[k].notna().any() else None
        if "depth_error_m" in scored and scored["depth_error_m"].notna().any():
            e = scored["depth_error_m"].astype(float)
            row["depth_mae_m"] = _f(e.abs().mean())
            row["depth_bias_m"] = _f(e.mean())
            row["depth_coverage"] = _f(scored["depth_covered"].dropna().astype(float).mean())
        row["runtime_s_mean"] = _f(d["runtime_s"].astype(float).mean())
        row["runtime_s_median"] = _f(d["runtime_s"].astype(float).median())
        out.append(row)
    return sorted(out, key=lambda r: -(r["composite"] if r["composite"] is not None else -1))


def build_leaderboard(df: pd.DataFrame, weights: ScoringWeights) -> dict:
    lb: dict = {"overall": leaderboard(df, weights)}
    for col, key in GROUPS.items():
        lb[key] = {str(v): leaderboard(d, weights) for v, d in df.groupby(col)} if col in df else {}
    return lb


def heldout_gap(df: pd.DataFrame, season: str, weights: ScoringWeights) -> dict[str, dict]:
    """Anti-memorisation hook: per agent, the composite on the cases of every other season ("train") and on the
    named season ("heldout"), and the gap (train - heldout). A large positive gap is the signature of an agent
    that fits the seasons it was tuned on."""
    if season not in set(df["season"]):
        raise ValueError(f"no scored case of season {season}")
    train, held = leaderboard(df[df["season"] != season], weights), leaderboard(df[df["season"] == season], weights)
    h = {r["agent_id"]: r for r in held}
    out = {}
    for r in train:
        hr = h.get(r["agent_id"])
        tc, hc = r["composite"], hr["composite"] if hr else None
        out[r["agent_id"]] = {"label": r["label"], "train_composite": tc, "heldout_composite": hc,
                              "gap": _f(tc - hc) if tc is not None and hc is not None else None,
                              "train_cases": r["scored"], "heldout_cases": hr["scored"] if hr else 0}
    return out


# --------------------------------------------------------------------------------------------- the run


@dataclass
class CompetitionResult:
    run_id: str
    run_dir: Path
    scores: pd.DataFrame
    leaderboard: dict
    manifest: RunManifest | None
    heldout_gap: dict | None = None
    resumed_cases: int = 0
    warnings: list[str] = field(default_factory=list)


def select_cases(paths: LabPaths, case_set: str = "all", splits: Iterable[str] | None = None,
                 sites: Iterable[str] | None = None, case_types: Iterable[str] | None = None,
                 forecast_sources: Iterable[str] | None = None, case_ids: Iterable[str] | None = None,
                 limit: int | None = None, weather_sources: Iterable[str] | None = None
                 ) -> list[tuple[Path, CaseManifest]]:
    """Scorable cases of a case set (sealed-test and unscored splits are never selected), sorted by case id.
    ``weather_sources``: station, mixed, era5_only (ADR-076; a case built before it has none and is not selected)."""
    out = []
    want_ids = set(case_ids) if case_ids else None
    for d in case_dirs(paths, case_set):
        m = read_manifest(d)
        if not scorable(m):
            continue
        if splits and m.split.value not in set(splits):
            continue
        if sites and str(m.site_code) not in {s.upper() for s in sites}:
            continue
        if case_types and m.case_type.value not in set(case_types):
            continue
        if forecast_sources and (m.forecast_source.value if m.forecast_source else None) not in set(forecast_sources):
            continue
        if weather_sources and (m.weather_source.value if m.weather_source else None) not in set(weather_sources):
            continue
        if want_ids is not None and m.case_id not in want_ids:
            continue
        out.append((d, m))
    out.sort(key=lambda x: x[1].case_id)
    return out[:limit] if limit else out


def case_set_hash(cases: list[tuple[Path, CaseManifest]]) -> str:
    h = hashlib.sha256()
    for d, m in cases:
        h.update(f"{m.case_id}\0{sha256_file(d / 'manifest.json')}\n".encode())
    return h.hexdigest()


def _pool_map(fn: Callable, items: list, workers: int, progress: Callable[[int, int], None] | None):
    done = 0
    if workers <= 1:
        for it in items:
            yield fn(it)
            done += 1
            if progress:
                progress(done, len(items))
        return
    with ProcessPoolExecutor(max_workers=workers) as ex:
        futs = [ex.submit(fn, it) for it in items]
        for f in as_completed(futs):
            yield f.result()
            done += 1
            if progress:
                progress(done, len(items))


def _library(paths: LabPaths, case_set: str, run_dir: Path, workers: int) -> list[SeasonEntry]:
    f = run_dir / "library.json"
    if f.is_file():
        return [SeasonEntry.model_validate(e) for e in json.loads(f.read_text())]
    dirs = case_dirs(paths, case_set)
    entries = [e for e in _pool_map(library_entry, dirs, workers, None) if e is not None]
    entries.sort(key=lambda e: (e.season, e.entry.digest.site_code, e.entry.digest.hs_now_m or 0))
    f.write_text(json.dumps([e.model_dump(mode="json") for e in entries]))
    return entries


def run_competition(paths: LabPaths, cfg, genomes: list[AgentGenome], *, case_set: str = "all",
                    splits: Iterable[str] | None = None, sites: Iterable[str] | None = None,
                    case_types: Iterable[str] | None = None, forecast_sources: Iterable[str] | None = None,
                    case_ids: Iterable[str] | None = None, limit: int | None = None, workers: int = 1,
                    run_id: str | None = None, seed: int = 0, engine: EngineSpec | None = None,
                    heldout_season: str | None = None,
                    progress: Callable[[int, int], None] | None = None,
                    weather_sources: Iterable[str] | None = None) -> CompetitionResult:
    t0 = time.time()
    created = datetime.now(UTC)
    engine = engine or EngineSpec()
    ids = [g.agent_id for g in genomes]
    if len(set(ids)) != len(ids):
        raise ValueError("two genomes are identical (same agent id)")
    cases = select_cases(paths, case_set, splits, sites, case_types, forecast_sources, case_ids, limit,
                         weather_sources=weather_sources)
    if not cases:
        raise ValueError(f"no scorable case in case set {case_set!r} with these filters")
    modes = {(m.split_mode.value if m.split_mode else "all") for _, m in cases}
    if len(modes) > 1:
        raise ValueError(f"cases of several split modes {sorted(modes)}: run one case set at a time")
    weights = cfg.scoring_weights
    plan = {"runner_version": RUNNER_VERSION, "scoring_version": scoring.SCORING_VERSION, "case_set": case_set,
            "split_mode": modes.pop(), "case_ids": [m.case_id for _, m in cases], "case_set_hash": case_set_hash(cases),
            "genome_hashes": {g.agent_id: g.genome_hash for g in genomes}, "seed": seed,
            "scoring_weights": weights.model_dump(), "config_hash": cfg.config_hash(), "engine": engine.plan()}
    plan_hash = hashlib.sha256(json.dumps(plan, sort_keys=True).encode()).hexdigest()
    run_id = run_id or new_run_id("competition", salt=plan_hash)
    run_dir = paths.outputs / "competitions" / run_id
    resumed = 0
    if (run_dir / "run.json").is_file():
        old = json.loads((run_dir / "run.json").read_text())
        if old.get("plan_hash") != plan_hash:
            raise ValueError(f"run {run_id} exists with another plan (cases, genomes, seed, weights, engine or "
                             "config differ); start a new run")
        created = datetime.fromisoformat(old["created_at"])
    (run_dir / "cases").mkdir(parents=True, exist_ok=True)
    (run_dir / "genomes").mkdir(exist_ok=True)
    if not (run_dir / "run.json").is_file():
        (run_dir / "run.json").write_text(json.dumps({"run_id": run_id, "plan_hash": plan_hash,
                                                      "created_at": created.isoformat(), **plan}, indent=1))
    for g in genomes:
        (run_dir / "genomes" / f"{g.agent_id}.json").write_text(g.model_dump_json(indent=1))
    lib = _library(paths, case_set, run_dir, workers) if any(g.family == AgentFamily.analogue for g in genomes) \
        else []
    todo = []
    for d, m in cases:
        if (run_dir / "cases" / f"{m.case_id}.json").is_file():
            resumed += 1
            continue
        todo.append({"case_dir": str(d), "run_dir": str(run_dir), "seed": seed, "weights": weights.model_dump(),
                     "genomes": [g.model_dump(mode="json") for g in genomes], "engine": engine.__dict__,
                     "library": [e.model_dump(mode="json") for e in lib if e.season != m.season] if lib else None})
    for _ in _pool_map(run_case, todo, workers, progress):
        pass
    rows, versions, profile_ids, engine_prov = [], set(), set(), []
    for _, m in cases:
        rec = json.loads((run_dir / "cases" / f"{m.case_id}.json").read_text())
        rows += rec["rows"]
        profile_ids.update(rec["visible_profile_ids"])
        if rec.get("target_profile_id"):
            profile_ids.add(rec["target_profile_id"])
        engine_prov.append(rec["engine"])
        versions.update(r["snowpack_version"] for r in rec["rows"] if r.get("snowpack_version"))
    df = pd.DataFrame(rows)
    df.to_parquet(run_dir / "scores.parquet", index=False)
    lb = build_leaderboard(df, weights)
    gap = heldout_gap(df, heldout_season, weights) if heldout_season else None
    reuse = sum(p.get("source") == "site_run_reuse" for p in engine_prov)
    reasons: dict[str, int] = {}
    for p in engine_prov:
        for r in (p.get("site_run") or {}).get("reasons", []):
            key = r.split(";")[0].split("(")[0].strip()
            reasons[key] = reasons.get(key, 0) + 1
    summary = {"run_id": run_id, "label": "decision support / research only, not an avalanche forecast",
               "cases": len(cases), "agents": ids, "resumed_cases": resumed, "engine": engine.plan() | {
                   "site_run_reused": reuse, "site_run_refusals": reasons}, "leaderboard": lb, "heldout_gap": gap}
    (run_dir / "leaderboard.json").write_text(json.dumps(summary, indent=1, default=_json_default))
    errors = int((df["status"] == "error").sum())
    warnings = [f"{errors} agent errors (scored as failures)"] if errors else []
    manifest = RunManifest(
        run_id=run_id, kind=RunKind.competition, status="ok" if not errors else "partial", created_at=created,
        finished_at=datetime.now(UTC), config_hash=cfg.config_hash(), data_hash=plan["case_set_hash"],
        software_version=software_version(), git_commit=git_commit(Path(__file__).parent),
        snowpack_version=sorted(versions)[0] if len(versions) == 1 else ("; ".join(sorted(versions)) or None),
        seed=seed, scoring_weights=weights, splits={plan["split_mode"]: sorted({m.season for _, m in cases})},
        case_ids=plan["case_ids"], agent_ids=ids, genome_hashes=plan["genome_hashes"],
        case_set_hash=plan["case_set_hash"], profile_ids_used=sorted(profile_ids),
        outputs=[str(run_dir / n) for n in ("scores.parquet", "leaderboard.json")],
        counts={"cases": len(cases), "agents": len(ids), "rows": len(df), "resumed_cases": resumed,
                "skipped": int((df["status"] == "skipped").sum()), "errors": errors, "site_run_reused": reuse},
        warnings=warnings, runtime_s=round(time.time() - t0, 1))
    reg = RunRegistry(paths.registry)
    if reg.get(run_id) is None:
        reg.record(manifest)
    paths.manifests.mkdir(parents=True, exist_ok=True)
    (paths.manifests / f"{run_id}.json").write_text(manifest.model_dump_json(indent=1))
    return CompetitionResult(run_id, run_dir, df, lb, manifest, gap, resumed, warnings)


def rescore_competition(paths: LabPaths, cfg, run_id: str, new_run_id: str | None = None) -> CompetitionResult:
    """Re-score a finished competition's stored predictions under the current scoring version (ADR-074), without
    running any agent. The result is a new competition run (default id ``<run_id>-<scoring version>``) with the same
    plan except ``scoring_version``, ``rescored_from`` and ``source_scoring_version``; the source run is not
    changed. Refused when the source run is unfinished or already of this scoring version, when its cases changed
    since (case-set hash), or when the frozen weights differ."""
    t0 = time.time()
    src = paths.outputs / "competitions" / run_id
    if not (src / "leaderboard.json").is_file():
        raise ValueError(f"competition run {run_id} not found or not finished")
    old = json.loads((src / "run.json").read_text())
    if old.get("scoring_version") == scoring.SCORING_VERSION:
        raise ValueError(f"run {run_id} is already scored with {scoring.SCORING_VERSION}")
    weights = cfg.scoring_weights
    if old.get("scoring_weights") != weights.model_dump():
        raise ValueError(f"run {run_id} was scored with other weights; the frozen weights may not change")
    cases = select_cases(paths, old["case_set"], case_ids=old["case_ids"])
    if [m.case_id for _, m in cases] != old["case_ids"] or case_set_hash(cases) != old["case_set_hash"]:
        raise ValueError(f"the cases of run {run_id} changed since it ran (case-set hash); re-run the competition")
    plan = {k: v for k, v in old.items() if k not in ("run_id", "plan_hash", "created_at")}
    plan |= {"scoring_version": scoring.SCORING_VERSION, "source_scoring_version": old.get("scoring_version"),
             "rescored_from": run_id}
    plan_hash = hashlib.sha256(json.dumps(plan, sort_keys=True).encode()).hexdigest()
    new_run_id = new_run_id or f"{run_id}-{scoring.SCORING_VERSION}"
    dst = paths.outputs / "competitions" / new_run_id
    if (dst / "run.json").is_file() and json.loads((dst / "run.json").read_text()).get("plan_hash") != plan_hash:
        raise ValueError(f"run {new_run_id} exists with another plan; name another --new-run-id")
    created = datetime.now(UTC)
    (dst / "cases").mkdir(parents=True, exist_ok=True)
    (dst / "genomes").mkdir(exist_ok=True)
    (dst / "run.json").write_text(json.dumps({"run_id": new_run_id, "plan_hash": plan_hash,
                                              "created_at": created.isoformat(), **plan}, indent=1))
    for f in (src / "genomes").glob("*.json"):
        (dst / "genomes" / f.name).write_bytes(f.read_bytes())
    if (src / "library.json").is_file():
        (dst / "library.json").write_bytes((src / "library.json").read_bytes())
    rows, profile_ids, versions = [], set(), set()
    for d, m in cases:
        rec = json.loads((src / "cases" / f"{m.case_id}.json").read_text())
        preds = rec["predictions"]
        rec["truth_used"] = score_rows(d, m, [(r, preds.get(r["agent_id"])) for r in rec["rows"]], weights)
        rec["rescored_from"] = run_id
        tmp = dst / "cases" / f".{m.case_id}.tmp"
        tmp.write_text(json.dumps(rec, default=_json_default))
        os.replace(tmp, dst / "cases" / f"{m.case_id}.json")
        rows += rec["rows"]
        profile_ids.update(rec["visible_profile_ids"])
        if rec.get("target_profile_id"):
            profile_ids.add(rec["target_profile_id"])
        versions.update(r["snowpack_version"] for r in rec["rows"] if r.get("snowpack_version"))
    df = pd.DataFrame(rows)
    df.to_parquet(dst / "scores.parquet", index=False)
    lb = build_leaderboard(df, weights)
    src_summary = json.loads((src / "leaderboard.json").read_text())
    summary = {"run_id": new_run_id, "label": "decision support / research only, not an avalanche forecast",
               "cases": len(cases), "agents": list(plan["genome_hashes"]), "resumed_cases": 0,
               "rescored_from": run_id, "scoring_version": scoring.SCORING_VERSION,
               "engine": src_summary.get("engine"), "leaderboard": lb, "heldout_gap": None}
    (dst / "leaderboard.json").write_text(json.dumps(summary, indent=1, default=_json_default))
    errors = int((df["status"] == "error").sum())
    warnings = [f"re-scored from {run_id} ({old.get('scoring_version')} -> {scoring.SCORING_VERSION}); "
                "predictions not re-run"] + ([f"{errors} agent errors (scored as failures)"] if errors else [])
    manifest = RunManifest(
        run_id=new_run_id, kind=RunKind.competition, status="ok" if not errors else "partial", created_at=created,
        finished_at=datetime.now(UTC), config_hash=old["config_hash"], data_hash=old["case_set_hash"],
        software_version=software_version(), git_commit=git_commit(Path(__file__).parent),
        snowpack_version=sorted(versions)[0] if len(versions) == 1 else ("; ".join(sorted(versions)) or None),
        seed=old["seed"], scoring_weights=weights, splits={old["split_mode"]: sorted({m.season for _, m in cases})},
        case_ids=old["case_ids"], agent_ids=list(plan["genome_hashes"]), genome_hashes=plan["genome_hashes"],
        case_set_hash=old["case_set_hash"], profile_ids_used=sorted(profile_ids),
        outputs=[str(dst / n) for n in ("scores.parquet", "leaderboard.json")],
        counts={"cases": len(cases), "agents": len(plan["genome_hashes"]), "rows": len(df), "resumed_cases": 0,
                "skipped": int((df["status"] == "skipped").sum()), "errors": errors,
                "site_run_reused": (src_summary.get("engine") or {}).get("site_run_reused", 0)},
        warnings=warnings, runtime_s=round(time.time() - t0, 1))
    reg = RunRegistry(paths.registry)
    if reg.get(new_run_id) is None:
        reg.record(manifest)
    paths.manifests.mkdir(parents=True, exist_ok=True)
    (paths.manifests / f"{new_run_id}.json").write_text(manifest.model_dump_json(indent=1))
    return CompetitionResult(new_run_id, dst, df, lb, manifest, None, 0, warnings)


def load_run(paths: LabPaths, run_id: str) -> tuple[pd.DataFrame, dict]:
    run_dir = paths.outputs / "competitions" / run_id
    df = pd.read_parquet(run_dir / "scores.parquet")
    if "weather_source" not in df:  # runs scored before ADR-076
        df["weather_source"] = None
    return df, json.loads((run_dir / "leaderboard.json").read_text())


def list_runs(paths: LabPaths) -> list[str]:
    root = paths.outputs / "competitions"
    return sorted((d.name for d in root.iterdir() if (d / "leaderboard.json").is_file()), reverse=True) \
        if root.is_dir() else []
