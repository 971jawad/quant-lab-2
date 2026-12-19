"""Reproduce V11 selections and attach only information known before the order."""
import sys, sqlite3, json
from pathlib import Path
import numpy as np
import pandas as pd

HERE = Path(__file__).resolve().parent
LAB = HERE.parent
OLD = LAB/'attribution'
sys.path.insert(0,str(OLD))
from pool import history,allocate
from windows import read


def leaders(db):
    # Choose without loading a single future order. Check the original frozen choice.
    rows=[]
    for q in pd.period_range('2023Q1','2026Q3',freq='Q'):
        a,b = history(db,q.start_time)
        scores = allocate(a,b)
        name = scores.index[scores.best_prior==1].item()
        saved = db.execute('SELECT name FROM v11_allocations WHERE quarter=? AND best_prior=1',(str(q),)).fetchone()[0]
        assert saved==name
        rows.append([str(q),a.index.max(),len(a.columns),name])
    rows.append(['2026Q4',*rows[-1][1:]])
    sel=pd.DataFrame(rows,columns=['quarter','last_train_day','prior_variants','chosen'])
    sel.to_csv(HERE/'lineage.csv',index=False)
    assert set(sel.chosen)=={'horizon/timing/hold_210','continuation/winners_only'}
    return sel.set_index('quarter').chosen


def core(db):
    chosen=leaders(db)
    f=pd.read_parquet(OLD/'decisions.parquet')
    pre=np.load(OLD/'predictions.npz')
    pred=pre['pred']
    f['side']=pre['sides'][:,767].astype(float)
    np.testing.assert_array_equal(f.side,np.sign(pred[:,255])*(np.abs(pred[:,255])>8))
    f['conviction']=abs(pred[:,255])
    side=f.side.to_numpy()[:,None]
    f['consensus']=(np.sign(pred[:,1:])*side).mean(axis=1)
    f['strong_consensus']=((pred[:,1:]*side)>8).mean(axis=1)
    without=255-2**np.arange(8)
    f['deletion_vote']=(np.sign(pred[:,without])*side).mean(axis=1)
    f['dispersion']=np.std(pred[:,1:],axis=1)
    f['no_macro_vote']=pred[:,255-16-32]*side[:,0]
    f=f[(f.side!=0)&(f.date>='2013')].copy()
    f['slot']='core'
    f['choice']=f.date.dt.to_period('Q').astype(str).map(chosen).fillna('horizon/timing/hold_210')
    table=pd.read_sql("""SELECT date,name,entryUTC,exitUTC,entry,exit,side,p2 FROM v11_archive_orders
                          WHERE name IN ('horizon/timing/hold_210','continuation/winners_only')""",db)
    extra=db.execute("""SELECT record FROM evidence WHERE source='continuation/recent_trades.csv'
                  AND json_extract(record,'$.policy')='winners_only'
                  AND json_extract(record,'$.date')>'2026-09-30'""")
    more=pd.DataFrame([json.loads(r[0]) for r in extra]).assign(name='continuation/winners_only').rename(columns={'net2':'p2'})
    table=pd.concat([table,more[table.columns]],ignore_index=True)
    for c in ['entryUTC','exitUTC']:
        table[c]=pd.to_datetime(table[c],utc=True)
    table.date=pd.to_datetime(table.date)
    table=table[table.name==table.date.dt.to_period('Q').astype(str).map(chosen)].set_index('date').sort_index()
    live=f.date>='2023'
    assert table.index.is_unique and (table.index==f.loc[live,'date']).all()
    for key in ['side','entry']:
        np.testing.assert_allclose(f.loc[live,key],table[key])
    assert (f.loc[live,'entryUTC'].array==table.entryUTC.array).all()
    f['frozen_exit']=f.date.map(table.exit)
    f['frozen_time']=f.date.map(table.exitUTC)
    f['archive_p2']=f.date.map(table.p2)
    f['minutes']=210
    f['clock']=f.entryUTC-pd.Timedelta(minutes=1)
    cols='date slot clock entryUTC entry side minutes choice frozen_exit frozen_time archive_p2 conviction consensus strong_consensus deletion_vote dispersion no_macro_vote dollar yield'.split()
    return f[cols].reset_index(drop=True)


def idle(f):
    z=pd.read_parquet(OLD/'clocks.parquet')
    z=z[(z.date>='2013')&z.shift_min.eq(0)]
    us=z[z.slot=='us'].set_index('date')
    x=z[z.slot.isin(['pm','late'])&~z.date.isin(f.date)].dropna(subset=['open0','gold','silver']).copy()
    x['us_gold']=x.date.map(us.gold)
    x['us_silver']=x.date.map(us.silver)
    x=x.dropna(subset=['us_gold','us_silver'])
    assert (x.clock>x.date.map(us.clock)+pd.Timedelta(minutes=5)).all()
    x['entry']=x.open0
    x['choice']='idle140'
    x['frozen_time']=x.x0
    x['frozen_exit']=x.px0
    x['side']=1.
    return x['date slot clock entryUTC entry side minutes choice frozen_time frozen_exit us_gold us_silver'.split()]


def enrich(g,s,t):
    n=len(t)
    clock=pd.DatetimeIndex(t.clock).as_unit('ns').asi8
    lag=60_000_000_000
    def past(asset):
        stamps=clock[:,None]+np.arange(-60,0)*lag
        pos=asset.index.asi8.searchsorted(stamps)
        clean=asset.index.asi8[pos]==stamps
        op=asset.open.values[pos]
        cl=asset.close.values[pos]
        return np.where(clean,op,np.nan),np.where(clean,cl,np.nan)
    o,c=past(g)
    so,sc=past(s)
    t['last_input']=t.clock-pd.Timedelta(minutes=1)
    assert (t.last_input<t.clock).all() and (t.clock<t.entryUTC).all()
    side=t.side.to_numpy()
    for length in [5,15,60]:
        t['gold'+str(length)]=side*(c[:,-1]/o[:,-length]-1)*1e4
        t['metal'+str(length)]=side*(sc[:,-1]/so[:,-length]-1)*1e4
    t['relative']=t.gold60-t.metal60
    t['turn']=t.gold5-t.gold15/3
    t['vol']=np.nanstd(1e4*(c/o-1),axis=1)
    t['scale']=(t.vol*np.sqrt(t.minutes)).clip(15,180).fillna(60.)
    t['pulse']=np.nanstd(1e4*(c[:,-10:]/o[:,-10:]-1),axis=1)/(t.vol+.01)
    t['abs15']=abs(t.gold15)
    t['efficiency']=t.gold60/(np.nansum(np.abs(c/o-1)*1e4,axis=1)+1.)
    t['weekday']=t.date.dt.weekday
    t['late']=t.slot.eq('late').astype(int)
    # Training targets are common timed exits. Execution uses the previously chosen rule.
    start=g.index.get_indexer(t.entryUTC)
    assert (start>=0).all()
    np.testing.assert_allclose(g.open.values[start],t.entry,atol=1e-7,rtol=0)
    H=240
    grid=g.index.asi8[start,None]+np.arange(H+1)*lag
    loc=g.index.asi8.searchsorted(grid)
    missing=g.index.asi8[loc]!=grid
    first=np.where(missing.any(axis=1),missing.argmax(axis=1),H)
    hold=np.minimum(first,t.minutes.to_numpy())
    i=np.arange(n)
    target=loc[i,hold]
    t['settled']=g.index[target]
    t['target_raw']=1e4*(g.open.values[target]/t.entry-1)
    t['target']=t.side*t.target_raw
    t['exitUTC']=t.frozen_time.fillna(t.settled)
    end=g.index.get_indexer(t.exitUTC)
    assert (end>start).all() and ((end-start)<=first).all()
    t['exit']=g.open.values[end]
    use=t.frozen_exit.notna()
    np.testing.assert_allclose(t.loc[use,'exit'],t.loc[use,'frozen_exit'],atol=1e-7,rtol=0)
    t['raw']=1e4*(t.exit/t.entry-1)
    t['duration']=end-start
    t['outage']=missing.any(axis=1)&(t.duration>=first)
    prices=t.entry.to_numpy()
    for label,h,stop in [('train',hold,target),('live',end-start,end)]:
        for name,q,func in [('hi',g.high,np.max),('lo',g.low,np.min)]:
            values=np.where(np.arange(H+1)<h[:,None],q.values[loc],g.open.values[stop,None])
            t[label+'_'+name]=1e4*(func(values,axis=1)/prices-1)
    t['mae']=np.where(t.slot.eq('core'),np.where(t.side>0,-t.train_lo,t.train_hi),
                       np.maximum(t.train_hi,-t.train_lo)).clip(min=0)
    a=t.archive_p2.notna()
    np.testing.assert_allclose(t.loc[a,'raw']*t.loc[a,'side']-2*(2+t.loc[a,'raw']/10000),t.loc[a,'archive_p2'],atol=1e-7)
    # Reprice a one-minute later entry with the same selected exit clock, or skip if unavailable.
    t['late_open']=np.where((first>1)&(t.duration>1),g.open.values[start+1],np.nan)
    assert not (t.exitUTC>t.entryUTC.shift(-1)).any()
    return t.drop(columns=['frozen_time','frozen_exit'])


if __name__=='__main__':
    with sqlite3.connect(f'file:{LAB/"memory.sqlite"}?mode=ro',uri=True) as db:
        f=core(db)
    panel=pd.concat([f,idle(f)],ignore_index=True).sort_values('entryUTC').reset_index(drop=True)
    g=read('/tmp/g7','XAU','2012','2026')
    for col in ['high','low']:
        files=sorted(p for p in Path('/tmp/g7').glob('OANDA_XAU*') if p.name.split('_')[-1][:4]>='2012')
        g[col]=pd.concat(pd.read_parquet(p,columns=[col]) for p in files)[col].values
    s=read('/tmp/g7','XAG','2012','2026')
    panel=enrich(g,s,panel)
    panel.to_parquet(HERE/'panel.parquet',index=False)
    print(panel.groupby('slot').size(),flush=True)
