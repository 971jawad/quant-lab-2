"""Cross both sides of the actual quote. Never infer aggressor size from quote updates."""
from engine import ROOT,sys,np,pd,NY,selected
from panel import Path
from evaluate import summary,weights
from sklearn.ensemble import HistGradientBoostingRegressor

FEATURES="impulse ratio changes efficiency acceleration width baseline expansion imbalance hour sign".split()
COSTS=[0,.1,.5,1,2,4]
PATHS={"short":(1,15),"main":(1,60),"long":(1,180),"slow":(3,60),
       "quarter":(1,900),"respond":(6,60)}


def quotes(root,day):
    q=pd.read_parquet(root/f"XAUUSD_{day:%Y%m%d}.parquet",columns=["time_msc","bid","ask"])
    q=q[(q.ask>=q.bid)&(q.bid>0)].sort_values("time_msc",kind="stable")
    return tuple(q[c].values for c in ["time_msc","bid","ask"])


def triggers(day,ts,bid,ask):
    mid=(bid+ask)/2
    base=day.value//1_000_000
    grid=base+1000*np.arange(9*3600-310,22*3600,5)
    # Exclude ticks stamped exactly on the boundary from decision features.
    j=np.searchsorted(ts,grid)-1
    ix=j.clip(0,len(ts)-1)
    pre=np.roll(ix,1)
    good=(j>=0)&(grid-ts[ix]<=1000)
    change=(mid[ix]/mid[pre]-1)*10000
    change[~(good&np.roll(good,1))]=np.nan
    change[0]=np.nan
    sign=np.sign(change)
    norm=pd.Series(abs(change)).shift().rolling(60,min_periods=30).median().to_numpy()
    spread=(ask[ix]-bid[ix])/mid[ix]*10000
    typical=pd.Series(np.where(good,spread,np.nan)).shift().rolling(60,min_periods=30).median().to_numpy()
    moves=ix-pre
    # Both quoted sides must participate.
    mask=(grid>=base+9*3600000)&(abs(change)>=2)&(abs(change)>=3*norm)&(moves>=8)&(spread<=.6)
    mask &= (sign*(bid[ix]-bid[pre])>0)&(sign*(ask[ix]-ask[pre])>0)
    raw=np.flatnonzero(mask)
    take=[]
    for t in raw:
        if not take or grid[t]-grid[take[-1]]>=60000:take.append(t)
    k=np.array(take,dtype=int)
    i=ix[k];p=pre[k]
    path=np.cumsum(abs(np.diff(mid,prepend=mid[0])))
    delta=np.sign(np.diff(mid,prepend=mid[0]))
    imbalance=np.cumsum(delta)
    half=np.searchsorted(ts,grid[k]-2500)-1
    return pd.DataFrame(dict(date=day,clock_ms=grid[k],last_seen=ts[i],mark=mid[i],
        hour=(grid[k]-base)/3600000-7,sign=sign[k],impulse=abs(change[k]),
        ratio=abs(change[k])/(norm[k]+.05),changes=moves[k],width=spread[k],baseline=norm[k],
        expansion=spread[k]/(typical[k]+.01),efficiency=abs(mid[i]-mid[p])/(path[i]-path[p]+1e-10),
        acceleration=sign[k]*(mid[i]-2*mid[half]+mid[p])/mid[p]*10000,
        imbalance=sign[k]*(imbalance[i]-imbalance[p])/moves[k]))


def labels(t,ts,bid,ask):
    x=t.copy()
    times=x.clock_ms.values
    obs=np.searchsorted(ts,times+5000)-1
    updated=(times+5000-ts[obs]<=1000)
    x["response"]=np.where(updated,np.sign((bid[obs]+ask[obs])/2-x.mark)*x.sign,np.nan)
    for key,(seconds,h) in PATHS.items():
        target=times+seconds*1000
        k=np.searchsorted(ts,target)
        start=k.clip(0,len(ts)-1)
        done=np.searchsorted(ts,ts[start]+1000*h)
        end=done.clip(0,len(ts)-1)
        valid=(k<len(ts))&(ts[start]-target<=5000)
        if (valid&(done>=len(ts))).any():
            raise ValueError(f"unsettled quote at end of {x.date.iloc[0]}")
        for field,val in dict(ok=valid,entry=ts[start],exit=ts[end],bid=bid[start],ask=ask[start],
                              outbid=bid[end],outask=ask[end]).items():
            x[key+"_"+field]=val
    x["gross"]=x.sign*((x.main_outbid+x.main_outask)/(x.main_bid+x.main_ask)-1)*10000
    return x


def learn(a):
    a=a.copy()
    a["forecast"]=np.nan
    for m in [8,9,10,11]:
        cut=pd.Timestamp(2025,m,1)
        train=a[(a.date<cut)&a.main_ok&(a.main_exit<cut.value//1000000)]
        use=a.date.dt.month==m
        if not use.any():continue
        tree=HistGradientBoostingRegressor(max_leaf_nodes=4,max_iter=35,min_samples_leaf=50,
                         learning_rate=.05,l2_regularization=10,random_state=1042,early_stopping=False)
        tree.fit(train[FEATURES],train.gross.clip(-40,40))
        a.loc[use,"forecast"]=tree.predict(a.loc[use,FEATURES])
    return a


def strategy(a,k,side):
    t=a.loc[side.ne(0),["date","clock_ms","sign","impulse","width","forecast"]].copy()
    t["side"]=side.loc[t.index]
    t["clock"]=t.clock_ms+(5000 if k=="respond" else 0)
    t["hold"]=PATHS[k][1]
    t["latency"]=PATHS[k][0]-(5 if k=="respond" else 0)
    for col in ["entry","exit","bid","ask","outbid","outask","ok"]:
        t[col]=a.loc[t.index,k+"_"+col]
    # An expired request cannot block future signals more than 5 seconds.
    t["entryUTC"]=t.clock
    t["exitUTC"]=t.exit
    t["available"]=t.ok
    f=selected(t)
    f["entry_px"]=np.where(f.side>0,f.ask,f.bid)
    f["exit_px"]=np.where(f.side>0,f.outbid,f.outask)
    f["pnl"]=10000*(f.exit_px/f.entry_px-1)*f.side
    f["midpoint"]=10000*((f.outbid+f.outask)/(f.bid+f.ask)-1)*f.side
    for col in ["entryUTC","exitUTC"]:
        stamp=pd.to_datetime(f["entry" if col=="entryUTC" else "exit"],unit="ms")
        f[col]=(stamp-pd.Timedelta(hours=7)).dt.tz_localize(NY).dt.tz_convert("UTC")
    return f,len(t)-int(t.ok.sum()),int(t.ok.sum())-len(f)


def evaluate(a,days):
    days=days[days.month>=8]
    z=a[a.date.isin(days)].copy()
    calls={}
    for k in PATHS:
        if k=="respond":continue
        calls[k]=strategy(z,k,z.sign)
        calls["fade_"+k]=strategy(z,k,-z.sign)
    calls["confirmed"]=strategy(z,"respond",z.sign*z.response.gt(0))
    calls["failed"]=strategy(z,"respond",-z.sign*z.response.lt(0))
    calls["learned"]=strategy(z,"main",z.sign*np.sign(z.forecast)*z.forecast.abs().ge(2.5))
    counts=pd.DataFrame({k:t.groupby("date").size() for k,(t,_,_) in calls.items()}).reindex(days).fillna(0)
    active=counts.resample("W-FRI").sum().gt(0)
    sample=weights(len(active),seed=1053)
    tables=[];pnl=[];bounds=[]
    for fee in COSTS:
        daily=pd.DataFrame({k:(t.pnl-fee*(1+t.exit_px/t.entry_px)).groupby(t.date).sum()
                  for k,(t,_,_) in calls.items()}).reindex(days).fillna(0.)
        w=daily.resample("W-FRI").sum()
        stats=summary(daily,active,days[0],days[-1])
        stats["trades"]=counts.sum().astype(int)
        stats["missed"]=[x[1] for x in calls.values()]
        stats["blocked"]=[x[2] for x in calls.values()]
        stats["midpoint_bp"]=[t.midpoint.mean() for t,_,_ in calls.values()]
        stats["crossed_bp"]=[t.pnl.mean() for t,_,_ in calls.values()]
        tables.append(stats.assign(fee=fee).rename_axis("model").reset_index())
        pnl.append(w.assign(fee=fee).rename_axis("friday").reset_index())
        b=sample@w.values
        mu=w.mean().values
        se=b.std(axis=0).clip(1e-8)
        null=((b-mu)/se).max(axis=1)
        lo,hi=np.quantile(b,[.025,.975],axis=0)
        bounds.append(pd.DataFrame(dict(model=w.columns,fee=fee,meanUSD=mu,low=lo,high=hi,
                        adj_p=(1+(null[:,None]>=mu/se).sum(axis=0))/(1+len(b)))))
    pd.concat(tables).to_csv(ROOT/"burst_stats.csv",index=False)
    pd.concat(pnl).to_csv(ROOT/"burst_weekly.csv",index=False)
    pd.concat(bounds).to_csv(ROOT/"burst_bootstrap.csv",index=False)
    pd.concat([t.assign(model=k) for k,(t,_,_) in calls.items()],ignore_index=True).to_parquet(ROOT/"burst_trades.parquet")
    print(tables[0][["model","trades","missed","midpoint_bp","crossed_bp","meanUSD","minus_best3"]].round(3).to_string(index=False))


def run(root):
    days=pd.DatetimeIndex(pd.read_csv(ROOT.parent/"specialists/quotes.csv",parse_dates=["date"]).date.unique()).sort_values()
    batches=[]
    for day in days:
        ts,bid,ask=quotes(root,day)
        t=triggers(day,ts,bid,ask)
        if t.empty:continue
        if t.clock_ms.max()+910000>ts[-1]:
            extra=quotes(root,day+pd.Timedelta(days=1))
            ts,bid,ask=[np.concatenate([x,y]) for x,y in zip((ts,bid,ask),extra)]
        batches.append(labels(t,ts,bid,ask))
    full=learn(pd.concat(batches,ignore_index=True))
    full.to_parquet(ROOT/"bursts.parquet",index=False)
    evaluate(full,days)

if __name__=="__main__":run(Path(sys.argv[1]))
