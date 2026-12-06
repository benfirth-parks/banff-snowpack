"""Buried persistent layers (facets, depth hoar, surface hoar >= 1 cm under >= 20 cm) at open high Parks pits vs the model; usage: facet_presence.py <variant> (exploratory, 2026-12-06)."""
import sys, json, glob
sys.path.insert(0,'scripts/region_terrain')
from concurrent.futures import ProcessPoolExecutor
import pandas as pd, numpy as np
from facet_check import pits, FACET
from spot_combined_rule import snow_rule, tree_share
from facet_fix_pits import genes_for

def obs_layers(pid):
    for f in glob.glob(f"observations/transcriptions/*/{pid}.json"):
        d=json.load(open(f)); ly=[x for x in d["layers"] if x.get("top_cm") is not None and x.get("bottom_cm") is not None]
        hs=max(x["top_cm"] for x in ly)
        return [(x["top_cm"]-x["bottom_cm"], (x.get("grain_form") or "")[:2], hs-x["top_cm"]) for x in ly]
def pres(lay):
    return int(any(g in ("FC","DH","SH") and t>=1 and a>=20 for t,g,a in lay))
def mid(lay, hs):
    return int(any(g in ("FC","DH") and t>=1 and a>=20 and hs-a-t>=30 for t,g,a in lay))
def one(p):
    from carver_at_point import run_point_detail
    snap=pd.Timestamp(p["t"].date()).tz_localize("UTC")+pd.Timedelta(hours=18)
    r=run_point_detail(p["lat"],p["lon"],p["season0"],snap=snap,boost_fn=snow_rule("station + height above it"),genes=genes_for(V))
    lay=r.get("mar1_layers") or []
    return p["id"], lay
V=sys.argv[1]
ps=[p for p in pits() if p["elev"]>=2200 and tree_share(p["lat"],p["lon"])<0.5]
with ProcessPoolExecutor(4) as ex: res=dict(ex.map(one, ps))
print("example model layer", next(iter(res.values()))[:2])
rows=[]
for p in ps:
    ol=obs_layers(p["id"]); hs=p["hs_obs"]
    ml=res[p["id"]]
    # model layers bottom-first [cm, grain, ...]
    th=np.array([x[0] for x in ml],float); above=th[::-1].cumsum()[::-1]-th; mhs=th.sum()
    mlay=[(x[0],x[1],above[k]) for k,x in enumerate(ml)]
    rows.append({"id":p["id"],"hs_obs":hs,"hs_mod":mhs,"obs_any":pres(ol),"mod_any":pres(mlay),"obs_mid":mid(ol,hs),"mod_mid":mid(mlay,mhs),
      "obs_FCDH_types":sorted({g for t,g,a in ol if g in ("FC","DH","SH") and a>=20})})
d=pd.DataFrame(rows); print(len(d)); print(d[["obs_any","mod_any","obs_mid","mod_mid"]].mean().round(2).to_string())
print(pd.crosstab(d.obs_any,d.mod_any))
d.to_csv("/tmp/presence.csv",index=False)
