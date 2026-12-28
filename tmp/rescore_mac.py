"""Temporary (not for merge): rescore the seed checks' fold winners and the main model on the lab's own case sets and on
the fresh copy's, for the three held-out winters. Run from the fresh copy's root:
  python rescore_mac.py /Users/benfirth/banff-snowpack/data/lab OUT.csv
Reads the lab's data only; the lab's three loso case sets must first be cloned into the fresh copy's benchmark folder."""
import json, os, sys
from pathlib import Path
import pandas as pd
R = Path.cwd(); LAB = Path(sys.argv[1]) if len(sys.argv) > 1 else None
sys.path.insert(0, str(R / "src"))
os.environ["SNOWAGENT_HARDFIX"] = str(LAB / "outputs/hardness_fit/hardfix-refit-clean-s118-s119-2026-12-24/hardness_fix.json")
from snowagent.lab.competition.runner import EngineSpec, select_cases
from snowagent.lab.settings import load_lab_config
from snowagent.lab.storage.paths import LabPaths
from snowagent.lab.training import loso
S = ["2020-2021", "2021-2022", "2022-2023"]


def main():
    cfg = load_lab_config(); paths = LabPaths(R / "data/lab")
    main_g, _ = loso.resolve_genome(paths, "config/site_main_model.json", cfg)
    checks = sorted(p for p in (LAB / "outputs/loso_checks").glob("check-loso-train-early-main-s*full-3s-cleanfit"))
    rows = []
    for y in S:
        roles = {"main": main_g}; stored = {}
        for c in checks:
            f = json.loads((c / "folds" / f"{y}.json").read_text()); s = c.name.split("-s")[1][:3]
            h = f["winner"]["genome_hash"]; hits = list((LAB / "outputs/training" / f["fold_run"] / "genomes").glob(f"{h}*.json"))
            if not hits:
                print("no genome for", s, y); continue
            d = json.loads(hits[0].read_text()); roles[s] = type(main_g).model_validate(d.get("genome", d)); stored[s] = f["winner_composite"]
            if f["main"]["genome_hash"] == main_g.genome_hash: stored["main"] = f["main_composite"]
        u = list({g.genome_hash: g for g in roles.values()}.values())
        for which, cs, split in (("labs_own", f"loso_{y}", ["holdout"]), ("fresh", "all", None)):
            cases = [c for c in select_cases(paths, cs, split, None, ["forecast_h72"]) if c[1].season == y]
            lib = loso.build_library(paths, cs, loso.TrainingCache(paths.outputs / "cache"), 4, exclude_seasons=())
            ctx = loso.EvalContext(paths=paths, case_set=cs, seed=129, weights=cfg.scoring_weights, config_hash=cfg.config_hash(), engine=EngineSpec(kind="none", hide_pits=True), library_file=lib)
            res = loso.evaluate_population(loso.case_refs(cases), u, ctx, 4)
            bd = {r["agent_id"]: r["composite"] for r in loso.rank_agents(res.scores, cfg.scoring_weights, u)}
            rows += [(who, y, which, len(cases), bd[g.agent_id], stored.get(who)) for who, g in roles.items()]
            m = res.scores[res.scores.genome_hash == main_g.genome_hash]
            m[["case_id", "composite", "observed_depth_m", "predicted_depth_m", "observed_layers", "predicted_layers"]].to_csv(f"{sys.argv[2]}.main-{which}-{y}.csv", index=False)
    d = pd.DataFrame(rows, columns=["who", "winter", "cases_from", "n", "score", "stored"]); d.to_csv(sys.argv[2], index=False)
    d["w"] = d.score * d.n; g = d.groupby(["who", "cases_from"])[["w", "n"]].sum(); g = (g.w / g.n).unstack()
    print(d.pivot_table(index="who", columns=["winter", "cases_from"], values="score").round(4).to_string()); print(d[d.cases_from == "labs_own"].pivot(index="who", columns="winter", values="stored").to_string())
    print((g - g.loc["main"]).round(4).add_suffix("_vs_main").join(g.round(4)).to_string())


if __name__ == "__main__":
    main()
