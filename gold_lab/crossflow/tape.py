"""Reprice fixed signals on Tickmill-labelled bid and ask using delayed entry."""
from engine import ROOT,pd,np,sys,NY,panels,fill,selected,reserve
from panel import Path
from shorts import rules as anchor_rules
from releases import rules as bls_rules
from evaluate import summary


def plans():
    a,prices,_=panels("standard")
    b=a["base"]
    cross={"base":fill(b,prices),"fade":fill(b,prices,side=-b.side),"hold_15":fill(b,prices,h=15),
           "lag_5":fill(b,prices,lag=5),"hold_120":fill(b,prices,h=120)}
    q=pd.read_parquet(ROOT/"standard_release_inputs.parquet")
    bprices={k:pd.read_parquet(ROOT/f"standard_release{k}.parquet") for k in [1,5]}
    bls,_=bls_rules(q,bprices)
    frames={k:bls[k] for k in ["base","fade","hold_15","lag_5","hold_240"]}
    frames["fade_15"]=bls["hold_15"].assign(side=-bls["hold_15"].side)
    x=pd.read_parquet(ROOT/"short_signals.parquet")
    prices={n:pd.read_parquet(ROOT/f"short_fill{n}.parquet") for n in [1,6,16,31]}
    return {"cross":cross,"repricing":frames,"shorts":anchor_rules(x,prices)}


def run(root):
    meta=pd.read_csv(ROOT.parent/"specialists/quotes.csv",parse_dates=["date"])
    assert meta.correlation.min()>.8
    days=pd.DatetimeIndex(meta.date.unique()).sort_values()
    requests=[]
    for family,group in plans().items():
        for model,entries in group.items():
            z=entries[entries.date.isin(days)]
            requests.append(z[["date","clock","entryUTC","hold","side"]].assign(family=family,model=model))
    req=pd.concat(requests,ignore_index=True)
    def read(day):
        q=pd.read_parquet(root/f"XAUUSD_{day:%Y%m%d}.parquet",columns=["time_msc","bid","ask"])
        return q[(q.ask>=q.bid)&(q.bid>0)].sort_values("time_msc",kind="stable")
    logs=[]
    for day,part in req.groupby("date"):
        q=read(day)
        stamp=q.time_msc.to_numpy()
        for i,r in part.iterrows():
            local=r.entryUTC.tz_convert(NY).tz_localize(None)+pd.Timedelta(hours=7)
            assert local.normalize()==day
            start=local.value//1000000
            j=stamp.searchsorted(start)
            if j==len(q) or stamp[j]-start>10000:continue
            k=stamp.searchsorted(stamp[j]+1000)
            if k==len(q) or stamp[k]-stamp[j]>9000:continue
            target=start+int(r.hold)*60000
            tape=q
            z=stamp.searchsorted(target)
            if z==len(q):
                tape=read(day+pd.Timedelta(days=1))
                z=tape.time_msc.searchsorted(target)
            close=tape.time_msc.iloc[z]
            logs.append([i,start,stamp[j],stamp[k],close,close-target,q.bid.iloc[k],q.ask.iloc[k],
                        tape.bid.iloc[z],tape.ask.iloc[z]])
    observed=pd.DataFrame(logs,columns="i start seen filled closed delay_ms bid ask exit_bid exit_ask".split()).set_index("i")
    f=req.join(observed,how="inner").sort_values("entryUTC")
    f["exitUTC"]=f.entryUTC+pd.to_timedelta(f.closed-f.start,unit="ms")
    f["entry"]=np.where(f.side>0,f.ask,f.bid)
    f["exit"]=np.where(f.side>0,f.exit_bid,f.exit_ask)
    ratio=f.exit/f.entry
    f["spread_bp"]=5000*(f.ask-f.bid+f.exit_ask-f.exit_bid)/f.entry
    f["spread_only"]=f.side*(ratio-1)*1e4
    f["observed"]=f.spread_only-(1+ratio)
    f["double"]=f.observed-f.spread_bp-(1+ratio)
    stats=[];records=[]
    for (family,model),g in req.groupby(["family","model"]):
        ok=f[f.index.isin(g.index)]
        t=reserve(ok)
        records.append(t)
        daily=t.groupby("date")[["spread_only","observed","double"]].sum().reindex(days,fill_value=0)
        active=t.groupby("date").size().reindex(days,fill_value=0).resample("W-FRI").sum().gt(0)
        summ=summary(daily,pd.DataFrame({key:active for key in daily}),days[0],days[-1])
        stats.append(summ.assign(model=model,family=family,dates=len(days),trades=len(t),spread_bp=t.spread_bp.mean(),
            missed=len(g)-len(ok),blocked=len(ok)-len(t),late=t.delay_ms.gt(60000).sum()))
    pd.concat(records,ignore_index=True).to_csv(ROOT/"tick_trades.csv",index=False)
    out=pd.concat(stats).rename_axis("cost").reset_index()
    out.to_csv(ROOT/"tick_stats.csv",index=False)
    print(out.query("cost=='observed'")[["family","model","trades","meanUSD","minus_best3","missed","late"]].round(2).to_string(index=False))

if __name__=="__main__":run(Path(sys.argv[1]))
