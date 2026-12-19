"""Offline checks on the distributed panels, predictions, fills and ledgers."""
from engine import ROOT,np,pd,panels,primary,predict,BLOCKS,net_bp,PERIODS
from panel import select
from bursts import learn
from pooled import series

def panels_ok():
    for block in BLOCKS:
        a,p,s=panels(block)
        primary_signals=a["base"]
        assert not primary_signals.duplicated(["date","window"]).any()
        assert primary_signals.votes.ge(3).all() and primary_signals.gap_z.ge(.5).all()
        assert primary_signals.pressure.abs().ge(1.25).all()
        assert (p[1].entryUTC==p[1].clock+pd.Timedelta(minutes=1)).all()
        assert (p[1].exitUTC60>=p[1].entryUTC).all()
        # Remove the response and every subsequent mark. No predictor should change.
        before=a["wide"].copy()
        before["first_response"]=9999.
        testyear=before.date.dt.year.max()
        p[1].loc[p[1].date.dt.year==testyear,"raw60"]=5000.
        got,_=predict(before,p[1],testyear)
        stored=pd.read_parquet(ROOT/f"{block}_forecasts.parquet")
        for key in ["model","expanded","ridge","local","no_activity"]:
            np.testing.assert_allclose(got[key],stored.loc[got.index,key])
        folds=pd.read_csv(ROOT/f"{block}_folds.csv",parse_dates=["last_label","first_signal"])
        assert (folds.last_label<folds.first_signal).all() and (folds.last_label.dt.year<folds.year).all()
        events=pd.read_csv(ROOT/f"{block}_bls_trades.csv",parse_dates=["clock","entryUTC"])
        assert events.clock.dt.tz_convert("America/New_York").dt.strftime("%H:%M").eq("08:35").all()
        assert (events.entryUTC-events.clock).dt.total_seconds().ge(60).all()
    print("Checked calendar stamps, annual folds and replacement of future labels")


def ledgers():
    count=0
    for prefix in ["standard","transfer","standard_bls","transfer_bls","short"]:
        stats=pd.read_csv(ROOT/f"{prefix}_stats.csv")
        w=pd.read_csv(ROOT/f"{prefix}_weekly.csv",parse_dates=["friday"])
        t=pd.read_csv(ROOT/f"{prefix}_trades.csv",parse_dates=["date","entryUTC","exitUTC"],low_memory=False)
        if prefix=="short":t["family"]="shorts"
        np.testing.assert_allclose(t.net2,net_bp(t.side,(t.exit/t.entry-1)*10000,2),atol=1e-7)
        keys=["family","period","fee"]
        groups={key:g for key,g in w.groupby(keys)}
        for (fam,period,rule),z in t.groupby(["family","period","model"]):
            z=z.sort_values("entryUTC")
            assert not (z.exitUTC>z.entryUTC.shift(-1)).any()
            ref=groups[fam,period,2].set_index("friday")[rule]
            weekly=z.groupby("date").net2.sum().resample("W-FRI").sum().reindex(ref.index,fill_value=0)
            np.testing.assert_allclose(weekly,ref,atol=1e-7)
        for row in stats.itertuples():
            v=groups[row.family,row.period,row.fee][row.model]
            np.testing.assert_allclose([v.mean(),v.median(),v.sum()],[row.meanUSD,row.medianUSD,row.totalUSD],atol=1e-7)
            assert v.ge(100).sum()==row.weekly100 and v.ge(1000).sum()==row.weekly1000
        count+=len(stats)
    result=series()
    assert result.index.is_unique and len(result.loc[2])==828
    pooled=pd.read_csv(ROOT/"pooled.csv")
    for col in result.columns:
        v=pooled[pooled.model==col].sort_values("fee")
        assert v.meanUSD.diff().dropna().le(1e-7).all()
        np.testing.assert_allclose(v.meanUSD,result[col].groupby(level=0).mean(),atol=1e-7)
    prior=pd.concat(pd.read_csv(ROOT.parent/"continuation"/f"{k}_trades.csv",parse_dates=["entryUTC"])
             for k in ["earlier","development","recent","transfer"])
    z=pd.read_csv(ROOT/"short_trades.csv",parse_dates=["entryUTC"])
    for start,end in [(2013,2017),(2021,2026),(2009,2009)]:
        old=prior[prior.entryUTC.dt.year.between(start,end)&prior.policy.eq("fixed240")].set_index("entryUTC")
        new=z[z.entryUTC.dt.year.between(start,end)&z.model.eq("both")].set_index("entryUTC")
        pd.testing.assert_index_equal(old.index.sort_values(),new.index.sort_values())
        np.testing.assert_allclose(old.net2.sort_index(),new.net2.sort_index(),atol=1e-7)
    print("Reconciled",count,"period, policy and fee summaries, the pooled series and prior short inputs")


def ticks():
    t=pd.read_csv(ROOT/"tick_trades.csv")
    assert (t.filled>=t.seen+1000).all() and (t.closed>=t.filled).all()
    np.testing.assert_allclose(t.entry,np.where(t.side>0,t.ask,t.bid))
    np.testing.assert_allclose(t.exit,np.where(t.side>0,t.exit_bid,t.exit_ask))
    a=pd.read_parquet(ROOT/"bursts.parquet")
    assert (a.last_seen<a.clock_ms).all()
    modified=a.copy()
    modified.loc[modified.date.dt.month==11,"gross"]=-789.
    re=learn(modified)
    np.testing.assert_allclose(a.forecast,re.forecast,equal_nan=True)
    tr=pd.read_parquet(ROOT/"burst_trades.parquet")
    assert (tr.entry>=tr.clock+tr.latency*1000).all() and (tr.exit>=tr.entry+tr.hold*1000).all()
    np.testing.assert_allclose(tr.entry_px,np.where(tr.side>0,tr.ask,tr.bid))
    np.testing.assert_allclose(tr.exit_px,np.where(tr.side>0,tr.outbid,tr.outask))
    for r in pd.read_csv(ROOT/"burst_stats.csv").itertuples():
        x=tr[tr.model==r.model]
        np.testing.assert_allclose((x.pnl-r.fee*(1+x.exit_px/x.entry_px)).sum(),r.totalUSD,atol=1e-6)
    f=pd.read_csv(ROOT/"fill_attribution.csv")
    np.testing.assert_allclose(f.net_USD,f.market_USD+f.on_fills_delta-f.missed_market_USD,atol=1e-7)
    print("Verified opposing quote sides, latency, burst forecasts and missed-fill accounting")

if __name__=="__main__":
    panels_ok()
    ledgers()
    ticks()
