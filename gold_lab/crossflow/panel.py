"""Create a same-clock, strictly lagged surprise panel. No return labels in the selector."""
from clock_check import ROOT,Path,SYMBOLS,NY,inputs,sys,pd,np
import hashlib
from get_data import jobs
from prepare import early

BLOCKS={"standard":("2010-01-01","2026-11-06",2013),
        "transfer":("2006-03-01","2009-12-31",2008)}
PERIODS={"early":("2013-01-01","2017-12-31"),"bridge":("2018-01-01","2020-12-31"),
       "development":("2021-01-01","2025-12-31"),"recent":("2026-01-01","2026-11-06"),
       "transfer":("2008-01-01","2009-12-31")}
FLOORS={"XAU":1.,"XAG":2.,"EUR":.5,"USD":.5,"USB":.4}
WEIGHTS={"XAG":.4,"EUR":.2,"USD":.2,"USB":.2}
LAG=60_000_000_000
CALENDAR="f4e92bca4168cfe6e4598d3d2a69ac933dfd6c7c94550e056498a418e3efaf5e"
NEWS={"CPI m/m":("cpi",-1.),"Core CPI m/m":("cpi",-1.),"Non-Farm Employment Change":("jobs",-1.),
      "Average Hourly Earnings m/m":("jobs",-1.),"Unemployment Rate":("jobs",1.)}


def calendar(path):
    assert hashlib.sha256(path.read_bytes()).hexdigest()==CALENDAR
    c=pd.read_csv(path,usecols=["DateTime","Currency","Event","Actual","Forecast"])
    c=c[(c.Currency=="USD")&c.Event.isin(NEWS)].copy()
    c["when"]=pd.to_datetime(c.DateTime,utc=True).dt.tz_convert(NY)
    c["day"]=pd.to_datetime(c.DateTime.str[:10])
    c=c[c.day<="2025-03-31"].copy()
    c["timed"]=c.when.dt.strftime("%H:%M").eq("08:30")&c.when.dt.tz_localize(None).dt.normalize().eq(c.day)
    c["family"]=c.Event.map({k:v[0] for k,v in NEWS.items()})
    for k in ["Actual","Forecast"]:
        num=pd.to_numeric(c[k].str.replace("[^0-9.+-]","",regex=True),errors="coerce")
        c[k]=np.where(c[k].str.endswith("M",na=False),num*1000,num)
    c["score"]=np.sign(c.Actual-c.Forecast)*c.Event.map({k:v[1] for k,v in NEWS.items()})
    c[["day","when","family","Event","Actual","Forecast","timed","score"]].to_csv(ROOT/"calendar_audit.csv",index=False)
    usable=c[c.timed&c.score.notna()].groupby(["day","family"]).score.mean().unstack()
    return usable


def price_grid(root,block):
    start,end,first=BLOCKS[block]
    days=pd.bdate_range(start,end)
    bar=np.arange(120,840,5)
    day=days.repeat(len(bar))
    minute=np.tile(bar,len(days))
    when=(day+pd.to_timedelta(minute,unit="min")).tz_localize(NY).tz_convert("UTC")
    a=pd.DataFrame(dict(date=day,minute=minute,window=(minute-120)//120,clock=when,weekday=day.weekday))
    labels={}
    for sym in SYMBOLS:
        market,step=inputs(root,sym,int(start[:4]),int(end[:4]))
        price=market.close
        def at(delta):
            return price.reindex(when+pd.Timedelta(minutes=delta-step)).to_numpy()
        current=at(0)
        sign=-1 if sym=="USD" else 1
        move=sign*(current/at(-15)-1)*10000
        history=pd.DataFrame(np.abs(move.reshape(len(days),-1)))
        scale=history.shift().rolling(63,min_periods=25).quantile(.75)/1.15
        scale=scale.clip(lower=FLOORS[sym]).to_numpy().ravel()
        a[sym]=move/scale
        a[sym+"_bp"]=move
        if sym=="XAU":
            a["scale"]=scale
            a["fast"]=(current/at(-5)-1)*10000/scale
            a["slow"]=(current/at(-60)-1)*10000/scale
            a["last"]=current
            a["first_response"]=(at(1)/current-1)*10000
            iterator=early if block=="transfer" else jobs
            paths=sorted(p for p,_ in iterator(root) if p.name.startswith("OANDA_XAU"))
            v=pd.concat(pd.read_parquet(p,columns=["volume"]) for p in paths)
            assert len(v)==len(price)
            v.index=price.index
            vol=v.volume.rolling(15).sum().reindex(when-pd.Timedelta(minutes=1)).to_numpy()
            past=pd.DataFrame(vol.reshape(len(days),-1)).shift().rolling(63,min_periods=25).median()
            a["activity"]=np.log((1+vol)/(1+past.to_numpy().ravel()))
            gold=market.open.copy()
        for h in [15,60]:
            labels[f"{sym}_forward{h}"]=sign*(at(h)/current-1)*10000/scale
    return a,pd.DataFrame(labels),gold


def pressure(a,omit=None):
    keys=[s for s in WEIGHTS if s!=omit]
    w=np.array([WEIGHTS[s] for s in keys])
    x=a[keys].to_numpy()
    basket=x.clip(-6,6)@(w/w.sum())
    side=np.sign(basket)
    votes=(side[:,None]*x>0).sum(axis=1)
    gap=abs(basket)-side*a.XAU.to_numpy()
    return basket,votes,gap


def select(a,threshold=1.25,gap=.5,omit=None):
    pre,votes,lag=pressure(a,omit)
    ok=(abs(pre)>=threshold)&(votes>=(3 if omit is None else 2))&(lag>=gap)
    # A missing entry cannot give the strategy a second chance later in this block.
    keep=a.loc[ok,["date","window"]].drop_duplicates().index
    frame=a.loc[keep].copy()
    frame["pressure"]=pre[keep]
    frame["votes"]=votes[keep]
    frame["gap_z"]=lag[keep]
    frame["side"]=np.sign(frame.pressure)
    return frame


def events(a,news):
    e=a[(a.minute==515)&a.date.isin(news.index)].copy()
    e=e.join(news,on="date")
    pre,votes,gap=pressure(e)
    e["pressure"],e["votes"],e["gap_z"]=pre,votes,gap
    e["side"]=np.sign(e[["jobs","cpi"]].sum(axis=1))
    return e[e.side.ne(0)&e["last"].notna()]


def outcome(a,gold,delay,horizons):
    z=a[["date","clock"]].copy()
    z["entryUTC"]=a.clock+pd.Timedelta(minutes=delay)
    idx=gold.index.as_unit("ns").asi8
    start=pd.DatetimeIndex(z.entryUTC).as_unit("ns").asi8
    grid=start[:,None]+np.arange(max(horizons)+1)*LAG
    pos=idx.searchsorted(grid)
    assert pos.max()<len(idx)
    miss=idx[pos]!=grid
    hole=np.where(miss.any(axis=1),miss.argmax(axis=1),max(horizons)+1)
    z["available"]=hole>0
    z["first_gap"]=np.where(miss.any(axis=1),hole,-1)
    z["entry"]=gold.values[pos[:,0]]
    for h in horizons:
        j=pos[np.arange(len(pos)),np.minimum(hole,h)]
        z[f"exitUTC{h}"]=gold.index[j]
        z[f"exit{h}"]=gold.values[j]
        z[f"raw{h}"]=(z[f"exit{h}"]/z.entry-1)*10000
    return z


def generate(root,block,news):
    a,labels,gold=price_grid(root,block)
    plans={"base":select(a),"loose":select(a,1.),"strict":select(a,1.5),
           "wide":select(a,.8,.2),"news":events(a,news)}
    for sym in WEIGHTS:
        plans["no_"+sym]=select(a,omit=sym)
    ids=np.unique(np.concatenate([t.index for t in plans.values()]))
    inputs=a.loc[ids].join(labels)
    inputs.to_parquet(ROOT/f"{block}_signals.parquet")
    for delay in [0,1,2,5]:
        t=outcome(inputs,gold,delay,[15,30,60,120] if delay==1 else [60])
        t.to_parquet(ROOT/f"{block}_delay{delay}.parquet")
    candidates=pd.concat([v.assign(rule=k) for k,v in plans.items()])
    candidates.to_parquet(ROOT/f"{block}_candidates.parquet")
    print(block,{k:len(v) for k,v in plans.items()},flush=True)


if __name__=="__main__":
    generate(Path(sys.argv[1]),sys.argv[2],calendar(Path(sys.argv[3])))
