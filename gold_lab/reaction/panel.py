"""Assemble first observed gold breakouts. State inputs end before the routing minute."""
from pathlib import Path
import numpy as np
import pandas as pd
import sys
from get_data import jobs
HERE=Path(__file__).parent
NY='America/New_York'
SLOTS=(180,510,615,780)

def read(root,first,last):
    paths=[p for p,_ in jobs(root) if first<=int(p.name.split('_')[-1][:4])<=last]
    def one(sym,fields):
        fs=sorted(p for p in paths if p.name.startswith('OANDA_'+sym))
        assert len(fs)==(last-first+1)*12
        frame=pd.concat(pd.read_parquet(p,columns=['time',*fields]) for p in fs)
        frame.index=pd.to_datetime(frame.pop('time'),unit='s',utc=True)
        if not frame.index.is_monotonic_increasing or not frame.index.is_unique or not (frame>0).all().all():
            raise ValueError(f'Check {sym} data')
        return frame
    return one('XAU',['open','high','low','close']),{k:one(k,['close']).close for k in ['XAG','EURUSD','USDJPY','USB10Y']}

def sample(g,refs,days,slot):
    time=(days+pd.Timedelta(minutes=slot)).tz_localize(NY).tz_convert('UTC')
    def grid(minutes):
        return pd.to_datetime((time.asi8[:,None]+np.array(minutes)*60000000000).ravel(),utc=True)
    # 65 minutes of lookback, through the last possible entry decision.
    hist=g.reindex(grid(range(-65,41))).values.reshape(len(days),106,4)
    prior=hist[:,:105,:].reshape(len(days),21,5,4)
    high=prior[:,:,:,1].max(axis=2)
    low=prior[:,:,:,2].min(axis=2)
    def windows(a):return np.lib.stride_tricks.sliding_window_view(a,12,axis=1)[:,:9]
    ceiling=windows(high).max(axis=2)
    floor=windows(low).min(axis=2)
    typical=np.median(windows(high-low),axis=2)
    # Both-sided sweeps are ineligible. Condition only on pre-trigger data.
    up=high[:,12:]>ceiling
    down=low[:,12:]<floor
    span=high[:,12:]-low[:,12:]
    mask=(up^down)&(span>=1.25*typical)&(typical>0)
    ii=np.flatnonzero(mask.any(axis=1))
    j=mask[ii].argmax(axis=1)
    d=np.where(up[ii,j],1.,-1.)
    trigger=time[ii]+pd.to_timedelta(j*5,unit='min')
    ix=ii,j
    base=typical[ix]
    end=65+j*5
    last=hist[ii,end-1,3]
    post=hist[ii,end,3]
    level=np.where(d>0,ceiling[ix],floor[ix])
    peak=np.where(d>0,high[ii,j+12],low[ii,j+12])
    f=pd.DataFrame(dict(date=days[ii],slot=slot,trigger=trigger,break_side=d,break_level=level,
                        signal_close=post,prior_close=last,minute=j*5))
    f['width']=(2*base/last).clip(.0025,.008)
    f['range_ratio']=span[ix]/base
    f['prior_vol']=base/last
    f['hour_width']=(ceiling[ix]-floor[ix])/base
    f['approach']=d*(hist[ii,end-6,3]-hist[ii,end-65,0])/base
    f['impulse']=d*(last-hist[ii,end-5,0])/base
    f['pierce']=d*(peak-level)/base
    f['hold']=d*(last-level)/base
    f['giveback']=d*(peak-last)/base
    f['reaction']=d*(post-last)/base
    f['confirmed']=d*(post-level)/base
    f['weekday']=days[ii].weekday
    # Currency and note timestamps identify the OPEN of a five-minute bar.
    for k,a in refs.items():
        lag=1 if k=='XAG' else 5
        def prior_close(n):
            return a.reindex(trigger-pd.Timedelta(minutes=n+lag),method='ffill',
                             tolerance=pd.Timedelta(minutes=5)).values
        for n in (5,30):
            f[k+str(n)]=d*(prior_close(0)/prior_close(n)-1)*1e4
    # Futures are accessed only after a date's trigger has been selected.
    entry=trigger+pd.Timedelta(minutes=2)
    grid2=entry.asi8[:,None]+np.arange(61)*60000000000
    pos=g.index.asi8.searchsorted(grid2)
    if (pos>=len(g)).any():raise ValueError('incomplete last date')
    present=g.index.asi8[pos]==grid2
    values=g.values[pos]
    first_hole=np.where(present.all(axis=1),60,present.argmin(axis=1))
    index=np.arange(len(ii))
    e=values[:,0,0]
    exitpx=values[index,first_hole,0]
    f['available']=present[:,0]&np.isfinite(post)
    f['gap']=~present.all(axis=1)
    f['entryUTC']=entry
    f['exitUTC']=g.index[pos[index,first_hole]]
    f['entry']=e
    f['exit']=exitpx
    f['outcome']=d*(exitpx/e-1)
    before=np.arange(60)[None,:]<first_hole[:,None]
    h=np.where(before,values[:,:60,1],e[:,None])
    l=np.where(before,values[:,:60,2],e[:,None])
    hi=np.maximum(h.max(axis=1),exitpx)
    lo=np.minimum(l.min(axis=1),exitpx)
    f['mfe']=np.where(d>0,hi/e-1,1-lo/e)
    f['mae']=np.where(d>0,1-lo/e,hi/e-1)
    # Gap-aware stops. If both barriers trade in one minute, take the loss first.
    for side,key in [(1,'buy'),(-1,'sell')]:
        step=f.width.values*e
        stop=e-side*step
        goal=e+side*2*step
        out=exitpx.copy()
        held=np.ones(len(out),bool)
        for t in range(60):
            o=values[:,t,0]
            for condition,price in [
                ((side*(o-stop)<=0)|(side*(o-goal)>=0),o),
                (l[:,t]<=stop if side>0 else h[:,t]>=stop,stop),
                (h[:,t]>=goal if side>0 else l[:,t]<=goal,goal)]:
                take=held&condition&before[:,t]
                out[take]=price[take]
                held[take]=False
        f[key]=out/e-1
    return f

if __name__=='__main__':
    root=Path(sys.argv[1])
    back='--back' in sys.argv
    first,last=(2010,2017) if back else (2018,2026)
    g,refs=read(root,first,last)
    days=pd.bdate_range(str(first)+'-01-01','2017-12-31' if back else '2026-12-10')
    panel=pd.concat([sample(g,refs,days,m) for m in SLOTS]).sort_values(['date','slot'])
    assert (panel.exitUTC>=panel.entryUTC).all() and not panel.duplicated(['date','slot']).any()
    print(panel.groupby('slot')[['available','gap']].agg(['size','sum']))
    panel.to_parquet(HERE/('old.parquet' if back else 'main.parquet'),index=False)
