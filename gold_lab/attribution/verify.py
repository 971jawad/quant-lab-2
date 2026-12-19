"""A scalar candle replay independent of trades.path_exit, and structural falsification tests."""
import hashlib
import sqlite3
import numpy as np
import pandas as pd
from trades import OUT, REF, predictors, weeks, path_exit
from ledger import history, decisions
from inference import contrasts


def scalar_exit(candles, width, side, end, flags):
    # Work entirely in price units rather than vectorized signed returns.
    price = candles[0,0]
    floor = -price*width if flags&1 else -np.inf
    for j in range(end):
        o,h,l = candles[j]
        if side*(o-price) <= floor:
            return o,j
        if min(side*(h-price),side*(l-price))<=floor:
            return price+side*floor,j
        gain = max(side*(h-price),side*(l-price))
        if flags&2 and gain>=price*width:
            floor=max(floor,price*.0004/(1-side*.0002))
        if flags&4 and gain>=1.5*price*width:
            floor=max(floor,gain-1.5*price*width)
    return candles[end,0],end


def candles():
    bars = np.load(OUT/'paths.npz')['bars']
    ev = pd.read_parquet(OUT/'decisions.parquet')
    paths = pd.read_parquet(OUT/'exits.parquet')
    recheck = np.zeros(len(ev))
    gap = np.where(ev.first_gap<0,240,ev.first_gap)
    for (code,side),f in paths.groupby(['code','side']):
        ends = np.minimum(gap,240 if code&1 else 90)
        recovered = np.array([scalar_exit(b,w,side,n,code>>1)
                              for b,w,n in zip(bars,ev.width,ends)])
        np.testing.assert_allclose(recovered[:,0],f.exit,rtol=1e-11)
        assert (ev.date.values==f.date.values).all()
        mins = np.minimum(ends,(f.exitUTC-f.entryUTC).dt.total_seconds().to_numpy()/60)
        np.testing.assert_array_equal(recovered[:,1],mins)
        gain = (side*(recovered[:,0]-ev.entry)-.0002*(recovered[:,0]+ev.entry))*1e4/ev.entry
        recheck = np.maximum(recheck,gain)
    summary = pd.read_csv(OUT/'bounds.csv')
    latest = summary[(summary.group=='all_exits')&(summary.fee==2)]
    calendar,ix = weeks(ev.date)
    np.testing.assert_allclose(np.bincount(ix,weights=recheck,minlength=len(calendar)),latest.upper,atol=1e-8)
    print(len(paths),'independent exits, verified best attainable weekly mean',latest.upper.mean())
    toy = np.array([[[100.,102.,99.],[99.,101.,99.],[103.,103.,103.]]])
    px,k,reason = path_exit(toy,np.array([.01]),np.array([2]),1,2)
    assert k[0]==1 and reason[0]=='stop_open' and px[0]==99.


def selections():
    db = sqlite3.connect(f"file:{OUT/'ledger.sqlite'}?mode=ro",uri=True)
    assert db.execute("PRAGMA integrity_check").fetchone()[0]=='ok'
    saved = pd.read_csv(OUT/'choices.csv')
    pd.testing.assert_frame_equal(decisions(db),saved)
    small = sqlite3.connect(':memory:',uri=True)
    small.execute('ATTACH DATABASE ? AS original',(f"file:{OUT/'ledger.sqlite'}?mode=ro",))
    small.execute('CREATE TABLE annual4 AS SELECT * FROM original.annual4 WHERE year < 2019')
    for a,b in zip(history(small,2019,2013),history(db,2019,2013)):
        np.testing.assert_array_equal(a,b)
    test = pd.read_parquet(OUT/'inputs.parquet')
    recent = test[(test.origin==2021)&(test.date.dt.year<=2021)].copy()
    recent.loc[recent.date.dt.year==2021,'target'] = 99999
    t,p,_ = predictors(recent)
    old = np.load(OUT/'predictions.npz')
    idx = pd.read_parquet(OUT/'decisions.parquet').date.dt.year==2021
    np.testing.assert_allclose(p,old['pred'][idx])
    assert db.execute('SELECT COUNT(*) FROM scores').fetchone()[0]==65536
    grid = pd.read_csv(OUT/'grid.csv.gz')
    assert grid.groupby('fee')['mask'].nunique().eq(16384).all()
    sh = pd.read_csv(OUT/'effects.csv')
    assert (sh[sh.scope=='interaction'].groupby('fee').size()==91).all()
    assert (pd.read_csv(OUT/'fits.csv').apply(lambda f:f.last_label<f.first_entry,axis=1)).all()
    w = pd.read_parquet(OUT/'weeks.parquet')
    a = w[(w.model=='reference')&~w.sequential&(w.fee==2)]
    assert abs(a.capped.sum()-2322.83)<.01
    assert len(a)==828 and (a.capped>=100).sum()==32
    # Unique realized sides, then unique sides plus exit prices for selected trades.
    exits = pd.read_parquet(OUT/'exits.parquet')
    s = old['sides']
    side_paths = len(set(row.tobytes() for row in s.T))
    distinct = set()
    for code in range(16):
        u = exits[exits.code==code]
        positive,negative = (u[u.side==sign].exit.to_numpy()[:,None] for sign in (1,-1))
        signed = np.where(s>0,positive,np.where(s<0,-negative,0.)).round(8)
        distinct.update(hashlib.sha256(row.tobytes()).digest() for row in signed.T)
    pd.DataFrame([dict(side_paths=side_paths,sign_and_price_paths=len(distinct),
                       total=16384)]).to_csv(OUT/'path_counts.csv',index=False)
    print('Distinct directions and signed fill paths',side_paths,len(distinct))
    db.close()


def check_sessions():
    x = pd.read_parquet(OUT/'clocks.parquet')
    g = x[(x.shift_min==0)&x[['gold','silver','cut','open0']].notna().all(axis=1)&
          x.gold.ne(0)&x.silver.ne(0)&x.gold.abs().gt(x.cut)].copy()
    t = pd.read_parquet(OUT/'session_orders.parquet')
    t = t[t.model=='joined']
    np.testing.assert_array_equal(g.entryUTC.to_numpy(),t.entryUTC.to_numpy())
    np.testing.assert_array_equal(np.sign(g.silver),t.side)
    independent = (np.sign(g.silver)*(g.px0-g.open0)*1e4-2*(g.open0+g.px0))/g.open0
    np.testing.assert_allclose(independent,t.net2,atol=1e-8)
    assert (g.x0>=g.entryUTC).all() and (g.entryUTC==g.clock+pd.Timedelta(minutes=6)).all()
    a = pd.read_csv(OUT/'sessions.csv')
    joined = a[(a.model=='joined')&(a.fee==2)&(a.lag==0)]
    np.testing.assert_allclose(joined['mean'],independent.sum()/828)
    print('Silver identity and net returns verified on',len(t),'trades')


if __name__=='__main__':
    selections()
    check_sessions()
    candles()
