#!/usr/bin/env bash
# ADR-188 weather-only retrain on the Mac, own worktree + data root. usage: bash mac_retrain.sh 81 (rerun = resume)
set -euo pipefail; SEED=${1:-81}; WT=~/banff-snowpack-wt-rules; RUN=nopit-rules188-s$SEED
if [ ! -d "$WT" ]; then
  git -C ~/banff-snowpack fetch origin claude/project-thread-omxi2v
  git -C ~/banff-snowpack worktree add "$WT" FETCH_HEAD
  mkdir -p "$WT/data"
  rsync -a --exclude outputs ~/banff-snowpack/data/lab/ "$WT/data/lab/"
  rsync -a --exclude outputs ~/banff-snowpack/data/lab_jasper/ "$WT/data/lab_jasper/"
fi
cd "$WT"; source ~/banff-snowpack/.venv/bin/activate; export PYTHONPATH="$WT/src"
python -c "import json;j=json.load(open('config/site_main_model.json'))['genome'];j['genes'].update(col_facet_persist='on',col_slow_facet_frac=0.5,col_slow_facet_mult=10.0,col_slow_facet_where='lower');j['label']='main-rules188';json.dump(j,open('data/main-rules188.json','w'))"
G=""; for x in snow_mult_bow snow_mult_goat snow_mult_simp col_facet_gradient_k_m col_facet_hours col_dh_gradient_k_m col_dh_hours col_round_hours col_pp_hours col_df_hours col_temp_coeff col_viscosity_mult col_destructive_mult proc_facet_density_max depth_spread_frac depth_spread_floor_m col_new_weak_factor; do G="$G --genes $x"; done
R=""; [ -d data/lab/outputs/training/$RUN ] && R=--resume
caffeinate -i snowagent lab train --initial data/main-rules188.json $G --case-types forecast_h72 --rounds 12 --population 12 --survivors 3 --seed $SEED --area-check jasper --hide-pits --stop-when-flat 5 --workers 8 --run-id $RUN $R 2>&1 | tee -a data/$RUN.log
