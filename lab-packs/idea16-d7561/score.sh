# usage: score.sh TAG HF_FILE|site "agents..."   (scores Banff held-out + Parker held-out, pits and hide modes)
# persistence-fair only makes sense with pits; it is dropped in hide mode.
cd /home/user/banff-snowpack; source .venv/bin/activate
TAG=$1; HFF=$2; AG=$3; W=${W:-4}
if [ "$HFF" = site ]; then unset SNOWAGENT_HARDFIX; else export SNOWAGENT_HARDFIX=$HFF; fi
J="--data-root data/lab_jasper --config config/lab_jasper.yaml"
PK=$(sed 's/^/--case-id /' /home/user/ho/parker-heldout-ids.txt | tr '\n' ' ')
for m in pits hide; do f=""; [ $m = hide ] && f=--hide-pits
 A=""; for a in $AG; do [ $m = hide ] && [[ $a == *persistence* ]] && continue; A="$A --agents $a"; done
 for area in banff parker; do id=$TAG-$area-$m
  grep -q "^$id exit 0" /home/user/ho/score.done 2>/dev/null && continue
  if [ $area = banff ]; then X="--case-set loso_2015-2016+2019-2020+2020-2021 --split holdout"; else X="$J $PK"; fi
  T0=$(date +%s); snowagent lab compete $A --workers $W --run-id $id $f $X > /home/user/ho/$id.log 2>&1
  echo "$id exit $? $(( ($(date +%s)-T0)/60 )) min $(date -u +%H:%M)" >> /home/user/ho/score.done; done; done
