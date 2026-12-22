"""Banff-only version of the fresh-hidden-winters recipe (third list of 20, item 10, 22 Dec 2026).
Same as train_heldout.py of the baseline pack except: no training area (Parker's pits judge nothing) and Parker's two
own genes are not in the free list (ADR-172: nothing would judge them). Everything else is read from the baseline pack.
Run from the repo root (config/lab.yaml = lab-heldout.yaml copy, as for the baseline):
  BASE=<baseline pack, e.g. ~/heldout-d4416> HF=<Banff-only hardfix.json> CHECK_ID=banffonly-d4416 python train_banff_only.py
Resumable with the same command."""
import json, os
from dataclasses import replace
from pathlib import Path

O = Path(os.environ['BASE']).expanduser()
os.environ['SNOWAGENT_HARDFIX'] = os.environ['HF']
from snowagent.lab.training import loso  # noqa: E402
from snowagent.lab.schemas import genome as _G  # noqa: E402

_G.default_spec.__defaults__ = (Path('config/lab-heldout.yaml').resolve(),)  # same gene list (and ids) as the baseline

loso.fold_groups = lambda seasons, folds: [sorted(seasons)]  # all drawn winters held out in one fold
from snowagent.lab.cli import _gene_lists, _train_options  # noqa: E402
from snowagent.lab.settings import load_lab_config  # noqa: E402
from snowagent.lab.storage.paths import LabPaths  # noqa: E402

PARK = {'snow_mult_park', 'sensor_scale_park'}
draw = json.loads((O / 'draw.json').read_text())
plan = json.loads((O / 'genomes/gene-plan.json').read_text())
evolve = [g for g in plan['evolve'] if g not in PARK]
assert len(evolve) == len(plan['evolve']) - 2, 'expected both Parker genes in the baseline plan'
cfg = load_lab_config('config/lab-heldout.yaml')
opts = _train_options(cfg, int(os.environ.get('ROUNDS', 12)), 12, 3, None, None, int(os.environ.get('SEED', 21)), None,
                      ['forecast_h72'], [str(O / 'genomes/plain-start.json')], None, None, 'auto', None,
                      hide_pits=True, stop_when_flat=0)
assert opts.train_area is None and opts.area_check is None, 'no Parker in this run'
opts = replace(opts, trim=True, trimmed_genes=_gene_lists(cfg, opts, [','.join(evolve)]))
if __name__ == '__main__':  # macOS starts worker processes that re-import this file: run once, in the parent only
    print('hidden', draw['drawn'], 'free genes', len(evolve), 'train_area', opts.train_area, flush=True)
    res = loso.check_loso(LabPaths(Path('data/lab')), cfg, str(O / 'genomes/plain-start.json'), opts,
                          workers=int(os.environ.get('WORKERS', 6)), check_id=os.environ['CHECK_ID'],
                          source=Path('.').resolve(), seasons=draw['drawn'], log=lambda m: print(m, flush=True),
                          exclude_locked=True, main_ref='config/site_main_model.json')
    print(json.dumps({k: res.result.get(k) for k in ('per_season', 'pooled_cases', 'pooled_evolved_composite',
          'pooled_incumbent_composite', 'pooled_vs_main', 'caveats', 'wall_s', 'published')}, indent=1, default=str))
