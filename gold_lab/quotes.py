from pathlib import Path
import pandas as pd,numpy as np,sys
root=Path(sys.argv[1])
out=Path('specialists')
g=pd.concat([pd.read_parquet(f) for f in sorted(root.glob('OANDA*Gold*2025-*-01*'))])
g.index=pd.to_datetime(g.time,unit='s')
rows=[]
for path in sorted(root.glob('XAUUSD_*.parquet')):
    q=pd.read_parquet(path,columns=['time_msc','bid','ask']).sort_values('time_msc')
    q=q[(q.ask>=q.bid)&(q.bid>0)]
    day=pd.Timestamp(path.stem.split('_')[1])
    # Server clock follows New York + 7 hours, check rather than optimize alignment.
    offset=int(7+day.tz_localize('America/New_York').utcoffset().total_seconds()/3600)
    mid=((q.bid+q.ask)/2).resample('min').first()
    mid.index-=pd.Timedelta(hours=offset)
    corr=mid.diff().corr(g.open.reindex(mid.index).diff())
    if not corr>.80:
        print('clock mismatch',day,corr)
        continue
    for m in [240,525,630,780]:
        vals=[]
        for t in [m+1,m+91]:
            wanted=(day+pd.Timedelta(minutes=t+420)).value//1000000
            j=q.time_msc.searchsorted(wanted)
            if j>=len(q) or q.time_msc.iloc[j]-wanted>10000:break
            vals.extend([q.bid.iloc[j],q.ask.iloc[j],q.time_msc.iloc[j]-wanted])
        if len(vals)==6:rows.append([day,m,corr,*vals])
a=pd.DataFrame(rows,columns='date window correlation bid ask delay_ms bid_out ask_out delay_out_ms'.split())
a['spread']=10000*(a.ask/a.bid-1)
a.to_csv(out/'quotes.csv',index=False)
print(a.groupby('window').spread.describe())
