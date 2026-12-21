# Second held-out recipe check on the Mac (draw 8823)

This is the same recipe as the cloud check (lab/analysis/held-out-recipe-2026-12-21, draw 7561), run on three other winters.

**Held-out winters:** 2009-10, 2017-18 and 2021-22, all in one fold. See draw.json, which was fixed before any scoring.

**Steps** (run in ~/banff-snowpack-honest, on main b51fc106 or later, with its own data root data/lab):
1. Copy config/lab-heldout.yaml and config/lab_jasper-heldout.yaml into the worktree's config/.
2. Build the hardness-fix table on the plain start, with locked and later winters never read:
   `python $PACK/hfx.py $PACK/genomes/plain-start.json table $PACK/hfx-table.parquet --workers 6`
3. Fit it without the three held-out winters:
   `python $PACK/hfx.py $PACK/genomes/plain-start.json fit $PACK/hfx-table.parquet --out $PACK/hardfix-d8823.json --exclude-season 2009-2010 --exclude-season 2017-2018 --exclude-season 2021-2022`
   Check that the "excluded" list holds those 3 winters.
4. Run the training, under caffeinate:
   `PACK=$PACK HF=$PACK/hardfix-d8823.json python $PACK/train_heldout.py > $PACK/train.log 2>&1`
   It runs 12 rounds of 12 from a plain column, with the 65 genes in gene-plan.json free to learn. Cases are weather-only, 72 hours, with Parker as the training area. Locked winters are kept out. It is scored against the main model and SNOWPACK. Seed 21, the same as the cloud run.
5. Refit the hardness fix on the winner, without the held-out winters, then score it on them. This matches the cloud check's last step.
