#!/bin/bash
# Once. Two worktrees of this branch, ~/banff-long-W (without) and ~/banff-long-B (bundle), each with its own copy-on-write
# data. The pits are rebuilt once in W with the corrected pit reading (PR 308, ADR-775), then B's data is copied from W, so
# both sides train and score on one identical set of pits. Weather is kept as in ~/banff-outside-pick (corrected lab wind).
# Touches no other checkout except `git fetch` and `git worktree add` in ~/banff-snowpack. Never `pip install -e`.
#   PY=<venv python> PROFILES=<raw pit upload folder, read only> bash setup.sh
set -euo pipefail
REPO=${REPO:-$HOME/banff-snowpack}; SRC=${SRC:-$HOME/banff-outside-pick/data}; B=claude/project-thread-fz3tft
PY=${PY:-python3}; PROFILES=${PROFILES:-$REPO/profiles}
[ -d "$PROFILES" ] || { echo "no raw pit folder at $PROFILES (set PROFILES)"; exit 1; }
[ -e "$SRC/lab/benchmark" ] && [ -e "$SRC/lab_jasper/benchmark" ] || { echo "no built cases in $SRC"; exit 1; }
git -C "$REPO" fetch origin $B; H=$(git -C "$REPO" rev-parse FETCH_HEAD)
for s in W B; do D=$HOME/banff-long-$s; [ -d "$D" ] || git -C "$REPO" worktree add --detach "$D" "$H"; git -C "$D" checkout -q -f --detach "$H"
  cp "$D/lab-packs/long-retrain/config-$s/lab.yaml" "$D/config/lab.yaml"; cp "$D/config/lab.yaml" "$D/config/lab-heldout.yaml"; done
cp "$HOME/banff-long-B/lab-packs/long-retrain/config-B/site_main_model.json" "$HOME/banff-long-B/config/site_main_model.json"
WD=$HOME/banff-long-W; mkdir -p $HOME/long-retrain
if [ ! -f "$WD/data/.pits-rebuilt" ]; then
  rm -rf "$WD/data/lab" "$WD/data/lab_jasper"; mkdir -p "$WD/data"
  for r in lab lab_jasper; do mkdir -p "$WD/data/$r"; for x in "$SRC/$r"/*; do [ "$(basename "$x")" = outputs ] || cp -c -R "$x" "$WD/data/$r/"; done; done
  cd "$WD"; export PYTHONPATH=$PWD/src
  $PY -m snowagent.cli obs profiles --path "$PROFILES" --out data/interim/obs/observed_profiles.jsonl
  OLD=$(ls "$SRC"/interim/obs/observed_profiles.jsonl "$REPO"/data/interim/obs/observed_profiles.jsonl 2>/dev/null | head -1)
  [ -n "$OLD" ] && $PY lab-packs/long-retrain/mac/pitcheck.py "$OLD" data/interim/obs/observed_profiles.jsonl | tee $HOME/long-retrain/pitcheck.txt
  $PY -m snowagent.cli lab import --only profiles
  $PY -m snowagent.cli lab import --only profiles --data-root data/lab_jasper --config config/lab_jasper.yaml
  $PY -m snowagent.cli lab build-cases
  $PY -m snowagent.cli lab build-cases --data-root data/lab_jasper --config config/lab_jasper.yaml
  touch data/.pits-rebuilt
fi
BD=$HOME/banff-long-B
if [ ! -f "$BD/data/.pits-rebuilt" ]; then rm -rf "$BD/data"; cp -c -R "$WD/data" "$BD/data"; rm -rf "$BD"/data/lab*/outputs; fi
echo "set up at $H"
