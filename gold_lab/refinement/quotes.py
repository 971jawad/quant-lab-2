"""Reprice the fixed order schedule on independently labelled historical quotes."""
from positions import HERE,pd,np,execute
from results import sample,strategies,summarize,returns
from inference import stats,blocks
from pathlib import Path

def extract():
    z=pd.read_parquet(HERE/'forecasts.parquet')
    a=pd.read_csv(HERE.parent/'specialists/quotes.csv',parse_dates=['date'])
    assert a.correlation.min()>.80
    cal=pd.DatetimeIndex(a.date.unique()).sort_values()
    assert cal.equals(pd.bdate_range(cal.min(),cal.max()))
    assert len(cal)==129
    x=z[z.date.isin(cal)&z.slot.eq('core')]
    rows=[]
    for r in x.itertuples():
        tape=pd.read_parquet('/tmp/metals/XAUUSD_'+r.date.strftime('%Y%m%d')+'.parquet',
                             columns=['time_msc','bid','ask'])
        tape=tape[(tape.bid>0)&(tape.ask>=tape.bid)].sort_values('time_msc',kind='stable')
        times=tape.time_msc.values
        def clock(x):
            local=x.tz_convert('America/New_York').tz_localize(None)+pd.Timedelta(hours=7)
            assert local.normalize()==r.date
            return local.value//1_000_000
        start=clock(r.entryUTC)
        end=clock(r.exitUTC)
        j=np.searchsorted(times,start)
        if j>=len(times) or times[j]-start>10000:continue
        k=np.searchsorted(times,times[j]+1000)
        e=np.searchsorted(times,end)
        if max(k,e)>=len(times) or times[k]-times[j]>9000:continue
        rows.append([r.date,r.entryUTC,r.exitUTC,times[k]-start,times[e]-end,tape.bid.iloc[k],
                     tape.ask.iloc[k],tape.bid.iloc[e],tape.ask.iloc[e]])
    frame=pd.DataFrame(rows,columns='date entryUTC exitUTC entry_ms exit_ms bid ask close_bid close_ask'.split())
    frame.to_csv(HERE/'quote_marks.csv',index=False)
    print('Requested',len(x),'covered',len(frame))

def run():
    q=pd.read_csv(HERE/'quote_marks.csv',parse_dates=['date','entryUTC','exitUTC'])
    z=pd.read_parquet(HERE/'forecasts.parquet')
    x,cal=sample(z,('2025-06-02','2025-11-27'))
    x=x[x.slot=='core'].reset_index(drop=True)
    assert len(cal)==129
    a=x.merge(q,how='left',on=['date','entryUTC','exitUTC'])
    policies=strategies(a,pd.read_csv(HERE/'choices.csv'))
    marks=[]
    for mult in [1,2,4]:
        frames=[]
        for name,plan in policies.items():
            weight,brake,full=plan
            d=np.sign(weight)
            p=np.where(d>0,a.ask,a.bid)
            close=np.where(d>0,a.close_bid,a.close_ask)
            ratio=close/p
            spread=5000*(a.ask-a.bid+a.close_ask-a.close_bid)/p
            net=d*(ratio-1)*1e4-(1+ratio)*mult-(mult-1)*spread
            # Missing requests remain cash. No substitutions or exit retiming.
            actual=np.where(a.bid.notna(),weight,0.)
            f=execute(a,(actual,brake,full),0,marked=net.to_numpy())
            m=summarize(f,cal)
            m.update(policy=name,missed=int(np.count_nonzero(weight)-len(f)),multiple=mult,
                     spread_bp=spread.loc[f.index].mean())
            m.pop('adverse_dd');m.pop('worst_dip')
            marks.append(m)
            frames.append(returns(f,cal)[1])
        w=pd.concat(frames,axis=1)
        result=stats(w.values,blocks(w.index),both=True)
        for j,i in enumerate(marks[-len(frames):]):
            i.update(result.iloc[j].to_dict())
    s=pd.DataFrame(marks)
    s.to_csv(HERE/'quotes.csv',index=False)
    print(s[(s.multiple<=2)&s.policy.isin(['base','conviction','reduced_joint','learned'])][
             ['policy','trades','missed','spread_bp','multiple','mean','low','high','ex3']].round(3).to_string(index=False))

if __name__=='__main__':
    import sys
    if '--raw' in sys.argv:extract()
    run()
