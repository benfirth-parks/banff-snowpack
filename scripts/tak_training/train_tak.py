"""ADR-382: the honest held-out recipe (fresh-hidden-winters-2026-12-22/train_heldout.py) with Tak Falls' past pits added
to the training area beside Parker's (data/lab_jtak), and Tak's own snowfall and sensor-scale settings free.
Run from the repo root: DRAW=<draw.json> HF=<hardfix.json> CHECK_ID=<id> python train_tak.py   (resumable: same command).
ROUNDS/SEED as the baseline (12, 21). config/lab-heldout.yaml must also be copied over config/lab.yaml for the run."""
import json, os
from dataclasses import replace
from pathlib import Path

FRESH = Path(os.environ.get('FRESH', '/mnt/project-files/lab/analysis/fresh-hidden-winters-2026-12-22'))
os.environ['SNOWAGENT_HARDFIX'] = os.environ['HF']
from snowagent.lab.schemas import genome as _G  # noqa: E402
from snowagent.lab.training import loso  # noqa: E402

_G.default_spec.__defaults__ = (Path('config/lab-heldout.yaml').resolve(),)
loso.fold_groups = lambda seasons, folds: [sorted(seasons)]  # all drawn winters held out in one fold
from snowagent.lab.cli import _gene_lists, _train_options  # noqa: E402
from snowagent.lab.settings import load_lab_config  # noqa: E402
from snowagent.lab.storage.paths import LabPaths  # noqa: E402

draw = json.loads(Path(os.environ['DRAW']).read_text())
plan = json.loads((FRESH / 'genomes/gene-plan.json').read_text())
start = str(FRESH / 'genomes/plain-start.json')
cfg = load_lab_config('config/lab-heldout.yaml')
opts = _train_options(cfg, int(os.environ.get('ROUNDS', 12)), 12, 3, None, None, int(os.environ.get('SEED', 21)), None,
                      ['forecast_h72'], [start], None, None, 'auto', None, hide_pits=True, stop_when_flat=0)
opts = replace(opts, train_area='jasper', area_config='config/lab_jasper-heldout.yaml',
               area_data_root=os.environ.get('AREA_ROOT', 'data/lab_jtak'))
evolve = [*plan['evolve'], 'snow_mult_tak', 'sensor_scale_tak']
opts = replace(opts, trim=True, trimmed_genes=_gene_lists(cfg, opts, [','.join(evolve)]))
if __name__ == '__main__':
    res = loso.check_loso(LabPaths(Path('data/lab')), cfg, start, opts, workers=int(os.environ.get('WORKERS', 4)),
                          check_id=os.environ['CHECK_ID'], source=Path('.').resolve(), seasons=draw['drawn'],
                          log=lambda m: print(m, flush=True), exclude_locked=True,
                          main_ref='config/site_main_model.json')
    print(json.dumps({k: res.result.get(k) for k in ('per_season', 'pooled_cases', 'pooled_evolved_composite',
          'pooled_incumbent_composite', 'pooled_vs_main', 'caveats', 'wall_s', 'published')}, indent=1, default=str))
