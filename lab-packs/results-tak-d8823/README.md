# Tak Falls training, set B (draw 8823), Mac run 22-23 Dec 2026

Research and decision support only, not an avalanche forecast.

- Worktree ~/banff-snowpack-tak at b9d4dad9 (claude/project-thread-pug0ii). No `pip install -e`: PYTHONPATH=<worktree>/src.
- data/ cloned from ~/banff-snowpack-honest. profiles/, data/raw/fts360 and data/interim/era5 cloned from the main checkout
  (read only).
- Fingerprint: `fingerprint.txt`. Counts and ids match (PARK 227, TAK 190, ids 16e32f95aa75). Contents is e8c220304aa1, not
  the cloud's 02f28e92956a.
- ERA5 months missing: 2002-04, 2002-09 to 2002-11, 2004-04 and 2026-06.
- Settings: HF = ~/heldout-d8823/hardfix-d8823.json (the start-of-run fix); FRESH = ~/heldout-d4416; 12 rounds, seed 21,
  6 workers.
- Leakage: 409 Banff cases and 337 training-area cases (PARK 195, TAK 142). None are from 2009-10, 2017-18, 2021-22, 2023-26
  or 2026-27.
- Ran 20:53 to 00:19 UTC (wall time 12,369 s), 13-18 min a round. A queue job shared the CPU until 21:46.
- Winner: r12-x01-process_settle (`winner-tak-d8823.json`), training score 0.574.
- Built-in check (59 cases): winner 0.591, SNOWPACK 0.419, main model 0.630. Published measure (x100): 50.2, 48.4 and 53.6.
- Not scored here: the hardness refit and scoring are done in the cloud.
