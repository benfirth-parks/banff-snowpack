"""Collect set B/C compete runs: our score + Herla (published) measure per case, paired diffs with 90% bootstrap ranges."""
import json, sys, glob
from pathlib import Path
import numpy as np, pandas as pd
sys.path.insert(0, 'src')
from snowagent.lab.training import published as PUB
from snowagent.lab.benchmark.loader import read_manifest
from snowagent.lab.competition.truth import load_hidden_truth

S = Path('/Users/benfirth/heldout-d4416/score'); OUT = Path('data/lab/outputs/competitions')
CS = {'C': 'loso_2013-2014+2016-2017+2018-2019', 'B': 'loso_2009-2010+2017-2018+2021-2022'}

def model(kind, r):
    if kind == 'win': return 'winner'
    if kind == 'winon': return 'winner_rule_on'
    if r['family'] == 'persistence': return 'copy_last_pit'
    if r['family'] == 'snowpack': return r['label'] or r['agent_id']
    return 'main'

def case_dir(area, s, cid):
    return Path(f'data/lab/benchmark/{CS[s]}/holdout/{cid}') if area == 'banff' else Path(f'data/lab_jasper/benchmark/all/training/{cid}')

rows, payload = [], []
for line in (S / 'score.done').read_text().splitlines():
    rid, _, code = line.split()[:3]
    if code != '0': continue
    _, s, kind, area, mode = rid.split('-')
    base = OUT if area == 'banff' else Path('data/lab_jasper/outputs/competitions')
    sc = pd.read_parquet(base / rid / 'scores.parquet')
    for cf in sorted((base / rid / 'cases').glob('*.json')):
        c = json.loads(cf.read_text())
        try:
            ref = PUB.truth_profile(load_hidden_truth(case_dir(area, s, c['case_id'])).truth_profile)
        except Exception as e:  # noqa: BLE001
            ref = None
        for aid, pred in (c.get('predictions') or {}).items():
            q = PUB.forecast_profile(pred)
            if ref and q: payload.append({'id': f'{rid}|{c["case_id"]}|{aid}', 'ref': ref, 'query': q})
    for r in sc.to_dict('records'):
        rows.append({'run_id': rid, 'set': s, 'kind': kind, 'area': area, 'mode': mode, 'model': model(kind, r),
                     'agent_id': r['agent_id'], 'case_id': r['case_id'], 'season': r['season'], 'case_type': r['case_type'],
                     'status': r['status'], 'composite': r['composite']})
df = pd.DataFrame(rows)
cache = S / 'herla.json'
done = json.loads(cache.read_text()) if cache.exists() else {}
todo = [p for p in payload if p['id'] not in done]
print('herla pairs', len(payload), 'to align', len(todo), flush=True)
if todo:
    res = PUB.align(todo, chunks=6)
    done |= {k: v.get('sim') for k, v in res.items()}
    cache.write_text(json.dumps(done))
df['herla'] = [done.get(f'{a}|{b}|{c}') for a, b, c in zip(df.run_id, df.case_id, df.agent_id)]
df.to_parquet(S / 'scores-all.parquet')

rng = np.random.default_rng(21)
def paired(a, b):
    m = pd.concat([a, b], axis=1, keys=['a', 'b']).dropna()
    if len(m) < 2: return len(m), (m.a - m.b).mean() if len(m) else np.nan, np.nan, np.nan
    d = (m.a - m.b).to_numpy(); bs = d[rng.integers(0, len(d), (4000, len(d)))].mean(1)
    return len(d), d.mean(), *np.percentile(bs, [5, 95])

def wide(sub, col):
    return sub.pivot_table(index='case_id', columns='model', values=col, aggfunc='first')

out = []
for (s, area, mode), sub in df.groupby(['set', 'area', 'mode']):
    for col in ('composite', 'herla'):
        w = wide(sub, col)
        means = {m: round(w[m].mean(), 4) for m in w}
        for base in ('snowpack-era5-fix', 'main'):
            for wm in ('winner', 'winner_rule_on'):
                if wm in w and base in w:
                    n, d, lo, hi = paired(w[wm], w[base])
                    out.append(dict(set=s, area=area, mode=mode, measure=col, model=wm, vs=base, n=n, diff=round(d, 4), lo90=round(lo, 4), hi90=round(hi, 4)))
        print(s, area, mode, col, means)
pd.DataFrame(out).to_csv(S / 'paired.csv', index=False)
print(pd.DataFrame(out).to_string())
pw = df[df.area == 'banff'].pivot_table(index=['set', 'mode', 'season'], columns='model', values='composite', aggfunc='mean').round(3)
pw.to_csv(S / 'per-winter.csv'); print(pw.to_string())
pwh = df[df.area == 'banff'].pivot_table(index=['set', 'mode', 'season'], columns='model', values='herla', aggfunc='mean').round(3)
pwh.to_csv(S / 'per-winter-herla.csv'); print(pwh.to_string())
