from pathlib import Path
import numpy as np,pandas as pd,sys
root=Path(sys.argv[1])
out=Path('metals')
pred=pd.read_csv(out/'predictions.csv',index_col=0,parse_dates=True)
idx=pred.index
def data(k):
    a=pd.concat([pd.read_parquet(f) for f in sorted(root.glob('OANDA_'+k+'*.parquet')) if f.name.split('_')[-1][:4]>='2021'])
    a.index=pd.to_datetime(a.time,unit='s',utc=True)
    return a
x=data('XAU')
start=(idx+pd.Timedelta(hours=10)).tz_localize('America/New_York').tz_convert('UTC')
def at(n):return x.open.reindex(start+pd.Timedelta(minutes=n)).values
entry=at(0)
# Prior risk rule on completed 15-minute ranges.
bars=x.resample('15min').agg({'high':'max','low':'min'})
risk=np.maximum(.006*entry,3*(bars.high-bars.low).rolling(20,min_periods=16).mean().shift().reindex(start).values)
valid=np.isfinite(risk)
m=np.arange(300)
grid=pd.DatetimeIndex((start.tz_localize(None).values[:,None]+m*np.timedelta64(1,'m')).ravel(),tz='UTC')
arr=x.reindex(grid)[['open','high','low']].values.reshape(len(idx),300,3)
valid &= np.isfinite(arr).all(axis=(1,2))
print('complete panels',sum(valid))
def payoff(d):
    stop=entry-d*risk
    goal=entry+3*d*risk
    price=at(300)
    active=valid.copy()
    for o,h,l in arr.transpose(1,2,0):
        gap=active&((d*(o-stop)<=0)|(d*(o-goal)>=0))
        price[gap]=o[gap]
        active &= ~gap
        hit=active&np.where(d>0,l<=stop,h>=stop)
        price[hit]=stop[hit]
        active &= ~hit
        hit=active&np.where(d>0,h>=goal,l<=goal)
        price[hit]=goal[hit]
        active &= ~hit
    return price/entry
long=payoff(1)
short=payoff(-1)
results=[]
for k in ['always_long',*pred.columns]:
    sig=pred[k].values if k!='always_long' else np.ones(len(idx))
    for gate in [0,8]:
        d=np.sign(sig)*(abs(sig)>gate/10000)
        for method,ratio in [('time',at(300)/entry),('3R',np.where(d>0,long,short))]:
            for fee in [1,4,8,16]:
                r=(d*(ratio-1)-abs(d)*(1+ratio)*fee/10000)[valid]
                eq=np.cumprod(1+r)
                results.append([k,gate,method,fee,len(r),sum(r!=0),r.mean()*10000,eq[-1]**.2-1,min(eq/np.maximum.accumulate(np.maximum(eq,1))-1),sum(r>=.001),sum(r>=.01),sum(r<0)])
a=pd.DataFrame(results,columns='model hurdle exit bp days trades dailyUSD CAGR DD plus10 plus100 losses'.split())
a.to_csv(out/'components.csv',index=False)
print(a.query('bp==4 and hurdle==0').nlargest(4,'dailyUSD').round(4).to_string(index=False))
rows=[]
for path in sorted(root.glob('XAUUSD_*.parquet')):
    q=pd.read_parquet(path).sort_values('time_msc')
    q=q[(q.ask>=q.bid)&(q.bid>0)]
    mid=((q.bid+q.ask)/2).resample('min').first()
    mid.index=mid.index.tz_localize('UTC')-pd.Timedelta(hours=3)
    corr=mid.diff().corr(x.open.reindex(mid.index).diff())
    for t in [10,15]:
        # September EDT to UTC+3
        mark=q.index[0].normalize()+pd.Timedelta(hours=t+7)
        s=q[q.index>=mark]
        if s.empty or (s.index[0]-mark).total_seconds()>5:continue
        first=s.iloc[0]
        late=s[s.time_msc>=first.time_msc+1000]
        if late.empty or late.time_msc.iloc[0]-first.time_msc>6000:continue
        delayed=late.iloc[0]
        rows.append([mark.date(),t,corr,1e4*(first.ask-first.bid)/first.bid,1e4*abs(delayed.ask/first.ask-1),first.bid,first.ask])
t=pd.DataFrame(rows,columns='day NY_hour correlation spread_bp absolute_ask_move_1s_bp bid ask'.split())
t.to_csv(out/'ticks.csv',index=False)
print(t.iloc[:,2:5].describe().round(3))
# Preserve the earlier bullish breakout and add one confirmation at a time.
features=pd.read_csv(out/'features.csv',index_col=0,parse_dates=True).loc[idx]
high=bars.high.rolling(8).max().shift(2).reindex(start).values
close=x.close.reindex(start-pd.Timedelta(minutes=1)).values
joint=(close>high)&(close>at(-15))&(close>at(-241))
signals=dict(breakout=joint,silver=joint&(features.silver.values>0),weakUSD=joint&(features.dollar.values<0),
              fallingYield=joint&(features.yield10.values<0),london=joint&(features.london.values>0),
              ny=joint&(features.ny.values>0),sweep=joint&(features.failed_low.values>0))
extra=[]
for k,d in signals.items():
    for fee in [1,4,8,16]:
        r=(d*((long-1)-(1+long)*fee/10000))[valid]
        eq=np.cumprod(1+r)
        extra.append([k,fee,len(r),sum(r!=0),r.mean()*10000,eq[-1]**.2-1,min(eq/np.maximum.accumulate(np.maximum(eq,1))-1),sum(r>=.001),sum(r>=.01),sum(r<0)])
z=pd.DataFrame(extra,columns='confirmation bp days trades dailyUSD CAGR DD plus10 plus100 losses'.split())
z.to_csv(out/'breakouts.csv',index=False)
print(z.query('bp==4').round(4).to_string(index=False))
