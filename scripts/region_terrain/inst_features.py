import glob,json,sys,numpy as np,pandas as pd
sys.path.insert(0,'scripts/region_terrain')
from bulletin_check import bulletins, BANDS
zb={z:b for b,zs in BANDS.items() for z in zs}
rows=[]
for f in glob.glob(sys.argv[1]+'/*.json'):
    r=json.load(open(f))
    y=int(r['winter'][:4])
    if y<2014 or y>2021: continue
    hs=pd.Series(r['hs_cm_daily']); hs.index=pd.to_datetime(hs.index)
    inc=hs.diff().clip(lower=0)
    for day,lay in r.get('profiles',{}).items():
        if len(day)!=10 or day[5:7] not in ('12','01','02','03','04'): continue
        t=pd.Timestamp(day)
        th=np.array([x[0] for x in lay],float); H=th.sum(); above=th[::-1].cumsum()[::-1]-th
        pw=[k for k,x in enumerate(lay) if x[1] in ('FC','DH','SH') and x[0]>=1 and 15<=above[k]<=150]
        pu=[x[2] for k,x in enumerate(lay) if len(x)>2 and x[2] is not None and above[k]>=15]
        top=min(pw,key=lambda k:above[k]) if pw else None
        ns7=inc[(inc.index>t-pd.Timedelta(days=7))&(inc.index<=t)].sum()
        ns14=inc[(inc.index>t-pd.Timedelta(days=14))&(inc.index<=t)].sum()
        ns3=inc[(inc.index>t-pd.Timedelta(days=3))&(inc.index<=t)].sum()
        rows.append({'date':day,'winter':y,'band':zb[r['z_band']],'aspect':r['aspect'],'id':r['id'],
          'pwl':int(bool(pw)),'pwl_cm':sum(th[k] for k in pw),'slab_cm':above[top] if top is not None else 0.0,
          'pwl_pu':max([lay[k][2] for k in pw if len(lay[k])>2 and lay[k][2] is not None] or [0]),
          'pu_max':max(pu) if pu else 0.0,'hs':H,'ns3':ns3,'ns7':ns7,'ns14':ns14,
          'load7_on_pwl':ns7*int(bool(pw)),'sh':int(any(lay[k][1]=='SH' for k in pw)),
          'fc_young':int(any(lay[k][1]=='FC' and above[k]<=60 for k in pw))})
m=pd.DataFrame(rows)
g=m.groupby(['date','winter','band','aspect']).mean(numeric_only=True).reset_index()
b=bulletins()
d=g.merge(b,on=['date','band','aspect'])
d=d[d.date<'2022-09-01']
d['month']=pd.to_datetime(d.date).dt.month
d['doy']=(pd.to_datetime(d.date)-pd.to_datetime(d.winter.astype(str)+'-11-01')).dt.days
d.to_csv('data/raw/region_terrain/inst_feat.csv',index=False); print(d.shape, d.groupby('band').bulletin.mean().round(2).to_dict())
