#!/usr/bin/env bash
# Dress rehearsal of the spring retrain (ADR-291, owner card "Two steps, then new blind", 2026-12-22): a past winter
# plays this winter's part, end to end, on the cloud or the Mac, so broken steps show up now and not in July 2027.
#   OUT=/path/to/report SEASON=2025-2026 bash scripts/spring_rehearsal.sh       (resumable: rerun the same command)
# Steps (the plan's 4 to 11): close the winter's pit set; score the "frozen" model (today's main model) against
# standard SNOWPACK on its Banff cases and give the ADR-271 verdict; leak checks; baselines; step-one retrain with the
# winter kept out (SNOWAGENT_REHEARSAL_BLIND, which can only keep more winters out) and the locked winters in
# training; one look at the winter; a small random-winter check; step-two retrain with the winter in; hardness refit.
# ROUNDS/POP are small by default: the rehearsal tests the plumbing, not the model. Spring uses the recipe's 12x12.
# The live blind winter (training.loop.BLIND_FROM) is never read: every step runs on winters before it.
# Research and decision support only, not an avalanche forecast.
set -uo pipefail
cd "$(dirname "$0")/.."
source .venv/bin/activate
S=${SEASON:-2025-2026}
O=${OUT:?set OUT to a report folder}
W=${W:-4}
ROUNDS=${ROUNDS:-4}
POP=${POP:-8}
SEED=${SEED:-31}
TAG=${TAG:-reh-${S%%-*}}
PLOTS=${PLOTS:-BOW,GOAT,SIMP}
J="--data-root data/lab_jasper --config config/lab_jasper.yaml"
PERSIST=${PERSIST:-}
mkdir -p "$O/genomes" "$O/scores"
LOG=$O/steps.log
unset SNOWAGENT_REHEARSAL_BLIND SNOWAGENT_HARDFIX SNOWAGENT_HARDFIT_GENOME

isdone() { grep -qx "$1" "$O/done" 2>/dev/null; }
step() {
  local name=$1; shift
  isdone "$name" && { echo "skip $name (done)"; return 0; }
  local t0; t0=$(date +%s)
  echo "== $name start $(date -u +%FT%TZ)" | tee -a "$LOG"
  if "$@"; then
    echo "$name" >> "$O/done"
    echo "== $name done $(( ($(date +%s) - t0) / 60 )) min" | tee -a "$LOG"
  else
    echo "== $name FAILED after $(( ($(date +%s) - t0) / 60 )) min" | tee -a "$LOG"; exit 1
  fi
}
ids() { sed 's/^/--case-id /' "$1" | tr '\n' ' '; }
compete() {  # compete RUN_ID IDS_FILE [extra args...]: skips a finished run
  local id=$1 f=$2; shift 2
  [ -s "$f" ] || { echo "no cases in $f: $id skipped" | tee -a "$LOG"; return 0; }  # never "every case"
  [ -f "data/lab/outputs/competitions/$id/scores.parquet" ] && [ "${AREA:-banff}" = banff ] && return 0
  [ -f "data/lab_jasper/outputs/competitions/$id/scores.parquet" ] && [ "${AREA:-banff}" = parker ] && return 0
  # shellcheck disable=SC2046
  snowagent lab compete --workers "$W" --run-id "$id" $(ids "$f") "$@" > "$O/scores/$id.log" 2>&1
}
winner() {  # winner RUN_ID OUT.json: the last round's top agent
  python - "$1" "$2" <<'PY'
import json, sys
from pathlib import Path
from snowagent.lab.schemas.genome import AgentGenome
from snowagent.lab.training.loop import load_round
rd = Path("data/lab/outputs/training") / sys.argv[1]
last = max(int(p.name[1:]) for p in (rd / "rounds").glob("r[0-9]*") if (p / "leaderboard.json").is_file())
r = load_round(rd, last)
top = r["leaderboard"]["ranked"][0]
g = next(AgentGenome.model_validate(x["genome"]) for x in r["population"]
         if AgentGenome.model_validate(x["genome"]).genome_hash == top["genome_hash"])
d = g.model_dump(mode="json")
Path(sys.argv[2]).write_text(json.dumps({"name": f"{sys.argv[1]}-winner", "genome": d}, indent=1))
print("winner", top["genome_hash"][:10], "round", last, "composite", top.get("composite"))
PY
}
seasons_of() {  # seasons_of RUN_ID: the run's training winters
  python -c "import json; p=json.load(open('data/lab/outputs/training/$1/run.json'))['plan']; print(' '.join(p['seasons']))"
}

python -c "import json; d=json.load(open('config/site_main_model.json')); json.dump(d, open('$O/genomes/main.json','w'), indent=1)"
MAIN=$O/genomes/main.json

# 4. close the winter: pit fingerprints, then verify nothing moved
step close bash -c "snowagent lab spring close --season $S --out-dir $O/close && snowagent lab spring verify --season $S --out-dir $O/close > $O/close/verify.json"

# case lists: the winter's Banff cases (blind test: next pit and 72 h, with pits) and Parker cases
step ids bash -c "python scripts/spring_tools.py case-ids --season $S --plots $PLOTS --types next_pit,forecast_h72 > $O/ids-banff.txt && python scripts/spring_tools.py case-ids --season $S --data-root data/lab_jasper > $O/ids-parker.txt && wc -l $O/ids-*.txt"

# 5. official verdict (rehearsal): frozen = today's main model, standard = plain SNOWPACK, ADR-271 pass mark
official() {
  compete "$TAG-official" "$O/ids-banff.txt" --agents "$MAIN" --agents snowpack || return 1
  local rd=data/lab/outputs/competitions/$TAG-official
  python scripts/spring_tools.py store "$rd" "$O/official/scores.jsonl" --role snowpack=standard \
    --role process_settle=frozen || return 1
  python scripts/spring_tools.py published "$rd" "$O/official/published.csv" --role snowpack=standard \
    --role process_settle=frozen || echo "published measure skipped" | tee -a "$LOG"
  local pub=""; [ -s "$O/official/published.csv" ] && pub="--published $O/official/published.csv"
  # shellcheck disable=SC2086
  snowagent lab spring blind-final --season "$S" --entry frozen --store "$O/official/scores.jsonl" $pub --rehearsal \
    --out "$O/official" | tee "$O/official/verdict.txt"
}
mkdir -p "$O/official"
step official official

# 6. leak checks on every built case
step leak bash -c "snowagent lab check-leakage > $O/leak.txt 2>&1; tail -5 $O/leak.txt"

# 7. baselines on the winter, before any retrain: main, best standard SNOWPACK, copy-the-last-pit (with pits)
baseline() {
  local A=(--agents "$MAIN" --agents snowpack-era5-fix)
  [ -n "$PERSIST" ] && A+=(--agents "$PERSIST")
  compete "$TAG-base-banff-pits" "$O/ids-banff.txt" "${A[@]}" || return 1
  compete "$TAG-base-banff-hide" "$O/ids-banff.txt" --agents "$MAIN" --agents snowpack-era5-fix --hide-pits || return 1
  # shellcheck disable=SC2086
  AREA=parker compete "$TAG-base-parker-pits" "$O/ids-parker.txt" $J --agents "$MAIN" --agents snowpack-era5-fix
}
step baseline baseline

# 8. step-one retrain: the winter kept out, the locked winters in training (--locked-seasons 0)
TRAIN=(--initial "$MAIN" --locked-seasons 0 --case-types forecast_h72 --hide-pits --train-area jasper
       --stop-when-flat 0 --rounds "$ROUNDS" --population "$POP" --survivors 3 --seed "$SEED" --workers "$W")
step1() {
  SNOWAGENT_REHEARSAL_BLIND=$S snowagent lab train --run-id "$TAG-step1" "${TRAIN[@]}" > "$O/step1.log" 2>&1 || return 1
  local seen; seen=$(seasons_of "$TAG-step1")
  echo "step1 winters: $seen" | tee -a "$LOG"
  case " $seen " in *" $S "*) echo "LEAK: $S trained in step one" | tee -a "$LOG"; return 1 ;; esac
  winner "$TAG-step1" "$O/genomes/step1-winner.json"
}
step step1 step1

# 9. one look at the winter: step-one winner vs main vs best standard SNOWPACK
look() {
  local G=$O/genomes/step1-winner.json
  compete "$TAG-look-banff-pits" "$O/ids-banff.txt" --agents "$G" --agents "$MAIN" --agents snowpack-era5-fix || return 1
  compete "$TAG-look-banff-hide" "$O/ids-banff.txt" --agents "$G" --agents "$MAIN" --agents snowpack-era5-fix --hide-pits
}
step look look

# 10. promotion check, small: one random winter, retrained from the run's start (plumbing only)
step check bash -c "SNOWAGENT_REHEARSAL_BLIND=$S snowagent lab check-loso --genome $TAG-step1/$ROUNDS/1 --random-winters 1 --draw-seed 7 --include-locked --rounds 2 --population 6 --workers $W --check-id $TAG-check > $O/check.log 2>&1; tail -20 $O/check.log"

# 11. step-two retrain: the winter in, same recipe and seed, nothing re-picked; then the hardness refit
step2() {
  snowagent lab train --run-id "$TAG-step2" "${TRAIN[@]}" > "$O/step2.log" 2>&1 || return 1
  local seen; seen=$(seasons_of "$TAG-step2")
  echo "step2 winters: $seen" | tee -a "$LOG"
  case " $seen " in *" $S "*) ;; *) echo "MISSING: $S not trained in step two" | tee -a "$LOG"; return 1 ;; esac
  winner "$TAG-step2" "$O/genomes/step2-winner.json"
}
step step2 step2
step refit bash -c "SNOWAGENT_HARDFIT_GENOME=$O/genomes/step2-winner.json python scripts/fit_hardness_fix.py table $O/hf-table.parquet --workers $W && SNOWAGENT_HARDFIT_GENOME=$O/genomes/step2-winner.json python scripts/fit_hardness_fix.py fit $O/hf-table.parquet --out $O/hardfix-step2.json"
echo "REHEARSAL_DONE $(date -u +%FT%TZ)" | tee -a "$LOG"
