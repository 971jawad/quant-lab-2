"""Fixed three-year rolling model and cost-aware replay."""
import sys
from itertools import product
from pathlib import Path
import pandas as pd
import numpy as np
from sklearn.ensemble import HistGradientBoostingRegressor as HGR,HistGradientBoostingClassifier as HGC
from sklearn.metrics import roc_auc_score
ROOT=Path(__file__).parent
LOCAL='slot weekday minute break_side prior_vol range_ratio hour_width approach impulse pierce hold giveback reaction confirmed'.split()
CONTEXT={'silver':['XAG5','XAG30'],'fx':['EURUSD5','EURUSD30','USDJPY5','USDJPY30'],'bond':['USB10Y5','USB10Y30']}
SPECS={'full':LOCAL+sum(CONTEXT.values(),[]),'local':LOCAL}
for k,vals in CONTEXT.items():SPECS['no_'+k]=[c for c in SPECS['full'] if c not in vals]
SPECS['no_confirmation']=[c for c in SPECS['full'] if c not in ['confirmed','reaction']]
PERIODS={'main':[('discovery','2021-01-01','2025-12-31'),('recent','2026-01-01','2026-12-10')],
         'old':[('earlier','2013-01-01','2017-12-31')]}
def forecast(p):
    result=[]
    yrs=p.date.dt.year
    for y in range(yrs.min()+3,yrs.max()+1):
        cutoff=pd.Timestamp(f'{y}-01-01',tz='UTC')
        train=p[(yrs>=y-3)&(yrs<y)&p.available&(p.exitUTC<cutoff)]
        t=p[(yrs==y)&p.available].copy()
        assert train.exitUTC.max()<t.trigger.min()
        for key,cols in SPECS.items():
            opts=dict(max_iter=45,learning_rate=.05,max_leaf_nodes=5,min_samples_leaf=60,
                      l2_regularization=2.,early_stopping=False,random_state=710)
            X=train[cols]
            m=HGC(**opts).fit(X,train.outcome>0)
            t['prob_'+key]=m.predict_proba(t[cols])[:,1]
            for label in ['mfe','mae']:
                v=HGR(**opts,loss='quantile',quantile=.5).fit(X,train[label]*10000)
                t['est_'+label+'_'+key]=v.predict(t[cols])/10000
        result.append(t)
    return pd.concat(result).reset_index(drop=True)
def rules(a):
    df=pd.DataFrame(index=a.index)
    df['always_follow']=1
    df['always_fade']=-1
    df['level']=np.sign(a.confirmed)
    for k in SPECS:
        p=a['prob_'+k]
        best=a['est_mfe_'+k]
        worst=a['est_mae_'+k]
        b=(p>=.55).astype(int)-(p<=.45).astype(int)
        x=(best>1.1*worst).astype(int)-(worst>1.1*best).astype(int)
        df[k]=b.where(b==x,0)
        if k=='full':
            df['prob_only']=b
            df['excursion_only']=x
            df['follow_leg']=df.full.clip(lower=0)
            df['reverse_leg']=df.full.clip(upper=0)
    return df.mul(a.break_side,axis=0)
def size(width,friction):
    # Uses no signal or prediction, so changing conviction cannot change trade size.
    limited=np.minimum(1,.0025/width)
    return limited*np.minimum(1,.10*width/np.maximum(friction,1e-10))
def metrics(daily,period,bp):
    w=daily.resample('W-FRI').sum()*1e4
    eq=(1+daily).cumprod()
    years=((daily.index[-1]-daily.index[0]).days+1)/365.25
    dd=(eq/eq.cummax().clip(lower=1)-1).min()
    cg=eq.iloc[-1]**(1/years)-1
    return pd.DataFrame(dict(period=period,bp=bp,days=len(daily),weeks=len(w),meanUSD=w.mean(),medianUSD=w.median(),
        minus_best3=(w.sum()-np.sort(w.clip(lower=0),axis=0)[-3:].sum(axis=0))/(len(w)-np.minimum(3,(w>0).sum())),
        won=(w>0).sum(),lost=(w<0).sum(),idle=(w==0).sum(),weekly100=(w>=100).sum(),worst=w.min(),
        dailyUSD=daily.mean()*10000,day10=(daily>=.001).sum(),day100=(daily>=.01).sum(),maxDD=dd,CAGR=cg,
        calmar=cg/-dd.replace(0,np.nan),mean_annual_DD=daily.mean()*252/-dd.replace(0,np.nan)))
def samples(a,period,bp):
    weekly=a.resample('W-FRI').sum()*1e4
    for col in ('always_follow','always_fade','level','local','prob_only','excursion_only','no_confirmation','no_fx','no_bond','no_silver'):
        weekly['full_minus_'+col]=weekly.full-weekly[col]
    rng=np.random.default_rng(710)
    n=len(weekly)
    idx=(rng.integers(n,size=(3000,(n+3)//4,1))+np.arange(4)).reshape(3000,-1)[:,:n]%n
    weights=np.array([np.bincount(i,minlength=n) for i in idx])/n
    boot=weights@weekly.values
    mean=weekly.mean().values
    se=boot.std(axis=0).clip(1e-9)
    max_stat=np.max((boot-mean)/se,axis=1)
    lo,hi=np.quantile(boot,[.025,.975],axis=0)
    return pd.DataFrame(dict(period=period,bp=bp,meanUSD=mean,low=lo,high=hi,
        adjusted_p=(1+(max_stat[:,None]>=mean/se).sum(axis=0))/3001),index=weekly.columns)
def run(a,panel):
    # Never stack positions in the same interval.
    assert not (a.exitUTC>a.entryUTC.shift(-1)).any()
    signals=rules(a)
    for slot in sorted(a.slot.unique()):
        signals['slot_'+str(slot)]=signals.full.where(a.slot==slot,0)
    signals['protected']=signals.full
    signals['scaled']=signals.full
    fr=size(a.width,.0004)
    assert fr.between(0,1).all()
    a['side']=signals.full
    a['risk_scale']=fr
    a['gap_minutes']=(a.exitUTC-a.entryUTC).dt.total_seconds()/60-60
    a['gross']=a.exit/a.entry-1
    a['net2']=a.side*a.gross-a.side.abs()*.0002*(2+a.gross)
    a.to_parquet(ROOT/f'{panel}_forecast.parquet',index=False)
    subset=a[a.side!=0]
    subset.to_csv(ROOT/f'{panel}_trades.csv',index=False)
    stats=[]; CIs=[];quality=[];weekly=[]
    for period,start,end in PERIODS[panel]:
        eligible=a.date.between(start,end)
        idx=pd.bdate_range(start,end)
        f=a[eligible]
        quality.append([period,len(f),f.side.ne(0).sum(),f.gap.sum(),((f.side!=0)&(f.gap_minutes>5)).sum(),
           (f.outcome>0).mean(),roc_auc_score(f.outcome>0,f.prob_full),
           np.median(abs(f.est_mfe_full-f.mfe))*10000,np.median(abs(f.est_mae_full-f.mae))*10000])
        for bp in [1,2,4,8]:
            r=signals.mul(a.gross,axis=0)-signals.abs().mul((2+a.gross)*bp/10000,axis=0)
            alt=np.where(a.side>0,a.buy,a.sell)
            r['protected']=a.side*alt-a.side.abs()*(2+alt)*bp/10000
            r['scaled']=r.full*fr
            daily=r[eligible].groupby(f.date).sum().reindex(idx,fill_value=0.)
            m=metrics(daily,period,bp)
            m['trades']=signals[eligible].ne(0).sum()
            stats.append(m)
            CIs.append(samples(daily,period,bp))
            weekly.append((daily.resample('W-FRI').sum()*1e4).assign(period=period,bp=bp))
            if bp==2:print(m.loc[['full','always_follow','always_fade','local','prob_only','excursion_only','protected','scaled'],['period','meanUSD','medianUSD','minus_best3','weekly100','trades']].round(2))
    for name,frames in [('stats',stats),('bootstrap',CIs),('weekly',weekly)]:
        pd.concat(frames).to_csv(ROOT/f'{panel}_{name}.csv',index_label='friday' if name=='weekly' else 'model')
    pd.DataFrame(quality,columns='period signals trades missing delays_over5 follow_rate auc mfe_error_bp mae_error_bp'.split()).to_csv(ROOT/f'{panel}_quality.csv',index=False)
if __name__=='__main__':
    name='old' if '--back' in sys.argv else 'main'
    preds=forecast(pd.read_parquet(ROOT/f'{name}.parquet'))
    run(preds,name)
