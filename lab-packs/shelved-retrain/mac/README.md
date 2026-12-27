# Shelved rules retrain: Mac runbook (test-card.md has the design and pass marks). Not for merging to main.

1. `bash setup.sh` (from a fetched copy of this folder): two new worktrees, `~/banff-shelved-OP` and `~/banff-shelved-R`, sharing one
   copy-on-write clone of `~/banff-outside-pick/data`. No other checkout is touched. Never `pip install -e`.
2. In `~/banff-shelved-OP`: `PYTHONPATH=src $PY scripts/check_fastcol.py --workers 4`. Any difference: stop.
3. `PY=<venv python> W=4 caffeinate -is nohup bash ~/banff-shelved-OP/lab-packs/shelved-retrain/mac/chain.sh > ~/shelved-retrain/chain.log 2>&1 &`
   Resumes, skips finished runs. It stops by itself if the first run does not reproduce stored run 1-41.
4. Send back per run: winner.json, winner-fix.json, training.json, train.log; and TABLE.parquet, TRAINING.csv, chain.log.
   No pit files, no observers' names. Open no score before "all done".
