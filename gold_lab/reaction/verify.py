"""Independent crosschecks. Run with OMP_NUM_THREADS=1."""
from study import ROOT,PERIODS,forecast,rules,pd,np
from panel import sample

def trigger_test():
    # Two paths agree through the confirmation minute. Later candles must not affect features.
    day=pd.DatetimeIndex(['2025-06-05'])
    key=pd.Timestamp('2025-06-05T12:30Z')
    minutes=pd.date_range(key-pd.Timedelta(minutes=90),periods=250,freq='min')
    gold=pd.DataFrame(dict(open=100.,high=100.1,low=99.9,close=100.),index=minutes)
    gold.loc[key-pd.Timedelta(minutes=1),['high','close']]=[101.,100.9]
    gold.loc[key]=[100.9,101.,100.5,100.8]
    data=sample(gold,{},day,510)
    assert data.trigger.iloc[0]==key
    gold.loc[key+pd.Timedelta(minutes=1):]*=1.02
    gold.loc[key+pd.Timedelta(minutes=2),['high','low']]=[104.,98.]
    b=sample(gold,{},day,510)
    pd.testing.assert_frame_equal(data.loc[:,:'weekday'],b.loc[:,:'weekday'])
    assert b.entry.iloc[0]==102 and b.buy.iloc[0]<0 and b.sell.iloc[0]>0

def verify():
    trigger_test()
    for name,periods in PERIODS.items():
        p=pd.read_parquet(ROOT/f'{name}_forecast.parquet')
        a=pd.read_parquet(ROOT/f'{name}.parquet')
        assert not (p.exitUTC>p.entryUTC.shift(-1)).any()
        assert (p.entryUTC-p.trigger==pd.Timedelta(minutes=2)).all()
        assert (p[['mfe','mae']]>=0).all().all()
        assert p.side.equals(rules(p).full) or np.array_equal(p.side,rules(p).full)
        # Replace every current-year label. Earlier-year training predictions must survive.
        y=p.date.dt.year.max()
        sub=a.loc[a.date.dt.year>=y-3].copy()
        sub.loc[sub.date.dt.year==y,['outcome','mfe','mae']]=.99
        check=forecast(sub)
        expected=p[p.date.dt.year==y].reset_index(drop=True)
        pd.testing.assert_frame_equal(check.filter(regex='^(prob|est)_'),expected.filter(regex='^(prob|est)_'))
        wk=pd.read_csv(ROOT/f'{name}_weekly.csv')
        trades=pd.read_csv(ROOT/f'{name}_trades.csv',parse_dates=['date']).set_index('date')
        for period,start,end in periods:
            got=trades.loc[start:end].net2.resample('W-FRI').sum()*1e4
            cached=wk[(wk.period==period)&(wk.bp==2)].set_index('friday').full
            cached.index=pd.to_datetime(cached.index)
            np.testing.assert_allclose(got.reindex(cached.index,fill_value=0.),cached,atol=1e-8)
        for r in pd.read_csv(ROOT/f'{name}_stats.csv').itertuples():
            f=wk[(wk.period==r.period)&(wk.bp==r.bp)][r.model]
            assert np.isclose(f.mean(),r.meanUSD) and len(f)==r.weeks
            assert (f>=100).sum()==r.weekly100 and (f<0).sum()==r.lost
    t=pd.read_csv(ROOT/'ticks.csv')
    assert (t.fill-t.observe>=1000).all() and (t.close>t.fill).all()
    assert (t.full_fixed_double<=t.full_fixed_bidask).all()
    assert not pd.read_csv(ROOT/'missing_ticks.csv').side.ne(0).any()
    assert (pd.read_csv(ROOT/'hindsight_only.csv').possible100<=pd.read_csv(ROOT/'hindsight_only.csv').weeks).all()
    print('PASS trigger, stop ordering, annual training separation, weekly P&L, quote checks')
if __name__=='__main__':verify()
