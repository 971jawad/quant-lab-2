"""Sampled variable bid/ask replay of frozen reference and selected entries."""
from expansion_data import OUT,Path,pd,np
from expansion_report import portfolio
import sys

def fill(t,q):
    side=int(t.side)
    style=t.model.split(':')[-1]
    # Tickmill file clock = NY + seven hours in this archive. V5 cross-check by minute correlation.
    local=t.entryUTC.tz_convert('America/New_York').tz_localize(None)+pd.Timedelta(hours=7)
    start=local.value//1000000
    finish=start+90*60000
    ms=q.time_msc.to_numpy()
    i,j=np.searchsorted(ms,[start,finish])
    if j>=len(ms) or ms[i]-start>10000 or ms[j]-finish>10000:return
    entry=q.ask.iloc[i] if side==1 else q.bid.iloc[i]
    px=q.bid.to_numpy() if side==1 else q.ask.to_numpy()
    spread=q.ask.to_numpy()-q.bid.to_numpy()
    R=t.R/t.px*entry
    exit_index=j
    reason='time'
    if style in ['3R','BE']:
        gap=np.diff(ms[i:j+1]).max()
        a=side*(px[i:j]-entry)
        barrier=-R
        if style=='3R':
            hit=(a<=barrier)|(a>=3*R)
        else:
            prior=np.r_[-np.inf,np.maximum.accumulate(a)[:-1]]
            completed=(ms[i:j]-start)//60000
            first=np.searchsorted(completed,completed)
            barrier=np.where(prior[first]>=R,.0002*entry/(1-side*.0001),-R)
            hit=a<=barrier
        if hit.any():
            exit_index=i+int(hit.argmax())
            reason='target' if a[hit.argmax()]>=3*R else 'stop'
    elif style!='time':raise ValueError(style)
    price=px[exit_index]
    observed=side*(price/entry-1)-.0001*(1+price/entry)
    extra=.5*(spread[i]+spread[exit_index])/entry+.0001*(1+price/entry)
    return [entry,price,reason,1e4*spread[i]/entry,ms[i]-start,ms[exit_index]-start,
            np.diff(ms[i:exit_index+1]).max(initial=0),observed,observed-extra]
def replay(root):
    frozen=pd.read_csv(OUT/'frozen.csv',index_col=0)
    trades=pd.read_csv(OUT/'trades.csv',parse_dates=['date','entryUTC'])
    qinfo=pd.read_csv('specialists/quotes.csv',parse_dates=['date'])
    days=pd.DatetimeIndex(qinfo.date.unique()).sort_values()
    assert qinfo.correlation.min()>.8
    logs=[]
    for day,active in trades[trades.date.isin(days)].groupby('date'):
        q=pd.read_parquet(Path(root)/f'XAUUSD_{day:%Y%m%d}.parquet',columns=['time_msc','bid','ask']).sort_values('time_msc')
        q=q[(q.ask>=q.bid)&(q.bid>0)]
        for row in active.itertuples():
            a=fill(row,q)
            logs.append([day,row.model,row.side,*(a if a else [np.nan]*9)])
    tape=pd.DataFrame(logs,columns='date model side entry exit reason spread_bp latency_ms hold_ms max_gap_ms observed doubled'.split())
    tape.to_csv(OUT/'ticks.csv',index=False)
    missing=tape.loc[tape.observed.isna(),'date'].unique()
    print('Missing observations',len(missing),'of',len(days))
    summary=[]
    for mode in ['observed','gate','doubled']:
        net=tape['doubled' if mode=='doubled' else 'observed']
        if mode=='gate':net=net.where(tape.spread_bp<=.30,0.)
        a=tape.assign(ret=net).pivot(index='date',columns='model',values='ret')
        a=a.reindex(index=days.difference(missing),columns=frozen.index).fillna(0)
        r=portfolio(a,frozen)
        w=r.resample('W-FRI').sum()*10000
        for k in r:
            summary.append([k,mode,len(r),r[k].ne(0).sum(),len(w),w[k].mean(),w[k].drop(w[k].nlargest(3).index).mean(),(w[k]>=100).sum()])
    s=pd.DataFrame(summary,columns='model mode days active weeks weekly ex_top3 hit100'.split())
    s.to_csv(OUT/'quote_summary.csv',index=False)
    print(s.pivot(index='model',columns='mode',values='weekly').round(2))
if __name__=='__main__':replay(sys.argv[1])
