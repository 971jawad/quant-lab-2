"""External bid and ask replay. Direction is fixed before the quote and risk decision."""
from study import ROOT,rules,metrics,size,np,pd
from pathlib import Path
import sys

def quote(q,when,wait):
    i=q.time_msc.searchsorted(when)
    if i==len(q) or q.time_msc.iloc[i]-when>wait:return None
    return q.iloc[i]

def run(root):
    qinfo=pd.read_csv(ROOT.parent/'specialists/quotes.csv',parse_dates=['date'])
    assert qinfo.correlation.min()>.8
    dates=pd.DatetimeIndex(qinfo.date.unique()).sort_values()
    p=pd.read_parquet(ROOT/'main_forecast.parquet')
    tape=p[p.date.isin(dates)].copy()
    logs=[];missed=[]
    for day,part in tape.groupby('date'):
        path=root/f'XAUUSD_{day:%Y%m%d}.parquet'
        q=pd.read_parquet(path,columns=['time_msc','bid','ask']).sort_values('time_msc')
        q=q[(q.ask>=q.bid)&(q.bid>0)]
        for i,row in part.iterrows():
            local=row.entryUTC.tz_convert('America/New_York').tz_localize(None)
            start=(local+pd.Timedelta(hours=7)).value//1000000
            seen=quote(q,start,10000)
            fill=quote(q,seen.time_msc+1000,9000) if seen is not None else None
            close=quote(q,start+3600000,60000)
            if fill is None or close is None:
                missed.append((i,day,row.slot,row.side,fill is None,close is None));continue
            spread=(seen.ask-seen.bid)/seen.bid
            risk=size(row.width,0)
            scaled=size(row.width,spread+.0002)
            logs.append(dict(i=i,observe=seen.time_msc,fill=fill.time_msc,close=close.time_msc,
                             spread=spread,risk=risk,scaled=scaled,bid=fill.bid,ask=fill.ask,
                             exit_bid=close.bid,exit_ask=close.ask))
    pd.DataFrame(missed,columns='row day slot side no_entry no_exit'.split()).to_csv(ROOT/'missing_ticks.csv',index=False)
    a=tape.join(pd.DataFrame(logs).set_index('i'),how='inner')
    assert (a.fill-a.observe>=1000).all() and (a.scaled<=a.risk).all()
    r=rules(a)
    out={}
    for k in ['full','always_follow','always_fade','local','prob_only','excursion_only']:
        side=r[k]
        e=np.where(side>0,a.ask,a.bid)
        x=np.where(side>0,a.exit_bid,a.exit_ask)
        base=side*(x/e-1)-side.abs()*.0001*(1+x/e)
        stress=base-side.abs()*(.0001*(1+x/e)+.5*(a.ask-a.bid+a.exit_ask-a.exit_bid)/e)
        for label,alloc in [('fixed',1.),('risk',a.risk),('cost',a.scaled),('inclusive',np.minimum(a.scaled,.0025/(a.width+a.spread+.0002)))]:
            for scenario,net in [('bidask',base),('double',stress)]:
                name=f'{k}_{label}_{scenario}'
                out[name]=(net*alloc).groupby(a.date).sum().reindex(dates,fill_value=0)
                if k=='full':a[name]=net*alloc
    a[['date','slot','side','observe','fill','close','spread','risk','scaled','bid','ask','exit_bid','exit_ask']+[k for k in out if k.startswith('full_')]].to_csv(ROOT/'ticks.csv',index=False)
    d=pd.DataFrame(out)
    d.to_csv(ROOT/'tick_daily.csv')
    m=metrics(d,'quotes','variable')
    m.to_csv(ROOT/'ticks_summary.csv',index_label='model')
    print('missed',len(missed),'of',len(tape),'primary fills',a.side.ne(0).sum())
    print(m.head(6)[['meanUSD','medianUSD','minus_best3','weekly100','lost','idle']])
if __name__=='__main__':run(Path(sys.argv[1]))
