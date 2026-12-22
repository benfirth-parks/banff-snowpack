"""New training methods (22 Dec 2026, ideas 15-18): the 21 Dec held-out recipe exactly (draw 7561: 2015-16, 2019-20,
2020-21 held out together; plain start; 65 genes; 12x12, 3 survivors; h72 hide-pits; Parker pits as training area;
locked winters and 2026-27 out), with ONE change in how survivors are chosen or which cases train, by MODE:
  drift   - idea 17: 5x the pull back toward textbook (plain-start) values: drift penalty 0.002 -> 0.01
  plot    - idea 15: survivors chosen by their WORST plot (Bow, Goat's Eye, Simpson, Parker), not the pooled mean
  stab    - idea 18 (parent-side, Mac-safe): + 0.25 x share of pits whose compression-test break sits at the model's weakest layer (four-sign
            count, the stability check's measure), over training cases whose pit has a test
  station - idea 16: train only on cases with station weather (Banff station winters), 18 rounds instead of 12
Mac version of idea 18 only. Run from the repo root (worktree): O=<training-methods folder>/mac-idea16/inputs python train_stab_mac.py (resumable).
Needs config/lab-heldout.yaml copied over config/lab.yaml for the whole run (held-out recipe gotcha)."""
import json, os
from dataclasses import replace
from pathlib import Path

import pandas as pd

O = Path(os.environ['O'])
MODE = 'stab'
os.environ['SNOWAGENT_HARDFIX'] = str(O / 'hardfix-start.json')
from snowagent.lab.schemas import genome as _G  # noqa: E402
_G.default_spec.__defaults__ = (Path('config/lab-heldout.yaml').resolve(),)
from snowagent.lab.training import loso, loop, evaluate  # noqa: E402

loso.fold_groups = lambda seasons, folds: [sorted(seasons)]  # all drawn winters held out in one fold
from snowagent.lab.cli import _gene_lists, _train_options  # noqa: E402
from snowagent.lab.settings import load_lab_config  # noqa: E402
from snowagent.lab.storage.paths import LabPaths  # noqa: E402

_rank = loop.rank_agents
STAB_K = 0.25


def _resort(ranked, extra):
    """Re-rank rows by their selection score (or composite) plus ``extra[agent_id]``; unscored rows stay last."""
    def key(r):
        if r.get('composite_exact') is None:
            return (1, 0.0, r['genome_hash'])
        base = r.get('selection_score', r['composite_exact'])
        r['tm_score'] = base + extra.get(r['agent_id'], 0.0)
        return (0, -r['tm_score'], r['genome_hash'])
    ranked = sorted(ranked, key=key)
    return [r | {'rank': i + 1} for i, r in enumerate(ranked)]


def main():
    # Parent-side (Mac-safe, no worker patch): after each population evaluation, read each (case, agent) prediction
    # back from the training cache and add stab_hit = the four-sign weakest-layer hit at the pit's test breaks.
    from snowagent.lab.services import stability as st
    from snowagent.lab.schemas.prediction import SnowpackPrediction

    BRK = {}
    for root in ('data/lab', 'data/lab_jasper'):
        rows, _ = st.eligible_cases(LabPaths(Path(root)), include_locked=True)
        for r in rows:
            BRK[r['case_id']] = (st._breaks(r['breaks']), r['pit_hs_m'])
    print(f'stability: {len(BRK)} cases with a pit test break', flush=True)
    _evalpop = loop.evaluate_population
    _memo = {}

    def evalpop_stab(refs, genomes, ctx, *a, **k):
        res = _evalpop(refs, genomes, ctx, *a, **k)
        df = res.scores
        if df is None or not len(df):
            return res
        byg = {g.agent_id: g for g in genomes}
        byc = {r.case_id: r for r in refs}
        vals = []
        for aid, cid, status in zip(df['agent_id'], df['case_id'], df['status']):
            v = None
            if status == 'ok' and cid in BRK and aid in byg and cid in byc:
                key = ctx.key(byg[aid], byc[cid])
                if key in _memo:
                    v = _memo[key]
                else:
                    e = ctx.cache.get(key)
                    if e and e.get('prediction'):
                        try:
                            prof = st.prediction_profile(SnowpackPrediction.model_validate(e['prediction']))
                            x = st.score_pit(prof, *BRK[cid]).get('all', {}).get(st.COMMON_INDICATOR)
                            v = None if x is None else float(x['hit'])
                        except Exception:
                            v = None
                    _memo[key] = v
            vals.append(v)
        df['stab_hit'] = pd.to_numeric(pd.Series(vals, index=df.index), errors='coerce')
        return res
    loop.evaluate_population = evalpop_stab

    def rank_stab(df, *a, **k):
        ranked = _rank(df, *a, **k)
        extra = {}
        if 'stab_hit' in df:
            d = df[(df['status'] == 'ok') & df['stab_hit'].notna()]
            extra = {aid: STAB_K * float(x.mean()) for aid, x in d.groupby('agent_id')['stab_hit']}
        return _resort(ranked, extra)
    loop.rank_agents = rank_stab

    draw = json.loads((O / 'draw.json').read_text())
    plan = json.loads((O / 'genomes/gene-plan.json').read_text())
    cfg = load_lab_config('config/lab-heldout.yaml')
    rounds = int(os.environ.get('ROUNDS', 18 if MODE == 'station' else 12))
    opts = _train_options(cfg, rounds, 12, 3, None, None, int(os.environ.get('SEED', 21)), None,
                          ['forecast_h72'], [str(O / 'genomes/plain-start.json')], None, None, 'auto', None,
                          hide_pits=True, stop_when_flat=0)
    opts = replace(opts, train_area='jasper', area_config='config/lab_jasper-heldout.yaml')
    opts = replace(opts, trim=True, trimmed_genes=_gene_lists(cfg, opts, [','.join(plan['evolve'])]))
    print('options', {k: getattr(opts, k) for k in ('rounds', 'drift_penalty', 'selection', 'weather_sources')}, flush=True)
    res = loso.check_loso(LabPaths(Path('data/lab')), cfg, str(O / 'genomes/plain-start.json'), opts, workers=int(os.environ.get('WORKERS', 4)),
                          check_id=os.environ.get('CHECK_ID', f'tm-{MODE}-d7561'), source=Path('.').resolve(),
                          seasons=draw['drawn'], log=lambda m: print(m, flush=True), exclude_locked=True,
                          main_ref='config/site_main_model.json')
    print(json.dumps({k: res.result.get(k) for k in ('per_season', 'pooled_cases', 'pooled_evolved_composite',
          'pooled_incumbent_composite', 'pooled_vs_main', 'caveats', 'wall_s', 'published')}, indent=1, default=str))


if __name__ == '__main__':
    main()
