"""Point-in-time feature panels. Bar times denote the opening of each minute."""
import sys
from pathlib import Path
import numpy as np
import pandas as pd
ROOT=Path(__file__).resolve().parent
sys.path.insert(0,str(ROOT.parent/"horizon"))
from forecast import label, jobs
from grid import inputs, prepare, VARS, DecisionTreeRegressor
from archive import files
from timing import DURATIONS, timed

NY="America/New_York"
WINDOWS={"asia":("UTC",60,240),"london":("Europe/London",480,210),
         "afternoon":(NY,780,165)}
DATES={"earlier":("2013-01-01","2017-12-31"),"development":("2021-01-01","2025-12-31"),
       "recent":("2026-01-01","2026-11-06"),"transfer":("2009-01-01","2009-12-31")}
CUTS=list(range(30,240,30))
PRICE="fast15 fast60 fast120 range60 vol30 pulse position efficiency trend".split()
CAL="weekday month_day month_end".split()
SILVER="metal15 metal60 relative".split()
PATH="elapsed move highwater underwater open_vol impulse15".split()
BASE=PRICE+CAL+SILVER
FEATURES=BASE+PATH+["orig_"+c for c in PRICE+SILVER]


def read(root,start,end,transfer):
    jobs_here=files if transfer else jobs
    paths=[p for p,u in jobs_here(root) if int(start[:4])<=int(p.name.split("_")[-1][:4])<=int(end[:4])]
    def asset(sym,cols):
        data=pd.concat(pd.read_parquet(p,columns=["time",*cols])
                       for p in sorted(paths) if p.name.startswith("OANDA_"+sym))
        data.index=pd.to_datetime(data.pop("time"),unit="s",utc=True)
        assert data.index.is_unique and data.index.is_monotonic_increasing and (data>0).all().all()
        return data
    return asset("XAU",["open","high","low","close"]),asset("XAG",["open","close"])


def clock(days,zone,minute):
    return (days+pd.Timedelta(minutes=minute)).tz_localize(zone).tz_convert("UTC")


def past(g,s,when,days):
    # At decision t use bars stamped t-1 or earlier. Fill available at t+1.
    offsets=np.arange(-120,0)
    ix=pd.to_datetime((when.as_unit("ns").asi8[:,None]+offsets*60000000000).ravel(),utc=True)
    o,h,l,c=g.reindex(ix).to_numpy().reshape(len(days),120,4).transpose(2,0,1)
    a=pd.DataFrame({"date":days,"decision":when,"entryUTC":when+pd.Timedelta(minutes=1),
                    "last":c[:,-1],"weekday":days.weekday,"month_day":days.day,
                    "month_end":(days.days_in_month-days.day<=3).astype(float)})
    for n in [15,60,120]:
        a[f"fast{n}"]=10000*(a["last"]/o[:,-n]-1)
    for n in [15,60]:
        b=s.open.reindex(when-pd.Timedelta(minutes=n)).values
        end=s.close.reindex(when-pd.Timedelta(minutes=1)).values
        a[f"metal{n}"]=10000*(end/b-1)
    a["relative"]=a.fast60-a.metal60
    hi=h[:,-60:].max(axis=1)
    lo=l[:,-60:].min(axis=1)
    bars=(c[:,-60:]/o[:,-60:]-1)*10000
    a["vol30"]=bars[:,-30:].std(axis=1)
    a["pulse"]=bars[:,-10:].std(axis=1)/(bars.std(axis=1)+.01)
    a["range60"]=(hi-lo)/a["last"]*10000
    a["position"]=(a["last"]-lo)/(hi-lo+1e-8)
    a["efficiency"]=a.fast60/(np.abs(bars).sum(axis=1)+1)
    a["trend"]=a.fast15-.25*a.fast60
    return a


def anchor_signals(g,s,days,first_test):
    st=prepare(g)[["vol","range15"]]
    f=inputs(g,s,days,525,st).dropna(subset=VARS)
    f=label(f,g.open,[120])
    f["v5"]=0.
    for year in range(first_test,days.year.max()+1):
        start=pd.Timestamp(f"{year}-01-01",tz="UTC")
        train=f.loc[(f.x120<start)&(f.settled<start)&f.expansion]
        use=(f.date.dt.year==year)&f.expansion
        if len(train)<60 or not use.any():
            continue
        tree=DecisionTreeRegressor(max_depth=2,min_samples_leaf=30,random_state=17)
        tree.fit(train[VARS],train.target.clip(-.02,.02))
        pred=tree.predict(f.loc[use,VARS])
        f.loc[use,"v5"]=np.sign(pred)*(np.abs(pred)>.0008)
    return f.loc[f.v5.ne(0)].set_index("entryUTC").v5


def checkpoint(g,s,a,h):
    dates=pd.DatetimeIndex(a.date)
    entry=pd.DatetimeIndex(a.entryUTC)
    when=entry+pd.Timedelta(minutes=h-1)
    t=past(g,s,when,dates)
    # Intratrade history includes entry through h-2, never the routing minute.
    offsets=np.arange(h-1)
    ix=pd.to_datetime((entry.as_unit("ns").asi8[:,None]+offsets*60000000000).ravel(),utc=True)
    op,hi,lo,cl=g.reindex(ix).to_numpy().reshape(len(a),h-1,4).transpose(2,0,1)
    t["elapsed"]=h
    t["move"]=10000*(t["last"]/a.entry-1)
    t["highwater"]=10000*(hi.max(axis=1)/a.entry-1)
    t["underwater"]=10000*(lo.min(axis=1)/a.entry-1)
    t["open_vol"]=10000*(cl/op-1).std(axis=1)
    t["impulse15"]=t.fast15-t["move"]*15/h
    for c in PRICE+SILVER:
        t["orig_"+c]=a[c]
    t["entryUTC"]=a.entryUTC
    t["v5"]=a.v5
    t["still_open"]=(a.first_gap.lt(0)|a.first_gap.gt(h))&t["last"].notna()
    t["target_bp"]=10000*(a[f"px{h+30}"]/a[f"px{h}"]-1)
    t["settled"]=a[f"x{h+30}"]
    return t


def build(root,start,end,first,transfer=False):
    gold,silver=read(root,start,end,transfer)
    days=pd.bdate_range(start,end)
    when=clock(days,NY,525)
    gold_days=label(past(gold,silver,when,days),gold.open,DURATIONS)
    sig=anchor_signals(gold,silver,days,first)
    gold_days["v5"]=gold_days.entryUTC.map(sig).fillna(0.)
    gold_days["slot"]=525
    gold_days["width"]=(gold_days.range60/10000).clip(.0025,.008)
    a=gold_days[gold_days.v5.ne(0)].copy()
    if not transfer:
        vintage=pd.read_parquet(ROOT.parent/"horizon/timing.parquet")
        old=vintage[vintage.date.between(start,end)].set_index("entryUTC")
        pd.testing.assert_series_equal(old.v5,a.set_index("entryUTC").v5)
        for h in DURATIONS:
            np.testing.assert_allclose(old[f"px{h}"],a[f"px{h}"])
    a["yearly"]=timed(a)["yearly"].hold_min
    if transfer:
        assert a.yearly.eq(90).all()
    marks=pd.concat([checkpoint(gold,silver,gold_days,h) for h in CUTS],ignore_index=True)
    sessions=[]
    for name,(zone,minute,h) in WINDOWS.items():
        obs=past(gold,silver,clock(days,zone,minute),days)
        obs=obs[obs["last"].notna()]
        table=label(obs,gold.open,[h])
        table["window"]=name
        table["hold"]=h
        table["target_bp"]=table[f"r{h}"]
        table["settled"]=table[f"x{h}"]
        table["exit"]=table[f"px{h}"]
        sessions.append(table[["date","decision","entryUTC","entry","window","target_bp",
                               "settled","exit","hold","first_gap",*BASE]])
    return a.reset_index(drop=True), marks, pd.concat(sessions,ignore_index=True)
