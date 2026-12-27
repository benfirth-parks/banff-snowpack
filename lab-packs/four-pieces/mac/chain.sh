#!/bin/bash
# Four-pieces retrain, unattended and resumable. PY=.. W=6 RUNS="Q-1-41 .." bash lab-packs/four-pieces/mac/chain.sh  (from a worktree)
# RUNS = arm-block-seed. Q: trained here with all four pieces on. W0, WS, PS: no training; the finished W or P winner of the same block and
# start, as trained (W0) or with all four pieces switched on (WS, PS). Every arm: hardness fix refitted, second-opinion rule on.
# No hidden-winter score goes to this log; do not open one before both chains say "all done".
set -euo pipefail
W=${W:-6}; PY=${PY:?}; BASE=${BASE:-$HOME/four-pieces}; OUT=$BASE/runs; mkdir -p "$OUT"
NAME=$(basename "$PWD"); PACK=$PWD/lab-packs/four-pieces/mac; IN=$BASE/inputs-${NAME##*-}
export PYTHONPATH=$PWD/src SNOWAGENT_BLEND_FOLDS=$IN/folds.json SNOWAGENT_BLEND_CACHE=$IN/blend-cache OMP_NUM_THREADS=1 OPENBLAS_NUM_THREADS=1 VECLIB_MAXIMUM_THREADS=1
cmp config/lab.yaml config/lab-heldout.yaml; cmp config/lab.yaml $PACK/../config/lab.yaml; [ -f $IN/odds-b2.json ]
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
S=$BASE/starts-$NAME; mkdir -p $S
for bs in ${RUNS:?}; do
  IFS=- read -r SIDE b seed <<< "$bs"; run=$bs; R=$OUT/$run; mkdir -p $R; [ -f $R/done ] && continue
  export SNOWAGENT_LAYER_ODDS=$IN/odds-b$b.json; unset SNOWAGENT_HARDFIX
  if [[ $SIDE == [QHNP] ]]; then  # N: new drawing (v1-cuts), 65 settings free; P: the same with 22 free
    if [ $SIDE = H ]; then grep -q "^HEAT_LW_WM2, HEAT_SW = 20.9, 0.84" src/snowagent/lab/agents/column.py; else ! grep -q "^HEAT_" src/snowagent/lab/agents/column.py; fi
    [ -f $S/fix-$SIDE-b$b.json ] || { $PY $PACK/hfx.py $PACK/start-$SIDE.json table $S/table-$SIDE-b$b.parquet --workers $W; fitfix $PACK/start-$SIDE.json $S/table-$SIDE-b$b.parquet $S/fix-$SIDE-b$b.json $b; }
    T=data/lab/outputs/training/${TAG:-fp}$SIDE-b$b-s$seed-fold1of1
    echo "== $run train $(date -u +%FT%TZ)"
    SIDE=$SIDE BLOCK=$b SEED=$seed HF=$S/fix-$SIDE-b$b.json WORKERS=$W $PY $PACK/train.py >> $R/train.log 2>&1
    grep -q "LEAK CHECK banff: [1-9][0-9]* training cases, 0 from" $R/train.log
    grep -q "LEAK CHECK parker: [1-9][0-9]* training cases, 0 from" $R/train.log
    $PY - $T $R <<'PY'
import json, shutil, sys
from pathlib import Path
t, r = sys.argv[1:]; rounds = sorted(Path(t, "rounds").glob("r*/leaderboard.json")); top = json.loads(rounds[-1].read_text())["ranked"][0]
shutil.copy(f"{t}/genomes/{top['genome_hash']}.json", f"{r}/winner.json")
json.dump({"score": 100 * (top.get("composite_exact") or top["composite"]), "genome_hash": top["genome_hash"], "rounds": len(rounds)}, open(f"{r}/training.json", "w"))
PY
  elif [ $SIDE = SH ]; then  # a finished Q training, read with the weather put right (the code here), no new training
    [ -f $OUT/Q-$b-$seed/done ]; cp $OUT/Q-$b-$seed/{training,winner}.json $R/
  elif [[ $SIDE == R* ]]; then  # R12, R30: the leader of a finished Q training after that many rounds (no new training)
    T=$(ls -d $HOME/banff-four-[AB]/data/lab/outputs/training/fpQ-b$b-s$seed-fold1of1); [ -f $OUT/Q-$b-$seed/done ]
    $PY - $T $R ${SIDE#R} <<'PY'
import json, shutil, sys
t, r, n = sys.argv[1:]; top = json.load(open(f"{t}/rounds/r{int(n):02d}/leaderboard.json"))["ranked"][0]
shutil.copy(f"{t}/genomes/{top['genome_hash']}.json", f"{r}/winner.json")
json.dump({"score": 100 * (top.get("composite_exact") or top["composite"]), "genome_hash": top["genome_hash"], "rounds": int(n)}, open(f"{r}/training.json", "w"))
PY
  else
    o=${SIDE:0:1}-$b-$seed; SRC=$HOME/pieces-retrain/runs/$o; [ -f $SRC/done ] || SRC=$HOME/long-retrain/runs/$o; [ -f $SRC/done ]
    cp $SRC/training.json $R/; $PY $PACK/switch.py $SRC/winner.json $R/winner.json $SIDE
  fi
  echo "== $run hardness fix $(date -u +%FT%TZ)"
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
  export SNOWAGENT_HARDFIX=$R/winner-fix.json
  for m in hide pits; do f=""; [ $m = hide ] && f=--hide-pits
    $PY -m snowagent.cli lab compete --agents $R/winner.json --workers $W --run-id fp-$run-banff-$m --seed 21 $f --case-set $CS --split holdout --config config/lab.yaml > $R/score-banff-$m.log 2>&1
    $PY -m snowagent.cli lab compete --agents $R/winner.json --workers $W --run-id fp-$run-parker-$m --seed 21 $f --data-root data/lab_jasper --config config/lab_jasper.yaml $PK > $R/score-parker-$m.log 2>&1
  done
  $PY - $run <<'PY'
import sys
import pandas as pd
n = bad = 0
for a, r in (("banff", "data/lab"), ("parker", "data/lab_jasper")):
    for m in ("hide", "pits"):
        s = pd.read_parquet(f"{r}/outputs/competitions/fp-{sys.argv[1]}-{a}-{m}/scores.parquet"); n += len(s); bad += int((s.status == "error").sum())
print("forecasts", n, "errors", bad); sys.exit(1 if bad or not n else 0)
PY
  touch $R/done; echo "== $run done $(date -u +%FT%TZ)"
done
[ -n "${NOTABLE:-}" ] || PREFIX=fp $PY $PACK/table.py $OUT ${TABLE:-$NAME} ${RUNS}
echo "== all done $NAME $(date -u +%FT%TZ)"
