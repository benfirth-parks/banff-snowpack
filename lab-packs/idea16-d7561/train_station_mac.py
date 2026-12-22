"""Idea 16 (22 Dec 2026): held-out recipe (draw 7561: 2015-16, 2019-20, 2020-21 held out together; plain start; 65 genes;
12 agents x 18 rounds, 3 survivors; h72 hide-pits; Parker pits as training area; locked winters and 2026-27 out),
trained ONLY on cases with station weather (weather_sources=['station']). The held-out winters are still scored on all
their cases. Mac-safe (spawned workers): main guard, lab-heldout spec default. Resumable: same command.
Run from the repo root (worktree), with config/lab-heldout.yaml copied over config/lab.yaml:
  O=<this folder>/inputs python train_station_mac.py"""
import json, os
from dataclasses import replace
from pathlib import Path

O = Path(os.environ['O'])
os.environ['SNOWAGENT_HARDFIX'] = str(O / 'hardfix-start.json')
from snowagent.lab.schemas import genome as _G  # noqa: E402
_G.default_spec.__defaults__ = (Path('config/lab-heldout.yaml').resolve(),)
from snowagent.lab.training import loso  # noqa: E402

loso.fold_groups = lambda seasons, folds: [sorted(seasons)]
_fr = loso._fold_result


def fold_result_all(paths, cfg, key, label, fold_run, winner, checked, opts, *a, **k):
    return _fr(paths, cfg, key, label, fold_run, winner, checked, replace(opts, weather_sources=None), *a, **k)


loso._fold_result = fold_result_all

if __name__ == '__main__':
    from snowagent.lab.cli import _gene_lists, _train_options
    from snowagent.lab.settings import load_lab_config
    from snowagent.lab.storage.paths import LabPaths
    draw = json.loads((O / 'draw.json').read_text())
    plan = json.loads((O / 'genomes/gene-plan.json').read_text())
    cfg = load_lab_config('config/lab-heldout.yaml')
    start = str(O / 'genomes/plain-start.json')
    opts = _train_options(cfg, int(os.environ.get('ROUNDS', 18)), 12, 3, None, None, 21, None, ['forecast_h72'], [start],
                          None, None, 'auto', None, hide_pits=True, stop_when_flat=0)
    opts = replace(opts, train_area='jasper', area_config='config/lab_jasper-heldout.yaml')
    opts = replace(opts, trim=True, trimmed_genes=_gene_lists(cfg, opts, [','.join(plan['evolve'])]))
    opts = replace(opts, weather_sources=['station'])
    print('options', {k: getattr(opts, k) for k in ('rounds', 'drift_penalty', 'selection', 'weather_sources')}, flush=True)
    res = loso.check_loso(LabPaths(Path('data/lab')), cfg, start, opts, workers=int(os.environ.get('WORKERS', 4)),
                          check_id='tm-station-d7561', source=Path('.').resolve(), seasons=draw['drawn'],
                          log=lambda m: print(m, flush=True), exclude_locked=True, main_ref='config/site_main_model.json')
    print(json.dumps({k: res.result.get(k) for k in ('per_season', 'pooled_cases', 'pooled_evolved_composite',
          'pooled_incumbent_composite', 'pooled_vs_main', 'wall_s')}, indent=1, default=str))
