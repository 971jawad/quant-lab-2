"""Reconcile weekly net P&L and test invariance to changes in future outcomes."""
from forecast import ROOT,pd,np,H,fit,label
from policies import clocks,breaks,net_bp,execute
from timing import timed
from extensions import ranks


def test_calendar():
    p = pd.read_csv(ROOT/"folds.csv",parse_dates=["last_label","first_trigger"])
    assert len(p)==22 and (p.last_label<p.first_trigger).all()
    assert (p.last_label.dt.year<p.year).all()
    a = pd.read_parquet(ROOT/"breaks.parquet")
    assert (a.trigger+pd.Timedelta(minutes=2)==a.entryUTC).all()
    assert len(a)==7672
    for end in [2017,2026]:
        # Recompute a rolling annual fold with arbitrary replacement of test-period labels.
        b = a[a.date.dt.year.between(end-3,end)].copy()
        b.loc[b.date.dt.year==end,[f"r{h}" for h in H]] = -9876.5
        test,_ = fit(b)
        forecast = [f"{key}{h}" for h in H for key in ["p","gain","loss","mag","edge"]]
        np.testing.assert_allclose(test[forecast],a.loc[a.date.dt.year==end,forecast])
    for file,method in [("reference",clocks),("timing",timed),("breaks",breaks),("breaks",ranks)]:
        d = pd.read_parquet(ROOT/f"{file}.parquet")
        fun = lambda frame: method(frame,log=False) if method==clocks else method(frame)
        old = fun(d)
        d.loc[d.date.dt.year==2026,d.columns.str.fullmatch(r"r[0-9]+")] = 5000.
        new = fun(d)
        for k in old:
            pd.testing.assert_frame_equal(old[k],new[k])
    r = ranks(a)
    for key in ["adaptive","local_120"]:
        idx = execute(a,r[key]).index
        prefix = "pooled" if key=="adaptive" else "window"
        for h in [15,30,60,90]:
            m = r[f"{prefix}_match_{h}"]
            assert m.index.equals(idx)
            assert (m.side==r[key].loc[idx,"side"]).all()


def test_holes():
    at = pd.date_range("2025-07-01 10:00",periods=200,tz="UTC",freq="min")
    prices = pd.Series(np.arange(200.)+100,index=at).drop(at[10:13])
    t = label(pd.DataFrame({"entryUTC":[at[0],at[11]]}),prices)
    assert len(t)==1 and t.first_gap.iloc[0]==10
    for h in H:
        assert t[f"x{h}"].iloc[0]==at[13] and t[f"px{h}"].iloc[0]==113


def test_ledgers():
    total = 0
    for prefix in ["","grid_","rank_","timing_","segments_","sizing_"]:
        stats = pd.read_csv(ROOT/f"{prefix}stats.csv")
        weekly = pd.read_csv(ROOT/f"{prefix}weekly.csv",parse_dates=["friday"])
        if prefix!="sizing_":
            trades = pd.read_csv(ROOT/f"{prefix}trades.csv",parse_dates=["date","entryUTC","exitUTC"])
            assert (trades.exitUTC>=trades.entryUTC).all()
            net = net_bp(trades.side,(trades.exit/trades.entry-1)*10000,2)
            np.testing.assert_allclose(trades.net2,net,atol=1e-8)
            for (family,policy,period),v in trades.groupby(["family","policy","period"]):
                assert not (v.exitUTC>v.entryUTC.shift(-1)).any()
                w = weekly[(weekly.family==family)&(weekly.period==period)&(weekly.bp==2)].set_index("friday")
                actual = v.set_index("date").net2.resample("W-FRI").sum().reindex(w.index,fill_value=0)
                np.testing.assert_allclose(actual,w[policy],atol=1e-8)
        else:
            stats["family"] = weekly["family"] = "sizing"
        groups = dict(tuple((key,frame) for key,frame in weekly.groupby(["family","period","bp"])))
        for r in stats.itertuples():
            w = groups[r.family,r.period,r.bp]
            x = w[r.policy]
            assert len(x)==r.weeks and x.ge(100).sum()==r.weekly100 and x.ge(1000).sum()==r.weekly1000
            assert x.between(100,1000).sum()==r.in_band and x.lt(0).sum()==r.lost
            np.testing.assert_allclose([x.mean(),x.median(),x.sum()],[r.meanUSD,r.medianUSD,r.totalUSD],atol=1e-7)
            if "complete" in w:
                np.testing.assert_allclose(x[w.complete].mean(),r.complete_mean,atol=1e-7)
        for _,frame in stats.groupby(["family","period","policy"]):
            assert (frame.sort_values("bp").meanUSD.diff().dropna()<=1e-8).all()
        total += len(stats)
    print("Verified",total,"strategy / period / fee rows")
    grid = pd.read_parquet(ROOT/"grid.parquet")
    ref = pd.read_parquet(ROOT/"reference.parquet")
    anchor = grid[(grid.date.dt.year>=2021)&(grid.slot==525)]
    for k in ["v5","entry","px90","px120"]:
        pd.testing.assert_series_equal(ref[ref.slot==525].set_index("entryUTC")[k],anchor.set_index("entryUTC")[k])
    allocation = pd.read_csv(ROOT/"sizing_choices.csv",parse_dates=["quarter","last_exit"])
    done = allocation.dropna(subset=["last_exit"])
    assert (done.last_exit<done.quarter.dt.tz_localize("UTC")).all()
    q = pd.read_csv(ROOT/"ticks.csv")
    assert (q.seen>=q.start).all() and (q.routing-q.seen>=1000).all()
    assert (q.double<=q.observed).all() and (q.closed>=q.routing).all()
    side = q.side
    np.testing.assert_allclose(q.entry,np.where(side>0,q.ask,q.bid))
    np.testing.assert_allclose(q.exit,np.where(side>0,q.exit_bid,q.exit_ask))
    for r in pd.read_csv(ROOT/"ticks_stats.csv").itertuples():
        z = q[(q.family==r.family)&(q.policy==r.policy)&q.filled]
        assert len(z)==r.trades
        np.testing.assert_allclose(z[r.cost].sum(),r.totalUSD,atol=1e-7)
    print("Verified V5 reference, allocation cutoffs and quote fills")


if __name__=="__main__":
    test_holes()
    test_calendar()
    test_ledgers()
    print("V8 checks passed")
