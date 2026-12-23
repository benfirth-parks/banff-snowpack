# Banff-only training pack (third list of 20, item 10)

Two runs on the Mac, set C (draw 4416) then set B (draw 8823), each the baseline recipe with Parker's pits left out.
Design and pass marks: ../test-card.md (written before any training).

1. Copy this folder to the Mac (default ~/banff-only), worktree ~/banff-snowpack-honest with config/lab.yaml = the
   lab-heldout.yaml copy, as for the baselines.
2. `caffeinate -i bash ~/banff-only/run_set.sh C > ~/banff-only/run-C.log 2>&1`, then the same with `B`.
   Each: Banff-only hardness fix (reuses the baseline's plain-start table), 12 rounds of 12 (seed 21, about a third
   fewer cases a round than the baseline), winner fix, then scoring of the new winner (Banff-only fix), the new
   winner with the usual fix, and the control, on the set's hidden winters in both modes.
3. Send back run-d4416/ and run-d8823/ plus the per-forecast score tables and Herla for the bo-* runs.
4. Restore config/lab.yaml afterwards.

Checks built in: the fix must exclude the hidden and locked winters; train.log must say `train_area None`.
The paths at the top of run_set.sh are taken from the baseline's logs; adjust if they differ.
