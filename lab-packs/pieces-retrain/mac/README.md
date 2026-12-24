# Pieces retrain: Mac runbook. Design and pass marks: ../test-card.md. Not for merging to main.
- `~/banff-pieces-P` and `~/banff-pieces-W`: two worktrees of this branch, same config, each with its own copy-on-write data taken from
  `~/banff-long-W` (corrected pits), without its outputs. Results: `~/pieces-retrain/runs`.
- `python3 mac/launch.py` starts both chains fully detached (new session, caffeinate, nice 10); running it again resumes and skips
  finished runs. It refuses to start while a chain is alive (pid files in ~/pieces-retrain).
- Chain 1 (P): starts 41-43 both blocks, 44 both, P-1-45. Chain 2 (W): W 44-46 both blocks, then P-2-45, P-1-46, P-2-46.
- Open no score before both chain logs say "all done".
