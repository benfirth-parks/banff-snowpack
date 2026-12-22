#!/bin/bash
# after training: winner genome, winner hardness refit without the hidden winters, rule-on copy, restore lab.yaml, then scoring
set -euo pipefail
cd /Users/benfirth/banff-snowpack-honest
export PYTHONPATH=$PWD/src
PY=/Users/benfirth/banff-snowpack/.venv/bin/python; P=/Users/benfirth/heldout-d4416; T=data/lab/outputs/training/heldout-recipe-d4416-fold1of1
H=$(python3 -c "import json;print(json.load(open('$T/rounds/r12/leaderboard.json'))['ranked'][0]['genome_hash'])")
cp $T/genomes/$H.json $P/genomes/winner-d4416.json; echo "winner $H"
cmp config/lab.yaml config/lab-heldout.yaml
echo "== winner table $(date -u +%FT%TZ)"
[ -f $P/run/hfx-winner-table.parquet ] || $PY $P/hfx.py $P/genomes/winner-d4416.json table $P/run/hfx-winner-table.parquet --workers 6
echo "== winner fit $(date -u +%FT%TZ)"
$PY $P/hfx.py $P/genomes/winner-d4416.json fit $P/run/hfx-winner-table.parquet --out $P/hardfix-d4416-winner.json --exclude-season 2013-2014 --exclude-season 2016-2017 --exclude-season 2018-2019
python3 -c "import json,sys;e=json.load(open('$P/hardfix-d4416-winner.json'));print('excluded',e['excluded'],'hash',e['genome_hash'][:10]);sys.exit(0 if sorted(e['excluded'])==['2013-2014','2016-2017','2018-2019'] and not set(e['seasons'])&{'2013-2014','2016-2017','2018-2019','2023-2024','2024-2025','2025-2026','2026-2027'} else 1)"
python3 - <<PY
import json
m=json.load(open('config/site_main_model.json')); m=m.get('genome',m)
for src,dst in [('$P/genomes/winner-d4416.json','$P/genomes/winner-d4416-rule-on.json'),('/Users/benfirth/heldout-d8823/genomes/winner-r12-x01.json','$P/genomes/winner-d8823-rule-on.json')]:
    g=json.load(open(src)); g=g.get('genome',g)
    for k in ('proc_pit_second','proc_pit_second_frac','proc_pit_second_prob','proc_pit_second_keep'): g['genes'][k]=m['genes'][k]
    g['label']=(g.get('label') or 'winner')+'-rule-on'; g['origin']='file'
    json.dump(g,open(dst,'w'),indent=1); print('rule-on',dst)
PY
cp $P/run/lab.yaml.orig config/lab.yaml; git diff --quiet -- config/lab.yaml && echo "lab.yaml restored"
S=$P/score; WB=/Users/benfirth/heldout-d8823
echo "== scoring $(date -u +%FT%TZ)"
$S/score.sh C base; $S/score.sh B base
$S/score.sh C win $P/genomes/winner-d4416.json $P/hardfix-d4416-winner.json
$S/score.sh C winon $P/genomes/winner-d4416-rule-on.json $P/hardfix-d4416-winner.json
$S/score.sh B win $WB/genomes/winner-r12-x01.json $WB/hardfix-d8823-winner.json
$S/score.sh B winon $P/genomes/winner-d8823-rule-on.json $WB/hardfix-d8823-winner.json
echo "== analyze $(date -u +%FT%TZ)"
$PY $S/analyze.py
echo "== post done $(date -u +%FT%TZ)"
