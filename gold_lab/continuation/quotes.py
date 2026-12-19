"""Reprice V9 decisions on observed sides. Entry can be missed, exits cannot be discarded."""
from features import ROOT,pd,np,Path,NY,sys
from evaluate import summary
from primary import combine


def run(root):
    meta=pd.read_csv(ROOT.parent/"specialists/quotes.csv",parse_dates=["date"])
    dates=pd.DatetimeIndex(meta.date.unique()).sort_values()
    assert meta.correlation.min()>.8
    items=[]
    for source in ["development_trades","main_secondary_trades"]:
        f=pd.read_csv(ROOT/f"{source}.csv",parse_dates=["date","entryUTC","exitUTC"])
        use=f.date.isin(dates)&~f.policy.isin(["unrestricted","walk"])
        items.append(f[use].copy())
    requests=pd.concat(items,ignore_index=True)
    assert (requests.entryUTC.dt.tz_convert(NY).dt.tz_localize(None).add(pd.Timedelta(hours=7)).dt.normalize()==requests.date).all()
    records=[]
    for day,part in requests.groupby("date"):
        q=pd.read_parquet(root/f"XAUUSD_{day:%Y%m%d}.parquet",columns=["time_msc","bid","ask"])
        q=q[(q.ask>=q.bid)&(q.bid>0)].sort_values("time_msc",kind="stable")
        stamps=q.time_msc.to_numpy()
        for i,r in part.iterrows():
            wall=r.entryUTC.tz_convert(NY).tz_localize(None)+pd.Timedelta(hours=7)
            start=wall.value//1_000_000
            j=stamps.searchsorted(start)
            if j==len(q) or stamps[j]-start>10000:continue
            k=stamps.searchsorted(stamps[j]+1000)
            if k==len(q) or stamps[k]-stamps[j]>9000:continue
            target=start+int(r.hold)*60000
            z=stamps.searchsorted(target)
            tape=q
            if z==len(q):
                # Early holiday close. Pay the reopening gap, never drop a filled order.
                path=root/f"XAUUSD_{day+pd.Timedelta(days=1):%Y%m%d}.parquet"
                nxt=pd.read_parquet(path,columns=["time_msc","bid","ask"])
                tape=nxt[(nxt.ask>=nxt.bid)&(nxt.bid>0)].sort_values("time_msc",kind="stable")
                z=tape.time_msc.searchsorted(target)
            closed=tape.time_msc.iloc[z]
            records.append([i,start,stamps[j],stamps[k],closed,closed-target,q.bid.iloc[k],
                            q.ask.iloc[k],tape.bid.iloc[z],tape.ask.iloc[z]])
    fields="i start observe filled closed delay_ms bid ask bid_out ask_out".split()
    observed=pd.DataFrame(records,columns=fields).set_index("i")
    got=requests.join(observed,how="inner").sort_values("entryUTC")
    got["exitUTC"]=got.entryUTC+pd.to_timedelta(got.closed-got.start,unit="ms")
    got["fill_price"]=np.where(got.side>0,got.ask,got.bid)
    got["close_price"]=np.where(got.side>0,got.bid_out,got.ask_out)
    ratio=got.close_price/got.fill_price
    got["spread_bp"]=5000*(got.ask-got.bid+got.ask_out-got.bid_out)/got.fill_price
    got["observed"]=10000*got.side*(ratio-1)-(1+ratio)
    got["double"]=got.observed-got.spread_bp-(1+ratio)
    assert (got.filled-got.observe>=1000).all()
    stats,ledger=[],[]
    for name,req in requests.groupby("policy"):
        valid=got[got.policy==name]
        t=combine(valid)
        ledger.append(t)
        daily=t.groupby("date")[["observed","double"]].sum().reindex(dates,fill_value=0)
        active=t.groupby("date").size().reindex(dates,fill_value=0).resample("W-FRI").sum().gt(0)
        m=summary(daily,pd.DataFrame({k:active for k in daily}),dates[0],dates[-1])
        stats.append(m.assign(policy=name,dates=len(dates),trades=len(t),missed=len(req)-len(valid),
                     overlap=len(valid)-len(t),late_closes=t.delay_ms.gt(60000).sum()))
    frame=pd.concat(stats).rename_axis("cost").reset_index()
    frame.to_csv(ROOT/"tick_stats.csv",index=False)
    pd.concat(ledger,ignore_index=True).to_csv(ROOT/"tick_ledger.csv",index=False)
    print(frame[["policy","cost","trades","meanUSD","minus_best3","weekly100","missed"]].round(2).to_string(index=False))

if __name__=="__main__":run(Path(sys.argv[1]))
