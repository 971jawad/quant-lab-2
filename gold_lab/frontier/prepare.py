"""Build lagged research indicators and pack only transformations for the offline study."""
import json
import hashlib
from pathlib import Path
import numpy as np
import pandas as pd
from download import RAW,files
ROOT=Path(__file__).resolve().parent
STAMPS=['fund','options','shanghai']
CN='Asia/Shanghai'
NY='America/New_York'
END='2026-11-06'


def read_bars(folder,symbol):
    paths=sorted(p for p in Path(folder).glob('OANDA_'+symbol+'*parquet') if p.name.split('_')[-1][:4]>='2016')
    x=pd.concat(pd.read_parquet(p,columns=['time','open','close','high','low']) for p in paths)
    x.index=pd.DatetimeIndex(pd.to_datetime(x.pop('time'),unit='s',utc=True)).as_unit('ns')
    assert x.index.is_monotonic_increasing and x.index.is_unique and (x>0).all().all()
    return x


def standard(x):
    moment=x.shift().rolling(120,min_periods=45)
    return ((x-moment.mean())/moment.std().clip(lower=1e-8)).clip(-3,3)


def fund_options():
    sheet=pd.read_excel(RAW/'flow.xlsx',sheet_name=1)
    sheet.columns='date price weight nav iv midpoint premium volume ounces tonnes assets'.split()
    sheet.index=pd.to_datetime(sheet.pop('date'),format='%d-%b-%Y')
    assert sheet.index.is_unique and sheet.index.is_monotonic_increasing
    f=sheet.apply(pd.to_numeric,errors='coerce')
    f=f[(f.price>0)&(f.volume>0)&(f.ounces>0)]
    ounces=np.log(f.ounces)
    fund=pd.DataFrame(dict(flow=standard(ounces.diff()),flow5=standard(ounces.diff(5)),
                     premium=standard(f.premium),activity=standard(np.log(f.volume))))
    fund['flow_volume']=fund.flow*fund.activity
    v=pd.read_csv(RAW/'gvz',index_col=0,parse_dates=True).GVZ.dropna()
    independent=pd.read_csv(RAW/'fred',index_col=0,parse_dates=True).GVZCLS.dropna()
    ix=v.index.intersection(independent.index)
    np.testing.assert_allclose(v.loc[ix],independent.loc[ix],atol=.01)
    assert v.index.is_monotonic_increasing and v.index.is_unique
    vol=np.log(f.price).diff().rolling(21).std()*np.sqrt(252)*100
    options=pd.DataFrame(dict(iv_level=standard(v),iv_change=standard(v.diff()),
                         iv_spread=standard(v-vol.reindex(v.index,method='ffill'))))
    print('Common Cboe and FRED closes',len(ix),flush=True)
    return fund.dropna(),options.dropna()


def at(days,mins,zone):
    return (days+pd.Timedelta(minutes=mins)).tz_localize(zone).tz_convert('UTC')


def shanghai(g,cnh,shift):
    rows=json.loads((RAW/'chart').read_text())
    def quotes(k):
        d,p=zip(*rows[k])
        idx=pd.to_datetime(d,unit='ms',utc=True).tz_convert(CN).tz_localize(None).normalize()
        assert idx.is_unique and idx.is_monotonic_increasing
        return pd.Series(p,index=idx,dtype=float)
    def spread(key,minute):
        p=quotes(key)
        when=at(p.index,minute+shift,CN)
        ref=g.open.reindex(when).values*cnh.open.reindex(when).values/31.1034768
        return 1e4*(p/ref-1)
    am=spread('zp',615)
    pm=spread('wp',855)
    both=pd.concat([am,pm],axis=1).dropna()
    both=both[both.abs().max(axis=1)<2500]
    basis=both.mean(axis=1)
    return pd.DataFrame(dict(basis=standard(basis),pressure=standard(basis.diff()),
          rotation=standard(both[1]-both[0]),persistent=standard(basis.rolling(5).mean()))).dropna()


def align(x,days,lag,key):
    # Use the kth strictly previous eligible vendor date. Never join a current close.
    pos=x.index.searchsorted(days,side='left')-lag
    assert (pos>=0).all()
    z=x.iloc[pos].copy()
    published=z.index
    assert (published<days).all()
    z.index=days
    stale=(days-published).days>14
    z.loc[stale,:]=np.nan
    # Store only coarsened, clipped research indicators, never sponsor values.
    z=(z*2).round()/2.
    z[key+'_asof']=published
    return z


def asia(g,cnh,days,m):
    zone=CN
    when=at(days,m,zone)
    entry=when+pd.Timedelta(minutes=1)
    exit_time=at(days,846,CN) if m==625 else at(days,496,NY)
    assert (exit_time>entry).all()
    length=np.asarray((exit_time-entry)/pd.Timedelta(minutes=1),int)
    t=pd.DataFrame(dict(date=days,slot='am' if m==625 else 'pm',entryUTC=entry,clock=when))
    def move(bars,h,step):
        x=bars.open.reindex(when-pd.Timedelta(minutes=h)).values
        end=bars.close.reindex(when-pd.Timedelta(minutes=step)).values
        return 1e4*(end/x-1)
    t['local10']=move(g,10,1);t['local120']=move(g,120,1)
    t['fx10']=move(cnh,10,5);t['fx120']=move(cnh,120,5)
    t['cny_move']=t.local120+t.fx120
    t['hour']=m
    clk=g.index.asi8
    minute=60_000_000_000
    past=when.as_unit('ns').asi8[:,None]+np.arange(-60,0)*minute
    ids=clk.searchsorted(past)
    valid=(clk[ids]==past).all(axis=1)
    log=np.log(g.close.values[ids]/g.open.values[ids])*1e4
    t['scale']=np.clip(log.std(axis=1)*np.sqrt(length),15,180)
    t['pulse']=log[:,-10:].std(axis=1)/(log.std(axis=1)+.01)
    times=entry.as_unit('ns').asi8[:,None]+np.arange(length.max()+1)*minute
    pos=clk.searchsorted(times)
    assert pos.max()<len(g)
    missing=clk[pos]!=times
    gap=np.where(missing.any(axis=1),missing.argmax(axis=1),length.max()+1)
    use=valid&(gap>0)
    j=pos[np.arange(len(t)),np.minimum(gap,length)]
    t['entry']=g.open.values[pos[:,0]]
    t['exit']=g.open.values[j]
    t['exitUTC']=g.index[j]
    t['outage']=gap<=length
    t['side']=1.
    t['prior']=0.
    t['raw']=1e4*(t.exit/t.entry-1)
    t['target']=t.raw
    t['settled']=t.exitUTC
    t['late_entry']=np.where(gap>1,g.open.values[pos[:,1]],np.nan)
    return t.loc[use].dropna(subset=['local120','fx10','fx120'])


def build():
    checks={k:v for v,k in (s.split() for s in (ROOT/'inputs.sha256').read_text().splitlines())}
    for name,_ in files():
        assert hashlib.sha256((RAW/name).read_bytes()).hexdigest()==checks[name],name
    g=read_bars('/tmp/g7','XAU')
    cnh=read_bars(RAW,'USDCNH')
    a=pd.read_parquet(ROOT.parent/'refinement/forecasts.parquet')
    core=a[(a.slot=='core')&(a.date>='2016-10-01')].rename(columns={'no_tape':'prior','late_open':'late_entry'})
    days=pd.bdate_range('2016-10-03',END)
    cols='date slot clock entryUTC exitUTC entry exit side prior target settled raw scale late_entry outage'.split()
    p=pd.concat([core[cols],*(asia(g,cnh,days,m) for m in [625,865])],ignore_index=True)
    p=p.sort_values('entryUTC').reset_index(drop=True)
    assert p.entryUTC.is_unique and (p.clock<p.entryUTC).all() and (p.entryUTC<p.exitUTC).all()
    assert (p.date>=days.min()).all() and p.date.max()<=days.max()
    # Do not discard overlapping trade paths. The replay explicitly reserves capital.
    print('Opportunity counts',p.groupby('slot').size().to_dict(),'overlaps',sum(p.entryUTC.shift(-1)<p.exitUTC))
    p.to_parquet(ROOT/'opportunities.parquet',index=False)
    fund,options=fund_options()
    sh={n:shanghai(g,cnh,n) for n in [0,10]}
    for lag,shift in [(2,0),(1,0),(3,0),(2,10)]:
        sources=[fund,options,sh[shift]]
        x=pd.concat([align(data,days,lag,key) for data,key in zip(sources,STAMPS)],axis=1)
        print('Timing',lag,shift,'missing indicator days',x.isna().any(axis=1).sum())
        x.to_parquet(ROOT/f'context{lag}_{shift}.parquet')
    print('Market sources',[(s.index.min().date(),s.index.max().date(),len(s)) for s in sources])


if __name__=='__main__':build()
