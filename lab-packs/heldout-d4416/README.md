# Mac steps (worktree ~/banff-snowpack-honest at origin/main, own data root)
PACK = this folder. Inputs and configs as for draw 8823: config/lab-heldout.yaml and lab_jasper-heldout.yaml in the worktree's config/, and lab-heldout.yaml copied over config/lab.yaml for the run (restore after).
1. Hardness fix on the plain start without the hidden winters (reuse ~/heldout-d8823/hfx-table.parquet if main's table code is unchanged, else rebuild the table):
   python PACK/hfx.py PACK/genomes/plain-start.json fit <table> --out PACK/hardfix-d4416.json --exclude-season 2013-2014 --exclude-season 2016-2017 --exclude-season 2018-2019
2. Leakage check, then train: PACK=PACK HF=PACK/hardfix-d4416.json WORKERS=6 python PACK/train_heldout.py   (check id heldout-recipe-d4416)
3. Refit the fix on the winner without the hidden winters; score as DESIGN.md says (set C), and rescore the draw-8823 winner the same way (set B).
