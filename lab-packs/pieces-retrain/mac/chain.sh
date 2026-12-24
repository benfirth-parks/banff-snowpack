#!/bin/bash
# Pieces retrain, unattended and resumable. Run from a worktree of this branch (see launch.sh):
#   PY=<venv python> W=6 RUNS="P-1-41 W-1-44" bash lab-packs/pieces-retrain/mac/chain.sh
# RUNS = side-block-seed. SIDE W: plain start, 65 settings free (the long retrain's W, new random starts). SIDE P: the same 65 free,
# with the eight ADR-680 rules and the Hedstrom new-snow density fixed on. 60 rounds of 12, 3 kept.
# No hidden-winter score goes to the chain log; do not open one before both chains say "all done".
set -euo pipefail
W=${W:-6}; PY=${PY:?}; OUT=${OUT:-$HOME/pieces-retrain/runs}; mkdir -p "$OUT"
NAME=$(basename "$PWD"); PACK=$PWD/lab-packs/pieces-retrain/mac
export PYTHONPATH=$PWD/src; cmp config/lab.yaml config/lab-heldout.yaml; cmp config/lab.yaml $PACK/../config/lab.yaml
seasons() { $PY -c "import json;print(*sorted(s for g in json.load(open('$PACK/../blocks.json'))['blocks']['$1'].values() for s in g))"; }
fitfix() { # genome table out block
  local ex=""; for s in $(seasons $4); do ex="$ex --exclude-season $s"; done
  $PY $PACK/hfx.py $1 fit $2 --out $3.part $ex
  $PY - "$3.part" $(seasons $4) <<'PY'
import json, sys
e = json.load(open(sys.argv[1])); h = set(sys.argv[2:])
bad = set(e["seasons"]) & (h | {"2023-2024", "2024-2025", "2025-2026", "2026-2027"})
print("hardness fix: winters used", len(e["seasons"]), "forbidden", sorted(bad)); sys.exit(1 if bad or set(e["excluded"]) != h else 0)
PY
  mv $3.part $3
}
# start fixes are kept per worktree, so two chains never write the same file
S=$OUT/../starts-$NAME; mkdir -p $S
for bs in ${RUNS:?}; do
  IFS=- read -r SIDE b seed <<< "$bs"; run=$bs; R=$OUT/$run; mkdir -p $R; [ -f $R/done ] && continue
  [ -f $S/table-$SIDE.parquet ] || { $PY $PACK/hfx.py $PACK/start-$SIDE.json table $S/tmp-$SIDE.parquet --workers $W; mv $S/tmp-$SIDE.parquet $S/table-$SIDE.parquet; }
  [ -f $S/fix-$SIDE-b$b.json ] || fitfix $PACK/start-$SIDE.json $S/table-$SIDE.parquet $S/fix-$SIDE-b$b.json $b
  T=data/lab/outputs/training/pr$SIDE-b$b-s$seed-fold1of1
  echo "== $run train $(date -u +%FT%TZ)"
  SIDE=$SIDE BLOCK=$b SEED=$seed HF=$S/fix-$SIDE-b$b.json WORKERS=$W $PY $PACK/train.py >> $R/train.log 2>&1
  grep -q "LEAK CHECK banff: [1-9][0-9]* training cases, 0 from" $R/train.log
  grep -q "LEAK CHECK parker: [1-9][0-9]* training cases, 0 from" $R/train.log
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
    SNOWAGENT_HARDFIX=$R/winner-fix.json $PY -m snowagent.cli lab compete --agents $R/winner.json --workers $W --run-id pr-$run-banff-$m --seed 21 $f --case-set $CS --split holdout --config config/lab.yaml > $R/score-banff-$m.log 2>&1
    SNOWAGENT_HARDFIX=$R/winner-fix.json $PY -m snowagent.cli lab compete --agents $R/winner.json --workers $W --run-id pr-$run-parker-$m --seed 21 $f --data-root data/lab_jasper --config config/lab_jasper.yaml $PK > $R/score-parker-$m.log 2>&1
  done
  touch $R/done; echo "== $run done $(date -u +%FT%TZ)"
done
[ -n "${NOTABLE:-}" ] || $PY $PACK/table.py $OUT $NAME ${RUNS}
echo "== all done $NAME $(date -u +%FT%TZ)"
