#!/bin/bash
# usage: run_set.sh C|B     One whole Banff-only run for a hidden-winter set: fix, train, winner fix, scoring.
# Paths follow the baseline runs (results/logs/run_all.sh, post.sh, score.sh of fresh-hidden-winters-2026-12-22);
# adjust the five marked lines if the Mac's folders differ. Needs config/lab.yaml = lab-heldout.yaml copy while it
# trains and scores (restore it afterwards as the baseline's post.sh does).
set -euo pipefail
SET=$1
cd /Users/benfirth/banff-snowpack-honest
export PYTHONPATH=$PWD/src
PY=/Users/benfirth/banff-snowpack/.venv/bin/python
BO=${BO:-/Users/benfirth/banff-only}                     # this pack on the Mac            (adjust)
S=/Users/benfirth/heldout-d4416/score                    # parker-<SET>-ids.txt live here   (adjust)
CMP=/Users/benfirth/heldout-d8823/compete_heldout.py     # compete under held-out configs   (adjust)
if [ $SET = C ]; then D=4416; BASE=/Users/benfirth/heldout-d4416; TAB=$BASE/run/hfx-table.parquet        # (adjust)
  EX="2013-2014 2016-2017 2018-2019"; CS=loso_2013-2014+2016-2017+2018-2019; CTRL=$BASE/genomes/winner-d4416.json; CTRLHF=$BASE/hardfix-d4416-winner.json
else D=8823; BASE=/Users/benfirth/heldout-d8823; TAB=$BASE/hfx-table.parquet                             # (adjust)
  EX="2009-2010 2017-2018 2021-2022"; CS=loso_2009-2010+2017-2018+2021-2022; CTRL=$BASE/genomes/winner-r12-x01.json; CTRLHF=$BASE/hardfix-d8823-winner.json; fi
R=$BO/run-d$D; mkdir -p $R; ID=banffonly-d$D; T=data/lab/outputs/training/$ID-fold1of1
EXA=$(for s in $EX; do printf -- "--exclude-season %s " $s; done)
cmp config/lab.yaml config/lab-heldout.yaml
chk() { python3 -c "import json,sys;e=json.load(open('$1'));print('excluded',e['excluded'],'seasons',len(e['seasons']));sys.exit(0 if sorted(e['excluded'])==sorted('$EX'.split()) and not set(e['seasons'])&(set('$EX'.split())|{'2023-2024','2024-2025','2025-2026','2026-2027'}) else 1)"; }

echo "== start fix, Banff pits only $(date -u +%FT%TZ)"
$PY $BO/banff_rows.py $TAB $R/hfx-table-banff.parquet
$PY $BASE/hfx.py $BASE/genomes/plain-start.json fit $R/hfx-table-banff.parquet --out $R/hardfix-start-banff.json $EXA
chk $R/hardfix-start-banff.json

echo "== train $(date -u +%FT%TZ)"
BASE=$BASE HF=$R/hardfix-start-banff.json CHECK_ID=$ID WORKERS=${W:-6} $PY $BO/train_banff_only.py 2>&1 | tee -a $R/train.log
grep -q "train_area None" $R/train.log

echo "== winner $(date -u +%FT%TZ)"
H=$(python3 -c "import json;print(json.load(open('$T/rounds/r12/leaderboard.json'))['ranked'][0]['genome_hash'])")
cp $T/genomes/$H.json $R/winner.json; echo "winner $H"
for r in $(ls $T/rounds); do cp $T/rounds/$r/leaderboard.json $R/leaderboard-$r.json; done
[ -f $R/hfx-winner-table.parquet ] || $PY $BASE/hfx.py $R/winner.json table $R/hfx-winner-table.parquet --workers ${W:-6}
$PY $BO/banff_rows.py $R/hfx-winner-table.parquet $R/hfx-winner-table-banff.parquet
$PY $BASE/hfx.py $R/winner.json fit $R/hfx-winner-table-banff.parquet --out $R/hardfix-winner-banff.json $EXA; chk $R/hardfix-winner-banff.json
$PY $BASE/hfx.py $R/winner.json fit $R/hfx-winner-table.parquet --out $R/hardfix-winner-usual.json $EXA; chk $R/hardfix-winner-usual.json

echo "== scoring $(date -u +%FT%TZ)"
PK=$(sed 's/^/--case-id /' $S/parker-$SET-ids.txt | tr '\n' ' ')
score() {  # KIND GENOME HARDFIX : both modes, Banff hidden winters and the set's Parker forecasts
  for m in pits hide; do f=""; [ $m = hide ] && f=--hide-pits
    for area in banff parker; do id=bo-$SET-$1-$area-$m
      grep -q "^$id exit 0" $R/score.done 2>/dev/null && continue
      if [ $area = banff ]; then X="--case-set $CS --split holdout --config config/lab-heldout.yaml"; else X="--data-root data/lab_jasper --config config/lab_jasper-heldout.yaml $PK"; fi
      T0=$(date +%s); rc=0; SNOWAGENT_HARDFIX=$3 $PY $CMP --agents $2 --workers ${W:-6} --run-id $id --seed 21 $f $X > $R/$id.log 2>&1 || rc=$?
      echo "$id exit $rc $(( ($(date +%s)-T0)/60 )) min $(date -u +%H:%M)" | tee -a $R/score.done; done; done; }
score new   $R/winner.json $R/hardfix-winner-banff.json    # the judged one
score newuf $R/winner.json $R/hardfix-winner-usual.json    # shown: same winner, usual fix
score ctrl  $CTRL $CTRLHF                                  # control rescored beside it
echo "== done $(date -u +%FT%TZ)   send back: $R (winner.json, hardfix-*.json, leaderboard-*.json, train.log, score.done) and the per-forecast score tables of the 12 runs bo-$SET-* (as for d4416-*), plus Herla on them"
