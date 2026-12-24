#!/bin/bash
# The spring retrain rehearsal, unattended and resumable: caffeinate -is nohup $PACK/mac/chain.sh > ~/spring-rehearsal/chain.log 2>&1 &
# Run from the ~/banff-spring-rehearsal worktree (its own data copy; prepare.py done). No score is printed before the end.
set -euo pipefail
PACK=$(cd "$(dirname "$0")" && pwd); W=${W:-6}; PY=${PY:-python}; OUT=${OUT:-$HOME/spring-rehearsal/runs}
export PYTHONPATH=$PWD/src; mkdir -p "$OUT"
cmp config/lab.yaml config/lab-heldout.yaml
seasons() { python3 -c "import json;print(*sorted(s for g in json.load(open('$PACK/../blocks.json'))['blocks']['$1'].values() for s in g))"; }
fitfix() { # genome table out block
  local ex=""; for s in $(seasons $4); do ex="$ex --exclude-season $s"; done
  $PY $PACK/hfx.py $1 fit $2 --out $3 $ex
  python3 - "$3" $(seasons $4) <<'PY'
import json, sys
e = json.load(open(sys.argv[1])); h = set(sys.argv[2:])
bad = set(e["seasons"]) & (h | {"2023-2024", "2024-2025", "2025-2026", "2026-2027"})
print("hardness fix: winters used", len(e["seasons"]), "forbidden", sorted(bad)); sys.exit(1 if bad or set(e["excluded"]) != h else 0)
PY
}
[ -f $OUT/start-table.parquet ] || { $PY $PACK/hfx.py $PACK/main-start.json table $OUT/tmp-start.parquet --workers $W; mv $OUT/tmp-start.parquet $OUT/start-table.parquet; }
for b in 1 2; do [ -f $OUT/start-fix-b$b.json ] || fitfix $PACK/main-start.json $OUT/start-table.parquet $OUT/start-fix-b$b.json $b; done
for run in ${ONLY:-1-0 2-0 $(python3 -c "import json;print(*json.load(open('$PACK/../blocks.json'))['run_order'])")}; do
  b=${run%-*}; seed=${run#*-}; R=$OUT/$run; mkdir -p $R; [ -f $R/done ] && continue
  if [ $seed = 0 ]; then  # today's main model itself, with its hardness fix refitted without the block's winters
    cp $PACK/main-start.json $R/winner.json; cp $OUT/start-fix-b$b.json $R/winner-fix.json
  else
  T=data/lab/outputs/training/springreh-b$b-s$seed-fold1of1
  echo "== $run train $(date -u +%FT%TZ)"
  BLOCK=$b SEED=$seed HF=$OUT/start-fix-b$b.json WORKERS=$W $PY $PACK/train.py >> $R/train.log 2>&1
  grep -q "LEAK CHECK banff: [0-9]* training cases, 0 from" $R/train.log
  grep -q "LEAK CHECK parker: [0-9]* training cases, 0 from" $R/train.log
  echo "== $run winner and its hardness fix $(date -u +%FT%TZ)"
  python3 - $T $R <<'PY'
import json, shutil, sys
t, r = sys.argv[1:]; top = json.load(open(f"{t}/rounds/r12/leaderboard.json"))["ranked"][0]
shutil.copy(f"{t}/genomes/{top['genome_hash']}.json", f"{r}/winner.json")
json.dump({"score": 100 * (top.get("composite_exact") or top["composite"]), "genome_hash": top["genome_hash"]}, open(f"{r}/training.json", "w"))
PY
  $PY $PACK/hfx.py $R/winner.json table $R/winner-table.parquet --workers $W >> $R/fix.log 2>&1
  fitfix $R/winner.json $R/winner-table.parquet $R/winner-fix.json $b
  fi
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
    SNOWAGENT_HARDFIX=$R/winner-fix.json $PY -m snowagent.cli lab compete --agents $R/winner.json --workers $W --run-id sr-$run-banff-$m --seed 21 $f --case-set $CS --split holdout --config config/lab.yaml > $R/score-banff-$m.log 2>&1
    SNOWAGENT_HARDFIX=$R/winner-fix.json $PY -m snowagent.cli lab compete --agents $R/winner.json --workers $W --run-id sr-$run-parker-$m --seed 21 $f --data-root data/lab_jasper --config config/lab_jasper.yaml $PK > $R/score-parker-$m.log 2>&1
  done
  touch $R/done; echo "== $run done $(date -u +%FT%TZ)"
done
[ -n "${ONLY:-}" ] && exit 0
$PY $PACK/table.py $OUT && $PY $PACK/../judge.py $OUT | tee $OUT/RESULT.txt
echo "== all done $(date -u +%FT%TZ)"
# Results only (settings, scores, times; no logs, pit files or names) to this test's own branch
RES=lab-packs/spring-rehearsal/results; rm -rf $RES; mkdir -p $RES; cp $OUT/TABLE.parquet $OUT/TRAINING.csv $OUT/RESULT.txt $RES/
for r in $OUT/[12]-*; do n=$(basename $r); mkdir -p $RES/$n; for f in winner.json winner-fix.json training.json; do [ ! -f $r/$f ] || cp $r/$f $RES/$n/; done; done
grep '^== \|^hardness fix' ${LOG:-$HOME/spring-rehearsal/chain.log} > $RES/times.txt || true
git add -f $RES && git commit -q -m "Spring retrain rehearsal: Mac results (not for main)" -- $RES
for i in 1 2 3 4; do git push origin HEAD:claude/project-thread-ivxamx && echo "== pushed" && break; sleep $((i * 15)); done
