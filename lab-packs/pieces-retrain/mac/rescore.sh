#!/bin/bash
# From-a-pit scores of finished winners with the site's pit second-opinion rule on (card, 25 Dec line). Same hardness fix, no training.
#   cd <worktree>; PY=.. RUNS="P-1-41 .." NAME=x bash rescore.sh   -> ~/pieces-retrain/rescore/TABLE-<NAME>.parquet
set -euo pipefail
W=${W:-6}; OUT=$HOME/pieces-retrain/rescore; PACK=$HOME/banff-pieces-P/lab-packs/pieces-retrain/mac; export PYTHONPATH=$PWD/src
CFG=config/lab.yaml
for run in ${RUNS:?}; do
  IFS=- read -r SIDE b seed <<< "$run"; R=$OUT/$run; mkdir -p $R; [ -f $R/done ] && continue
  SRC=$HOME/pieces-retrain/runs/$run; [ -f $SRC/done ] || SRC=$HOME/long-retrain/runs/$run; [ -f $SRC/done ]
  cp $SRC/winner-fix.json $SRC/training.json $R/
  $PY - $SRC/winner.json $R/winner.json <<'P'
import json, sys
g = json.load(open(sys.argv[1]))
assert g["genes"]["proc_pit_second"] == "off"
g["genes"].update(proc_pit_second="rgdfmf", proc_pit_second_frac=0.5, proc_pit_second_prob=0.0, proc_pit_second_keep="on")
json.dump(g, open(sys.argv[2], "w"), indent=1)
P
  S=$($PY -c "import json;print(*sorted(s for g in json.load(open('$PACK/../blocks.json'))['blocks']['$b'].values() for s in g))")
  PK=$($PY - $S <<'P'
import sys
from pathlib import Path
from snowagent.lab.benchmark.loader import read_manifest
h = set(sys.argv[1:])
print(*(f"--case-id {d.name}" for d in sorted(Path("data/lab_jasper/benchmark/all/training").iterdir()) if d.is_dir() and read_manifest(d).season in h))
P
)
  export SNOWAGENT_HARDFIX=$R/winner-fix.json
  $PY -m snowagent.cli lab compete --agents $R/winner.json --workers $W --run-id pr2-$run-banff-pits --seed 21 --case-set loso_$(echo $S | tr ' ' '+') --split holdout --config $CFG > $R/score-banff.log 2>&1
  $PY -m snowagent.cli lab compete --agents $R/winner.json --workers $W --run-id pr2-$run-parker-pits --seed 21 --data-root data/lab_jasper --config config/lab_jasper.yaml $PK > $R/score-parker.log 2>&1
  touch $R/done; echo "== $run rescored $(date -u +%T)"
done
PREFIX=pr2 MODES=pits $PY $PACK/table.py $OUT $NAME $RUNS
echo "== all done $NAME"
