#!/bin/bash
# Long retrain (tenth list item 1), unattended and resumable. One chain per side, each in its own worktree and data copy:
#   cd ~/banff-long-W && PY=<venv python> W=<workers> SIDE=W caffeinate -is nohup bash lab-packs/long-retrain/mac/chain.sh > ~/long-retrain/chain-W.log 2>&1 &
#   cd ~/banff-long-B && PY=<venv python> W=<workers> SIDE=B caffeinate -is nohup bash lab-packs/long-retrain/mac/chain.sh > ~/long-retrain/chain-B.log 2>&1 &
# SIDE=W: plain start, the outside-pick recipe's 65 settings free. SIDE=B: eight shelved rules fixed on, April pair and
# new-snow density free (72). 60 rounds of 12, seeds 41-43, both winter blocks. RUNS="1-41" limits it (block-seed).
# No hidden-winter score is printed; do not open one before both chains say "all done".
set -euo pipefail
W=${W:-4}; PY=${PY:-python3}; OUT=${OUT:-$HOME/long-retrain/runs}; mkdir -p "$OUT"
SIDE=${SIDE:?SIDE=W or SIDE=B}; PACK=$PWD/lab-packs/long-retrain/mac
[ "$(basename "$PWD")" = "banff-long-$SIDE" ] || { echo "run from ~/banff-long-$SIDE"; exit 1; }
export PYTHONPATH=$PWD/src; cmp config/lab.yaml config/lab-heldout.yaml
cmp config/lab.yaml lab-packs/long-retrain/config-$SIDE/lab.yaml
seasons() { $PY -c "import json;print(*sorted(s for g in json.load(open('$PACK/../blocks.json'))['blocks']['$1'].values() for s in g))"; }
fitfix() { # genome table out block
  local ex=""; for s in $(seasons $4); do ex="$ex --exclude-season $s"; done
  $PY $PACK/hfx.py $1 fit $2 --out $3 $ex
  $PY - "$3" $(seasons $4) <<'PY'
import json, sys
e = json.load(open(sys.argv[1])); h = set(sys.argv[2:])
bad = set(e["seasons"]) & (h | {"2023-2024", "2024-2025", "2025-2026", "2026-2027"})
print("hardness fix: winters used", len(e["seasons"]), "forbidden", sorted(bad)); sys.exit(1 if bad or set(e["excluded"]) != h else 0)
PY
}
ALL=""; for s in 41 42 43; do for b in 1 2; do ALL="$ALL $b-$s"; done; done
[ -f $OUT/start-table-$SIDE.parquet ] || { $PY $PACK/hfx.py $PACK/start-$SIDE.json table $OUT/tmp-$SIDE.parquet --workers $W; mv $OUT/tmp-$SIDE.parquet $OUT/start-table-$SIDE.parquet; }
for b in 1 2; do [ -f $OUT/start-fix-$SIDE-b$b.json ] || fitfix $PACK/start-$SIDE.json $OUT/start-table-$SIDE.parquet $OUT/start-fix-$SIDE-b$b.json $b; done
for bs in ${RUNS:-$ALL}; do
  b=${bs%-*}; seed=${bs#*-}; run=$SIDE-$b-$seed
  R=$OUT/$run; mkdir -p $R; [ -f $R/done ] && continue
  T=data/lab/outputs/training/lr$SIDE-b$b-s$seed-fold1of1
  echo "== $run train $(date -u +%FT%TZ)"
  SIDE=$SIDE BLOCK=$b SEED=$seed HF=$OUT/start-fix-$SIDE-b$b.json WORKERS=$W $PY $PACK/train.py >> $R/train.log 2>&1
  grep -q "LEAK CHECK parker: [0-9]* training cases, 0 from" $R/train.log
  echo "== $run winner and its hardness fix $(date -u +%FT%TZ)"
  $PY - $T $R <<'PY'
import json, shutil, sys
t, r = sys.argv[1:]; top = json.load(open(f"{t}/rounds/r60/leaderboard.json"))["ranked"][0]
shutil.copy(f"{t}/genomes/{top['genome_hash']}.json", f"{r}/winner.json")
json.dump({"score": 100 * (top.get("composite_exact") or top["composite"]), "genome_hash": top["genome_hash"]}, open(f"{r}/training.json", "w"))
PY
  $PY $PACK/hfx.py $R/winner.json table $R/winner-table.parquet --workers $W >> $R/fix.log 2>&1
  fitfix $R/winner.json $R/winner-table.parquet $R/winner-fix.json $b >> $R/fix.log 2>&1
  echo "== $run scoring $(date -u +%FT%TZ)"
  CS=loso_$(seasons $b | tr ' ' '+')
  PK=$($PY - $(seasons $b) <<'PY'
import sys
from pathlib import Path
from snowagent.lab.benchmark.loader import read_manifest
h = set(sys.argv[1:])
print(*(f"--case-id {d.name}" for d in sorted(Path("data/lab_jasper/benchmark/all/training").iterdir()) if d.is_dir() and read_manifest(d).season in h))
PY
)
  for m in hide pits; do f=""; [ $m = hide ] && f=--hide-pits
    SNOWAGENT_HARDFIX=$R/winner-fix.json $PY -m snowagent.cli lab compete --agents $R/winner.json --workers $W --run-id lr-$run-banff-$m --seed 21 $f --case-set $CS --split holdout --config config/lab.yaml > $R/score-banff-$m.log 2>&1
    SNOWAGENT_HARDFIX=$R/winner-fix.json $PY -m snowagent.cli lab compete --agents $R/winner.json --workers $W --run-id lr-$run-parker-$m --seed 21 $f --data-root data/lab_jasper --config config/lab_jasper.yaml $PK > $R/score-parker-$m.log 2>&1
  done
  touch $R/done; echo "== $run done $(date -u +%FT%TZ)"
done
[ -n "${RUNS:-}" ] && exit 0
$PY $PACK/table.py $OUT $SIDE
echo "== all done $SIDE $(date -u +%FT%TZ)"
