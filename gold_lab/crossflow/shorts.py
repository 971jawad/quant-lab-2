"""Exploratory attribution of the earlier model by event day, sign and routing delay."""
from engine import ROOT,pd,np,sys,PERIODS,fill,selected
from panel import Path,NY,outcome,early,jobs
from score import assess
from grid import VARS,inputs,prepare,DecisionTreeRegressor
from forecast import label

# Origin retained through the omitted bridge, reset for the original modern V5 period.
SETS=[("2006-03-01","2009-12-31",2008),("2010-01-01","2020-12-31",2013),("2018-01-01","2026-11-06",2021)]


def make(root,setup,calendar):
    start,end,first=setup
    iterator=early if first==2008 else jobs
    paths=[p for p,_ in iterator(root) if int(start[:4])<=int(p.name.split("_")[-1][:4])<=int(end[:4])]
    def read(sym,cols):
        files=sorted(p for p in paths if p.name.startswith("OANDA_"+sym))
        data=pd.concat(pd.read_parquet(f,columns=["time",*cols]) for f in files)
        data.index=pd.to_datetime(data.pop("time"),unit="s",utc=True)
        return data
    g=read("XAU",["open","high","low","close"])
    s=read("XAG",["open","close"])
    f=inputs(g,s,pd.bdate_range(start,end),525,prepare(g)[["vol","range15"]]).dropna(subset=VARS)
    f=label(f,g.open,[120])
    f=f[f.expansion].copy()
    f["score"]=0.
    for year in range(first,int(end[:4])+1):
        cut=pd.Timestamp(f"{year}-01-01",tz="UTC")
        old=f[(f.x120<cut)&(f.settled<cut)]
        now=f.date.dt.year==year
        if len(old)<60 or not now.any():continue
        tree=DecisionTreeRegressor(max_depth=2,min_samples_leaf=30,random_state=17)
        tree.fit(old[VARS],old.target.clip(-.02,.02))
        f.loc[now,"score"]=tree.predict(f.loc[now,VARS])*10000
    v=f[(f.date.dt.year>=first)&(f.date.dt.year<=int(end[:4]))].copy()
    if first==2013:v=v[v.date.dt.year<2021]
    v["side"]=np.sign(v.score)*v.score.abs().gt(8)
    v["release"]=v.date.map(calendar)
    v["clock"]=v.entryUTC-pd.Timedelta(minutes=1)
    v["window"]=3
    v["minute"]=525
    v["pressure"]=np.nan
    v["gap_z"]=np.nan
    result=v[["date","clock","window","minute","pressure","gap_z","score","side","release"]].reset_index(drop=True)
    panels={k:outcome(result,g.open,k,[90,120,240] if k==1 else [241-k]) for k in [1,6,16,31]}
    return result,panels


def rules(a,prices):
    v=a[a.side.ne(0)]
    short=v[v.side.lt(0)]
    core=short[short.release.isna()]
    ordinary=a[a.release.isna()]
    def orders(t,h=240,lag=1):
        z=fill(t,prices,h=h,lag=lag)
        z["source"]="anchor"
        z["score"]=t.score
        z["release"]=t.release
        return z
    group=dict(base=orders(core),both=orders(v),all_shorts=orders(short),
          release_only=orders(short[short.release.notna()]),high_vol=orders(ordinary.assign(side=-1.)),
          other_longs=orders(v[v.release.isna()&v.side.gt(0)]),
          hold_90=orders(core,h=90),hold_120=orders(core,h=120))
    for wait in [5,15,30]:group[f"delay_{wait}"]=orders(core,h=240-wait,lag=wait+1)
    return group


def matched(core,universe,period,start,end):
    weeks=len(pd.Series(0,index=pd.bdate_range(start,end)).resample("W-FRI").sum())
    obs=core[core.date.between(start,end)]
    rng=np.random.default_rng(1131)
    paths=np.zeros(5000)
    for year,t in obs.groupby(obs.date.dt.year):
        u=universe[universe.date.dt.year==year]
        assert t.entryUTC.isin(u.entryUTC).all()
        idx=rng.random((5000,len(u))).argsort(axis=1)[:,:len(t)]
        paths+=u.net2.to_numpy()[idx].sum(axis=1)
    actual=obs.net2.sum()
    return [period,len(obs),actual/weeks,paths.mean()/weeks,*np.quantile(paths/weeks,[.025,.975]),
            (1+(paths>=actual).sum())/5001]


def run(a,prices):
    plans=rules(a,prices)
    out=[];log=[];trades=[]
    for period,(start,end) in PERIODS.items():
        res=assess(plans,period,start,end,"shorts")
        out.append(res)
        log.append(matched(selected(plans["base"]),selected(plans["high_vol"]),period,start,end))
        for k,t in plans.items():
            z=selected(t[t.date.between(start,end)])
            trades.append(z.assign(period=period,model=k))
    for k in ["stats","weekly","bootstrap"]:
        pd.concat([z[k] for z in out],ignore_index=True).to_csv(ROOT/f"short_{k}.csv",index=False)
    pd.concat(trades,ignore_index=True).to_csv(ROOT/"short_trades.csv",index=False)
    pd.DataFrame(log,columns="period trades meanUSD random_mean low high tail_p".split()).to_csv(ROOT/"short_matched.csv",index=False)


if __name__=="__main__":
    cal=pd.read_csv(ROOT/"bls_schedule.csv",parse_dates=["date"]).set_index("date").release
    data=[make(Path(sys.argv[2] if o[2]==2008 else sys.argv[1]),o,cal) for o in SETS]
    a=pd.concat([d[0] for d in data],ignore_index=True)
    prices={n:pd.concat([d[1][n] for d in data],ignore_index=True) for n in [1,6,16,31]}
    assert a.clock.is_unique
    a.to_parquet(ROOT/"short_signals.parquet")
    for n,z in prices.items():z.to_parquet(ROOT/f"short_fill{n}.parquet")
    run(a,prices)
