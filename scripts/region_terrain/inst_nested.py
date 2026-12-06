import pandas as pd,numpy as np,itertools
from sklearn.metrics import roc_auc_score
a=pd.read_csv('data/raw/region_terrain/inst_feat.csv'); b=pd.read_csv('data/raw/region_terrain/inst_dry.csv')
d=a.merge(b.drop(columns=['bulletin']),on=['date','winter','band','aspect']); d=d[d.band!='Below Treeline'].reset_index(drop=True)
base=['pwl_cm','slab_cm','pwl_pu','pu_max','ns14']
dry=[f'len_L{L}_load{l}' for L in (5,7,10) for l in (20,40)]
cands=[c for k in (1,2,3) for c in itertools.combinations(base+dry,k) if sum(x in dry for x in c)<=1]
def score(df,cols,mu,sd):
    return sum((df[c]-mu[c])/sd[c] for c in cols)
p=np.zeros(len(d)); chosen={}
for w in sorted(d.winter.unique()):
    tr,te=d[d.winter!=w],d[d.winter==w]
    mu,sd=tr.mean(numeric_only=True),tr.std(numeric_only=True)+1e-9
    best=max(cands,key=lambda c: np.mean([roc_auc_score(x.bulletin,score(x,c,mu,sd)) for _,x in tr.groupby('winter')]))
    chosen[w]=best; p[(d.winter==w).to_numpy()]=score(te,best,mu,sd)
print('nested held-out AUC (feature choice made without the test winter):',round(roc_auc_score(d.bulletin,p),3))
print('per winter',{int(w):round(roc_auc_score(d.bulletin[d.winter==w],p[(d.winter==w).to_numpy()]),2) for w in sorted(d.winter.unique())})
print('within-winter mean',round(np.mean([roc_auc_score(d.bulletin[d.winter==w],p[(d.winter==w).to_numpy()]) for w in d.winter.unique()]),3))
for w,c in chosen.items(): print(int(w),c)
pm=d.pu_max; print('punstable max AUC all',round(roc_auc_score(d.bulletin,pm),3),'within-winter',round(np.mean([roc_auc_score(x.bulletin,x.pu_max) for _,x in d.groupby('winter')]),3))
for band in ['Alpine','Treeline']:
    m=(d.band==band).to_numpy(); print(band,'nested',round(roc_auc_score(d.bulletin[m],p[m]),3),'punstable',round(roc_auc_score(d.bulletin[m],pm[m]),3))
