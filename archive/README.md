# archive/

Small derived extracts kept in git so they survive the ephemeral compute environment (user decision
2026-09-30). Raw sources are public and immutable; see `docs/decisions.md` ADR-019.

- `forecasts/gfs/gfs_<YYYYMMDDHH>.csv`: archived GFS 0.25 deg forecasts at the stations and study plots,
  bilinear point values with the model surface height (`model_elev_m`), leads 0-72 h every 3 h, units as
  in the column suffixes (K, %, m s-1, kg m-2, W m-2, Pa). Accumulations/averages as GFS reports them
  (`*_desc` column gives the window). Not downscaled, not bias-corrected.
- `forecasts/gfs/*.provenance.json.gz`: per GRIB message the source URL, byte range and sha256.
- `forecasts/gefs/gefs_<YYYYMMDDHH>.csv.gz`: GEFS ensemble 6-hour precipitation (kg m-2) at three study plots, 31
  members, leads 6-72 h, bilinear, 0.5 deg, not corrected; `*.provenance.json.gz` as for GFS (ADR-352).
- `forecasts/region/<rdps|hrdps>/*.csv.gz`: the regional map's raw weather per 00 UTC run at its spots, as issued
  (6 significant figures), with `*.provenance.json.gz` (source URL and sha256 per file). Written once (ADR-514).
- `ops/runs.jsonl`: one line per `snowagent update fetch` / `update build` / `update restore-web` run (start time UTC, command, ok, exit
  code, duration, failed steps, key counts, warnings per level); appended by the CLI, never rewritten (ADR-044).
- `snowpackbc/<season>/<run>/<location>/<YYYYMMDDTHHMMZ>.json.gz`: SnowpackBC's flat-field profiles (last 3 days and
  its forecast) as its data service returned them, one snapshot a day; `index.jsonl` gives each file's URL, retrieval
  time, sha256 and time span (ADR-112). Blind-test comparison only.
- `region_live/<season>/issued/<nowcast hour>.json.gz`: the regional map's numbers as each daily run issued them (per
  spot the nowcast and the forecasts, with the run's settings), written once (ADR-470). Read with
  `snowagent.ops.region_issued.load`; the first run of a UTC day is the one that counts. `region_live/<season>/*.json.gz`
  are the older snapshots (ADR-262), `region_live/<season>/deep_slab/` the deep slab readings (ADR-263). Check only.
