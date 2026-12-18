"""Independent upside and downside excursion probabilities with out-of-year scoring."""
from expansion_data import *
from sklearn.metrics import brier_score_loss,roc_auc_score
import sys
windows=[240,525,630,780]

def forecast(g,s,m,prepped,days):
    t=stamp(days,m)
    minute=pd.Timedelta(minutes=1)
    past=prepped.reindex(t-minute).set_axis(days)
    def change(back,df=g):
        return df.close.reindex(t-minute).values/df.open.reindex(t-back*minute).values-1
    close=g.close.reindex(t-minute).values
    f=pd.DataFrame(index=days)
    for n in [1,5,15,60,120]:f[f'r{n}']=change(n)
    f['silver']=f.r120-change(120,s)
    f['vol']=past.vol
    f['accel']=past.burst/(past.vol+1e-9)
    f['loc']=(close-past.lo)/(past.hi-past.lo+1e-10)
    f['eff']=f.r60/(past.path+1e-8)
    v=f.vol.rolling(60,min_periods=30).quantile(.75).shift()
    eligible=f.notna().all(axis=1)&v.notna()
    # Forward prices used only below for labels and scoring, never as input columns.
    start=g.open.reindex(t+minute).values
    grid=(t.asi8[:,None]+np.arange(1,91)*minute.value).ravel()
    path=g.reindex(pd.to_datetime(grid,utc=True))[['high','low']].values.reshape(len(t),90,2)
    known=np.isfinite(path).all(axis=(1,2))&np.isfinite(start)
    scores=pd.DataFrame(index=days)
    scores['high_now']=f.vol>v
    scores['clock']=m
    scores['eligible']=eligible
    scores['complete_outcome']=known
    for side,y in [('up',path[:,:,0].max(1)>=1.005*start),('down',path[:,:,1].min(1)<=.995*start)]:
        scores[side]=np.where(known,y.astype(float),np.nan)
        for yr in range(2021,2027):
            train=eligible&known&(days.year<yr)
            test=eligible&(days.year==yr)
            assert (days[train].max()<days[test].min()) and len(set(y[train]))==2
            est=GradientBoostingClassifier(max_depth=2,min_samples_leaf=35,n_estimators=40,learning_rate=.055,random_state=17)
            est.fit(f[train],y[train])
            scores.loc[test,'p_'+side]=est.predict_proba(f[test])[:,1]
            scores.loc[test,'prior_'+side]=np.mean(y[train])
    diff=scores.p_up-scores.p_down
    scores['side']=np.sign(diff).where((diff.abs()>=.1)&(scores[['p_up','p_down']].max(axis=1)>=.30),0)
    scores['confirmation']=np.sign(g.close.reindex(t).values-g.open.reindex(t).values)
    return scores.loc['2021':].rename_axis('date').reset_index()

def score(a):
    rec=[]
    for m,f in a.groupby('clock'):
        for period,start,end in [('history','2021-01-01','2025-12-31'),('later','2026-02-01','2026-09-30'),('extension','2026-10-01','2026-12-10')]:
            h=f[f.date.between(start,end)&f.eligible]
            for state,keep in [('before',~h.high_now),('high',h.high_now),('persistent',h.high_now&(h.probability>=.35))]:
                sample=h[keep]
                sub=sample[sample.complete_outcome]
                if sub.empty:continue
                for j,key in [(1,'up'),(-1,'down')]:
                    pred=sub['p_'+key]
                    y=sub[key]
                    hits=sub[sub.side==j]
                    auc=roc_auc_score(y,pred) if y.nunique()>1 else np.nan
                    skill=1-brier_score_loss(y,pred)/max(brier_score_loss(y,sub['prior_'+key]),1e-12)
                    rec.append([m,period,state,key,len(sample),len(sub),y.mean(),len(hits),hits[key].mean(),
                                (hits['down' if j==1 else 'up']==1).sum(),skill,auc])
    return pd.DataFrame(rec,columns='clock period state side eligible outcomes rate alerts precision opposite_touches brier_skill auc'.split())

if __name__=='__main__':
    g,s=read_pair(sys.argv[1],sys.argv[2])
    prepared=prepare(g)
    days=pd.bdate_range('2018-01-01','2026-12-10')
    a=pd.concat([forecast(g,s,m,prepared,days) for m in windows])
    old=pd.read_csv(OUT/'signals_extended.csv',parse_dates=['date'])
    a=a.merge(old[['date','clock','v5','move','width','probability','expansion_score']],on=['date','clock'],validate='one_to_one')
    a.to_csv(OUT/'barriers.csv',index=False)
    r=score(a)
    r.to_csv(OUT/'barrier_quality.csv',index=False)
    print(r.query('clock==525 and period=="history"').round(3).to_string(index=False))
