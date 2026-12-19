"""Separate unlevered equity replay and assessment of the best historical short leg."""
from engine import ROOT,pd,np,net_bp,PERIODS
from score import FEES


def policies():
    stocks=pd.read_csv(ROOT/"short_trades.csv",parse_dates=["date","entryUTC","exitUTC"])
    for key in ["both","all_shorts","base"]:
        yield "shorts_"+key,stocks[stocks.model==key]
    for family,stem in [("cross",""),("repricing","bls_")]:
        for k in ["base","fade"]:
            t=pd.concat(pd.read_csv(ROOT/f"{b}_{stem}trades.csv",parse_dates=["date","entryUTC","exitUTC"],
                        low_memory=False) for b in ["standard","transfer"])
            yield family+"_"+k,t[(t.family==family)&t.model.eq(k)]


def run():
    rows=[];history=[];yearly=[]
    pool=pd.read_csv(ROOT/"pooled.csv")
    for name,all_trades in policies():
        t=all_trades.sort_values("entryUTC")
        assert not (t.exitUTC>t.entryUTC.shift(-1)).any()
        for fee in FEES:
            dollars=net_bp(t.side,t.raw_bp,fee)
            expect=pool[(pool.model==name)&(pool.fee==fee)].total.item()
            np.testing.assert_allclose(dollars.sum(),expect,atol=1e-6)
            equity=peak=10000.
            maxdd=0.
            ret=[]
            for profit in dollars:
                size=max(0.,min(10000.,equity))
                delta=size*profit/10000
                ret.append(delta)
                equity+=delta
                peak=max(peak,equity)
                maxdd=max(maxdd,1-equity/peak)
            groups=[]
            for a,b in [("2008-01-01","2009-12-31"),("2013-01-01","2026-11-06")]:
                idx=pd.bdate_range(a,b)
                daily=pd.Series(ret,index=t.date).groupby(level=0).sum().reindex(idx,fill_value=0)
                groups.append(daily.resample("W-FRI").sum())
            w=pd.concat(groups)
            assert len(w)==828
            rows.append([name,fee,len(t),len(w),equity,maxdd,w.mean(),w.median(),w.ge(100).sum(),w.ge(1000).sum()])
            history.append(w.rename("netUSD").rename_axis("friday").reset_index().assign(model=name,fee=fee))
            for yr,d in t.groupby(t.date.dt.year):
                r=net_bp(d.side,d.raw_bp,fee)
                yearly.append([name,fee,yr,len(r),r.sum(),r.mean(),r.gt(0).mean()])
    pd.DataFrame(rows,columns="model fee trades weeks ending_equity max_trade_close_DD meanUSD medianUSD weekly100 weekly1000".split()).to_csv(ROOT/"capped.csv",index=False)
    pd.concat(history).to_csv(ROOT/"capped_weekly.csv",index=False)
    pd.DataFrame(yearly,columns="model fee year trades totalUSD per_trade win_rate".split()).to_csv(ROOT/"years.csv",index=False)

if __name__=="__main__":run()
