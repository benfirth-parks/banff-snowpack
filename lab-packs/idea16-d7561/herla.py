"""Herla et al. (2021) profile similarity (sarp.snowprofile.alignment via r/dtw_similarity.R) for stored lab
competition predictions and for same-plot pit pairs. Research only; past winters only.

  python herla.py runs OUT.parquet DATA_ROOT RUN_DIR [RUN_DIR ...]
  python herla.py pits OUT.parquet PAIRS.parquet
Run from the repository root with the venv active.
"""
import json, subprocess, sys, tempfile
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path
import pandas as pd

from snowagent.lab.competition import scoring as S

SCRIPT = Path('r/dtw_similarity.R').resolve()
UNK = {None, '', 'UNKNOWN', '?'}


def gtype(g):
    if g in UNK:
        return None
    return 'MFcr' if g.startswith('MFcr') else g[:2]


def truth_r(p):
    hs = S.truth_depth(p)
    if not hs:
        return None
    ly = [{'top': round((hs - l.top_depth_m) * 100, 2), 'gtype': gtype(l.grain_primary),
           'hardness': l.hardness_index if l.hardness_index is not None else S.hardness_index(l.hardness)}
          for l in p.layers]
    ly = [x for x in ly if x['gtype'] and x['top'] > 0]
    return {'hs': round(hs * 100, 2), 'layers': ly} if ly else None


def pred_r(pred):
    if not pred or pred.get('status') != 'ok' or not pred.get('bulk_state'):
        return None
    hs = pred['bulk_state']['snow_depth_m']['p50']
    if not hs or hs <= 0:
        return None
    ly = []
    for l in pred['layers']:
        if l.get('probability_present', 1) < 0.5:
            continue
        g = gtype(l['grain_form'][0] if l.get('grain_form') else None)
        top = (hs - l['top_depth_m']['p50']) * 100
        if g and top > 0:
            ly.append({'top': round(top, 2), 'gtype': g, 'hardness': S.hardness_index(l.get('hardness'))})
    # drop duplicate tops (R needs strictly increasing heights)
    seen, out = set(), []
    for x in sorted(ly, key=lambda x: -x['top']):
        if x['top'] not in seen:
            seen.add(x['top']); out.append(x)
    return {'hs': round(hs * 100, 2), 'layers': out} if out else None


def run_r(payload, chunks=4):
    parts = [payload[i::chunks] for i in range(chunks)]

    def one(part):
        with tempfile.TemporaryDirectory() as d:
            fi, fo = Path(d) / 'in.json', Path(d) / 'out.json'
            fi.write_text(json.dumps(part))
            subprocess.run(['Rscript', str(SCRIPT), str(fi), str(fo)], check=True, capture_output=True, text=True)
            return json.loads(fo.read_text())
    with ThreadPoolExecutor(chunks) as ex:
        res = [r for rs in ex.map(one, [p for p in parts if p]) for r in rs]
    return {r['id']: r for r in res}


def runs(out, root, run_dirs):
    from snowagent.lab.storage.paths import LabPaths
    from snowagent.lab.competition.runner import select_cases
    from snowagent.lab.competition.truth import scoring_truth
    paths = LabPaths(Path(root))
    dirs = {m.case_id: (d, m) for d, m in select_cases(paths, 'all')}
    payload, meta = [], {}
    for rd in map(Path, run_dirs):
        for f in sorted((rd / 'cases').glob('*.json')):
            rec = json.loads(f.read_text())
            if not rec.get('truth_used'):
                continue
            d, m = dirs[rec['case_id']]
            ref = truth_r(scoring_truth(d, m).truth_profile)
            for row in rec['rows']:
                key = f"{rd.name}|{rec['case_id']}|{row['agent_id']}"
                meta[key] = {k: row.get(k) for k in ('case_id', 'agent_id', 'label', 'season', 'site_code', 'case_type',
                             'composite', 'snow_depth', 'layer_structure', 'critical_layers', 'uncertainty',
                             'match_f1', 'grain_agreement', 'hardness_agreement')} | {'run': rd.name}
                q = pred_r(rec['predictions'].get(row['agent_id']))
                if ref and q:
                    payload.append({'id': key, 'ref': ref, 'query': q})
                else:
                    meta[key]['err'] = 'no truth/prediction layers'
    print('alignments', len(payload), 'of', len(meta), flush=True)
    res = run_r(payload)
    rows = [v | {'sim': res.get(k, {}).get('sim'), 'sim_rescaled': res.get(k, {}).get('sim_rescaled'),
                 'r_error': res.get(k, {}).get('error')} for k, v in meta.items()]
    pd.DataFrame(rows).to_parquet(out)


def pits(out, pairs_file):
    from snowagent.lab.ingest.profiles import profile_from_observed
    from snowagent.lab.schemas.common import SiteCode
    recs = {}
    for fn in ('data/interim/obs/observed_profiles.jsonl', 'data/lab_jasper/observed_profiles.jsonl'):
        for line in open(fn):
            r = json.loads(line)
            recs.setdefault(r['profile_id'], r)
    prof = {}

    def get(pid):
        if pid not in prof:
            r = recs[pid]
            prof[pid] = truth_r(profile_from_observed(dict(r, site_key=r.get('site_key') or 'other'), SiteCode.BOW))
        return prof[pid]
    P = pd.read_parquet(pairs_file)
    P = P[P.dt <= 14].reset_index(drop=True)
    payload = []
    for i, r in P.iterrows():
        a, b = get(r.fc_pid), get(r.obs_pid)
        if a and b:
            payload.append({'id': str(i), 'ref': b, 'query': a})
    print('pit alignments', len(payload), 'of', len(P), flush=True)
    res = run_r(payload)
    P['sim'] = [res.get(str(i), {}).get('sim') for i in range(len(P))]
    P['sim_rescaled'] = [res.get(str(i), {}).get('sim_rescaled') for i in range(len(P))]
    P.to_parquet(out)


if __name__ == '__main__':
    if sys.argv[1] == 'runs':
        runs(sys.argv[2], sys.argv[3], sys.argv[4:])
    else:
        pits(sys.argv[2], sys.argv[3])
