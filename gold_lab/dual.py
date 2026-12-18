"""Run from gold_lab after V2. No broker access."""
from pathlib import Path
import numpy as np,pandas as pd,json,sys,subprocess
from engine import allocate
out=Path('dual')
records=[]; catalog=[]
for repo in Path('../..').resolve().iterdir():
    if not (repo/'.git').exists():continue
    def git(*args):return subprocess.run(['git',*args],cwd=repo,capture_output=True,text=True).stdout.splitlines()
    sha=git('rev-parse','HEAD')[0]
    hits=set(git('grep','-IlEi','xauusd|gold[ _-]?(m15|trading|paper)|DIV8-CONFIRM','--','.'))
    for p in sorted(hits|set(git('ls-files','.github/workflows'))):
        if '/dual/' not in p:catalog.append([repo.name,sha,p,p in hits])
    for p in (repo/'research').glob('summary*.csv'):
        for row in pd.read_csv(p).to_dict('records'):
            if 'XAUUSD' in str(row):records.append(dict(row,source=p.name))
    led=repo/'research/ledger.jsonl'
    if led.exists():
        for line in led.read_text().splitlines():
            if 'XAUUSD' in line:records.append(dict(json.loads(line),source=led.name))
pd.DataFrame(catalog,columns=['repo','sha','file','gold_match']).to_csv(out/'inventory.csv',index=False)
hist=pd.DataFrame(records)
hist=hist.loc[~hist.astype(str).duplicated()]
hist.to_csv(out/'prior.csv',index=False)
drift=hist[hist.source=='summary_drift_15m_dev.csv'].set_index('family').cagr_pct
rules=hist[hist.source=='summary_rules_15m_dev.csv'].groupby('family').cagr_pct.mean()
print(len(hist),len(catalog),drift.to_dict())
x=pd.read_parquet(sys.argv[1])
x.index=pd.to_datetime(x.time,unit='s')
x=x.loc['2011':'2025']
days=x.index.normalize().unique()
c=x.close
vol=c.pct_change().rolling(96).std()
features=pd.DataFrame(dict(up=c>c.rolling(480).mean(),fast=c>c.shift(16),
 wild=vol>vol.rolling(960).median(),bull=c>x.open,
 wick=(x.high-c)>(c-x.low),big=(c-x.open).abs()>(x.high-x.low)*.55,
 sweep=x.low<x.low.rolling(8).min().shift(),breakout=c>x.high.rolling(8).max().shift(),
 risk=(x.high-x.low).rolling(20).mean()*2,prev=c)).shift()
clean=~x.index.to_series().diff().gt(pd.Timedelta(days=4)).rolling(1801,min_periods=1).max().astype(bool)
pool={}; labels={}
# Filter session and pattern branches using prior failure records.
for hour in [2,9,15]:
    if hour==2 and drift['asia_drift']<0:continue
    ix=days+pd.Timedelta(hours=hour)
    f=features.reindex(ix).set_axis(days)
    bars=[x.reindex(ix+pd.Timedelta(minutes=15*j)) for j in range(25)]
    price=bars[0].open.to_numpy()
    valid=clean.reindex(ix,fill_value=False).values & f.risk.notna().values
    # Enter only on observed opens. On missing bars exit at first resumed open.
    risk=np.maximum(f.risk.values,.004*f.prev.values)
    for d in [1,-1]:
        stop=price-d*risk
        alive=valid.copy()
        end=bars[-1].open.to_numpy().copy()
        for j,b in enumerate(bars[:-1]):
            o,h,l=[b[k].to_numpy() for k in ['open','high','low']]
            gap=alive & np.isnan(o)
            if gap.any():end[gap]=x.open.reindex(b.index[gap],method='bfill').values
            alive &= ~gap
            hit=alive & ((l<=stop) if d==1 else (h>=stop))
            end[hit]=price[hit]+d*np.minimum(d*(stop[hit]-price[hit]),d*(o[hit]-price[hit]))
            alive &= ~hit
            gain=d*((h if d==1 else l)-price)
            move=alive & (gain>=risk)
            stop[move]=price[move]+d*np.maximum.reduce([d*(stop-price),.0008*price/(1-d*.0004),gain-2*risk])[move]
        miss=alive & np.isnan(end)
        end[miss]=x.open.reindex(bars[-1].index[miss],method='bfill').values
        payoff=np.where(valid,d*(end/price-1),0)
        assert np.isfinite(payoff).all()
        def add(layer,mask,tag):
            name=f'{layer}_{hour}_{d}_{tag}'
            pool[name]=np.where(mask&valid,payoff-.0004*(2+d*payoff),0)
            labels[name]=np.where(mask&valid,(2+d*payoff)*.0001,0)
        for k in ['up','wild','fast']:
            for flag in [0,1]:
                m=(f[k]==flag).values
                add('top',m,k+str(flag))
                if drift['fri_drift']>0:add('top',m&(days.weekday==4),k+str(flag)+'Fri')
        for k in ['wick','sweep','breakout','big']:
            if k=='sweep' and rules.get('mrev',0)<-10:continue
            for flag in [0,1]:
                trigger=((f[k]==True)&(f.bull==flag)).values
                add('bottom',trigger,k+str(flag))
                for context in ['wild','up','fast']:
                    for level in [0,1]:
                        add('joint',trigger&(f[context]==level).values,k+str(flag)+context+str(level))
r=pd.DataFrame(pool,index=days)
cost=pd.DataFrame(labels,index=days)
log=[];chosen={}
for layer in ['top','bottom','joint']:
    cols=r.filter(regex='^'+layer).columns
    for fit in ['rolling','anchored']:
        picks=pd.Series(0.,index=days)
        for year in range(2019,2026):
            train=(days.year>= (year-5 if fit=='rolling' else 2012))&(days.year<year)
            a=r.loc[train,cols]
            score=(a.mean()-.5*a.std()/np.sqrt(len(a))).where(a.ne(0).sum()>=40)
            best=score.idxmax()
            for col in cols:log.append([fit,year,col,score[col],col==best])
            test=days.year==year
            picks.loc[test]=r.loc[test,best]
            chosen.setdefault((layer,fit),pd.Series(0.,index=days)).loc[test]=cost.loc[test,best]
        r[layer+fit]=picks
        cost[layer+fit]=chosen[layer,fit]
pd.DataFrame(log,columns=['fit','year','rule','score','selected']).to_csv(out/'selection.csv',index=False)
ml=pd.read_csv('evidence/daily.csv',index_col=0,parse_dates=True)
idx=ml.index
assert idx.equals(days[days.year>=2021])
rows=[]
for bp in [4,8,16]:
    a=r-(bp-4)*cost
    for fit in ['rolling','anchored']:
        pair=a[['top'+fit,'bottom'+fit]]
        a['blend'+fit]=pair.mean(axis=1)
        a['kelly'+fit]=(pair*allocate(pair)).sum(axis=1)
    a=a.loc[idx].copy()
    a['priorML']=ml[f'high_anchored_none_2_{bp}']
    a['combined']=(a['priorML']+a['blendanchored'])/2
    a.to_csv(out/f'daily{bp}.csv')
    for name,s in a.items():
        eq=(1+s).cumprod()
        dd=(eq/eq.cummax().clip(lower=1)-1).min()
        rows.append([name,bp,eq.iloc[-1]**.2-1,dd,s.mean()*10000,(s>=.001).sum(),(s>=.01).sum(),(s<0).sum(),(s==0).sum(),s.min()*10000])
z=pd.DataFrame(rows,columns='rule bp CAGR DD meanUSD hit10 hit100 losses flat worstUSD'.split())
z.to_csv(out/'scores.csv',index=False)
print(z.query('bp==4').tail(10).round(3).to_string(index=False))
print(z.groupby('bp').meanUSD.max())
