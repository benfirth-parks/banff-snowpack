#!/bin/bash
# Once. Two worktrees of this branch (OP: rules fixed off; R: rule numbers free) that share one copy-on-write clone of the
# outside-pick data (its weather and cases are already the corrected ones). Touches no other checkout and rebuilds nothing.
set -euo pipefail
REPO=${REPO:-$HOME/banff-snowpack}; SRC=${SRC:-$HOME/banff-outside-pick/data}; B=claude/project-thread-l0di0f
git -C "$REPO" fetch origin $B; H=$(git -C "$REPO" rev-parse FETCH_HEAD)
for s in OP R; do W=$HOME/banff-shelved-$s; [ -d "$W" ] || git -C "$REPO" worktree add --detach "$W" "$H"; git -C "$W" checkout -q -f --detach "$H"; done
OP=$HOME/banff-shelved-OP; R=$HOME/banff-shelved-R
[ -e "$SRC/lab/benchmark" ] && [ -e "$SRC/lab_jasper/benchmark" ] || { echo "no built cases in $SRC"; exit 1; }
if [ ! -e "$OP/data/lab/benchmark" ]; then
  mkdir -p "$OP/data"
  for r in lab lab_jasper; do
    mkdir -p "$OP/data/$r"
    for x in "$SRC/$r"/*; do [ "$(basename "$x")" = outputs ] || cp -c -R "$x" "$OP/data/$r/"; done
  done
fi
for r in lab lab_jasper; do [ -e "$R/data/$r" ] || { mkdir -p "$R/data"; ln -s "$OP/data/$r" "$R/data/$r"; }; done
P=lab-packs/shelved-retrain
cp "$OP/$P/config-OP/lab.yaml" "$OP/config/lab.yaml"; cp "$OP/$P/config-OP/lab.yaml" "$OP/config/lab-heldout.yaml"
cp "$R/$P/config-R/lab.yaml" "$R/config/lab.yaml"; cp "$R/$P/config-R/lab.yaml" "$R/config/lab-heldout.yaml"
cp "$R/$P/config-R/site_main_model.json" "$R/config/site_main_model.json"
echo "set up at $H"
