# Published-pick test: Mac runbook (../DESIGN.md has the design). Not for main.

Uses the existing worktree ~/banff-outside-pick as it is (code c4c79ec, corrected wind, config/lab.yaml already prepared). Do not run prepare.py again.
1. This folder's parent goes to ~/published-pick/pack; copy ~/outside-pick/pack/mac/plain-start.json into ~/published-pick/pack/mac/,
   and ~/outside-pick/runs/start-table.parquet into ~/published-pick/runs/ (same start, same weather).
2. From ~/banff-outside-pick, with PY=~/banff-snowpack/.venv/bin/python: `ONLY=3-51 caffeinate -is ~/published-pick/pack/mac/chain.sh`
3. The rest: `caffeinate -is nohup ~/published-pick/pack/mac/chain.sh > ~/published-pick/chain.log 2>&1 &` (resumes, skips done runs).
No score is opened before all 20 are done.
