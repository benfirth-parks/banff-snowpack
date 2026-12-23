"""ADR-456: two tougher bars beside every score: the usual pit and an earlier real pit (reporting only).

Standard SNOWPACK is an easy bar. Two others need no model at all and are shown beside it wherever the lab prints a
score; nothing here feeds a pass/fail rule, a pick or a training round.

- **The usual pit** (``usual``): for each tenth of the pack's height and each month, the grain type and median hardness
  that pits of *other* winters most often showed (same lab area). Neighbouring tenths with one grain are one layer.
  Depth is the plot sensor's at as-of, else the median pit depth of that plot and month in other winters. It is the
  best of the three guesses of the 22 Dec 2026 study (lab/analysis/simple-guess-plots-2026-12-22) and keeps its
  settings. It never reads a pit of the scored winter, of a locked test winter or of the blind winter.
- **An earlier real pit** (``earlier``): the newest pit dug at the same plot 1 to 14 days before the scored pit, scored
  as if it were the forecast (every layer certain, depth within 10 cm), as in the pit-disagreement study of the same
  day. It may be newer than the forecast's as-of time: it says how closely two observers agree, it is not a forecast.
  Cases without such a pit have no value, so a model is always compared on the cases that have one.

Cases of the blind winter get no bars: its pits stay unread until its season is closed. Differences are paired, case
by case, on our score (the mean of the case composites, 0-100, without the leaderboard's robustness part) and on the
published measure (ADR-237) where it ran; 90% ranges come from resampling whole winters (cases below four winters).
"""

from __future__ import annotations

import json
import subprocess
from collections import defaultdict
from dataclasses import dataclass
from datetime import datetime
from pathlib import Path
from types import SimpleNamespace

import numpy as np
import pandas as pd

from snowagent.lab.agents.common import (
    Lyr,
    build_prediction,
    hardness_code,
    last_value,
    stamp_prediction,
    weather_frame,
)
from snowagent.lab.benchmark.loader import load_visible_case
from snowagent.lab.competition import scoring as S
from snowagent.lab.competition.runner import select_cases
from snowagent.lab.competition.truth import scoring_truth
from snowagent.lab.genome import default_genome
from snowagent.lab.schemas.benchmark import CaseManifest, TargetScope
from snowagent.lab.schemas.genome import AgentFamily, AgentGenome
from snowagent.lab.schemas.profile import SnowProfile
from snowagent.lab.schemas.run import ScoringWeights
from snowagent.lab.storage.paths import LabPaths
from snowagent.lab.training import published
from snowagent.lab.training.loop import LOCKED_TEST_WINTERS, blind_from

USUAL, EARLIER = "usual", "earlier"
NAMES = {USUAL: "the usual pit", EARLIER: "a real pit up to two weeks earlier"}
NOTE = (
    "tougher bars than SNOWPACK (ADR-456), shown for comparison, not used for picking: the usual pit = the grain "
    "type and hardness other winters' pits most often showed at each height and month; an earlier pit = a real pit "
    "from the same plot 1 to 14 days before, scored as if it were the forecast"
)
BANDS = 10
MIN_CM = 30.0  # a band and month with fewer centimetres of pit samples uses the all-month table
PROB = 0.7  # presence of a guessed layer (the lab default)
DEPTH_SPREAD = {"depth_spread_frac": 0.12, "depth_spread_floor_m": 0.05, "boundary_spread_m": 0.05}
LAG_DAYS = (1.0, 14.5)
EARLIER_HALF_M = 0.10
COLUMNS = ["case_id", "season", "bar", "composite", *S.COMPONENTS, "published_sim", "pit_age_days"]


@dataclass(frozen=True)
class Pit:
    season: str
    plot: str
    t: datetime
    profile: SnowProfile
    hs: float
    layers: list[
        tuple[float, float, str | None, float | None]
    ]  # relative top and bottom, grain class, hardness


def _month(m: int) -> int:
    """November counts as December and May as April: too few pits of their own."""
    return {9: 12, 10: 12, 11: 12, 5: 4, 6: 4, 7: 4}.get(m, m)


def _hardness(lyr) -> float | None:  # noqa: ANN001 - a profile layer
    return lyr.hardness_index if lyr.hardness_index is not None else S.hardness_index(lyr.hardness)


def pit_pool(cases: list[tuple[Path, CaseManifest]]) -> dict[str, Pit]:
    """The withheld pits of full-profile cases with a depth and layers, by profile id."""
    out: dict[str, Pit] = {}
    for d, m in cases:
        if (
            m.target_profile_id in out
            or m.target_scope != TargetScope.full_profile
            or m.season >= blind_from()
        ):
            continue
        p = scoring_truth(d, m).truth_profile
        hs = S.truth_depth(p)
        if not hs or not p.layers:
            continue
        layers = [
            (
                ly.top_depth_m / hs,
                min(ly.bottom_depth_m / hs, 1.0),
                published.gtype(ly.grain_primary),
                _hardness(ly),
            )
            for ly in sorted(p.layers, key=lambda x: x.top_depth_m)
        ]
        out[m.target_profile_id] = Pit(m.season, str(p.plot_id), m.valid_time, p, hs, layers)
    return out


# --------------------------------------------------------------------------------------------- the usual pit


class UsualPit:
    """The most common grain and median hardness per tenth of the height and month, from the given pits."""

    def __init__(self, pits: list[Pit]) -> None:
        self.cm: dict = defaultdict(lambda: defaultdict(float))
        self.hard: dict = defaultdict(list)
        for p in pits:
            n = max(int(round(p.hs * 100)), 1)
            for i in range(n):
                z = (i + 0.5) / n  # relative depth from the surface
                layer = next((x for x in p.layers if x[0] <= z < x[1]), None)
                if layer is None or layer[2] is None:
                    continue
                band = min(int((1 - z) * BANDS), BANDS - 1)  # band 0 = the ground
                for key in ((band, _month(p.t.month)), (band, 0)):
                    self.cm[key][layer[2]] += 1.0
                    if layer[3] is not None:
                        self.hard[(*key, layer[2])].append(layer[3])

    def layers(self, month: int, hs: float) -> list[Lyr]:
        rows: list[dict] = []
        for band in range(BANDS - 1, -1, -1):  # surface first
            key = (band, _month(month))
            if sum(self.cm.get(key, {}).values()) < MIN_CM:
                key = (band, 0)
            cell = self.cm.get(key)
            if not cell:
                continue
            grain = max(cell, key=cell.get)
            hard = self.hard.get((*key, grain))
            top, bottom = (BANDS - 1 - band) / BANDS * hs, (BANDS - band) / BANDS * hs
            if not rows or rows[-1]["grain"] != grain:
                rows.append({"top": top, "grain": grain, "h": []})
            rows[-1]["bottom"] = bottom
            if hard:
                rows[-1]["h"].append(float(np.median(hard)))
        return [
            Lyr(
                top=r["top"],
                bottom=r["bottom"],
                grain=r["grain"],
                prob=PROB,
                source="usual pit",
                hardness_index=float(np.mean(r["h"])) if r["h"] else None,
            )
            for r in rows
        ]


def _usual_depth(sensor: float | None, plot: str, month: int, others: list[Pit]) -> float | None:
    if sensor is not None and sensor > 0.05:
        return float(sensor)
    in_month = [p for p in others if _month(p.t.month) == _month(month)]
    pits = [p for p in in_month if p.plot == plot] or in_month or others
    return float(np.median([p.hs for p in pits])) if pits else None


def _guess_genome() -> AgentGenome:
    g = default_genome(AgentFamily.persistence)
    return g.model_copy(update={"genes": g.genes | DEPTH_SPREAD, "label": "usual pit"})


# --------------------------------------------------------------------------------------------- an earlier pit


def earlier_pit(target: Pit, pool: dict[str, Pit]) -> tuple[Pit, float] | None:
    """The newest pit of the same plot dug 1 to 14 days before ``target``, and its age in days."""
    best = None
    for p in pool.values():
        lag = (target.t - p.t).total_seconds() / 86400
        if p.plot == target.plot and LAG_DAYS[0] <= lag <= LAG_DAYS[1] and (best is None or lag < best[1]):
            best = (p, lag)
    return best


def _as_forecast(p: Pit) -> SimpleNamespace:
    """A pit in the shape the scorer reads a forecast in: certain layers, depth within ``EARLIER_HALF_M``."""

    def q(x: float, half: float = 0.0) -> SimpleNamespace:
        return SimpleNamespace(p10=max(0.0, x - half), p50=x, p90=x + half)

    layers = [
        SimpleNamespace(
            top_depth_m=q(ly.top_depth_m),
            bottom_depth_m=q(ly.bottom_depth_m),
            grain_form=[ly.grain_primary] if ly.grain_primary else [],
            hardness=hardness_code(_hardness(ly)),
            critical_class=ly.critical_class,
            probability_present=1.0,
        )
        for ly in sorted(p.profile.layers, key=lambda x: x.top_depth_m)
    ]
    return SimpleNamespace(
        status="ok", layers=layers, bulk_state=SimpleNamespace(snow_depth_m=q(p.hs, EARLIER_HALF_M))
    )


# --------------------------------------------------------------------------------------------- scoring the bars


def score_bars(
    cases: list[tuple[Path, CaseManifest]],
    pool_cases: list[tuple[Path, CaseManifest]],
    weights: ScoringWeights,
    with_published: bool = True,
) -> tuple[pd.DataFrame, str | None]:
    """One row per (case, bar) for the full-profile cases outside the blind winter, and why the published measure
    is missing (None when it ran). ``pool_cases``: where the bars' pits come from; pits of a locked winter are read
    only when a case of that winter is scored, and never enter the usual pit."""
    cases = [
        (d, m) for d, m in cases if m.season < blind_from() and m.target_scope == TargetScope.full_profile
    ]
    scored = {m.season for _, m in cases}
    pool = pit_pool(
        [
            *cases,
            *[(d, m) for d, m in pool_cases if m.season in scored or m.season not in LOCKED_TEST_WINTERS],
        ]
    )
    learn = [p for p in pool.values() if p.season not in LOCKED_TEST_WINTERS and any(x[2] for x in p.layers)]
    tables = {s: UsualPit([p for p in learn if p.season != s]) for s in scored}
    genome = _guess_genome()
    rows, payload = [], []

    def add(m: CaseManifest, bar: str, pred, target: Pit, profile: dict | None, age: float | None) -> None:  # noqa: ANN001
        s = S.score_case(pred, target.profile, m.target_scope)
        rows.append(
            {
                "case_id": m.case_id,
                "season": m.season,
                "bar": bar,
                "composite": S.case_composite(s, weights),
                **{c: s.get(c) for c in S.COMPONENTS},
                "published_sim": None,
                "pit_age_days": age,
            }
        )
        ref = published.truth_profile(target.profile)
        if ref and profile:
            payload.append({"id": f"{m.case_id}|{bar}", "ref": ref, "query": profile})

    for d, m in cases:
        target = pool.get(m.target_profile_id)
        if target is None:
            continue
        case = load_visible_case(d, weather_since_h=-24.0)  # only the sensor's last day is read
        wx = weather_frame(case)
        sensor = last_value(wx["hs_m"], 0.0, 24.0) if len(wx) else None
        others = [p for p in learn if p.season != m.season]
        hs = _usual_depth(sensor, target.plot, m.valid_time.month, others)
        if hs:
            layers = tables[m.season].layers(m.valid_time.month, hs)
            pred = stamp_prediction(build_prediction(case, genome, hs, layers, PROB), m)
            add(m, USUAL, pred, target, published.forecast_profile(pred.model_dump(mode="json")), None)
        if found := earlier_pit(target, pool):
            add(
                m,
                EARLIER,
                _as_forecast(found[0]),
                target,
                published.truth_profile(found[0].profile),
                round(found[1], 1),
            )
    df = pd.DataFrame(rows, columns=COLUMNS)
    why = published.unavailable_reason() if with_published else "not asked for"
    if not why and payload:
        try:
            sims = {k: v.get("sim") for k, v in published.align(payload).items()}
            df["published_sim"] = [
                sims.get(f"{c}|{b}") for c, b in zip(df["case_id"], df["bar"], strict=True)
            ]
        except (OSError, subprocess.SubprocessError) as exc:
            why = f"R run failed ({exc.__class__.__name__})"
    df["published_sim"] = df["published_sim"].astype(float)
    return df, why


# --------------------------------------------------------------------------------------------- beside the scores


def _paired(a: pd.Series, b: pd.Series, seasons: pd.Series, seed: int) -> dict | None:
    d = pd.DataFrame({"a": a, "b": b}).astype(float).dropna() * 100
    if d.empty:
        return None
    diff = d["a"] - d["b"]
    out = {
        "cases": int(len(d)),
        "score": round(float(d["a"].mean()), 1),
        "bar": round(float(d["b"].mean()), 1),
        "difference": round(float(diff.mean()), 1),
        "ahead": int((diff > 0).sum()),
    }
    groups = [g.to_numpy() for _, g in diff.groupby(seasons.reindex(diff.index))]
    rng = np.random.default_rng(seed)
    if len(groups) >= 4:  # whole winters: the pits of one winter are not independent
        tot, n = np.array([g.sum() for g in groups]), np.array([len(g) for g in groups])
        pick = rng.integers(0, len(groups), (2000, len(groups)))
        boot = tot[pick].sum(axis=1) / n[pick].sum(axis=1)
    else:
        v = diff.to_numpy()
        boot = v[rng.integers(0, len(v), (2000, len(v)))].mean(axis=1)
    out["range90"] = [round(float(np.percentile(boot, 5)), 1), round(float(np.percentile(boot, 95)), 1)]
    out["resampled"] = "winters" if len(groups) >= 4 else "cases"
    return out


def beside(scores: pd.DataFrame, bars: pd.DataFrame, by: str = "agent_id", seed: int = 0) -> dict:
    """``{agent: {bar: {"ours": {...}, "published": {...}}}}``: each agent's mean and each bar's on the cases both
    have, with the paired difference (agent minus bar). ``by``: the column that names the agents."""
    out: dict = {}
    if scores.empty or bars.empty:
        return out
    season = bars.drop_duplicates("case_id").set_index("case_id")["season"]
    for agent, d in scores.groupby(by, sort=False):
        d = d.groupby("case_id").first()
        for bar, b in bars.groupby("bar", sort=False):
            b = b.set_index("case_id")
            cell = {"ours": _paired(d["composite"], b["composite"], season, seed)}
            if "published_sim" in d:
                cell["published"] = _paired(d["published_sim"], b["published_sim"], season, seed)
            cell = {k: v for k, v in cell.items() if v}
            if cell:
                out.setdefault(str(agent), {})[str(bar)] = cell
    return out


MEASURES = {"ours": "our score", "published": "published measure"}


def table(res: dict, names: dict[str, str] | None = None) -> list[dict]:
    """``beside`` as rows for a screen: one per agent, bar and measure."""
    rows = []
    for agent, bars in res.items():
        for bar, cell in bars.items():
            for measure, v in cell.items():
                lo, hi = v["range90"]
                rows.append(
                    {
                        "agent": (names or {}).get(agent, agent),
                        "bar": NAMES.get(bar, bar),
                        "measure": MEASURES[measure],
                        "agent's score": v["score"],
                        "bar's score": v["bar"],
                        "lead": v["difference"],
                        "90% range": f"{lo:+.1f} to {hi:+.1f}",
                        "verdict": "ahead" if lo > 0 else "behind" if hi < 0 else "could be chance",
                        "cases": v["cases"],
                    }
                )
    return rows


def lines(res: dict | None, names: dict[str, str] | None = None) -> list[str]:
    """``beside`` as plain sentences for a terminal or a page."""
    out = []
    for r in table(res or {}, names):
        mine, bar = r["agent's score"], r["bar's score"]
        out.append(
            f"{r['agent']} against {r['bar']}, {r['measure']}: {mine:.1f} vs {bar:.1f}, {r['lead']:+.1f} "
            f"(90% range {r['90% range']}; {r['verdict']}; {r['cases']} cases)"
        )
    return out


# --------------------------------------------------------------------------------------------- where scores are made


ROLE_NAMES = {"evolved": "evolved", "incumbent": "SNOWPACK", "main": "main model", "start": "untrained"}


def for_holdout(
    paths: LabPaths,
    holdout: pd.DataFrame,
    weights: ScoringWeights,
    out: Path | None = None,
    exclude_seasons: list[str] | tuple = (),
) -> dict:
    """The bars of a check's held-out rows (promotion check, winter test): ``{"note", "roles"}``, or why there are
    none. ``exclude_seasons``: the winters the check keeps out of every part; their pits are not read here either.
    Never raises: a check must not stop or change because of a comparison shown beside it."""
    try:
        every = [(d, m) for d, m in select_cases(paths, "all") if m.season not in set(exclude_seasons)]
        ids = set(holdout["case_id"])
        cases = [(d, m) for d, m in every if m.case_id in ids]
        if not cases:
            return {"note": NOTE, "unavailable": "the held-out cases are not in the case set 'all'"}
        df, why = score_bars(
            cases,
            every,
            weights,
            with_published=bool("published_sim" in holdout and holdout["published_sim"].notna().any()),
        )
        if out is not None:
            df.to_parquet(out, index=False)
        res = {"note": NOTE, "roles": beside(holdout, df, by="role")}
        return res if not why else res | {"published_unavailable": why}
    except Exception as exc:  # noqa: BLE001 - shown beside a check, never part of it
        return {"note": NOTE, "unavailable": f"failed ({exc.__class__.__name__}: {exc})"[:200]}


def run_files(paths: LabPaths, run_id: str) -> tuple[Path, Path]:
    d = paths.outputs / "competitions" / run_id
    return d / "bars.parquet", d / "published.parquet"


def for_competition(
    paths: LabPaths, run_id: str, weights: ScoringWeights, with_published: bool = False
) -> tuple[pd.DataFrame, str | None]:
    """Score the bars on a finished competition's cases and keep them beside its scores (``bars.parquet``); with
    ``with_published`` also the published measure of the bars and of every agent (``published.parquet``; needs R)."""
    run_dir = paths.outputs / "competitions" / run_id
    plan = json.loads((run_dir / "run.json").read_text())
    pool = select_cases(paths, "all")
    df, why = score_bars(
        select_cases(paths, plan["case_set"], case_ids=plan["case_ids"]), pool, weights, with_published
    )
    bars_file, sims_file = run_files(paths, run_id)
    if with_published and not why:
        payload = []
        for d, m in select_cases(paths, plan["case_set"], case_ids=set(df["case_id"])):
            ref = published.truth_profile(scoring_truth(d, m).truth_profile)
            rec = run_dir / "cases" / f"{m.case_id}.json"
            for agent, pred in (
                json.loads(rec.read_text())["predictions"] if ref and rec.is_file() else {}
            ).items():
                if q := published.forecast_profile(pred):
                    payload.append({"id": f"{m.case_id}|{agent}", "ref": ref, "query": q})
        sims = [(*k.rsplit("|", 1), v.get("sim")) for k, v in published.align(payload).items()]
        pd.DataFrame(sims, columns=["case_id", "agent_id", "published_sim"]).to_parquet(
            sims_file, index=False
        )
    df.to_parquet(bars_file, index=False)
    return df, why


def load_competition(paths: LabPaths, run_id: str) -> tuple[pd.DataFrame | None, pd.DataFrame | None]:
    """The stored bars of a competition and its agents' published scores (None: not made yet)."""
    return tuple(pd.read_parquet(f) if f.is_file() else None for f in run_files(paths, run_id))


def beside_competition(scores: pd.DataFrame, bars: pd.DataFrame, sims: pd.DataFrame | None = None) -> dict:
    """``beside`` for (a selection of) a competition's score rows."""
    d = scores[scores["status"] != "skipped"] if "status" in scores else scores
    if sims is not None and len(sims):
        d = d.merge(sims, on=["case_id", "agent_id"], how="left")
    return beside(d, bars)
