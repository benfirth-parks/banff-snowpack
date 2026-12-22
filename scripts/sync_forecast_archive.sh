#!/usr/bin/env bash
# Copy finished GFS (default) or HRDPS (`sync_forecast_archive.sh hrdps`) point extracts from data/interim
# (gitignored) into the tracked archive/ folder. A second argument `new_sites` syncs the new site plots' own extracts
# (data/interim/forecasts/new_sites/<model> -> archive/forecasts/new_sites/<model>, ADR-139); `tak_falls` those of Tak Falls (ADR-353).
# CSVs are copied as-is; provenance JSON is gzipped. Existing archive files are kept unless the new extract is larger (superseding an early partial extract).
set -euo pipefail
model=${1:-gfs}
case "$model" in gfs|hrdps) ;; *) echo "unknown model $model" >&2; exit 2;; esac
sub=${2:-}
case "$sub" in "") ;; new_sites|tak_falls) sub=$sub/ ;; *) echo "unknown folder $sub" >&2; exit 2;; esac
src=data/interim/forecasts/$sub$model; dst=archive/forecasts/$sub$model
mkdir -p "$dst"
for csv in "$src"/"$model"_*.csv; do
  stem=$(basename "$csv" .csv)
  [ -f "$src/$stem.provenance.json" ] || continue   # run not finished
  # copy new runs; replace an archived copy only if the new extract is larger (a superseded partial/test extract)
  if [ ! -f "$dst/$stem.csv" ] || [ "$(wc -l < "$csv")" -gt "$(wc -l < "$dst/$stem.csv")" ]; then
    cp "$csv" "$dst/$stem.csv"; gzip -c "$src/$stem.provenance.json" > "$dst/$stem.provenance.json.gz"
  fi
  [ -f "$dst/$stem.provenance.json.gz" ] || gzip -c "$src/$stem.provenance.json" > "$dst/$stem.provenance.json.gz"
done
ls "$dst"/*.csv | wc -l
