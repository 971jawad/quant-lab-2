"""Bar-open execution on the vendor's clock. No broker connection."""
import hashlib,sys
from pathlib import Path
import numpy as np
import pandas as pd

def features(x):
    assert x.index.is_monotonic_increasing and x.index.is_unique
    o,h,l,c=(x[k] for k in ['open','high','low','close'])
    assert ((l>0)&(l<=np.minimum(o,c))&(h>=np.maximum(o,c))).all()
    atr=(h-l).rolling(20).mean()
    fast=c.ewm(span=16,adjust=False).mean()
    slow=c.ewm(span=64,adjust=False).mean()
    trend=np.sign(fast-slow)
    br=(c>h.rolling(8).max().shift()).astype(int)-(c<l.rolling(8).min().shift()).astype(int)
    pull=np.where((l<=fast)&(c>fast)&(c>o),1,np.where((h>=fast)&(c<fast)&(c<o),-1,0))
    hour=x.index.hour
    body=np.sign(c-o)
    signals=dict(momentum=np.where(trend==br,br,0),retest=np.where(trend==pull,pull,0),
        morning=np.where((body>0)&(hour<5),1,0),
        fade=np.where((body<0)&(hour>=9)&(hour<12),-1,0),
        pm=np.where((hour>=14)&(trend==br),br,0),
        # Matched session control
        clock=np.where(hour==1,1,0))
    return pd.DataFrame(signals,index=x.index).assign(atr=atr).shift()

def simulate(x,f,name,bp,manage=True):
    t=x.index
    day=t.normalize().asi8
    stamp=t.to_numpy()
    a=x[['open','high','low','close']].to_numpy()
    side=f[name].fillna(0).to_numpy()
    atr=f.atr.to_numpy()
    minute=(t.hour*60+t.minute).to_numpy()
    end={'morning':540,'clock':540,'fade':1020}.get(name,1290)
    # Require 1800 fresh bars after a multi-day data outage.
    clean=~t.to_series().diff().gt(pd.Timedelta(days=4)).rolling(1801,min_periods=1).max().astype(bool).values
    starts=np.flatnonzero(clean&(side!=0)&(minute>=75)&(minute<end-30)&(atr>0)&(t.to_series().diff()==pd.Timedelta(minutes=15)).values)
    trades=[]
    busy=None
    fee=bp/10000
    for i in starts:
        if busy is not None and day[i]<=busy: continue
        d=side[i]
        entry=a[i,0]
        risk=2*atr[i]
        stop=entry-d*risk
        initial=stop
        best=0
        reason='initial'
        for j in range(i,len(t)):
            o,h,l,c=a[j]
            if day[j]!=day[i] or minute[j]>=end or (j>i and stamp[j]-stamp[j-1]!=np.timedelta64(15,"m")):
                price=o
                reason='time' if day[j]==day[i] and minute[j]==end else 'gap'
                break
            if (l<=stop if d==1 else h>=stop):
                price=min(stop,o) if d==1 else max(stop,o)
                break
            best=max(best,(h-entry if d==1 else entry-l))
            # Amend after completed bar. Never assume intrabar high preceded low.
            if manage and best>=risk:
                floor=2*fee*entry/(1-d*fee)
                gain=max(floor,best-2*risk)
                new=entry+d*gain
                if d*(new-stop)>0:
                    stop=new
                    reason='trail' if gain>floor else 'BE'
        else: break
        busy=day[j]
        trades.append([t[i],t[j],d,entry,initial,stop,price,reason,round((d*(price-entry)-fee*(price+entry))/entry,14)])
    return pd.DataFrame(trades,columns='entry_time exit_time side entry initial_stop final_stop exit reason net'.split())

def allocate(r):
    # Rolling diagonal shrinkage and positive-only fractional Kelly.
    a=r.to_numpy()
    w=np.zeros_like(a)
    for i in range(504,len(a)):
        z=a[i-504:i]
        cov=np.atleast_2d(np.cov(z.T))
        cov=.5*cov+.5*np.diag(cov.diagonal())+np.eye(z.shape[1])*1e-6
        v=np.clip(.125*np.linalg.solve(cov,.5*z.mean(0)),0,.5)
        w[i]=v/max(1,v.sum())
    return pd.DataFrame(w,index=r.index,columns=r.columns)

def run(x,out):
    out.mkdir(exist_ok=True)
    f=features(x)
    days=x.index.normalize().unique()
    rows=[]
    for bp in [1,4,8]:
        daily=pd.DataFrame(index=days)
        for k in f.columns[:-1]:
            for manage in [True,False]:
                name=k if manage else k+'_static'
                tr=simulate(x,f,k,bp,manage)
                tr.to_csv(out/f'{name}_{bp}.csv',index=False)
                daily[name]=tr.groupby(tr.exit_time.dt.normalize()).net.sum().reindex(days,fill_value=0)
        sleeves=daily[['momentum','retest','morning','fade','pm']]
        w=allocate(sleeves)
        w.to_csv(out/f'weights_{bp}.csv')
        daily['kelly']=(w*sleeves).sum(axis=1)
        daily['equal']=sleeves.mean(axis=1)
        daily.to_csv(out/f'daily_{bp}.csv')
        for start,end in [('2012','2018'),('2019','2022'),('2023','2025')]:
            for k,r in daily.loc[start:end].items():
                eq=(1+r).cumprod()
                cg=eq.iloc[-1]**(1/(int(end)-int(start)+1))-1
                dd=(eq/eq.cummax().clip(lower=1)-1).min()
                rows.append([k,bp,start,cg,dd,cg/-dd if dd else np.nan,len(r),(r==0).sum(),(r<0).sum(),(r>=.001).sum(),(r>=.01).sum(),r.mean()*10000,r.min()*10000])
    pd.DataFrame(rows,columns='model side_bp start CAGR DD Calmar days flat losses plus10 plus100 meanUSD worstUSD'.split()).to_csv(out/'summary.csv',index=False)

if __name__=='__main__':
    p=Path(sys.argv[1])
    assert hashlib.sha256(p.read_bytes()).hexdigest()=='9181edda459d70a420121eedf2f74ca4f356c92e1dd967e96175256de9ad8e01'
    x=pd.read_parquet(p)
    x.index=pd.to_datetime(x.time,unit='s')
    run(x.loc['2011':'2025'],Path('results'))
