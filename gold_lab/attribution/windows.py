"""Predefined session clocks, displaced controls and quote-side replay."""
from pathlib import Path
import numpy as np
import pandas as pd
from trades import OUT

LN, NY = 'Europe/London', 'America/New_York'
CLOCKS = [('tokyo','Asia/Tokyo',540,350),('london',LN,480,140),
          ('am',LN,630,110),('us',NY,510,50),('pm',LN,900,140),('late',NY,810,140)]
SLOTS = [r[0] for r in CLOCKS]
MIN = 60_000_000_000


def read(root,sym,start,end):
    paths = sorted(p for p in Path(root).glob('OANDA_'+sym+'*.parquet')
                   if start[:4]<=p.name.split('_')[-1][:4]<=end[:4])
    df = pd.concat(pd.read_parquet(p,columns=['time','open','close']) for p in paths)
    df.index = pd.DatetimeIndex(pd.to_datetime(df.pop('time'),unit='s',utc=True)).as_unit('ns')
    assert df.index.is_unique and df.index.is_monotonic_increasing and (df>0).all().all()
    return df


def panel(root,start,end):
    warm = str(int(start[:4])-1)+'-09-01'
    days = pd.bdate_range(warm,end)
    g,s = (read(root,sym,warm,end) for sym in ['XAU','XAG'])
    frames = []
    for key,zone,minute,length in CLOCKS:
        for shift in ([-60,0,60] if key in ('am','pm') else [0]):
            clock = (days+pd.Timedelta(minutes=minute+shift)).tz_localize(zone).tz_convert('UTC')
            def move(asset):
                loc = asset.index.get_indexer(clock)
                j = asset.index.get_indexer(clock+pd.Timedelta(minutes=4))
                ok = (loc>=0)&(j==loc+4)
                return np.where(ok,(asset.close.values[j]/asset.open.values[loc]-1)*10000,np.nan)
            a = pd.DataFrame(dict(date=days,slot=key,shift_min=shift,clock=clock,
                                  gold=move(g),silver=move(s),minutes=length))
            a['cut'] = a.gold.abs().shift().rolling(60,min_periods=30).quantile(.75)
            a = a[a.date>=start].copy()
            a['entryUTC'] = a.clock+pd.Timedelta(minutes=6)
            start_ns = pd.DatetimeIndex(a.entryUTC).as_unit('ns').asi8
            px_times = start_ns[:,None] + np.arange(length+1)*MIN
            positions = g.index.asi8.searchsorted(px_times)
            assert positions.max()<len(g)
            missing = g.index.asi8[positions] != px_times
            for lag in [0,1]:
                first = np.where(missing[:,lag:].any(axis=1),lag+missing[:,lag:].argmax(axis=1),length)
                a['open'+str(lag)] = np.where(missing[:,lag],np.nan,g.open.values[positions[:,lag]])
                j = positions[np.arange(len(a)),first]
                a['x'+str(lag)] = g.index[j]
                a['px'+str(lag)] = g.open.values[j]
                a['gap'+str(lag)] = missing[:,lag:].any(axis=1)
            frames.append(a)
    return pd.concat(frames,ignore_index=True).sort_values('clock')


def quotes(a,root):
    # Reuse the V10 clock alignment on the previously checked broker dates.
    alignment = pd.read_csv(OUT.parent/'specialists/quotes.csv',parse_dates=['date'])
    assert alignment.correlation.min()>.8
    rows = []
    for date,qry in a[(a.shift_min==0)&a.date.isin(alignment.date)].groupby('date'):
        tape = pd.read_parquet(root/f'XAUUSD_{date:%Y%m%d}.parquet',columns=['time_msc','bid','ask'])
        tape = tape[(tape.ask>=tape.bid)&(tape.bid>0)].sort_values('time_msc',kind='stable')
        stamp = tape.time_msc.values
        for r in qry.itertuples():
            local = r.entryUTC.tz_convert(NY).tz_localize(None)+pd.Timedelta(hours=7)
            assert local.normalize()==date
            start = local.value//1_000_000
            end = start+r.minutes*60000
            j = stamp.searchsorted(start)
            if j>=len(tape) or stamp[j]-start>10000:
                continue
            k = stamp.searchsorted(stamp[j]+1000)
            z = stamp.searchsorted(end)
            if k>=len(tape) or stamp[k]-stamp[j]>9000 or z>=len(tape):
                continue
            rows.append([r.Index,date,r.slot,stamp[k]-start,stamp[z]-end,
                         tape.bid.iloc[k],tape.ask.iloc[k],tape.bid.iloc[z],tape.ask.iloc[z]])
    return pd.DataFrame(rows,columns='id date slot lag_ms exit_delay_ms bid ask end_bid end_ask'.split())


if __name__=='__main__':
    x = pd.concat([panel('/tmp/g9','2008-01-01','2009-12-31'),
                   panel('/tmp/g7','2013-01-01','2026-11-06')],ignore_index=True)
    x.to_parquet(OUT/'clocks.parquet',index=False)
    b = quotes(x,Path('/tmp/metals'))
    b.to_csv(OUT/'book.csv',index=False)
    print(len(x),len(b),b.date.nunique())
