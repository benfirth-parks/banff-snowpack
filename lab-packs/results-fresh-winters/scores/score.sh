#!/bin/bash
# usage: score.sh SET(B|C) KIND(base|win|winon) [GENOME.json HARDFIX.json]
# base: main, SNOWPACK, best SNOWPACK (+ copy-last-pit in pit mode), site fix, current main configs.
# win: GENOME under the held-out configs with HARDFIX, both modes. winon: GENOME with the pit second-opinion rule on, pit mode only.
set -uo pipefail
cd /Users/benfirth/banff-snowpack-honest
export PYTHONPATH=$PWD/src
PY=/Users/benfirth/banff-snowpack/.venv/bin/python; S=/Users/benfirth/heldout-d4416/score; W=${W:-6}
SET=$1; KIND=$2
[ $SET = C ] && CS=loso_2013-2014+2016-2017+2018-2019 || CS=loso_2009-2010+2017-2018+2021-2022
PK=$(sed 's/^/--case-id /' $S/parker-$SET-ids.txt | tr '\n' ' ')
modes="pits hide"
if [ $KIND = base ]; then unset SNOWAGENT_HARDFIX; CMD="$PY -m snowagent.cli lab compete"; CB=config/lab.yaml; CJ=config/lab_jasper.yaml
  cmp -s config/lab.yaml config/lab-heldout.yaml && { echo "lab.yaml is still the held-out copy"; exit 1; }
else export SNOWAGENT_HARDFIX=$4; CMD="$PY /Users/benfirth/heldout-d8823/compete_heldout.py"; CB=config/lab-heldout.yaml; CJ=config/lab_jasper-heldout.yaml
  [ $KIND = winon ] && modes=pits; fi
for m in $modes; do f=""; [ $m = hide ] && f=--hide-pits
 if [ $KIND = base ]; then A="--agents config/site_main_model.json --agents snowpack --agents snowpack-era5-fix"; [ $m = pits ] && A="$A --agents persistence"; else A="--agents $3"; fi
 for area in banff parker; do id=d4416-$SET-$KIND-$area-$m
  grep -q "^$id exit 0" $S/score.done 2>/dev/null && continue
  if [ $area = banff ]; then X="--case-set $CS --split holdout --config $CB"; else X="--data-root data/lab_jasper --config $CJ $PK"; fi
  T0=$(date +%s); $CMD $A --workers $W --run-id $id --seed 21 $f $X > $S/$id.log 2>&1
  echo "$id exit $? $(( ($(date +%s)-T0)/60 )) min $(date -u +%H:%M)" | tee -a $S/score.done; done; done
