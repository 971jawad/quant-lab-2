from pathlib import Path
import pandas as pd,numpy as np,sys
from sklearn.preprocessing import StandardScaler
from sklearn.linear_model import Ridge
from sklearn.pipeline import make_pipeline
root=Path(sys.argv[1])
out=Path('metals')
out.mkdir(exist_ok=True)
def load(s):
    files=sorted(p for p in root.glob('OANDA_'+s+'*.parquet') if '2026-' not in p.name)
    assert len(files)==96
    a=pd.concat([pd.read_parquet(f,columns=['time','open','high','low','close']) for f in files])
    a.index=pd.to_datetime(a.pop('time'),unit='s',utc=True)
    assert a.index.is_unique and a.index.is_monotonic_increasing
    return a
g=load('XAU')
silver=load('XAG')
D=pd.bdate_range('2018-01-01','2025-12-31')
def stamp(m,zone='America/New_York'):return (D+pd.Timedelta(minutes=m)).tz_localize(zone).tz_convert('UTC')
def at(m,asset=g,zone='America/New_York'):
    return asset.open.reindex(stamp(m,zone)).values
def pre(m,asset=g):
    return asset.close.reindex(stamp(m-1)).values
def macro(k):
    s=pd.read_csv('../data/external/'+k+'.csv',index_col=0,parse_dates=True).iloc[:,0].dropna()
    return s.diff().reindex(D-pd.Timedelta(days=4),method='ffill').values
f=pd.DataFrame(index=D)
f['momentum']=pre(600)/at(360)-1
f['silver']=f.momentum-(pre(600,silver)/at(360,silver)-1)
f['dollar']=macro('DTWEXBGS')
f['yield10']=macro('DGS10')
f['london']=at(660,g,'Europe/London')/at(480,g,'Europe/London')-1
f['ny']=pre(600)/at(510)-1
f['interaction']=f.london*f.ny
def extreme(col,m,n):
    a=g[col].rolling(n)
    return (a.max() if col=='high' else a.min()).reindex(stamp(m-1)).values
for col,sign in [('high',-1),('low',1)]:
    level=extreme(col,585,105)
    f['failed_'+col]=sign*((sign*(extreme(col,600,15)-level)<0)&(sign*(pre(600)-level)>0)).astype(float)
events=pd.read_csv(root/'forex_factory_cache.csv',usecols=['Currency','Event','DateTime','Actual','Forecast'])
events=events[events.Currency=='USD'].copy()
events['day']=pd.to_datetime(events.DateTime.str[:10])
def numeric(x):return pd.to_numeric(x.str.replace(r'[%K,]','',regex=True),errors='coerce')
events['surprise']=numeric(events.Actual)-numeric(events.Forecast)
news=['CPI m/m','Core CPI m/m','Non-Farm Employment Change','Unemployment Rate','Average Hourly Earnings m/m']
for key in news:
    s=events[events.Event==key].groupby('day').surprise.last()
    f[key]=s.reindex(D).fillna(0)
    f.loc[D>'2025-03-31',key]=0
# Baseline entry at 10:00 NY. Time exit 15:00. No future confirmation used at 10:00.
f['vol']=g.close.pct_change().rolling(120).std().reindex(stamp(599)).values
entry=at(600)
exitp=at(900)
valid=f.notna().all(axis=1)&np.isfinite(entry+exitp+at(601)+at(605)+pre(601)+pre(605))
f=f[valid]
f.to_csv(out/'features.csv')
target=pd.Series(exitp/entry-1,index=D)[valid]
groups={'silver':['silver'],'dollar':['dollar'],'treasury':['yield10'],'sessions':['london','ny','interaction'],'sweep':['failed_high'],'lower_sweep':['failed_low'],'news':news}
base=['momentum','vol']
models={'base':base,'all':list(f)}
for k,v in groups.items():
    models['add_'+k]=base+v
    models['remove_'+k]=[i for i in f if i not in v]
for k in news:models['add_'+k]=base+[k]
idx=f.index[f.index.year>=2021]
pred=pd.DataFrame(index=idx)
for name,cols in models.items():
    for year in range(2021,2026):
        train=f.index.year<year
        test=f.index.year==year
        m=make_pipeline(StandardScaler(),Ridge(alpha=100))
        m.fit(f.loc[train,cols],target[train])
        pred.loc[f.index[test],name]=m.predict(f.loc[test,cols])
pred.to_csv(out/'predictions.csv')
def subset(a):return pd.Series(a,index=D).loc[idx].values
rows=[]; daily={}
for model in pred:
    signal=pred[model].to_numpy()
    side=np.sign(signal)*(abs(signal)>.0008)
    for delay in ([0,1,5] if model in ['all','base'] else [0]):
        for confirm in ([False,True] if delay else [False]):
            d=side.copy()
            if confirm:d*=d*subset(pre(600+delay)-entry)>0
            ratio=subset(exitp/at(600+delay))
            for bp in [1,4,8,16]:
                r=d*(ratio-1)-abs(d)*bp*.0001*(1+ratio)
                eq=np.cumprod(1+r)
                dd=min(eq/np.maximum.accumulate(np.maximum(eq,1))-1)
                rows.append([model,delay,confirm,bp,len(idx),sum(d!=0),r.mean()*1e4,eq[-1]**.2-1,dd,sum(r>=.001),sum(r>=.01),sum(r<0),min(r)*1e4])
                if bp==4:daily[f'{model}_{delay}_{confirm}']=r
a=pd.DataFrame(rows,columns='model delay confirm bp days trades dailyUSD CAGR DD hit10 hit100 losses worstUSD'.split())
a.to_csv(out/'tests.csv',index=False)
pd.DataFrame(daily,index=idx).to_csv(out/'daily.csv')
print(len(f),len(idx),f.loc[idx,news].ne(0).any(axis=1).sum())
print(a.query('bp==4').iloc[:17,[0,1,2,5,6,7,8]].round(4).to_string(index=False))
