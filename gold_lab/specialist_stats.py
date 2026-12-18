import pandas as pd,numpy as np
from pathlib import Path
from scipy.stats import norm
p=Path('specialists')
def read(k):return pd.read_csv(p/(k+'.csv'),index_col=0,parse_dates=True)
rng=np.random.default_rng(99)
rows=[]
def score(a,tag):
    n=len(a)
    block=min(20,n//5)
    i=(rng.integers(n,size=(3000,(n+block-1)//block,1))+np.arange(block)).reshape(3000,-1)[:,:n]%n
    w=np.array([np.bincount(t,minlength=n) for t in i])/n
    assert a.notna().all().all()
    means=w@a.values*1e4
    for j,key in enumerate(a):
        v=means[:,j]
        u=a[key].mean()*1e4
        rows.append([tag,key,n,u,*np.quantile(v,[.025,.975]),norm.sf(u/max(1e-10,v.std()))])
for mode in ['daily1','daily2','daily4','daily8','mid','spread','observed','gated','double']:
    a=read(mode)
    masks=[('history',a.loc[:'2025']),('later',a.loc['2026-02':])] if mode.startswith('daily') else [('quotes',a)]
    for period,v in masks:
        tag=period+'_'+mode
        e=v.filter(regex='_event_')
        if period=='history':
            score(e.loc[:'2025-03'],tag+'_events')
        portfolio=v.filter(regex='^(K|equal)').loc['2023':]
        score(portfolio,tag+'_portfolio')
        non=v.filter(regex='^[0-9]').drop(columns=e.columns)
        score(non,tag)
        compare={}
        for key in non:
            if '_boost' in key:
                compare[key+'_vs_tree']=non[key]-non[key.replace('boost','tree')]
            if '_all_' not in key and '_long' not in key:
                parts=key.split('_')
                compare[key+'_vs_pooled']=non[key]-non[parts[0]+'_all_'+parts[2]]
        score(pd.DataFrame(compare),tag+'_paired')
for l,r in [('spread','mid'),('observed','spread'),('gated','observed'),('double','gated')]:
    score(read(l)-read(r),l+'_minus_'+r)
z=pd.DataFrame(rows,columns='sample model n daily low high p'.split())
z['adjusted_p']=(z.p*len(z)).clip(upper=1)
z.to_csv(p/'bootstrap.csv',index=False)
print(len(z),z.adjusted_p.min())
