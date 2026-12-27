"""One training of the four-pieces retrain. SIDE=Q BLOCK=1|2 SEED=41 HF=<start fix> python train.py (same command resumes).
The pieces retrain recipe (same 65 settings free); Q also has the grain blend, the layer cuts and the pit second opinion fixed on.
Every hidden winter is also barred at Parker by name and the plan is checked before round 1: any hidden, locked or blind winter
in training stops the run."""
import json
import os
import sys
from dataclasses import replace
from pathlib import Path

P = Path(__file__).parent
os.environ["SNOWAGENT_HARDFIX"] = os.environ["HF"]
from snowagent.lab.cli import _gene_lists, _train_options  # noqa: E402
from snowagent.lab.settings import load_lab_config  # noqa: E402
from snowagent.lab.storage.paths import LabPaths  # noqa: E402
from snowagent.lab.training import loop, loso  # noqa: E402

BLOCK, SEED, SIDE = os.environ["BLOCK"], int(os.environ["SEED"]), os.environ["SIDE"]
HIDDEN = sorted(s for ss in json.loads((P.parent / "blocks.json").read_text())["blocks"][BLOCK].values() for s in ss)
NEVER = {"2023-2024", "2024-2025", "2025-2026", "2026-2027"}
loso.fold_groups = lambda seasons, folds: [sorted(seasons)]  # all hidden winters in one fold
_odds = json.loads(Path(os.environ["SNOWAGENT_LAYER_ODDS"]).read_text())
if set(_odds["left_out"]) != set(HIDDEN) or set(_odds["seasons"]) & (set(HIDDEN) | NEVER):
    sys.exit("LEAK CHECK FAILED: the thickness odds were fitted with a hidden winter")
if not Path(os.environ["SNOWAGENT_BLEND_FOLDS"]).is_file():
    sys.exit("LEAK CHECK FAILED: no winter groups for the grain blend")
_barred, _plan = loop.area_barred_seasons, loop._plan
loop.area_barred_seasons = lambda paths, opts: _barred(paths, opts) | set(HIDDEN)


def season_of(case_id: str) -> str:
    d = next(x for x in case_id.split("_") if x[:8].isdigit())
    y = int(d[:4]) - (int(d[4:6]) < 8)
    return f"{y}-{y + 1}"


def checked_plan(*a, **k):
    plan = _plan(*a, **k)
    if "train_area" not in plan:
        sys.exit("LEAK CHECK: no Parker pits in this plan, not the recipe")
    ids = {"banff": plan["case_ids"], "parker": plan["train_area"]["case_ids"]}
    for area, x in ids.items():
        bad = [c for c in x if season_of(c) in set(HIDDEN) | NEVER]
        print(f"LEAK CHECK {area}: {len(x)} training cases, {len(bad)} from hidden, locked or blind winters", flush=True)
        if bad or not x:
            sys.exit(f"LEAK CHECK FAILED {area}: {bad[:5]}")
    return plan


loop._plan = checked_plan

if __name__ == "__main__":  # macOS workers re-import this file: run once, in the parent only
    cfg = load_lab_config("config/lab.yaml")
    start = str(P / f"start-{SIDE}.json")
    ROUNDS = int(os.environ.get("ROUNDS", 60))
    opts = _train_options(cfg, ROUNDS, 12, 3, None, None, SEED, None, ["forecast_h72"], [start], None, None, "auto", None,
                          hide_pits=True, stop_when_flat=0)
    opts = replace(opts, train_area="jasper", area_config="config/lab_jasper.yaml")
    evolve = json.loads((P / ("free-P.json" if SIDE == "P" else "gene-plan.json")).read_text())["evolve"]  # P: 22 of the 65
    opts = replace(opts, trim=True, trimmed_genes=_gene_lists(cfg, opts, [",".join(evolve)]))
    res = loso.check_loso(LabPaths(Path("data/lab")), cfg, start, opts, workers=int(os.environ.get("WORKERS", 6)),
                          check_id=os.environ.get("TAG", "fp") + f"{SIDE}-b{BLOCK}-s{SEED}", source=Path(".").resolve(), seasons=HIDDEN,
                          log=lambda m: print(m, flush=True), exclude_locked=True, main_ref="config/site_main_model.json")
    print("TRAINED", json.dumps({k: res.result.get(k) for k in ("pooled_cases", "wall_s")}), flush=True)
