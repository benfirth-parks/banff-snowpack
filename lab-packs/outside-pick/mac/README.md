# Outside-pick test: Mac runbook (DESIGN.md has the design and pass marks)

Not for merging to main. In a NEW worktree with its own copy of the data roots; leave other checkouts alone.

1. Worktree of `origin/main` with ADR-545 and ADR-410 in; copy `data/lab` and `data/lab_jasper` there (`cp -c -R`), and
   this folder to `~/outside-pick/pack`. Use PYTHONPATH, never `pip install -e`.
2. Rebuild weather and cases there: `snowagent lab import` and `snowagent lab build-cases`, both data roots (ADR-410).
3. `python scripts/check_fastcol.py --workers 6`, then again with `--data-root data/lab_jasper`. Any difference: stop.
4. `PACK=~/outside-pick/pack; python $PACK/mac/prepare.py`
5. Timing run: `ONLY=1-41 caffeinate -is $PACK/mac/chain.sh`. Report its minutes and the LEAK CHECK lines, no scores.
6. The rest: `caffeinate -is nohup $PACK/mac/chain.sh > ~/outside-pick/chain.log 2>&1 &` (resumes, skips done runs).
   Set `PY` to the venv's python. Do not open or report any score before all 20 are done.
7. Send back `~/outside-pick/runs` (winner.json, winner-fix.json, training.json, train.log, TABLE.parquet, TRAINING.csv,
   RESULT.txt), without pit files or observers' names.
