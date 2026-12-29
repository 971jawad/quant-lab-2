"""Daily inputs, with the same date offsets as the research model."""
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path
from tempfile import TemporaryDirectory
import subprocess
import numpy as np
import pandas as pd
from model import IV
URLS={k:'https://fred.stlouisfed.org/graph/fredgraph.csv?id='+k for k in ['DTWEXBGS','DGS10']}
URLS['GVZ']='https://cdn.cboe.com/api/global/us_indices/daily_prices/GVZ_History.csv'
URLS['GLD.xlsx']='https://api.spdrgoldshares.com/api/v1/historical-archive?product=gld&exchange=NYSE&lang=en'

def check(x):
    if x.empty or not x.index.is_unique or not x.index.is_monotonic_increasing:
        raise ValueError('Invalid daily calendar')
    return x

def prepare(folder,day):
    d=pd.Timestamp(day)
    values={}; asof={}
    for label,name in [('yield','DGS10'),('dollar','DTWEXBGS')]:
        y=check(pd.read_csv(folder/name,index_col=0,parse_dates=True,na_values=['.'])[name].dropna())
        a=y.loc[:d-pd.Timedelta(days=7)]
        if len(a)<2 or (d-a.index[-1]).days>14:raise ValueError('Stale '+name)
        asof[label]=str(a.index[-1].date())
        values[label]=float(a.iloc[-1]-a.iloc[-2])
    t=check(pd.read_csv(folder/'GVZ',index_col=0,parse_dates=True)['GVZ'].dropna())
    v=t[t.index<d]
    f=pd.read_excel(folder/'GLD.xlsx',sheet_name=1,usecols=[0,1,7,8])
    f.columns=['date','price','volume','ounces']
    f.index=pd.to_datetime(f.pop('date'),format='%d-%b-%Y')
    f=check(f.apply(pd.to_numeric,errors='coerce'))
    f=f[(f.price>0)&(f.volume>0)&(f.ounces>0)&(f.index<d)]
    realized=np.log(f.price).diff().rolling(21).std()*np.sqrt(252)*100
    spread=v-realized.reindex(v.index,method='ffill')
    def standard(x):
        hist=x.shift().rolling(120,min_periods=45)
        return ((x-hist.mean())/hist.std().clip(lower=1e-8)).clip(-3,3)
    z=pd.concat([standard(x) for x in (v,v.diff(),spread)],axis=1).dropna()
    dt=z.index[-2]
    fund=f.loc[:dt].index[-1]
    if (d-dt).days>10 or (dt-fund).days>5 or len(v)<125 or len(f)<150:
        raise ValueError('Stale or incomplete volatility data')
    asof.update(gvz=str(dt.date()),gld=str(fund.date()))
    values.update(zip(IV,((z.iloc[-2]*2).round()/2).tolist()))
    if not np.isfinite(list(values.values())).all():raise ValueError('Missing daily inputs')
    return dict(day=str(d.date()),values=values,asof=asof)

def fetch(day):
    with TemporaryDirectory() as path:
        def load(k):
            subprocess.run(['curl','-fsSL','--connect-timeout','8','--max-time','24','--retry','1',
                            URLS[k],'-o',str(Path(path)/k)],check=True,timeout=55)
        with ThreadPoolExecutor(4) as pool:list(pool.map(load,URLS))
        return prepare(Path(path),day)
