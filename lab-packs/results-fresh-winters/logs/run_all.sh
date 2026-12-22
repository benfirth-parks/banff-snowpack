#!/bin/bash
set -euo pipefail
cd /Users/benfirth/banff-snowpack-honest
cmp config/lab.yaml config/lab-heldout.yaml
export PYTHONPATH=$PWD/src
PY=/Users/benfirth/banff-snowpack/.venv/bin/python
P=/Users/benfirth/heldout-d4416
echo "== table $(date -u +%FT%TZ)"
[ -f $P/run/hfx-table.parquet ] || $PY $P/hfx.py $P/genomes/plain-start.json table $P/run/hfx-table.parquet --workers 6
echo "== fit $(date -u +%FT%TZ)"
$PY $P/hfx.py $P/genomes/plain-start.json fit $P/run/hfx-table.parquet --out $P/hardfix-d4416.json --exclude-season 2013-2014 --exclude-season 2016-2017 --exclude-season 2018-2019
python3 -c "import json,sys;e=json.load(open('$P/hardfix-d4416.json'));print('excluded',e['excluded'],'hash',e.get('genome_hash','')[:10],'seasons',e['seasons']);sys.exit(0 if sorted(e['excluded'])==['2013-2014','2016-2017','2018-2019'] and e.get('genome_hash','')[:10] in ('cc5603e2f4','9f1b26e508') and not set(e['seasons'])&{'2013-2014','2016-2017','2018-2019','2023-2024','2024-2025','2025-2026','2026-2027'} else 1)"
echo "== train $(date -u +%FT%TZ)"
PACK=$P HF=$P/hardfix-d4416.json WORKERS=6 $PY $P/train_heldout.py
echo "== done $(date -u +%FT%TZ)"
