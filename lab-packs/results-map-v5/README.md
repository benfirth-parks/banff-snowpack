# Map v5 open-slope columns (ADR-402), Mac run 23 Dec 2026

Model output only, no pit contents. Worktree ~/banff-snowpack-map at 17fb5925 (PYTHONPATH, no pip install -e). Only input: data/interim/era5 (cloned from the main checkout).
`region_columns.py run --variant combined_v5 --weekly --pu --open-only --workers 6`, 24 winters (1998-99 to 2022-23, without 2002-03).

| Pack | Runs | Size |
|---|---|---|
| rc_v5_grid.tgz | 5064 | 39.0 MB |
| rc_v5_named.tgz | 3168 | 25.4 MB |
| rc_v5_north.tgz | 1800 | 14.5 MB |

10,032 runs (418 open columns x 24 winters), none failed. Times in run.log.
