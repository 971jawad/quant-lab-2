from engine import *
# Exploratory second pass. Compare rare trend events with a daily long.
def explore(x):
    c=x.close
    f=features(x)
    trend=c>c.rolling(1800).mean()
    high=x.high.rolling(1800).max().shift()
    low=x.low.rolling(1800).min().shift()
    h=x.index.hour
    event=(c>high).astype(int)-(c<low).astype(int)
    rebound=(x.low<c.shift(16)*.993)&(c>x.open)&(c>x.high.shift())
    rules=dict(extreme=event,high=(c>high).astype(int),dip=(trend&rebound).astype(int),
               continuation=(trend&(c>x.high.rolling(32).max().shift())&(h>=12)).astype(int),
               daily=(h==2).astype(int))
    f.atr=f.atr.clip(lower=c.shift()*.0025)
    rows=[]
    out=Path('results')
    for k,s in rules.items():
        f[k]=pd.Series(s,index=x.index).shift()
        for bp in (1,4,8):
            tr=simulate(x,f,k,bp)
            tr.to_csv(out/f'{k}_{bp}.csv',index=False)
            r=tr.groupby(tr.exit_time.dt.normalize()).net.sum().reindex(x.index.normalize().unique(),fill_value=0)
            for start,end in [('2012','2018'),('2019','2022'),('2023','2025')]:
                v=r.loc[start:end]
                eq=(v+1).cumprod()
                dd=(eq/eq.cummax().clip(lower=1)-1).min()
                cg=eq.iloc[-1]**(1/(int(end)-int(start)+1))-1
                rows.append([k,bp,start,cg,dd,cg/-dd if dd else None,len(v),(v==0).sum(),(v<0).sum(),(v>=.001).sum(),(v>=.01).sum(),v.mean()*1e4,v.min()*1e4])
    pd.DataFrame(rows,columns=pd.read_csv(out/'summary.csv').columns).to_csv(out/'selective.csv',index=False)
if __name__=='__main__':
    x=pd.read_parquet(sys.argv[1])
    x.index=pd.to_datetime(x.time,unit='s')
    explore(x.loc['2011':'2025'])
