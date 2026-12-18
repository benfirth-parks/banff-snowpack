"""ADR-239: a switch, off by default, that hands Parker Ridge runs which start from a pit to a SNOWPACK model.

Owner (2026-12-17, picked on a card): at Parker Ridge, when the run starts from a pit, use the best standard
SNOWPACK (``snowpack-era5-fix``) or the SNOWPACK-tuned agent Adriana Kensington instead of the main model. The idea
comes from the held-out (locked) Parker winters, where both beat the main model with pits (published measure 58.7 and
59.0 against 51.7, mostly six March-April 2024 pits). Because the idea came from the locked look, those winters cannot
judge it, and the 14 Dec blend study found every always-SNOWPACK rule loses on the open winters. So it is judged once,
on the 2026-27 Parker spring pits, check only: nothing is trained, tuned or picked on them.

``config/parker_snowpack_switch.json`` holds the switch (``enabled``, which model it uses), both alternatives with
their genome fingerprints pinned on 17 Dec, and the check's rule, fixed before any 2026-27 Parker pit exists.

The switch decides per run from two things known before the run: the plot and whether the run starts from a pit (a
case with visible pits, with pits not hidden). So the lab scores it by running the main model and the alternatives on
the same cases and taking the alternative's forecast where the switch applies: no new agent family, no change to the
genome contract. The site's main-model step does not read the switch yet (it runs the lab's column model only);
wiring SNOWPACK into it is follow-up work if the check passes.
"""

from __future__ import annotations

import json
import math
from datetime import UTC, datetime
from pathlib import Path
from typing import Literal

from pydantic import BaseModel, ConfigDict, Field, model_validator

CONFIG = Path("config/parker_snowpack_switch.json")
ARCHIVE = Path("archive/parker_switch")
LABEL = ("Parker Ridge SNOWPACK switch check (ADR-239): research and decision support only, not an avalanche "
         "forecast. Check only: nothing was trained, tuned or picked on these pits.")


class Alternative(BaseModel):
    """A SNOWPACK model the switch can use: a standard one by name, or a genome, with its fingerprint pinned."""

    model_config = ConfigDict(extra="forbid")

    name: str
    named: str | None = None  # lab.genome.NAMED_MODELS
    genome: dict | None = None
    genome_hash: str = Field(min_length=64, max_length=64)

    @model_validator(mode="after")
    def _one(self) -> Alternative:
        if (self.named is None) == (self.genome is None):
            raise ValueError(f"{self.name}: give exactly one of named or genome")
        return self

    def checked_genome(self, spec=None):  # noqa: ANN001, ANN201 - a GenomeSpec, an AgentGenome
        """The alternative's genome; ValueError when it is not SNOWPACK or not the pinned one."""
        from snowagent.lab.genome import named_genome
        from snowagent.lab.schemas.genome import AgentGenome

        g = (named_genome(self.named, spec) if self.named
             else AgentGenome.model_validate(self.genome, context={"spec": spec} if spec else None))
        if g.family.value != "snowpack":
            raise ValueError(f"{self.name}: family {g.family.value}, the switch only hands runs to SNOWPACK")
        if g.genome_hash != self.genome_hash:
            raise ValueError(f"{self.name}: genome {g.genome_hash[:10]} is not the pinned {self.genome_hash[:10]}; "
                             "the check judges the model fixed on 2026-12-17, not a changed one")
        return g


class CheckRule(BaseModel):
    """The one check, fixed before its pits exist (ADR-239)."""

    model_config = ConfigDict(extra="forbid")

    season: str = "2026-2027"
    spring_from: str = "03-01"  # MM-DD, pit dates in the window count (inclusive)
    spring_to: str = "06-30"
    min_pits: int = Field(default=5, ge=1)
    min_win_share: float = Field(default=0.5, ge=0.0, le=1.0)
    primary: str = "best_snowpack"  # which alternative the switch takes if both pass (the simpler one)
    seed: int = 2027  # resampling for the 95% ranges only
    locked_seasons: list[str] = Field(default_factory=lambda: ["2023-2024", "2024-2025", "2025-2026"])


class SwitchConfig(BaseModel):
    model_config = ConfigDict(extra="forbid")

    enabled: bool = False
    site_codes: list[str] = Field(default_factory=lambda: ["PARK"])
    when: Literal["pit"] = "pit"
    spring_only: bool = True  # hand over only runs whose forecast falls in the check's spring window (what is tested)
    use: str = "best_snowpack"
    alternatives: dict[str, Alternative]
    check: CheckRule = Field(default_factory=CheckRule)
    decision: str = "ADR-239"
    chosen_utc: str

    @model_validator(mode="after")
    def _keys(self) -> SwitchConfig:
        for k in (self.use, self.check.primary):
            if k not in self.alternatives:
                raise ValueError(f"{k!r} is not one of the alternatives ({', '.join(self.alternatives)})")
        return self


def load_switch(path: Path = CONFIG) -> SwitchConfig:
    return SwitchConfig.model_validate(json.loads(Path(path).read_text()))


def model_for(cfg: SwitchConfig, site_code: str, visible_pits: int, valid: datetime, hide_pits: bool = False) -> str:
    """``"main"`` or the alternative's key for one run valid at ``valid`` (UTC). Only an enabled switch, at a switch
    plot, on a run that starts from a pit (visible pits, pits not hidden), in the spring window when ``spring_only``
    (any winter: the window's months and days), hands the run over."""
    if not (cfg.enabled and site_code in cfg.site_codes and cfg.when == "pit" and visible_pits > 0 and not hide_pits):
        return "main"
    if cfg.spring_only and not cfg.check.spring_from <= valid.strftime("%m-%d") <= cfg.check.spring_to:
        return "main"
    return cfg.use


def in_spring(t: datetime, rule: CheckRule) -> bool:
    """A pit time (UTC) inside the rule's spring window of the rule's season."""
    from snowagent.lab.settings import season_key

    if season_key(t, "09-15") != rule.season:
        return False
    md = t.strftime("%m-%d")
    return rule.spring_from <= md <= rule.spring_to


def spring_pit_ids(observed: Path, cfg: SwitchConfig, plot_ids: set[str], season: str | None = None) -> list[str]:
    """Profile ids of the observed set's pits at the switch plots in the check's spring window (``season`` overrides
    the rule's season for a rehearsal on an open winter)."""
    rule = cfg.check if season is None else cfg.check.model_copy(update={"season": season})
    out = []
    for line in Path(observed).read_text().splitlines():
        try:
            r = json.loads(line)
            t = datetime.fromisoformat(str(r["obs_time_utc"]).replace("Z", "+00:00"))
        except (ValueError, KeyError, TypeError):
            continue
        t = t.replace(tzinfo=UTC) if t.tzinfo is None else t.astimezone(UTC)
        if r.get("site_key") in plot_ids and in_spring(t, rule) and r.get("profile_id"):
            out.append(r["profile_id"])
    return sorted(set(out))


def summarise(rows, cfg: SwitchConfig, published_reason: str | None = None) -> dict:  # noqa: ANN001 - pandas
    """The check's verdict from per-case rows (columns ``case_id``, ``pit_id``, ``model`` (``main`` or an
    alternative key), ``composite`` (0-1), ``published`` (0-1 or NaN)). For each alternative: means, the mean
    difference from the main model over the cases both have (x100) with a 95% resampling range (resampled by pit, so
    a pit's two cases move together), cases won, and pass/fail under the rule fixed in the config."""
    import numpy as np

    rule = cfg.check
    out: dict = {"label": LABEL, "season": rule.season, "window": f"{rule.spring_from}..{rule.spring_to}",
                 "rule": rule.model_dump(), "published_unavailable": published_reason, "alternatives": {}}
    if rows is None or len(rows) == 0:
        out |= {"pits": 0, "cases": 0, "verdict": "no cases", "switch_takes": None}
        return out
    out["pits"] = int(rows["pit_id"].nunique())
    out["cases"] = int(rows["case_id"].nunique())
    rng = np.random.default_rng(rule.seed)
    passed = []
    for key, alt in cfg.alternatives.items():
        res: dict = {"name": alt.name}
        for measure in ("composite", "published"):
            p = rows.pivot_table(index=["pit_id", "case_id"], columns="model", values=measure, aggfunc="mean")
            if "main" not in p or key not in p:
                res[measure] = None
                continue
            d = (p[key] - p["main"]).dropna() * 100
            if d.empty:
                res[measure] = None
                continue
            pits = d.index.get_level_values(0)
            groups = [d[pits == q].to_numpy() for q in sorted(set(pits))]
            boot = []
            for _ in range(2000):
                pick = rng.integers(0, len(groups), len(groups))
                vals = np.concatenate([groups[i] for i in pick])
                boot.append(vals.mean())
            res[measure] = {"main": round(float(p.loc[d.index, "main"].mean() * 100), 2),
                            "alternative": round(float(p.loc[d.index, key].mean() * 100), 2),
                            "difference": round(float(d.mean()), 2),
                            "range95": [round(float(np.percentile(boot, 2.5)), 2),
                                        round(float(np.percentile(boot, 97.5)), 2)],
                            "cases": int(len(d)), "pits": int(len(groups)), "wins": int((d > 0).sum())}
        c, pub = res.get("composite"), res.get("published")
        reasons = []
        if out["pits"] < rule.min_pits:
            reasons.append(f"only {out['pits']} spring pits (the rule needs {rule.min_pits})")
        if c is None or c["difference"] <= 0:
            reasons.append("not ahead of the main model on our score")
        elif c["wins"] < math.ceil(rule.min_win_share * c["cases"]):
            reasons.append(f"wins {c['wins']} of {c['cases']} cases on our score (needs half)")
        if pub is None:
            reasons.append("published measure missing" + (f" ({published_reason})" if published_reason else ""))
        elif pub["difference"] <= 0:
            reasons.append("not ahead of the main model on the published measure")
        res["passes"] = not reasons
        res["why_not"] = reasons
        out["alternatives"][key] = res
        if not reasons:
            passed.append(key)
    takes = rule.primary if rule.primary in passed else (passed[0] if passed else None)
    out["switch_takes"] = takes
    out["verdict"] = (f"pass: switch to {cfg.alternatives[takes].name} at Parker runs that start from a pit"
                      if takes else "fail: the main model stays at Parker")
    return out


def report_lines(s: dict) -> list[str]:
    """Plain-words lines of a summary."""
    lines = [f"Parker Ridge spring {s['season']} ({s['window']}): {s.get('pits', 0)} pits, {s.get('cases', 0)} cases. "
             f"Verdict: {s['verdict']}."]
    for res in s.get("alternatives", {}).values():
        for m, words in (("composite", "our score"), ("published", "published measure")):
            v = res.get(m)
            if v:
                lines.append(f"  {res['name']} vs main model, {words}: {v['alternative']:.1f} vs {v['main']:.1f} "
                             f"({v['difference']:+.1f}, 95% range {v['range95'][0]:+.1f} to {v['range95'][1]:+.1f}; "
                             f"wins {v['wins']} of {v['cases']})")
        if res.get("why_not"):
            lines.append(f"  {res['name']}: does not pass: {'; '.join(res['why_not'])}")
    return lines


def live_lab_config(lab_config: Path, season: str):  # noqa: ANN201 - a LabConfig
    """The area lab's config with ``season`` added to its seasons, so its pits become scorable cases."""
    from snowagent.lab.settings import load_lab_config

    cfg = load_lab_config(lab_config)
    seasons = sorted(set(cfg.splits.all_seasons) | {season})
    return cfg.model_copy(update={"splits": cfg.splits.model_copy(update={"all_seasons": seasons})})


def run_check(data_root: Path = Path("data/lab_jasper"), lab_config: Path = Path("config/lab_jasper.yaml"),
              switch: Path = CONFIG, main: Path = Path("config/site_main_model.json"),
              observed: Path | None = None, workers: int = 4, rehearsal: str | None = None,
              out_dir: Path | None = None, now: datetime | None = None, engine=None,  # noqa: ANN001
              build: bool = True) -> dict:
    """The check, end to end: build the area lab's cases for the spring pits at the switch plots, run the main model
    and every alternative on them with pits visible, score them (our score and the published measure) and write
    ``<out>/result.json`` and ``report.md``.

    The real check (no ``rehearsal``) runs once, after the spring window has closed, on the rule's season; it refuses
    to run again over a written result (``archive/parker_switch/<season>/``). ``rehearsal`` names an open past winter
    to try the plumbing on (never a locked winter or the check's own season); its output goes to ``out_dir`` and
    decides nothing."""
    import pandas as pd

    from snowagent.lab.competition.runner import EngineSpec, select_cases
    from snowagent.lab.storage.paths import LabPaths
    from snowagent.lab.training import published
    from snowagent.lab.training.evaluate import EvalContext, case_refs, evaluate_population
    from snowagent.ops.main_model import load_main

    sw = load_switch(switch)
    rule = sw.check
    now = now or datetime.now(UTC)
    if rehearsal:
        if rehearsal == rule.season or rehearsal in rule.locked_seasons:
            raise ValueError(f"{rehearsal} cannot be a rehearsal: it is the check's season or a locked winter")
        season = rehearsal
        out = Path(out_dir or f"data/lab_rehearsal/parker_switch/{season}")
    else:
        season = rule.season
        end_year = int(season[5:])
        if now.strftime("%Y-%m-%d") <= f"{end_year}-{rule.spring_to}":
            raise ValueError(f"the check runs once, after {end_year}-{rule.spring_to} (spring window closed); "
                             "use --rehearsal <open winter> to try it before then")
        out = Path(out_dir or ARCHIVE / season)
        if (out / "result.json").exists():
            raise FileExistsError(f"{out / 'result.json'} exists: the check runs once (ADR-239)")
    lab = live_lab_config(lab_config, season)
    paths = LabPaths(data_root)
    plots = {s.plot_id for code, s in lab.sites.items() if code in sw.site_codes}
    observed = Path(observed or Path(data_root) / "observed_profiles.jsonl")
    pit_ids = spring_pit_ids(observed, sw, plots, season)
    t0 = datetime.now(UTC)
    if build and pit_ids:
        from snowagent.lab.benchmark.builder import build_cases
        from snowagent.lab.services.data import import_data

        import_data(Path("."), paths, lab, profiles_file=observed)  # the season's pits and weather, live config
        build_cases(paths, lab, Path("."), sites=sw.site_codes, profile_ids=pit_ids, prune=False)
    refs = [r for r in case_refs(select_cases(paths, lab.splits.case_set(), sites=sw.site_codes))
            if r.manifest.target_profile_id in set(pit_ids) and r.manifest.season == season
            and r.manifest.visible_counts.get("permitted_pits", 0) > 0]
    main_model = load_main(main)
    if main_model is None:
        raise FileNotFoundError(f"{main}: no main model to compare with")
    genomes = {"main": main_model.checked_genome(lab.genome)}
    genomes |= {k: a.checked_genome(lab.genome) for k, a in sw.alternatives.items()}
    by_hash = {g.genome_hash: k for k, g in genomes.items()}
    rows: list[dict] = []
    reason = None
    if refs:
        ctx = EvalContext(paths=paths, case_set=lab.splits.case_set(), seed=0, weights=lab.scoring_weights,
                          config_hash=lab.config_hash(), engine=engine or EngineSpec(kind="auto", source_root="."))
        res = evaluate_population(refs, list(genomes.values()), ctx, workers)
        sims, reason = published.score_pairs(refs, list(genomes.values()), ctx)
        pit_of = {r.case_id: r.manifest.target_profile_id for r in refs}
        for x in res.scores.to_dict("records"):
            if x.get("status") != "ok":
                continue
            rows.append({"case_id": x["case_id"], "pit_id": pit_of[x["case_id"]], "model": by_hash[x["genome_hash"]],
                         "composite": x.get("composite"), "published": sims.get((x["case_id"], x["genome_hash"]))})
    df = pd.DataFrame(rows, columns=["case_id", "pit_id", "model", "composite", "published"])
    summary = summarise(df, sw.model_copy(update={"check": rule.model_copy(update={"season": season})}), reason)
    summary |= {"rehearsal": bool(rehearsal), "run_utc": now.isoformat(timespec="seconds"),
                "minutes": round((datetime.now(UTC) - t0).total_seconds() / 60, 1),
                "models": {k: {"genome_hash": g.genome_hash, "label": g.display_name} for k, g in genomes.items()},
                "pit_ids": pit_ids}
    out.mkdir(parents=True, exist_ok=True)
    df.to_csv(out / "cases.csv", index=False)
    (out / "result.json").write_text(json.dumps(summary, indent=1, default=str) + "\n")
    (out / "report.md").write_text("\n".join([f"# {LABEL}", "", *report_lines(summary), ""]))
    return summary
