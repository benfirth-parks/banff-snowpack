"""Constants of web/ps_signal.py from region runs: usage inst_signal_constants.py <dir of combined_v2 column-winter JSONs> (2026-12-06)."""
import glob,json,sys,numpy as np,pandas as pd
sys.path.insert(0,'src')
from snowagent.web.ps_signal import features
rows=[]
for f in glob.glob(sys.argv[1]+'/*.json'):
    r=json.load(open(f)); y=int(r['winter'][:4])
    if y<2014 or y>2021 or r['z_band'] not in ('2200-2500','2500-2800'): continue
    for day,lay in r['profiles'].items():
        if len(day)!=10 or day[5:7] not in ('12','01','02','03','04'): continue
        rows.append(features(lay, r['hs_cm_daily'], day))
d=pd.DataFrame(rows)
mu=d.mean(); sd=d.std()
z=sum((d[c]-mu[c])/sd[c] for c in d.columns)
print(json.dumps({"mean":mu.round(3).to_dict(),"sd":sd.round(3).to_dict(),"n":len(d),
 "percentiles":[round(float(v),3) for v in np.percentile(z,np.arange(0,101,5))]}))
