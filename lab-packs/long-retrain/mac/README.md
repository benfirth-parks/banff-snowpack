# Long retrain (tenth list item 1): Mac runbook. Design and pass marks: ../test-card.md. Not for merging to main.

1. Get this folder: `git -C ~/banff-snowpack fetch origin claude/project-thread-fz3tft` and read setup.sh from it
   (`git -C ~/banff-snowpack show FETCH_HEAD:lab-packs/long-retrain/mac/setup.sh > ~/long-retrain-setup.sh`).
2. `PY=<venv python> PROFILES=<raw pit upload folder> bash ~/long-retrain-setup.sh`. Makes ~/banff-long-W and ~/banff-long-B,
   copies ~/banff-outside-pick/data (copy-on-write), rebuilds the pits once in W (corrected reading, PR 308) and copies W's
   data to B. Check ~/long-retrain/pitcheck.txt: about 30 records changed, Parker 2009-03-05 now has layers.
3. In each worktree: `PYTHONPATH=src $PY scripts/check_fastcol.py --workers 4` (and with `--data-root data/lab_jasper`).
   Any difference: stop.
4. Two chains, one per side, in parallel (each with about half the cores in W):
   `cd ~/banff-long-W && PY=$PY W=<n> SIDE=W caffeinate -is nohup bash lab-packs/long-retrain/mac/chain.sh > ~/long-retrain/chain-W.log 2>&1 &`
   `cd ~/banff-long-B && PY=$PY W=<n> SIDE=B caffeinate -is nohup bash lab-packs/long-retrain/mac/chain.sh > ~/long-retrain/chain-B.log 2>&1 &`
   Resumable: the same command skips finished runs. Report round timings and LEAK CHECK lines only, no scores.
5. Send back ~/long-retrain/runs (per run: winner.json, winner-fix.json, training.json, train.log; and TABLE-W/B.parquet,
   TRAINING-W/B.csv, chain logs, pitcheck.txt). No pit files, no observers' names. Open no score before both say "all done".
