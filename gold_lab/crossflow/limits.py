"""Follow-up comparing market sells/buys with delayed and missed limit orders."""
from engine import ROOT,np,pd,sys,net_bp,NY
from panel import early,jobs,Path,LAG
from tape import plans
from evaluate import summary
from score import FEES

def book(root,block):
    schedule=pd.read_csv(ROOT/f"{block}_bls_trades.csv",parse_dates=["date","clock","entryUTC","exitUTC"])
    t=schedule[(schedule.family=="repricing")&(schedule.model=="hold_15")].sort_values("date").reset_index(drop=True)
    t["side"]=-t.side
    it=early if block=="transfer" else jobs
    files=sorted(p for p,u in it(root) if p.name.startswith("OANDA_XAU"))
    g=pd.concat(pd.read_parquet(f,columns=["time","open","high","low","close"]) for f in files)
    g.index=pd.to_datetime(g.pop("time"),unit="s",utc=True)
    start=pd.DatetimeIndex(t.entryUTC).as_unit("ns").asi8
    clock=g.index.as_unit("ns").asi8
    stamps=start[:,None]+np.arange(31)*LAG
    pos=clock.searchsorted(stamps)
    hole=clock[pos]!=stamps
    end=np.where(hole.any(axis=1),hole.argmax(axis=1),31)
    assert (end>0).all()
    mark=g.close.reindex(t.clock-pd.Timedelta(minutes=1)).values
    # Without a gold decision mark no limit can be submitted. Market control stays in.
    ix=np.arange(len(t))
    result=[]
    for name,dist,deadline in [("market",0,15),("late",0,15),("limit_2",2,15),("limit_4",4,15),
                               ("limit_8",8,15),("longer",4,30)]:
        v=t[["date","release","side","clock","period"]].copy()
        v["mark"]=mark
        v["model"]=name
        side=t.side.values
        if dist:
            resting=mark*(1-side*dist/10000)
            extreme=np.where(side[:,None]>0,g.low.values[pos[:,:5]],g.high.values[pos[:,:5]])
            hit=(side[:,None]*(resting[:,None]-extreme)>=mark[:,None]*.0002)&(np.arange(5)<end[:,None])
            lag=hit.argmax(axis=1)
            filled=hit.any(axis=1)&np.isfinite(mark)
            px=resting
        else:
            lag=np.full(len(t),4 if name=="late" else 0)
            filled=end>lag
            px=g.open.values[pos[ix,lag]]
        x=pos[ix,np.minimum(end,deadline)]
        v["filled"]=filled
        v["entry"]=np.where(filled,px,np.nan)
        v["fill_bar"]=g.index[pos[ix,lag]]
        v.loc[~filled,"fill_bar"]=pd.NaT
        v["exit"]=g.open.values[x]
        v["exitUTC"]=g.index[x]
        v["raw_bp"]=10000*(v.exit/v.entry-1)
        v["market_net2"]=net_bp(side,t.raw_bp,2)
        v["net2"]=net_bp(side,v.raw_bp,2).fillna(0.)
        if name=="market":np.testing.assert_allclose(v.market_net2,v.net2,atol=1e-7)
        result.append(v)
    return pd.concat(result,ignore_index=True)


def replay(root):
    b=plans()["repricing"]["hold_15"]
    meta=pd.read_csv(ROOT.parent/"specialists/quotes.csv",parse_dates=["date"])
    days=pd.DatetimeIndex(meta.date.unique()).sort_values()
    z=b[b.date.isin(days)]
    result=[]
    for r in z.itertuples():
        q=pd.read_parquet(root/f"XAUUSD_{r.date:%Y%m%d}.parquet",columns=["time_msc","bid","ask"])
        q=q[(q.bid>0)&(q.ask>=q.bid)].sort_values("time_msc",kind="stable")
        ts=q.time_msc.to_numpy()
        base=(r.clock.tz_convert(NY).tz_localize(None)+pd.Timedelta(hours=7)).value//1000000
        mark=(q.ask.iloc[ts.searchsorted(base)-1]+q.bid.iloc[ts.searchsorted(base)-1])/2
        side=-r.side
        take=q.ask.values if side==1 else q.bid.values
        for dist in [0,2,4,8]:
            start=base+61000
            entry=ts.searchsorted(start)
            limit=mark*(1-side*dist/10000)
            if dist:
                k=np.flatnonzero((ts>=start)&(ts<base+360000)&(side*(limit-take)>=.01-1e-8))
                entry=k[0] if len(k) else None
            done=ts.searchsorted(base+960000)
            price=(q.bid if side==1 else q.ask).iloc[done]
            fill=(limit if dist else take[entry]) if entry is not None else np.nan
            usd=net_bp(side,10000*(price/fill-1),1) if entry is not None else 0.
            result.append([r.date,dist,side,mark,fill,price,entry is not None,usd])
    pd.DataFrame(result,columns="date distance side mark fill exit filled net1".split()).to_csv(ROOT/"limit_ticks.csv",index=False)


def compare(y):
    rows=[]
    for (period,key),g in y.groupby(["period","model"]):
        hit=g[g.filled]
        rows.append([period,key,len(g),len(hit),g.net2.sum(),g.market_net2.sum(),
                     (hit.net2-hit.market_net2).sum(),g.loc[~g.filled,"market_net2"].sum()])
    out=pd.DataFrame(rows,columns="period model intents fills net_USD market_USD on_fills_delta missed_market_USD".split())
    np.testing.assert_allclose(out.net_USD,out.market_USD+out.on_fills_delta-out.missed_market_USD,atol=1e-6)
    out.to_csv(ROOT/"fill_attribution.csv",index=False)
    print(out.groupby("model")[list(out.columns)[2:]].sum().round(2).to_string())

if __name__=="__main__":
    t=pd.concat([book(Path(sys.argv[1]),"standard"),book(Path(sys.argv[2]),"transfer")],ignore_index=True)
    t.to_csv(ROOT/"limit_trades.csv",index=False)
    compare(t)
    replay(Path(sys.argv[3]))
