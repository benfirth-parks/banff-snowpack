#!/usr/bin/env python
"""Build the data of the blind judging page (web/judge.html, ADR-590).

For past pits of open winters at the three Banff plots, run three predictions of each pit from the pit before it (the
site's main model, the best standard SNOWPACK and the previous pit carried forward) and write the real pit beside them
under opaque option ids. Which id is which goes to ``config/blind_judge_key.json``, never to the site.

Display only: nothing is trained, tuned or scored here. Locked winters and 2026-27 are never read.

    snowagent lab build-cases            # once, see docs/lab/run_locally.md
    python scripts/build_blind_judge.py --workers 4
"""

from __future__ import annotations

import argparse
import hashlib
import json
import tempfile
from concurrent.futures import ProcessPoolExecutor
from pathlib import Path

from snowagent.lab.benchmark.loader import case_dirs, load_hidden_truth, load_visible_case, read_manifest
from snowagent.lab.competition.runner import EngineSpec, run_case
from snowagent.lab.genome import default_genome, load_genome, named_genome
from snowagent.lab.schemas.genome import AgentFamily
from snowagent.lab.settings import load_lab_config
from snowagent.lab.storage.paths import LabPaths
from snowagent.lab.training.loop import LOCKED_TEST_WINTERS

OUT = Path("web/research-data/blind_judge/cases.json")
KEY = Path("config/blind_judge_key.json")
SNOWPACK = "snowpack-era5-fix-dh-base"  # the best standard SNOWPACK (ADR-410)
FIRST_BLIND_SEASON = "2026-2027"
PLOTS = {"BOW": "Bow Summit", "GOAT": "Goat's Eye", "SIMP": "Simpson"}
MIN_GAP_DAYS = 5.0  # a previous pit dug days before is nearly the answer itself


def is_open(season: str) -> bool:
    return season < FIRST_BLIND_SEASON and season not in LOCKED_TEST_WINTERS


def eligible(case_dir: Path) -> bool:
    m = read_manifest(case_dir)
    if m.case_type.value != "next_pit" or not is_open(m.season) or m.target_scope.value != "full_profile":
        return False
    pits = [p for p in load_visible_case(case_dir, weather_since_h=0.0).permitted_pits if p.layers]
    # t_rel_h is hours from the as-of time, so the days between the two pits are counted to the valid time
    return bool(pits) and (m.horizon_hours - max(p.t_rel_h for p in pits)) / 24.0 >= MIN_GAP_DAYS


def rows(layers) -> list[list]:
    """[top cm, bottom cm, grain or "", hand hardness 1..6 or null], depths from the surface."""
    out = []
    for top, bottom, grain, hardness in layers:
        a, b = round(top * 100), round(bottom * 100)
        if b > a:
            out.append([a, b, "" if grain in (None, "unknown") else grain,
                        None if hardness is None else round(float(hardness), 2)])
    return out


def predicted(pred: dict, to_index) -> dict | None:
    """One prediction as the page draws it: its most likely grain and median depths."""
    bulk = pred.get("bulk_state") or {}
    hs = (bulk.get("snow_depth_m") or {}).get("p50")
    layers = rows((ly["top_depth_m"]["p50"], ly["bottom_depth_m"]["p50"], (ly["grain_form"] or [None])[0],
                   to_index(ly["hardness"])) for ly in pred.get("layers", []))
    if pred.get("status") != "ok" or not layers or hs is None:
        return None
    return {"hs": round(hs * 100), "layers": layers}


def option_id(salt: str, case_id: str, model: str) -> str:
    return hashlib.sha256(f"{salt}:{case_id}:{model}".encode()).hexdigest()[:8]


def main() -> None:
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument("--data-root", type=Path, default=Path("data/lab"))
    ap.add_argument("--workers", type=int, default=4)
    ap.add_argument("--out", type=Path, default=OUT)
    ap.add_argument("--key", type=Path, default=KEY)
    a = ap.parse_args()
    from snowagent.obs.observed import hardness_index

    genomes = {"main": load_genome(Path("config/site_main_model.json")),
               "snowpack": named_genome(SNOWPACK),
               "last_pit": default_genome(AgentFamily.persistence)}
    by_agent = {g.agent_id: name for name, g in genomes.items()}
    dirs = [d for d in case_dirs(LabPaths(a.data_root), "all") if eligible(d)]
    print(f"{len(dirs)} past pits to predict")
    with tempfile.TemporaryDirectory() as tmp:
        (Path(tmp) / "cases").mkdir()
        tasks = [{"case_dir": str(d), "engine": EngineSpec(kind="auto").__dict__,
                  "genomes": [g.model_dump(mode="json") for g in genomes.values()], "library": [], "seed": 0,
                  "weights": load_lab_config(Path("config/lab.yaml")).scoring_weights.model_dump(mode="json"), "run_dir": tmp} for d in dirs]
        with ProcessPoolExecutor(a.workers) as pool:
            list(pool.map(run_case, tasks))
        cases, key, dropped = [], {}, 0
        salt = "blind-judge-1"
        for d in dirs:
            m = read_manifest(d)
            res = json.loads((Path(tmp) / "cases" / f"{m.case_id}.json").read_text())
            options = {}
            for agent_id, pred in res["predictions"].items():
                shown = predicted(pred, hardness_index)
                if shown:
                    options[by_agent[agent_id]] = shown
            truth = load_hidden_truth(d).truth_profile
            pit = rows((ly.top_depth_m, ly.bottom_depth_m, ly.grain_primary, ly.hardness_index) for ly in truth.layers)
            if len(options) != len(genomes) or not pit:
                dropped += 1
                continue
            cid = hashlib.sha256(f"{salt}:{m.case_id}".encode()).hexdigest()[:10]
            ids = {option_id(salt, m.case_id, name): name for name in options}
            key[cid] = {"case_id": m.case_id, "options": ids}
            hs = truth.snow_depth_m
            cases.append({"id": cid, "plot": PLOTS[str(getattr(m.site_code, "value", m.site_code))],
                          "season": m.season, "date": m.valid_time.date().isoformat(),
                          "pit": {"hs": round((hs or pit[-1][1] / 100) * 100), "layers": pit},
                          "options": [{"id": i} | options[ids[i]] for i in sorted(ids)]})
    cases.sort(key=lambda c: c["id"])
    a.out.parent.mkdir(parents=True, exist_ok=True)
    a.out.write_text(json.dumps({"set": salt, "cases": cases}, separators=(",", ":")))
    a.key.write_text(json.dumps({"set": salt, "models": {n: g.genome_hash for n, g in genomes.items()},
                                 "cases": dict(sorted(key.items()))}, indent=0) + "\n")
    print(f"{len(cases)} cases written to {a.out}; {dropped} dropped (a prediction or the pit had no layers)")


if __name__ == "__main__":
    main()
