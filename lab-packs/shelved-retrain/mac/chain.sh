#!/bin/bash
# Stage 2 of the shelved-rules retrain, unattended and resumable:
#   PY=<venv python> caffeinate -is nohup bash chain.sh > ~/shelved-retrain/chain.log 2>&1 &
# First O-1-41, which must come out the same as the stored outside-pick run 1-41; otherwise the chain stops there.
# RUNS="P-1-41 R-1-41" limits it. No hidden-winter score is printed; do not open one before all runs are done.
set -euo pipefail
W=${W:-6}; PY=${PY:-python3}; OUT=${OUT:-$HOME/shelved-retrain/runs}; mkdir -p "$OUT"
OP=$HOME/banff-shelved-OP; RR=$HOME/banff-shelved-R; PACK=$OP/lab-packs/shelved-retrain/mac
OLD=${OLD:-$HOME/outside-pick/runs/1-41}
ALL="O-1-41"; for s in 41 42 43 44 45 46; do for b in 1 2; do ALL="$ALL P-$b-$s R-$b-$s"; done; done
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
for run in ${RUNS:-$ALL}; do
  IFS=- read -r side b seed <<< "$run"
  if [ $side = R ]; then cd "$RR"; else cd "$OP"; fi
  export PYTHONPATH=$PWD/src; cmp config/lab.yaml config/lab-heldout.yaml
  R=$OUT/$run; mkdir -p $R; [ -f $R/done ] && continue
  [ -f $OUT/start-table-$side.parquet ] || { $PY $PACK/hfx.py $PACK/start-$side.json table $OUT/tmp-$side.parquet --workers $W; mv $OUT/tmp-$side.parquet $OUT/start-table-$side.parquet; }
  [ -f $OUT/start-fix-$side-b$b.json ] || fitfix $PACK/start-$side.json $OUT/start-table-$side.parquet $OUT/start-fix-$side-b$b.json $b
  T=data/lab/outputs/training/rs$side-b$b-s$seed-fold1of1
  echo "== $run train $(date -u +%FT%TZ)"
  SIDE=$side BLOCK=$b SEED=$seed HF=$OUT/start-fix-$side-b$b.json WORKERS=$W $PY $PACK/train2.py >> $R/train.log 2>&1
  grep -q "LEAK CHECK parker: [0-9]* training cases, 0 from" $R/train.log
  echo "== $run winner and its hardness fix $(date -u +%FT%TZ)"
  $PY - $T $R <<'PY'
import json, shutil, sys
t, r = sys.argv[1:]; top = json.load(open(f"{t}/rounds/r12/leaderboard.json"))["ranked"][0]
shutil.copy(f"{t}/genomes/{top['genome_hash']}.json", f"{r}/winner.json")
json.dump({"score": 100 * (top.get("composite_exact") or top["composite"]), "genome_hash": top["genome_hash"]}, open(f"{r}/training.json", "w"))
PY
  if [ $side = O ]; then $PY - $R $OLD <<'PY'
import json, sys
def load(p, f): return json.load(open(f"{p}/{f}"))
a, b = (load(p, "winner.json") for p in sys.argv[1:]); a, b = a.get("genome", a)["genes"], b.get("genome", b)["genes"]
diff = {k: (a.get(k), v) for k, v in b.items() if a.get(k) != v}
s = [load(p, "training.json")["score"] for p in sys.argv[1:]]
print("REPRODUCTION: genes that differ", diff, "training score same", abs(s[0] - s[1]) < 1e-9)
sys.exit(1 if diff or abs(s[0] - s[1]) >= 1e-9 else 0)
PY
  fi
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
    SNOWAGENT_HARDFIX=$R/winner-fix.json $PY -m snowagent.cli lab compete --agents $R/winner.json --workers $W --run-id rs-$run-banff-$m --seed 21 $f --case-set $CS --split holdout --config config/lab.yaml > $R/score-banff-$m.log 2>&1
    SNOWAGENT_HARDFIX=$R/winner-fix.json $PY -m snowagent.cli lab compete --agents $R/winner.json --workers $W --run-id rs-$run-parker-$m --seed 21 $f --data-root data/lab_jasper --config config/lab_jasper.yaml $PK > $R/score-parker-$m.log 2>&1
  done
  touch $R/done; echo "== $run done $(date -u +%FT%TZ)"
done
[ -n "${RUNS:-}" ] && exit 0
cd "$OP"; export PYTHONPATH=$PWD/src; $PY $PACK/table.py $OUT
echo "== all done $(date -u +%FT%TZ)"
