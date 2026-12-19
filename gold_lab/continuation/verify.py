"""Run against the intermediate panels in the download or after rebuilding."""
from features import ROOT, DATES, np,pd,WINDOWS,clock,NY,past,FEATURES
from train import fit,SETTINGS
from primary import load,manage,trade
from discovery import choose


def clock_test():
    # Destructive perturbation in a small synthetic panel, from the routing minute on.
    days=pd.bdate_range("2025-02-12",periods=3)
    when=clock(days,NY,525)
    idx=pd.date_range(when.min()-pd.Timedelta(hours=4),when.max()+pd.Timedelta(hours=1),freq="min")
    g=pd.DataFrame(dict(open=100.,high=101.,low=99.,close=100.5),index=idx)
    original=past(g,g,when,days)
    for t in when:
        g.loc[t:t+pd.Timedelta(minutes=30)]*=8.
    pd.testing.assert_frame_equal(original,past(g,g,when,days))


def future_test():
    m=load("main","marks")
    s=load("main","inputs")
    for name,data,out in [("anchor",m,"scores"),("asia",s[s.window=="asia"],"sessions")]:
        data=data.copy()
        data.loc[data.date.dt.year==2026,"target_bp"]=99999.
        pred,_=fit(data,2026,name)
        ref=load("main",out)
        if name=="asia":ref=ref[ref.window=="asia"]
        ref=ref[ref.date.dt.year==2026]
        np.testing.assert_allclose(pred.forecast,ref.forecast)
    a=load("main","anchor")
    m=load("main","scores")
    # At each individual exit, changing subsequent path marks must not delay an earlier exit.
    t=manage(a,m)
    m.loc[m.elapsed>120,["move","forecast"]]=10000.
    changed=manage(a,m)
    ids=t.hold.le(120)
    pd.testing.assert_frame_equal(t[ids],changed[ids])
    grid=load("main","grid")
    grid.loc[grid.date.dt.year==2026,"raw_bp"]=-500
    _,audit=choose(grid,2026)
    ref=pd.read_csv(ROOT/"main_schedules.csv")
    pd.testing.assert_frame_equal(audit.reset_index(drop=True),ref[ref.year==2026].reset_index(drop=True),check_dtype=False)


def reconcile():
    n=0
    for block in SETTINGS:
        folds=pd.read_csv(ROOT/f"{block}_folds.csv",parse_dates=["last_outcome","first_decision"])
        assert (folds.last_outcome<folds.first_decision).all()
        assert (folds.last_outcome.dt.year<folds.year).all()
        m=load(block,"scores")
        assert (m.decision==m.entryUTC+pd.to_timedelta(m.elapsed-1,unit="min")).all()
        assert all(c not in FEATURES for c in ["target_bp","settled","still_open","v5"])
        e=load(block,"sessions")
        assert (e.entryUTC-e.decision==pd.Timedelta(minutes=1)).all()
        for policy in ["walk","unrestricted"]:
            r=pd.read_csv(ROOT/f"{block}_schedules.csv")
            take=r[r.selection.isin([policy,"both"])]
            assert not take.duplicated(["year","window"]).any()
            if policy=="walk":assert take.allowed.all()
    v8=pd.read_csv(ROOT.parent/"horizon/timing_weekly.csv")
    for period in DATES:
        block="main" if period in ["recent","development"] else period
        for secondary in [False,True]:
            prefix=f"{block}_secondary_" if secondary else period+"_"
            scores=pd.read_csv(ROOT/f"{prefix}stats.csv")
            weekly=pd.read_csv(ROOT/f"{prefix}weekly.csv")
            scores=scores[scores.period==period]
            weekly=weekly[weekly.period==period]
            n+=len(scores)
            for row in scores.itertuples():
                x=weekly[weekly.bp==row.bp][row.policy]
                np.testing.assert_allclose([x.mean(),x.median(),x.sum()],[row.meanUSD,row.medianUSD,row.totalUSD],atol=1e-7)
                assert (x>=100).sum()==row.weekly100 and (x>=1000).sum()==row.weekly1000
            for _,table in scores.groupby("policy"):
                assert (table.sort_values("bp").totalUSD.diff().dropna()<=1e-7).all()
            t=pd.read_csv(ROOT/f"{prefix}trades.csv",parse_dates=["date","entryUTC","exitUTC"])
            for name,g in t[t.period==period].groupby("policy"):
                assert not (g.exitUTC>g.entryUTC.shift(-1)).any()
                ratio=g.exit/g.entry
                np.testing.assert_allclose(g.net2,g.side*(ratio-1)*10000-2*(1+ratio),atol=1e-7)
                expected=weekly[weekly.bp==2].set_index("friday")[name]
                expected.index=pd.to_datetime(expected.index)
                actual=g.set_index("date").net2.resample("W-FRI").sum().reindex(expected.index,fill_value=0)
                np.testing.assert_allclose(actual,expected,atol=1e-7)
            if not secondary and period!="transfer":
                old=v8[v8.period==("discovery" if period=="development" else period)]
                np.testing.assert_allclose(weekly[["yearly","fixed240"]],old[["yearly","hold_240"]],atol=1e-7)
    print("Reconciled",n,"strategy / period / cost rows and V8")
    q=pd.read_csv(ROOT/"tick_ledger.csv")
    assert (q.filled-q.observe>=1000).all() and (q.closed>=q.filled).all()
    np.testing.assert_allclose(q.fill_price,np.where(q.side>0,q.ask,q.bid))
    np.testing.assert_allclose(q.close_price,np.where(q.side>0,q.bid_out,q.ask_out))
    for r in pd.read_csv(ROOT/"tick_stats.csv").itertuples():
        t=q[q.policy==r.policy]
        assert len(t)==r.trades
        np.testing.assert_allclose(t[r.cost].sum(),r.totalUSD,atol=1e-6)
    f=pd.read_csv(ROOT/"feasibility.csv")
    assert (f.ceiling>=f.net_per_week-1e-7).all() and (f.possible_weeks>=f.hits).all()


if __name__=="__main__":
    clock_test()
    future_test()
    reconcile()
    print("V9 checks passed")
