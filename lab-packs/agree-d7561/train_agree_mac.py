"""Idea 4 of the 22 Dec literature review ("train on agreed pits"): the held-out recipe (draw 7561: 2015-16, 2019-20,
2020-21 held out together; plain start; 65 genes; 12 agents x 12 rounds, 3 survivors, seed 21; h72 hide-pits; Parker
pits as training area; locked winters and 2026-27 out) with ONE change: when survivors are chosen, a training case
whose pit disagrees with the pit before it (bottom third of copy-the-last-pit scores, agree-weights.csv) counts 0.25.
Held-out winters are scored as always, on every pit, unweighted. Mac-safe: only parent-side patches. Resumable.
Run from the repo root (worktree), with config/lab-heldout.yaml copied over config/lab.yaml:
  O=<training-methods-2026-12-22/mac-idea16/inputs> python train_agree_mac.py"""
import json, os
from dataclasses import replace
from pathlib import Path

O = Path(os.environ['O'])
os.environ['SNOWAGENT_HARDFIX'] = str(O / 'hardfix-start.json')
from snowagent.lab.schemas import genome as _G  # noqa: E402
_G.default_spec.__defaults__ = (Path('config/lab-heldout.yaml').resolve(),)
from snowagent.lab.training import loso  # noqa: E402

loso.fold_groups = lambda seasons, folds: [sorted(seasons)]
from snowagent.lab.training import loop  # noqa: E402

_rank = loop.rank_agents


def _resort(ranked, extra):
    def key(r):
        if r.get('composite_exact') is None:
            return (1, 0.0, r['genome_hash'])
        r['tm_score'] = r.get('selection_score', r['composite_exact']) + extra.get(r['agent_id'], 0.0)
        return (0, -r['tm_score'], r['genome_hash'])
    return [r | {'rank': i + 1} for i, r in enumerate(sorted(ranked, key=key))]


import pandas as pd  # noqa: E402

W = pd.read_csv(Path(__file__).with_name('agree-weights.csv')).set_index('case_id')['weight'].to_dict()


def rank_agree(df, *a, **k):  # composite shifted to its agreement-weighted mean (weight 0.25 on pits the previous pit disagrees with)
    ranked = _rank(df, *a, **k)
    d = df[df['status'] == 'ok']
    w = d['case_id'].map(W).fillna(1.0)
    extra = {}
    for aid, x in d.groupby('agent_id'):
        ww = w[x.index]
        extra[aid] = float((x['composite'] * ww).sum() / ww.sum()) - float(x['composite'].mean())
    return _resort(ranked, extra)


loop.rank_agents = rank_agree  # ranking runs in the parent process, so spawned workers are fine


if __name__ == '__main__':
    from snowagent.lab.cli import _gene_lists, _train_options
    from snowagent.lab.settings import load_lab_config
    from snowagent.lab.storage.paths import LabPaths
    draw = json.loads((O / 'draw.json').read_text())
    plan = json.loads((O / 'genomes/gene-plan.json').read_text())
    cfg = load_lab_config('config/lab-heldout.yaml')
    start = str(O / 'genomes/plain-start.json')
    opts = _train_options(cfg, int(os.environ.get('ROUNDS', 12)), 12, 3, None, None, 21, None, ['forecast_h72'], [start],
                          None, None, 'auto', None, hide_pits=True, stop_when_flat=0)
    opts = replace(opts, train_area='jasper', area_config='config/lab_jasper-heldout.yaml')
    opts = replace(opts, trim=True, trimmed_genes=_gene_lists(cfg, opts, [','.join(plan['evolve'])]))
    print('options', {k: getattr(opts, k) for k in ('rounds', 'drift_penalty', 'selection', 'weather_sources')}, flush=True)
    res = loso.check_loso(LabPaths(Path('data/lab')), cfg, start, opts, workers=int(os.environ.get('WORKERS', 4)),
                          check_id='agree-d7561', source=Path('.').resolve(), seasons=draw['drawn'],
                          log=lambda m: print(m, flush=True), exclude_locked=True, main_ref='config/site_main_model.json')
    print(json.dumps({k: res.result.get(k) for k in ('per_season', 'pooled_cases', 'pooled_evolved_composite',
          'pooled_incumbent_composite', 'pooled_vs_main', 'wall_s')}, indent=1, default=str))
