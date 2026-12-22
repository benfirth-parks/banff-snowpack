"""Idea 15 (22 Dec 2026): held-out recipe (draw 7561: 2015-16, 2019-20, 2020-21 held out together; plain start; 65 genes;
12 agents x 12 rounds, 3 survivors, seed 21; h72 hide-pits; Parker pits as training area; locked winters and 2026-27 out),
with survivors chosen by their WORST plot (Bow, Goat's Eye, Simpson, Parker): each agent's selection score is shifted
down by (its pooled mean - its worst plot's mean). Mac-safe (spawned workers): only parent-side patches. Resumable.
Run from the repo root (worktree), with config/lab-heldout.yaml copied over config/lab.yaml:
  O=<idea16 folder>/inputs python train_plot_mac.py"""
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


def rank_plot(df, *a, **k):  # composite shifted down to the agent's worst plot (>= 5 cases) level
    ranked = _rank(df, *a, **k)
    d = df[df['status'] == 'ok']
    g = d.groupby(['agent_id', 'site_code'])['composite'].agg(['mean', 'size']).reset_index()
    g = g[g['size'] >= 5]
    extra = {aid: float(x['mean'].min()) - float(d[d['agent_id'] == aid]['composite'].mean()) for aid, x in g.groupby('agent_id')}
    return _resort(ranked, extra)


loop.rank_agents = rank_plot  # ranking runs in the parent process, so spawned workers are fine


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
                          check_id='tm-plot-d7561', source=Path('.').resolve(), seasons=draw['drawn'],
                          log=lambda m: print(m, flush=True), exclude_locked=True, main_ref='config/site_main_model.json')
    print(json.dumps({k: res.result.get(k) for k in ('per_season', 'pooled_cases', 'pooled_evolved_composite',
          'pooled_incumbent_composite', 'pooled_vs_main', 'wall_s')}, indent=1, default=str))
