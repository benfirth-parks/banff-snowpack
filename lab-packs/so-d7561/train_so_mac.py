"""Retrain with the pit second-opinion rule on (ADR-278; owner card pick 22 Dec 2026). The 21 Dec held-out recipe
(draw 7561: 2015-16, 2019-20, 2020-21 held out together; plain start; 65 genes; 12 agents x 12 rounds, 3 survivors,
seed 21; 3-day forecasts; Parker pits as training area; locked winters and 2026-27 out) with two linked changes: the
start model has the rule on (plain-start-so.json), and training forecasts start FROM THE LAST PIT (pits not hidden),
because the rule does nothing when pits are hidden. About 3x slower per round than the pits-hidden recipe.
Mac-safe, resumable. Run from the repo root (worktree at main ad96b2a or later), with config/lab-heldout-so.yaml copied
over config/lab.yaml:   O=<training-methods-2026-12-22/mac-idea16/inputs> python train_so_mac.py"""
import json, os
from dataclasses import replace
from pathlib import Path

O = Path(os.environ['O'])
os.environ['SNOWAGENT_HARDFIX'] = str(O / 'hardfix-start.json')
from snowagent.lab.schemas import genome as _G  # noqa: E402
_G.default_spec.__defaults__ = (Path('config/lab-heldout-so.yaml').resolve(),)
from snowagent.lab.training import loso  # noqa: E402

loso.fold_groups = lambda seasons, folds: [sorted(seasons)]
from snowagent.lab.training import loop  # noqa: E402

if __name__ == '__main__':
    from snowagent.lab.cli import _gene_lists, _train_options
    from snowagent.lab.settings import load_lab_config
    from snowagent.lab.storage.paths import LabPaths
    draw = json.loads((O / 'draw.json').read_text())
    plan = json.loads((O / 'genomes/gene-plan.json').read_text())
    cfg = load_lab_config('config/lab-heldout-so.yaml')
    start = str(Path(__file__).with_name('plain-start-so.json'))
    opts = _train_options(cfg, int(os.environ.get('ROUNDS', 12)), 12, 3, None, None, 21, None, ['forecast_h72'], [start],
                          None, None, 'auto', None, hide_pits=False, stop_when_flat=0)
    opts = replace(opts, train_area='jasper', area_config='config/lab_jasper-heldout-so.yaml')
    opts = replace(opts, trim=True, trimmed_genes=_gene_lists(cfg, opts, [','.join(plan['evolve'])]))
    print('options', {k: getattr(opts, k) for k in ('rounds', 'drift_penalty', 'selection', 'weather_sources')}, flush=True)
    res = loso.check_loso(LabPaths(Path('data/lab')), cfg, start, opts, workers=int(os.environ.get('WORKERS', 4)),
                          check_id='so-pits-d7561', source=Path('.').resolve(), seasons=draw['drawn'],
                          log=lambda m: print(m, flush=True), exclude_locked=True, main_ref='config/site_main_model.json')
    print(json.dumps({k: res.result.get(k) for k in ('per_season', 'pooled_cases', 'pooled_evolved_composite',
          'pooled_incumbent_composite', 'pooled_vs_main', 'wall_s')}, indent=1, default=str))
