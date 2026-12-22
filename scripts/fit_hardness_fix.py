"""Fit the learned hardness fix (ADR-177) and write config/hardness_fix.json.

  python scripts/fit_hardness_fix.py table OUT.parquet [--workers 4]
      runs the main model (config/site_main_model.json, fix off) on every Banff and Parker Ridge case, with pits and
      with pits hidden (ADR-173), and writes one row per forecast layer: its features (hardness_fix.layer_rows) and
      what the pit later showed at that depth (mean hand hardness over the layer). The locked test winters and the
      blind winter and later are left out here already: their pits are never read (ADR-291: both are read from the
      training loop's named settings, not fixed dates, so the spring retrain moves them in one place). The
      environment variable SNOWAGENT_HARDFIT_GENOME names another genome file (``{"genome": ...}`` or a bare genome)
      to run instead of the main model, e.g. a retrain winner.
  python scripts/fit_hardness_fix.py fit TABLE.parquet [--out config/hardness_fix.json] [--exclude-season S ...]
      fits the two models (pits: columns started from a pit; hidden: no pit) and stores their trees as numbers.

Research and decision support only, not an avalanche forecast."""

from __future__ import annotations

import argparse
import json
import math
import os
import sys
import time
from multiprocessing import Pool
from pathlib import Path

import numpy as np
import pandas as pd

ROOT = Path(__file__).resolve().parents[1]
AREAS = (("banff", ROOT / "data/lab"), ("parker", ROOT / "data/lab_jasper"))


def skipped(season: str) -> bool:
    """ADR-291: never read a locked test winter's or the blind winter's (and later) pits."""
    from snowagent.lab.training.loop import LOCKED_TEST_WINTERS, blind_from

    return season in LOCKED_TEST_WINTERS or season >= blind_from()

FIT = dict(max_depth=3, learning_rate=0.05, max_iter=200, l2_regularization=1.0, min_samples_leaf=40)


def _genome():
    from snowagent.lab.schemas.genome import AgentGenome

    f = os.environ.get("SNOWAGENT_HARDFIT_GENOME") or ROOT / "config/site_main_model.json"
    d = json.loads(Path(f).read_text())
    d = d.get("genome", d)
    d = d | {"genes": {k: v for k, v in d["genes"].items() if k != "proc_sw_hardfix"}}
    return AgentGenome.model_validate(d)


def case_rows(args):
    area, case_dir = args
    from snowagent.lab.agents import column as cm
    from snowagent.lab.agents import hardness_fix as hf
    from snowagent.lab.agents.common import latest_season_pit
    from snowagent.lab.agents.process import ProcessExt, genes_of
    from snowagent.lab.benchmark.loader import load_hidden_truth, load_visible_case, read_manifest
    from snowagent.lab.competition import scoring as S
    from snowagent.lab.competition.runner import without_pits

    man = read_manifest(case_dir)
    if skipped(man.season) or man.split.value == "sealed_test" or man.target_scope.value != "full_profile":
        return []
    truth = load_hidden_truth(case_dir).truth_profile
    oc = S.truth_columns(truth)
    if not oc:
        return []
    g = genes_of(_genome())
    out = []
    for mode in ("pits", "hidden"):
        case = load_visible_case(case_dir)
        if case.site is None or not case.weather_observed:
            return []
        if mode == "hidden":
            case = without_pits(case)
        pit = latest_season_pit(case)
        if mode == "pits" and pit is None:
            continue  # the same run as the hidden one: counted there
        try:
            col, _ = cm.simulate(case, g, ProcessExt(g))
        except ValueError:
            continue
        if col.hs <= 0:
            continue
        layers = cm.column_layers(col, g, case)
        wx = cm.column_forcing(case, pit.t_rel_h if pit is not None else -math.inf)
        tv = float(case.horizon_hours)
        age, pit_hs = hf.pit_terms(pit, tv)
        plot = str(getattr(case.site_code, "value", case.site_code))
        rows = hf.layer_rows(layers, col.hs, hf.Windows(wx).at(tv), age, pit_hs, plot,
                             float(case.as_of_day_of_year) + tv / 24.0, hf.layer_history(col, layers))
        for r in rows:
            hard = [c.hardness for c in (S._at(oc, z) for z in np.linspace(r["top"], min(r["bot"], 0.999), 7))
                    if c is not None and c.hardness is not None]
            out.append(r | {"model": mode, "case_id": man.case_id, "season": man.season, "area": area,
                            "y_hard": float(np.mean(hard)) if hard else math.nan})
    return out


def table(out: Path, workers: int) -> None:
    jobs = [(area, d) for area, root in AREAS for d in sorted((root / "benchmark" / "all").glob("*/*"))
            if (d / "manifest.json").is_file()]
    t0 = time.time()
    with Pool(workers) as pool:
        rows = [r for rs in pool.imap_unordered(case_rows, jobs, chunksize=4) for r in rs]
    df = pd.DataFrame(rows)
    df.to_parquet(out)
    print(f"{len(df)} layers from {df.case_id.nunique()} cases ({len(jobs)} case folders) in {time.time() - t0:.0f} s")


def export(m) -> dict:
    trees = []
    for (pred,) in m._predictors:
        n = pred.nodes
        if n["is_categorical"].any():
            raise ValueError("categorical splits are not supported")
        trees.append({"feature": n["feature_idx"].astype(int).tolist(), "threshold": n["num_threshold"].tolist(),
                      "missing_left": n["missing_go_to_left"].astype(int).tolist(),
                      "left": n["left"].astype(int).tolist(), "right": n["right"].astype(int).tolist(),
                      "leaf": n["is_leaf"].astype(int).tolist(), "value": n["value"].tolist()})
    return {"baseline": float(np.ravel(m._baseline_prediction)[0]), "trees": trees}


def fit(tab: Path, out: Path, exclude: list[str], features: str = "base") -> None:
    import sklearn
    from sklearn.ensemble import HistGradientBoostingRegressor

    from snowagent.lab.agents import hardness_fix as hf

    df = pd.read_parquet(tab)
    df = df[~df.season.map(skipped) & ~df.season.isin(exclude) & df.y_hard.notna() & df.hard.notna()]
    feats = hf.FEATURE_SETS[features]  # ADR-385: "base" is the site's fix; the others add layer age and load
    models, meta = {}, {}
    for name in ("pits", "hidden"):
        sub = df[df.model == name]
        X = hf.matrix(sub.to_dict("records"), feats)
        X[:, np.isnan(X).all(axis=0)] = 0.0  # never-seen features (no pit terms without a pit): never split on
        m = HistGradientBoostingRegressor(random_state=0, **FIT).fit(X, sub.y_hard.to_numpy())
        d = export(m) | {"features": feats}
        check = hf.Trees(d).predict(X)
        gap = float(np.max(np.abs(check - m.predict(X))))
        if gap > 1e-6:
            raise SystemExit(f"{name}: stored trees differ from the fit by {gap}")
        models[name] = d
        err0 = float(np.mean(np.abs(sub.hard - sub.y_hard)))
        err1 = float(np.mean(np.abs(np.clip(m.predict(X), 1, 6) - sub.y_hard)))
        meta[name] = {"layers": len(sub), "cases": int(sub.case_id.nunique()),
                      "mean_abs_error_before": round(err0, 3), "mean_abs_error_after_in_sample": round(err1, 3)}
        print(f"{name}: {len(sub)} layers, {sub.case_id.nunique()} cases, hardness error {err0:.3f} -> {err1:.3f} "
              "(in sample)")
    doc = {"what": "learned hardness fix on the column model's layers (ADR-177); research and decision support only",
           "fitted_utc": pd.Timestamp.now(tz="UTC").isoformat(timespec="seconds"),
           "fit": FIT | {"model": "sklearn HistGradientBoostingRegressor", "sklearn": sklearn.__version__},
           "feature_set": features, "genome_hash": _genome().genome_hash,
           "seasons": sorted(df.season.unique()), "excluded": sorted(exclude),
           "never_read": "the locked test winters and the blind winter and later (training.loop)", "meta": meta, "models": models}
    out.write_text(json.dumps(doc, separators=(",", ":")))
    print(f"wrote {out} ({out.stat().st_size // 1024} KB)")


def main(argv: list[str]) -> None:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    sub = ap.add_subparsers(dest="cmd", required=True)
    a = sub.add_parser("table")
    a.add_argument("out", type=Path)
    a.add_argument("--workers", type=int, default=4)
    b = sub.add_parser("fit")
    b.add_argument("table", type=Path)
    b.add_argument("--out", type=Path, default=ROOT / "config/hardness_fix.json")
    b.add_argument("--exclude-season", action="append", default=[])
    b.add_argument("--features", choices=("base", "ageload", "history", "only"), default="base",
                   help="ADR-385: inputs of the fit (base: the site's; the others add layer age and load)")
    ns = ap.parse_args(argv)
    if ns.cmd == "table":
        table(ns.out, ns.workers)
    else:
        fit(ns.table, ns.out, ns.exclude_season, ns.features)


if __name__ == "__main__":
    main(sys.argv[1:])
