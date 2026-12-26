"""Sample the first tradable tick at a schedule of UTC cutoffs, without using future quotes for signals."""
import json,subprocess,hashlib
from pathlib import Path
from concurrent.futures import ThreadPoolExecutor
import pyarrow.parquet as pq
import pandas as pd
import numpy as np
from engine import ROOT
RAW=Path('/tmp/g13')
NAME='CarlosSilva1/xauusd-ticks'
SHA='d14fc64dc3b0452732e60662d94b500a6bb3d534'

def part(job):
    key,requests=job
    path=RAW/key.split('/')[-1]
    result=path.with_suffix('.subset')
    if result.exists():return result
    if not path.exists():
        url=f'https://huggingface.co/datasets/{NAME}/resolve/{SHA}/{key}'
        subprocess.run(['curl','-fsSL','--retry','2','--max-time','75',url,'-o',str(path)+'.tmp'],check=True)
        Path(str(path)+'.tmp').rename(path)
    saved=[]
    for batch in pq.ParquetFile(path).iter_batches(columns=['timestamp','bid_price','ask_price'],batch_size=300000):
        t,b,a=[batch.column(i).to_numpy() for i in range(3)]
        t=t.astype('datetime64[ms]').astype('int64')
        good=(a>=b)&(b>0)&np.isfinite(a)
        t,b,a=t[good],b[good],a[good]
        if not len(t):continue
        if (np.diff(t)<0).any():
            ix=np.argsort(t,kind='stable')
            t,b,a=t[ix],b[ix],a[ix]
        i=np.searchsorted(t,requests)
        ok=i<len(t)
        j=i[ok]
        saved.append(pd.DataFrame(dict(request=requests[ok],filled=t[j],bid=b[j],ask=a[j])))
    out=pd.concat(saved).sort_values('filled',kind='stable').drop_duplicates('request')
    out.to_parquet(result,index=False)
    path.unlink()
    return result

def main():
    RAW.mkdir(exist_ok=True)
    meta=RAW/'ticks.json'
    if not meta.exists():
        subprocess.run(['curl','-fsSL',f'https://huggingface.co/api/datasets/{NAME}/revision/{SHA}','-o',str(meta)],check=True)
    info=json.loads(meta.read_text())
    assert info['sha']==SHA
    raw=pd.read_parquet(ROOT/'opportunities.parquet')
    x=raw[raw.date.between('2023-01-01','2026-05-22')].copy()
    x['open_ms']=x.entryUTC.astype('int64')//10**6
    x['end_ms']=x.exitUTC.astype('int64')//10**6
    assert x.open_ms.min()>10**12 and x.open_ms.max()<2*10**12
    jobs=[]
    paths=[v['rfilename'] for v in info['siblings'] if v['rfilename'].endswith('parquet')]
    for month,g in x.groupby(x.date.dt.strftime('%Y-%m')):
        # A second and five seconds of routing lag plus control marks for clock validation.
        request=np.unique(np.concatenate([g.open_ms.to_numpy()+m for m in (-3600000,0,1000,5000,3600000)]+
                    [g.end_ms.to_numpy()+m for m in (0,1000,5000)]))
        keys=[p for p in paths if 'XAUUSD-'+month+'-part' in p]
        assert keys
        jobs.extend((p,request) for p in keys)
    print('Quote partitions',len(jobs),flush=True)
    with ThreadPoolExecutor(4) as pool:results=list(pool.map(part,jobs))
    ticks=pd.concat(pd.read_parquet(p) for p in results).sort_values('filled',kind='stable').drop_duplicates('request').set_index('request')
    z=x[['date','slot','entryUTC','exitUTC']].copy()
    for k,field,offset in [('before','open_ms',-3600000),('o','open_ms',0),('o1','open_ms',1000),('o5','open_ms',5000),('after','open_ms',3600000),
                           ('x','end_ms',0),('x1','end_ms',1000),('x5','end_ms',5000)]:
        req=x[field]+offset
        z[k+'_wait']=req.map(ticks.filled)-req
        for mark in ['bid','ask']:
            z[k+'_'+mark]=req.map(ticks[mark])
    z.to_parquet(ROOT/'quote_marks.parquet',index=False)
    print('Quote requests',len(z),'unmatched',z.o1_bid.isna().sum(),z.x1_bid.isna().sum())

if __name__=='__main__':main()
