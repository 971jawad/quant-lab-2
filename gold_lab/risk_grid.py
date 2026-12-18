"""Paired XAUUSD cost and R study. Run in gold_lab after discover.py."""
import sys,itertools,os
from pathlib import Path
import pandas as pd
import numpy as np
from sklearn.pipeline import make_pipeline
from sklearn.preprocessing import StandardScaler
from sklearn.linear_model import Ridge
out=Path('risk')
out.mkdir(exist_ok=True)
x=pd.read_parquet(sys.argv[1])
x.index=pd.to_datetime(x.time,unit='s')
x=x.loc['2011':'2025']
c=x.close
v=c.pct_change().rolling(96).std()
trend=c.pct_change(96)
features=pd.DataFrame(dict(trend=trend,vol=v,body=(c-x.open)/c,
 interaction=trend*v,hour=x.index.hour,slow=c.pct_change(480))).shift()
days=x.loc['2021':].index.normalize().unique()
t=pd.read_csv('results/high_4.csv',parse_dates=['entry_time','exit_time'])
z=features.loc[t.entry_time].reset_index(drop=True).fillna(0).assign(side=1.)
pred=np.full(len(t),-1.)
for y in range(2021,2026):
    fit=(t.exit_time.dt.year<y)&(t.entry_time.dt.year>=2012)
    test=t.entry_time.dt.year==y
    pred[test]=make_pipeline(StandardScaler(),Ridge(alpha=40)).fit(z[fit],t.net[fit]).predict(z[test])
ml=pd.DatetimeIndex(t.entry_time[pred>.0002])
atr=(x.high-x.low).rolling(20).mean().shift()*2
ix=days+pd.Timedelta(hours=15)
clean=~x.index.to_series().diff().gt(pd.Timedelta(days=4)).rolling(1801,min_periods=1).max().astype(bool)
valid=clean.reindex(ix,fill_value=False)&x.open.reindex(ix).notna()
bull=((c>x.open)&(c>x.high.rolling(8).max().shift())).shift(1,fill_value=False).reindex(ix,fill_value=False)
fast=(c>c.shift(16)).shift(1,fill_value=False).reindex(ix,fill_value=False)
fees=sorted(set([0,.25,.5,1,1.5,2,3,4,5,6,8,12,16]+list(map(float,sys.argv[2:]))))
rows=[];trades=[]
for key,entries in dict(clock=ix[valid],candle=ix[valid&bull],joint=ix[valid&bull&fast],ML=ml).items():
    starts=x.index.get_indexer(entries)
    assert (starts>=0).all()
    bars=x[['open','high','low']].to_numpy()
    info=[]
    for i in starts:
        n=(21*60+30-x.index[i].hour*60-x.index[i].minute)//15 if key=='ML' else 24
        j=i+1
        while j<i+n and x.index[j]-x.index[j-1]==pd.Timedelta(minutes=15):j+=1
        info.append((i,j,max(atr.iloc[i],(.005 if key=='ML' else .004)*c.iloc[i-1])))
    for scale,mode in itertools.product(sorted(set([.5,1,1.5]+list(map(float,os.getenv("SCALES","").split())))),[f"{float(v)}R" for v in os.getenv("TARGETS","").split()]+['static','1R','1.5R','2R','3R','4R','BE','trail1','trail2','trail3']):
        outcomes=[]
        for i,j,width in info:
            entry=bars[i,0];R=scale*width
            stop=entry-R
            target=entry+float(mode[:-1])*R if mode.endswith('R') else np.inf
            price=bars[j,0]
            for o,h,l in bars[i:j]:
                if o<=stop or o>=target:price=o;break
                if l<=stop:price=stop;break
                if h>=target:price=target;break
                if h>=entry+R and (mode=='BE' or mode.startswith('trail')):
                    stop=max(stop,entry*1.0004/.9996)
                    if mode.startswith('trail'): stop=max(stop,h-int(mode[-1])*R)
            outcomes.append([(price-entry)/entry,R/entry])
        gross,risk=np.array(outcomes).T
        be=gross.sum()*10000/(2+gross).sum()
        for bp in fees:
            net=gross-bp*.0001*(2+gross)
            net[abs(net)<1e-12]=0
            s=pd.Series(net,index=entries.normalize()).groupby(level=0).sum().reindex(days,fill_value=0)
            eq=(1+s).cumprod()
            dd=(eq/eq.cummax().clip(lower=1)-1).min()
            rows.append([key,scale,mode,bp,len(net),be,(net/risk).mean(),s.mean()*1e4,eq.iloc[-1]**.2-1,dd,(s>=.001).sum(),(s>=.01).sum(),(s<0).sum(),(s==0).sum(),s.min()*1e4])
            if scale==1 and mode=='trail2' and bp==4:
                ref={'joint':'joint_15_1_breakout1fast1','candle':'bottom_15_1_breakout1'}.get(key)
                if ref:np.testing.assert_allclose(s,pd.read_csv('dual/daily4.csv')[ref],atol=1e-12)
                if key=='ML':np.testing.assert_allclose(net,t.net[pred>.0002],atol=1e-12)
        trades.extend(zip([key]*len(entries),entries,[scale]*len(entries),[mode]*len(entries),gross,risk))
pd.DataFrame(trades,columns='model entry scale exit gross initial_risk'.split()).to_csv(out/'paths.csv',index=False)
a=pd.DataFrame(rows,columns='model scale exit side_bp trades break_even_bp mean_R dailyUSD CAGR DD hit10 hit100 losses flat worstUSD'.split())
a.to_csv(out/'grid.csv',index=False)
print(a.query('side_bp==4 and scale==1 and exit=="trail2"').round(4).to_string(index=False))
print(a.groupby('side_bp').dailyUSD.max())
