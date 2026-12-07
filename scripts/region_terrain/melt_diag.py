"""Melt-out vs Sentinel-2 by spring, zone, forest, steepness, height; per-column vs per-spring error split
(exploratory, 2026-12-07). Usage: melt_diag.py <dir of region_columns run JSONs>"""
import sys, json, glob, pandas as pd, numpy as np
sys.path.insert(0,"scripts/region_terrain")
import melt_compare as mc
s2=pd.read_csv("data/raw/region_terrain/s2_columns.csv").dropna(subset=["last_snow","first_bare"]); s2=s2[s2.clear_views>=6]
s2["unc"]=(pd.to_datetime(s2.first_bare)-pd.to_datetime(s2.last_snow)).dt.days
s2["obs"]=pd.to_datetime(s2.last_snow)+(pd.to_datetime(s2.first_bare)-pd.to_datetime(s2.last_snow))/2
s2=s2[s2.unc<=20]
cols={c["id"]:c for c in json.load(open("scripts/region_terrain/region_columns.json"))}
rows=[]
for f in glob.glob(sys.argv[1]+"/*.json"):
    r=json.load(open(f)); y=int(r["winter"][:4])+1
    if not 2017<=y<=2023: continue
    rows.append({"id":r["id"],"spring":y,"model":r.get("melt_out"),"peak":max(r["hs_cm_daily"].values()) if r["hs_cm_daily"] else 0,
                 "apr1":r["hs_cm_daily"].get(f"{y}-04-01")})
d=pd.DataFrame(rows).merge(s2[["id","spring","obs","unc"]],on=["id","spring"])
d=d[d.obs.dt.month<=6]
d["mt"]=pd.to_datetime(d.model).fillna(pd.to_datetime(d.spring.astype(str)+"-07-01"))
d["late"]=(d.mt-d.obs).dt.days
for k in ["aspect","z_band","steep","tree_share","band","elev_m","station"]:
    d[k]=d.id.map(lambda i: cols[i][k])
d["forest"]=d.tree_share>=0.5
pd.set_option("display.width",200)
print("MAE",d.late.abs().mean().round(1),"bias",d.late.mean().round(1),"n",len(d), "model missing", d.model.isna().sum())
for k in ["spring","band","forest","steep","z_band"]:
    print(d.groupby(k).late.agg(["mean",lambda s:s.abs().mean(),"size"]).round(1).rename(columns={"<lambda_0>":"mae"}).T.to_string())
# persistent per-column part
pc=d.groupby("id").late.transform("mean"); py=d.groupby("spring").late.transform("mean")
print("share explained: column mean MAE after removing column means", (d.late-pc).abs().mean().round(1), " after removing spring means", (d.late-py).abs().mean().round(1))
print("obs unc mean", d.unc.mean().round(1))
d.to_csv("/tmp/melt_diag.csv",index=False)
