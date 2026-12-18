"""Annual rolling and anchored research using Gold Lab's underlying trade tapes."""
import sys,sqlite3,hashlib,json
from pathlib import Path
import pandas as pd
import numpy as np
from scipy.stats import norm
from sklearn.linear_model import Ridge
from sklearn.preprocessing import StandardScaler
from sklearn.pipeline import make_pipeline

out=Path('evidence')
out.mkdir(exist_ok=True)
x=pd.read_parquet(sys.argv[1])
x.index=pd.to_datetime(x.time,unit='s')
x=x.loc['2011':'2025']
days=x.index.normalize().unique()
c=x.close
v=c.pct_change().rolling(96).std()
trend=c.pct_change(96)
features=pd.DataFrame(dict(trend=trend,vol=v,body=(c-x.open)/c,
 interaction=trend*v,hour=x.index.hour,slow=c.pct_change(480))).shift()
prior=pd.read_csv('results/selective.csv')
rank=prior.query('start==2012 and side_bp==8').sort_values('CAGR',ascending=False)
families=rank.model.head(3).tolist()
rank.to_csv(out/'parents.csv',index=False)
rows=[]; predictions={}; logs=[]
for k in families:
    t=pd.read_csv(f'results/{k}_4.csv',parse_dates=['entry_time','exit_time'])
    z=features.loc[t.entry_time].reset_index(drop=True).fillna(0)
    z['side']=t.side
    logs.append(t.assign(model=k,regime=np.where(z.trend>0,'up','down')))
    masks={'raw':np.ones(len(t),bool)}
    for mode in ['anchored','rolling']:
        for drop in ['none',*z.columns]:
            a=z.drop(columns=[] if drop=='none' else [drop])
            pred=np.full(len(t),-1.)
            for year in range(2019,2026):
                fit=(t.exit_time.dt.year<year)&(t.entry_time.dt.year>=(2012 if mode=='anchored' else year-5))
                test=t.entry_time.dt.year==year
                if fit.sum()<25 or not test.any():continue
                model=make_pipeline(StandardScaler(),Ridge(alpha=40)).fit(a[fit],t.net[fit])
                pred[test]=model.predict(a[test])
            for hurdle in ([0,2,4] if drop=='none' else [2]):
                masks[f'{mode}_{drop}_{hurdle}']=pred>hurdle/10000
    for suffix,mask in masks.items():
        name=k+'_'+suffix
        q=t[mask]
        # Freeze original stop path and stress actual fill charges separately.
        cost=(1+q.exit/q.entry)/10000
        tape=pd.DataFrame(dict(net=q.net,cost=cost)).groupby(q.exit_time.dt.normalize()).sum().reindex(days,fill_value=0)
        predictions[name]=tape
pd.concat(logs).to_csv(out/'regimes.csv',index=False)
idx=days[days.year>=2019]
controls=['fixed','risk','target','K0625','K125','K25']
for mode in ['anchored','rolling']:
    a=[predictions[k+'_'+mode+'_none_2'] for k in families]
    r=np.stack([s.net for s in a],axis=1)
    cost=np.stack([s.cost for s in a],axis=1)
    portfolios={k:[] for k in controls}
    for i in range(len(days)):
        weights={k:np.zeros(3) for k in controls}
        if days[i].year>=2021:
            h=r[i-504:i]
            cov=np.cov(h.T)
            cov=.5*cov+.5*np.diag(cov.diagonal())+np.eye(3)*1e-6
            equal=np.ones(3)/3
            risk=equal/np.sqrt(cov.diagonal())
            for _ in range(20):
                risk*=np.sqrt(1/(risk*(cov@risk)))
            weights.update(fixed=equal,risk=risk/risk.sum(),target=equal*min(1,.06/np.sqrt(252*equal@cov@equal)))
            mu=np.maximum(0,h.mean(0)-h.std(0)/np.sqrt(len(h)))
            for key,f in zip(controls[3:],[.0625,.125,.25]):
                w=np.clip(f*np.linalg.solve(cov,mu),0,.5)
                weights[key]=w/max(1,w.sum())
        for key,w in weights.items():portfolios[key].append(w)
    for key,ws in portfolios.items():
        w=np.array(ws)
        assert (w>=0).all() and w.sum(1).max()<1.00001
        predictions[mode+'_'+key]=pd.DataFrame(dict(net=(w*r).sum(1),cost=(w*cost).sum(1)),index=days)
idx=idx[idx.year>=2021]
bench=sum(predictions[k+'_raw'].net.loc[idx] for k in families)/3
rng=np.random.default_rng(88)
blocks=(rng.integers(len(idx),size=(1000,(len(idx)+19)//20,1))+np.arange(20)).reshape(1000,-1)[:,:len(idx)]%len(idx)
def brake(a):
    eq=peak=1.
    res=[]
    for y in a:
        gain=y*(.25 if eq<peak*.92 else .5 if eq<peak*.95 else 1)
        res.append(gain)
        eq*=1+gain
        peak=max(peak,eq)
    return np.array(res)
daily={}
for name,tape in predictions.items():
    for bp in [4,8,16]:
        s=tape.loc[idx]
        r=brake(s.net-(bp-4)*s.cost)
        daily[name+'_'+str(bp)]=r
        eq=np.cumprod(1+r)
        dd=min(eq/np.maximum.accumulate(np.maximum(eq,1))-1)
        cg=eq[-1]**.2-1
        b=bench.to_numpy()
        beta=np.cov(r,b)[0,1]/b.var(ddof=1)
        excess=r-beta*b
        boot=excess[blocks].mean(1)*252
        alpha=excess.mean()*252
        p=min(1,norm.sf(alpha/max(boot.std(),1e-12))*len(predictions)*3)
        rows.append([name,bp,cg,dd,cg/-dd if dd else None,r.mean()*252,alpha,np.quantile(boot,.025),p,
            np.quantile(np.prod(1+r[blocks],axis=1)-1,.05),sum(r<0),sum(r>=.001),sum(r>=.01),sum(r==0),r.mean()*1e4,
            r[idx.year>=2024].mean()*252-r[idx.year<2024].mean()*252])
report=pd.DataFrame(rows,columns='model bp CAGR DD Calmar annual alpha lower_alpha adjusted_p bootstrap_p05 losses hit10 hit100 flat meanUSD late_minus_early'.split())
report['pass_screen']=(report.CAGR>0)&(report.DD>=-.12)&(report.adjusted_p<.05)&(report.bootstrap_p05>0)
report.to_csv(out/'tests.csv',index=False)
pd.DataFrame(daily,index=idx).to_csv(out/'daily.csv')
print(families,report.groupby('bp').pass_screen.sum())
print(report.query('bp==4 and flat<1200').nlargest(4,'CAGR').round(4).to_string(index=False))
# Scenario assumptions, never estimated from tick counts.
capacity=[]
for capital in [10000,100000,1000000,10000000,100000000]:
    fill=min(1,1000000/capital)
    impact=2*np.sqrt(fill*capital/1000000)
    for name,tape in predictions.items():
        s=tape.loc[idx]
        r=brake(fill*(s.net-impact*s.cost))
        capacity.append([name,capital,fill,impact,r.mean()*capital,np.prod(1+r)**.2-1])
pd.DataFrame(capacity,columns='model equity fill_fraction extra_bp meanUSD CAGR'.split()).to_csv(out/'capacity.csv',index=False)
# Freeze a diagnostic challenger. No automatic promotion.
q=next(a for a in logs if a.model.iloc[0]=='high')
q=q[q.entry_time.dt.year>=2012]
z=features.loc[q.entry_time].fillna(0).assign(side=1)
sc=StandardScaler().fit(z)
m=Ridge(alpha=40).fit(sc.transform(z),q.net)
spec=dict(coef=(m.coef_/sc.scale_).tolist(),bias=m.intercept_-m.coef_@(sc.mean_/sc.scale_),threshold=.0002)
if not Path('frozen.json').exists():Path('frozen.json').write_text(json.dumps(spec))
