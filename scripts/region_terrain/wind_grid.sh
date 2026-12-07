#!/usr/bin/env bash
# Wind-exposure snowfall test (2026-12-07, exploratory): combined_v4 x wind factor at the region columns, only the
# column-springs with a Sentinel-2 melt-out date (2016-17..2022-23 training winters; 1,500 runs per setting).
# Usage: scripts/region_terrain/wind_grid.sh [workers] [set]   (from the repo root; needs data/interim/era5)
#   set "abs" (default): factor at the spot alone; "rel": spot's factor over its station's (the station's boost
#   already carries its own site's exposure)
set -euo pipefail
W=${1:-6}
SET=${2:-abs}
export REGION_CASES=scripts/region_terrain/wind_cases.txt REGION_WINTERS=2016-2022
if [ "$SET" = rel ]; then
  SPECS="tpi:0.15::rel tpi:0.3::rel tpi:0.45::rel sx:0.3::rel sx2k:0.3::rel tpi:0.3:open:rel"
else
  SPECS="tpi:0.15:: tpi:0.3:: tpi:0.45:: sx:0.15:: sx:0.3:: tpi:0.3:open: sx2k:0.3::"
fi
for spec in $SPECS; do
  IFS=: read -r idx k open rel <<<"$spec"
  name="wind_${idx}_${k}${open:+_open}${rel:+_rel}"
  REGION_WIND_INDEX=$idx REGION_WIND_K=$k REGION_WIND_OPEN=$open REGION_WIND_REL=$rel \
    python scripts/region_terrain/region_columns.py run --variant v4_wind --out "data/processed/region_columns_$name" --workers "$W"
  python scripts/region_terrain/region_columns.py pack --out "data/processed/region_columns_$name"
done
