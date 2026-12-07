#!/usr/bin/env bash
# Wind-exposure snowfall test (2026-12-07, exploratory): combined_v4 x wind factor at the region columns, only the
# column-springs with a Sentinel-2 melt-out date (2016-17..2022-23 training winters; 1,500 runs per setting).
# Usage: scripts/region_terrain/wind_grid.sh [workers]   (from the repo root; needs data/interim/era5)
set -euo pipefail
W=${1:-6}
export REGION_CASES=scripts/region_terrain/wind_cases.txt REGION_WINTERS=2016-2022
for spec in tpi:0.15: tpi:0.3: tpi:0.45: sx:0.15: sx:0.3: tpi:0.3:open sx2k:0.3:; do
  IFS=: read -r idx k open <<<"$spec"
  name="wind_${idx}_${k}${open:+_open}"
  REGION_WIND_INDEX=$idx REGION_WIND_K=$k REGION_WIND_OPEN=$open \
    python scripts/region_terrain/region_columns.py run --variant v4_wind --out "data/processed/region_columns_$name" --workers "$W"
  python scripts/region_terrain/region_columns.py pack --out "data/processed/region_columns_$name"
done
