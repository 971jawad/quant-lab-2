"""Leakage, accounting, data provenance and control tests on the compact panel."""
import sqlite3
from pathlib import Path
from results import pd,np,HERE,MAIN,FEES,strategies,sample
from choices import select
from learn import quarter,memory


def independent(t,scores):
    # Recompute the fixed follow-up from the archived prices without using execute().
    for fee in FEES:
        profit=[]
        capital=high=10000.
        worst=0.
        for x in t[t.slot=='core'].itertuples():
            rate=x.no_tape
            leverage=0 if rate<=4 else 1 if rate<8 else 1.5 if rate<16 else 2
            ounces=min(1.e4,capital)*leverage/x.entry
            pnl=ounces*((x.exit-x.entry)*x.side-(x.entry+x.exit)*fee/10000)
            capital+=pnl
            high=max(capital,high)
            worst=max(worst,1-capital/high)
            profit.append([x.date,pnl])
        x=pd.DataFrame(profit,columns=['date','net']).set_index('date')
        week=x.net.reindex(pd.bdate_range(*MAIN),fill_value=0.).resample('W-FRI').sum()
        s=scores[(scores.period=='main')&(scores.fee==fee)&(scores.policy=='reduced_joint')&scores.delayed.eq(0)].iloc[0]
        np.testing.assert_allclose([capital,worst,week.mean(),week.max(),week.min()],
                                   [s.ending,s.dd,s['mean'],s.best,s.worst],atol=1e-7)
        assert (x.net>=100).sum()==s.hit100 and (week>=1000).sum()==s.hit1000


def run():
    panel=pd.read_parquet(HERE/'panel.parquet')
    forecast=pd.read_parquet(HERE/'forecasts.parquet')
    choices=pd.read_csv(HERE/'choices.csv')
    scores=pd.read_csv(HERE/'scores.csv')
    t,days=sample(forecast,MAIN)
    assert len(t[t.slot=='core'])==195 and len(days)==978
    assert not panel.entryUTC.duplicated().any() and (panel.last_input<panel.clock).all()
    assert (panel.clock<panel.entryUTC).all() and (panel.exitUTC>panel.entryUTC).all()
    assert set(t.loc[t.slot=='core','date']).isdisjoint(t.loc[t.slot!='core','date'])
    assert not (panel.entryUTC.shift(-1)<panel.exitUTC).any()
    fit=pd.read_csv(HERE/'training.csv',parse_dates=['last_label','origin'])
    assert (fit.last_label<fit.origin.dt.tz_localize('UTC')-pd.Timedelta(days=7)).all()
    daily=pd.read_csv(HERE/'weekly.csv')
    benchmark=pd.read_csv(HERE/'benchmark.csv')
    for fee in FEES:
        a=daily[(daily.period=='main')&daily.fee.eq(fee)]
        np.testing.assert_allclose(a.base,benchmark.loc[benchmark.fee==fee,'best_prior'],atol=1e-7)
        for s in scores[(scores.period=='main')&scores.fee.eq(fee)&scores.delayed.eq(0)].itertuples():
            np.testing.assert_allclose(a[s.policy].sum()+10000,s.ending,atol=1e-7)
            assert len(a)==s.weeks and (a[s.policy]>=1000).sum()==s.hit1000
    independent(t,scores)
    print('Reconciled all 196 benchmark weeks at three fees and every main equity path.')
    future=['entry','exit','target','target_raw','mae','train_hi','train_lo','live_hi','live_lo','archive_p2','raw','late_open']
    for stamp in ['2024-04-01','2026-10-01']:
        cut=pd.Timestamp(stamp)
        p=panel.copy()
        p.loc[p.date>=cut,future]=-99999
        for core in [True,False]:
            z,_=quarter(p,cut,core)
            old=forecast.loc[forecast.entryUTC.isin(z.entryUTC)]
            for c in ['model','sigma','risk','no_tape'] if core else ['model','risk','sigma']:
                np.testing.assert_allclose(z[c],old[c],atol=1e-9)
    print('Mutating current and later outcomes left entry forecasts and risk estimates unchanged.')
    test=t.copy()
    test[future]=999999.
    original=strategies(t,choices)
    for k,plan in strategies(test,choices).items():
        np.testing.assert_array_equal(plan[0],original[k][0])
    # In a separate DB physically discard entries after the start of 2025.
    with sqlite3.connect(':memory:') as db:
        prior=forecast[forecast.date<'2025-04-01'].copy()
        prior.loc[prior.date>='2025-01-01','raw']=-1e5
        states,log=memory(db,prior)
        trimmed,_=select(db,states)
        pd.testing.assert_frame_equal(trimmed[trimmed.quarter<='2025Q1'],choices[choices.quarter<='2025Q1'])
        np.testing.assert_array_equal(states.admit.values,forecast.loc[forecast.date<'2025-04-01','admit'])
    assert choices.iloc[-1].variant==choices.iloc[-2].variant
    print('Prior-only selection and feedback passed truncation and outcome mutation.')
    q=pd.read_csv(HERE/'quote_marks.csv')
    assert ((q.ask>=q.bid)&(q.close_ask>=q.close_bid)&(q.entry_ms>=1000)).all() and len(q)==36
    sensitivity=pd.read_csv(HERE/'sensitivity.csv')
    for fee in FEES:
        check=sensitivity[(sensitivity.cut==4)&(sensitivity.middle==8)&(sensitivity.high==16)&
                          (sensitivity.cap==2)&(sensitivity.fee==fee)]
        expected=scores[(scores.policy=='reduced_joint')&(scores.fee==fee)&(scores.delayed==0)&(scores.period=='main')]
        np.testing.assert_allclose(check['mean'],expected['mean'])
    print('Quote prices, entry delay and all three central sensitivity cells verified.')


if __name__=='__main__':
    run()
