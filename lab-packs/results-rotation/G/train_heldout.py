"""Held-out recipe check (21 Dec 2026): retrain today's main-model recipe from a plain column start with the three
drawn winters held out TOGETHER (one fold), locked winters and 2026-27 kept out, Parker pits in training (ADR-244
keeps held-out-winter Parker pits out), weather-only 72 h cases (the recipe's training mode).
Run from the repo root:  PACK=<this folder> HF=<hardfix.json> python train_heldout.py   (resumable: same command)."""
import json, os, sys
from dataclasses import replace
from pathlib import Path

O = Path(os.environ['PACK'])  # Mac copy of the cloud check's files with the new draw (d4416)
os.environ['SNOWAGENT_HARDFIX'] = os.environ['HF']
from snowagent.lab.training import loso  # noqa: E402
from snowagent.lab.schemas import genome as _G  # noqa: E402

# genome ids drop 'fixed' genes, and some code re-reads genomes against the default config/lab.yaml: make the default
# gene list this check's own (17 genes free), or survivors get other ids than the leaderboard's (KeyError, Mac 22 Dec)
_G.default_spec.__defaults__ = (Path('config/lab-heldout.yaml').resolve(),)

loso.fold_groups = lambda seasons, folds: [sorted(seasons)]  # all drawn winters held out in one fold
# Fold G rerun fix (23 Dec): every drawn winter is barred from the training area too, also one with no Banff case
# (2002-03 has none, so ADR-244's rule, which bars only the case set's held-out winters, let its Parker pits train)
from snowagent.lab.training import loop as _loop  # noqa: E402
_orig_barred = _loop.area_barred_seasons
_DRAWN = set(json.loads((O / 'draw.json').read_text())['drawn'])
_loop.area_barred_seasons = lambda paths, opts: _orig_barred(paths, opts) | _DRAWN
from snowagent.lab.cli import _gene_lists, _train_options  # noqa: E402
from snowagent.lab.settings import load_lab_config  # noqa: E402
from snowagent.lab.storage.paths import LabPaths  # noqa: E402

draw = json.loads((O / 'draw.json').read_text())
plan = json.loads((O / 'genomes/gene-plan.json').read_text())
cfg = load_lab_config('config/lab-heldout.yaml')
opts = _train_options(cfg, int(os.environ.get('ROUNDS', 12)), 12, 3, None, None, int(os.environ.get('SEED', 21)), None,
                      ['forecast_h72'], [str(O / 'genomes/plain-start.json')], None, None, 'auto', None,
                      hide_pits=True, stop_when_flat=0)
opts = replace(opts, train_area='jasper', area_config='config/lab_jasper-heldout.yaml')
opts = replace(opts, trim=True, trimmed_genes=_gene_lists(cfg, opts, [','.join(plan['evolve'])]))
if __name__ == '__main__':  # macOS starts worker processes that re-import this file: run once, in the parent only
    res = loso.check_loso(LabPaths(Path('data/lab')), cfg, str(O / 'genomes/plain-start.json'), opts, workers=int(os.environ.get('WORKERS', 6)),
                          check_id=os.environ.get('CHECK_ID', 'heldout-recipe-d4416'), source=Path('.').resolve(),
                          seasons=draw['drawn'], log=lambda m: print(m, flush=True), exclude_locked=True,
                          main_ref='config/site_main_model.json')
    print(json.dumps({k: res.result.get(k) for k in ('per_season', 'pooled_cases', 'pooled_evolved_composite',
          'pooled_incumbent_composite', 'pooled_vs_main', 'caveats', 'wall_s', 'published')}, indent=1, default=str))
