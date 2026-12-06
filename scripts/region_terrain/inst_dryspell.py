import glob,json,sys,numpy as np,pandas as pd
sys.path.insert(0,'scripts/region_terrain')
from bulletin_check import bulletins, BANDS
from sklearn.metrics import roc_auc_score
zb={z:b for b,zs in BANDS.items() for z in zs}
rows=[]
for f in glob.glob(sys.argv[1]+'/*.json'):
    r=json.load(open(f)); y=int(r['winter'][:4])
    if y<2014 or y>2021 or r['z_band'] not in ('2200-2500','2500-2800'): continue
    hs=pd.Series(r['hs_cm_daily']); hs.index=pd.to_datetime(hs.index); hs=hs.asfreq('D').interpolate()
    inc=hs.diff().clip(lower=0).fillna(0)
    snowday=(inc>1.0).to_numpy(); idx=hs.index
    # dry spells: runs of >=L non-snow days with snow on the ground
    spells=[]; i=0
    while i<len(idx):
        if not snowday[i] and hs.iloc[i]>10:
            j=i
            while j<len(idx) and not snowday[j]: j+=1
            spells.append((idx[i],idx[j-1],j-i)); i=j
        else: i+=1
    for day in r.get('profiles',{}):
        if len(day)!=10 or day[5:7] not in ('12','01','02','03','04'): continue
        t=pd.Timestamp(day); out={}
        for L in (5,7,10):
            for load in (20,40):
                best=0; age=999
                for a,b,n in spells:
                    if n<L or b>=t or b<t-pd.Timedelta(days=75): continue
                    since=inc[(inc.index>b)&(inc.index<=t)].sum()
                    if since>=load: best=max(best,n); age=min(age,(t-b).days)
                out[f'buried_L{L}_load{load}']=int(best>0)
                out[f'len_L{L}_load{load}']=best
        rows.append({'date':day,'winter':y,'band':zb[r['z_band']],'aspect':r['aspect'],**out})
m=pd.DataFrame(rows).groupby(['date','winter','band','aspect']).mean(numeric_only=True).reset_index()
d=m.merge(bulletins(),on=['date','band','aspect']); d=d[d.date<'2022-09-01']
d.to_csv('data/raw/region_terrain/inst_dry.csv',index=False)
for c in [c for c in d.columns if c.startswith(('buried','len'))]:
    w=np.nanmean([roc_auc_score(x.bulletin,x[c]) if x.bulletin.nunique()>1 and x[c].nunique()>1 else np.nan for _,x in d.groupby('winter')])
    print(c, 'AUC', round(roc_auc_score(d.bulletin,d[c]),2), 'within-winter', round(w,2))
