"""Independent ledger, replay leakage challenges and reconciliation to the frozen control."""
import sqlite3,json
from allocation import (ROOT,DB,BASE,MAIN,FEES,SPLIT,pd,np,subset,plans,account,
                        weights,portfolio,COMPARE,PORT)
from execution import SPAN,KEYS,marked
from engine import panel,quarterly,orders,REVIEW
from nominate import choose


def ledger(x,p,fee,brake=None,quoted=False):
    actual,used,draw,blocked=account(x,p,fee,quoted=quoted,brake=brake)
    assert not blocked.any()
    for j,name in enumerate(p):
        bal=peak=1e4
        last=None
        end=None
        expected=np.zeros((len(x),3))
        for i in np.flatnonzero(p[name]):
            a=x.iloc[i]
            if quoted and pd.isna(a.ask):continue
            assert end is None or end<a.entryUTC
            end=a.exitUTC
            if a.date!=last:opening=bal
            last=a.date
            m=p[name].iat[i]
            if quoted:
                price,close=(a.ask,a.close_bid) if m>0 else (a.bid,a.close_ask)
            else:price,close=a.entry,a.exit
            risk=1.-bal/peak
            factor=1.
            if brake is not None and brake[j]:
                if risk>=.1:factor=.25
                elif risk>=.05:factor=.5
            ounces=m*min(bal,1e4,opening)*factor/price
            delta=ounces*(close-price)-abs(ounces)*(price+close)*fee/1e4
            bal+=delta;peak=max(peak,bal)
            expected[i]=delta,abs(ounces)*price,1-bal/peak
        np.testing.assert_allclose(expected[:,:2],np.c_[actual[:,j],used[:,j]],atol=1e-8)
        np.testing.assert_allclose(expected[:,2].max(),draw[:,j].max(),atol=1e-10)


def verify():
    w=pd.read_csv(ROOT/'weekly.csv')
    ref=pd.read_csv(ROOT/'reference.csv')
    path=ROOT.parent/'refinement/weekly.csv'
    if path.exists():
        upstream=pd.read_csv(path)
        pd.testing.assert_frame_equal(ref,upstream.loc[upstream.period=='main',ref.columns].reset_index(drop=True))
    v=ref.merge(w[w.period=='main'],on=['friday','fee'],validate='1:1')
    assert len(v)==len(ref)==588
    for a,b in [('base','V11_leader'),('reduced_joint','V12_filtered'),('reduced_tiers',BASE)]:
        np.testing.assert_allclose(v[a],v[b],atol=1e-10)
    t=pd.read_parquet(ROOT/'predictions.parquet')
    t0,audit=quarterly(panel(until=REVIEW[-1]))
    pd.testing.assert_frame_equal(t0,t[t.date<=REVIEW[-1]],check_dtype=False,atol=1e-10)
    primary,review=choose(t0)
    lock=json.loads((ROOT/'nomination.json').read_text())
    assert primary==lock['choice']==BASE and lock['passed']==review.passes.sum()==0
    assert review[review.secondary].nlargest(1,'paired_ex3').policy.item()==lock['followup']==SPLIT
    assert len(review)==84 and len(review[review.secondary])==4
    # Rewrite current and future prices and outcomes, keeping as-of predictors fixed.
    a=panel()
    assert (a.clock<a.entryUTC).all() and (a.entryUTC<a.exitUTC).all()
    assert not (a.entryUTC.shift(-1)<a.exitUTC).any()
    a.loc[a.date>='2026-01-01',['target','entry','exit','late_entry','raw']]=-98765.
    revised,audit=quarterly(a)
    assert (audit.last_label<audit.first_order).all()
    original=subset(t,('2026-01-01','2026-03-31'))
    test=subset(revised,('2026-01-01','2026-03-31'))
    forecast=[k+str(i) for i in range(8) for k in ('a','r')]
    np.testing.assert_array_equal(original[forecast],test[forecast])
    pd.testing.assert_frame_equal(orders(original)[0],orders(test)[0])
    x=subset(t,MAIN)
    with sqlite3.connect(DB) as db:
        p,brake=portfolio(db,x)
        temp=sqlite3.connect(':memory:')
        db.backup(temp)
        temp.execute("DELETE FROM sleeves WHERE friday >= '2025-12-25'")
        for d in pd.date_range('2023-01-01','2026-01-01',freq='QS'):
            pd.testing.assert_frame_equal(weights(db,d)[0],weights(temp,d)[0])
        temp.close()
    for fee in FEES:ledger(x,p,fee,brake)
    q=subset(t,SPAN).merge(pd.read_parquet(ROOT/'quote_marks.parquet'),on=KEYS,validate='1:1')
    assert len(q)==1911
    y=marked(q,1,1)
    assert (y.entryUTC>=q.entryUTC+pd.Timedelta(seconds=1)).all()
    assert (y.exitUTC>=q.exitUTC+pd.Timedelta(seconds=1)).all()
    ledger(y,plans(q),1,quoted=True)
    assert (pd.read_csv(ROOT/'allocation.csv').query("period=='main'").marked_dd.notna()).all()
    print('Passed 1,764 weekly checks, nomination, quarterly timestamp tests, SQLite truncation and independent bar and quote ledgers.')


if __name__=='__main__':verify()
