"""All predictors see the same eligibility calendar. Execution sees no labels."""
from pathlib import Path
import numpy as np
import pandas as pd
from sklearn.tree import DecisionTreeRegressor

OUT = Path(__file__).resolve().parent
FEATURES = 'fast slow silver vol dollar yield speed accel'.split()
RULES = 'short_only cutoff_8 hold_240 stop_1R breakeven trail'.split()
NAMES = FEATURES+RULES
SIZE = 2**len(NAMES)
REF = 2047
FEES = [0, 2, 4, 8]


def predictors(history):
    test, forecasts, audit = [], [], []
    for origin, panel in history.groupby("origin"):
        for year, now in panel[panel.date.dt.year >= origin].groupby(lambda i: panel.date.at[i].year):
            cutoff = pd.Timestamp(year=year, month=1, day=1, tz='UTC')
            old = panel[(panel.settled < cutoff) & (panel.x120 < cutoff)]
            assert old.date.max() < now.date.min() and len(old) >= 60
            audit.append([origin,year,len(old),len(now),max(old.x120.max(),old.settled.max()),now.entryUTC.min()])
            target = old.target.clip(-.02,.02).to_numpy()
            x, z = old[FEATURES].to_numpy(), now[FEATURES].to_numpy()
            preds = np.full((len(now),256),target.mean())
            for m in range(1,256):
                cols = [i for i in range(8) if (m>>i)&1]
                tree = DecisionTreeRegressor(max_depth=2,min_samples_leaf=30,random_state=17)
                preds[:,m] = tree.fit(x[:,cols], target).predict(z[:,cols])
            forecasts.append(preds*10000)
            test.append(now)
    return (pd.concat(test,ignore_index=True),np.vstack(forecasts),
            pd.DataFrame(audit,columns='origin year train test last_label first_entry'.split()))


def path_exit(bars, risk, limit, side, switches):
    """One signed stop ladder per path. At an adverse open, pay the open."""
    o,h,l = bars.transpose(2,0,1)
    entry = o[:,0]
    favorable = side*((h if side>0 else l)/entry[:,None]-1)
    adverse = side*((l if side>0 else h)/entry[:,None]-1)
    best = np.maximum.accumulate(favorable,axis=1)
    # Only completed candles may move the active stop.
    best = np.column_stack([np.full(len(entry),-np.inf),best[:,:-1]])
    stop = np.full_like(best,-np.inf)
    r = risk[:,None]
    if switches&1:
        stop = np.maximum(stop,-r)
    if switches&2:
        be = .0004/(1-side*.0002)
        stop = np.maximum(stop,np.where(best>=r,be,-np.inf))
    if switches&4:
        stop = np.maximum(stop,np.where(best>=1.5*r,best-1.5*r,-np.inf))
    hit = (adverse <= stop) & (np.arange(o.shape[1]) < limit[:,None])
    i = np.arange(len(o))
    k = np.where(hit.any(axis=1),hit.argmax(axis=1),limit)
    px = o[i,k]
    is_stop = k < limit
    gap = side*(px/entry-1) < stop[i,k]
    order = is_stop & ~gap
    px = np.where(order,entry*(1+side*stop[i,k]),px)
    return px, k, np.where(is_stop,np.where(gap,'stop_open','stop'),'time')


def run(history, bars):
    events, pred, audit = predictors(history)
    n = len(events)
    assert events.entryUTC.is_unique and events.entryUTC.is_monotonic_increasing
    np.testing.assert_allclose(events.entry,bars[:,0,0])
    sides = np.empty((n,1024),dtype=np.int8)
    for k in range(4):
        action = np.sign(pred)*(np.abs(pred) > (8 if k&2 else 0))
        sides[:,256*k:256*(k+1)] = np.minimum(action,0) if k&1 else action
    paths = []
    for code in range(16):
        minutes = 240 if code&1 else 90
        gap = events.first_gap.to_numpy()
        limit = np.where(gap<0,minutes,np.minimum(minutes,gap))
        for side in [-1,1]:
            px, k, why = path_exit(bars,events.width.to_numpy(),limit,side,code>>1)
            raw = (px/events.entry.to_numpy()-1)*10000
            if code<2:
                np.testing.assert_allclose(raw,events[f'r{minutes}'])
            when = events.entryUTC + pd.to_timedelta(k,unit='min')
            timed = k == limit
            when = when.where(~timed,events[f'x{minutes}'])
            why = np.where(timed & (gap>=0) & (gap<=minutes),'outage',why)
            paths.append(pd.DataFrame(dict(date=events.date,entryUTC=events.entryUTC,
                         entry=events.entry,side=side,exitUTC=when,exit=px,raw=raw,
                         reason=why,code=code,risk_bp=events.width*10000)))
    return events,pred,sides,pd.concat(paths,ignore_index=True),audit


def matrix(events, sides, paths):
    gross, units = (np.zeros((len(events),SIZE)) for _ in range(2))
    for (code,side), path in paths.groupby(['code','side']):
        sl = slice(1024*code,1024*(code+1))
        raw = path.raw.to_numpy()[:,None]
        live = sides==side
        gross[:,sl] += side*raw*live
        units[:,sl] += (2+raw/10000)*live
    return gross, units


def calendar(start, end):
    return pd.Series(0,index=pd.bdate_range(start,end)).resample('W-FRI').sum().index


def weeks(dates):
    grid = calendar('2008-01-01','2009-12-31').append(calendar('2013-01-01','2026-11-06'))
    ix = grid.get_indexer(dates.dt.to_period('W-FRI').dt.end_time.dt.normalize())
    assert len(grid)==828 and min(ix)>=0
    return grid,ix


def reduce(values, ix, n):
    out = np.zeros((n,values.shape[1]),dtype=values.dtype)
    ids, first = np.unique(ix,return_index=True)
    out[ids] = np.add.reduceat(values,first,axis=0)
    return out


def check(events,pred,sides,gross,units,grid,ix):
    active = units[:,REF]>0
    baseline = pd.read_csv(OUT/'reference.csv',parse_dates=['entryUTC','exitUTC']).sort_values('entryUTC')
    assert (sides[active,REF%1024]==-1).all() and len(baseline)==active.sum()==400
    t = events[active].reset_index(drop=True)
    assert (t.entryUTC==baseline.entryUTC).all() and (t.x240==baseline.exitUTC).all()
    assert (t.x240.iloc[:-1].array<t.entryUTC.iloc[1:].array).all()
    np.testing.assert_allclose(t.entry,baseline.entry)
    np.testing.assert_allclose(t.px240,baseline.exit)
    np.testing.assert_allclose(pred[active,255],baseline.score)
    np.testing.assert_allclose((gross[active,REF]-2*units[active,REF]),baseline.net2,atol=1e-8)
    print('Reconciled',len(t),'V10 trades.',len(events),'eligible dates.',len(grid),'weeks.',flush=True)
