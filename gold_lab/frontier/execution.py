"""Tick repricing and retrospective diagnostics. Keep original nominations separate."""
from evaluate import (ROOT,BASE,SPLIT,MAIN,PERIODS,FEES,pd,np,orders,subset,
                      account,stats,blocks,resample)
SPAN=('2023-01-01','2026-05-22')
KEYS=['date','slot','entryUTC','exitUTC']
COMPARE=[BASE,'V12_filtered','tilt_options',SPLIT,'split_am','split_pm','asia_am','asia_pm']
CHANGES=['consensus','risk_cap','risk_consensus']


def plans(x):
    p=orders(x)[0][COMPARE].copy()
    ny=p.tilt_options
    asia=p[SPLIT]-ny
    both=(np.minimum(x.a7.abs(),x.r7.abs())>8).astype(float)
    cap=(50./x.scale).clip(upper=1.)
    p['consensus']=ny+asia*both
    p['risk_cap']=ny+asia*cap
    p['risk_consensus']=ny+asia*both*cap
    return p


def enrich(w,f,ref):
    diff=w.sub(w[ref],axis=0)
    test=resample(diff.values,blocks(w.index),both=True)
    f['reference']=ref
    for k in ['mean','low','high','p_max']:f['delta_'+k]=test[k].values
    f['delta_ex3']=np.sort(diff.values,axis=0)[:-3].mean(axis=0)
    return f


def marked(x,lag,width):
    y=x.copy()
    for key,clock,prefix in [('o','entryUTC',''),('x','exitUTC','close_')]:
        col=key+(str(lag) if lag else '')+'_'
        wait=x[col+'wait']
        a,b=x[col+'ask'],x[col+'bid']
        assert (wait>=0).all() and ((a>=b)&(b>0)&np.isfinite(a)).all()
        y[clock]=x[clock]+pd.to_timedelta(1000*lag+wait,unit='ms')
        y[prefix+'wait_ms']=wait
        y[prefix+'ask']=a+(width-1)*(a-b)*.5
        y[prefix+'bid']=b-(width-1)*(a-b)*.5
    assert (y.entryUTC<y.exitUTC).all() and y.entryUTC.is_monotonic_increasing
    y.loc[y.wait_ms>10000,['ask','bid']]=np.nan
    return y


def quote_stats(x):
    checks=[]
    for slot,g in [('all',x),*x.groupby('slot')]:
        for k in ['before','o','o1','o5','after','x','x1','x5']:
            a,b=g[k+'_ask'],g[k+'_bid']
            mid=(a+b)/2
            residual=(1e4*(mid/(g.exit if k.startswith('x') else g.entry)-1)).abs()
            spread=1e4*(a-b)/mid
            wait=g[k+'_wait']
            checks.append(dict(slot=slot,mark=k,count=len(g),median_abs_bp=residual.median(),
                p95_abs_bp=residual.quantile(.95),median_spread_bp=spread.median(),
                p95_spread_bp=spread.quantile(.95),median_wait=wait.median(),p99_wait=wait.quantile(.99),
                max_wait=wait.max(),over10=(wait>10000).sum()))
    pd.DataFrame(checks).to_csv(ROOT/'alignment.csv',index=False)


def execution(t):
    x=subset(t,SPAN)
    q=pd.read_parquet(ROOT/'quote_marks.parquet')
    x=x.merge(q,on=KEYS,how='left',validate='1:1')
    assert len(q)==len(x) and x.o_bid.notna().all()
    quote_stats(x)
    p=plans(x)
    w,f=stats(x,p,SPAN)
    runs=[enrich(w,f,BASE).assign(mode='bars',lag=0,width=0,missed=0,slow_exits=0)]
    booked=[]
    for lag in (0,1,5):
        for width,fee in [(1,0),(1,1),(1,2),(2,2)]:
            y=marked(x,lag,width)
            w,f=stats(y,p,SPAN,fee,quoted=True)
            d,used,_,_=account(y,p,fee,quoted=True)
            missed=(p.ne(0).values & (y.wait_ms.values[:,None]>10000)).sum(axis=0)
            slow=((used>0)&(y.close_wait_ms.values[:,None]>10000)).sum(axis=0)
            assert (missed+f.trades+f.blocked==p.ne(0).sum().values).all()
            runs.append(enrich(w,f,BASE).assign(mode='quotes',lag=lag,width=width,missed=missed,slow_exits=slow))
            if (lag,width,fee)!=(1,1,1):continue
            for i,policy in enumerate(p.columns):
                a=y.loc[p[policy]!=0,KEYS+['wait_ms','close_wait_ms','bid','ask','close_bid','close_ask']].copy()
                a['policy']=policy
                a['units']=p.loc[a.index,policy]
                a['exposure']=used[a.index,i]
                a['pnl']=d[a.index,i]
                a['balance']=1e4+a.pnl.cumsum()
                booked.append(a)
    pd.concat(booked).to_parquet(ROOT/'quote_orders.parquet',index=False)
    report=pd.concat(runs,ignore_index=True)
    report.to_csv(ROOT/'execution.csv',index=False)
    print(report[(report['mode']=='bars')|((report.lag==1)&((report.fee==1)|(report.width==2)))][
            'policy mode width trades mean dd missed slow_exits delta_mean delta_low delta_high'.split()].round(3).to_string(index=False))


def diagnose(t):
    tests=[];by_year=[];parts=[];details=[]
    for period,span in PERIODS.items():
        x=subset(t,span)
        p=plans(x)
        for fee in FEES:
            w,f=stats(x,p,span,fee)
            tests.append(enrich(w,f,SPLIT).assign(period=period))
            if fee!=2:continue
            d,e,_,_=account(x,p)
            day=pd.DataFrame(d,index=x.date,columns=p.columns).groupby(level=0).sum().reindex(pd.bdate_range(*span),fill_value=0.)
            for i,k in enumerate(p.columns):
                extra=day.loc[day[BASE]==0,k]
                parts.append(dict(policy=k,period=period,idle_v12=len(extra),additional_days=(extra!=0).sum(),
                    win=(extra>0).sum(),loss=(extra<0).sum(),net=extra.sum(),hit100=(extra>=100).sum(),
                    loss100=(extra<=-100).sum(),active_days=(day[k]!=0).sum(),win_days=(day[k]>0).sum(),
                    lose_days=(day[k]<0).sum(),worst_day=day[k].min(),best_day=day[k].max()))
                if period!='main':continue
                for year,u in day[k].groupby(day.index.year):
                    by_year.append(dict(year=year,policy=k,days=len(u),pnl=u.sum(),active=(u!=0).sum(),
                            win=(u>0).sum(),hit100=(u>=100).sum(),loss100=(u<=-100).sum()))
                z=x[(p[k]!=0)&(x.slot!='core')].copy()
                z['policy']=k
                z['units']=p.loc[z.index,k]
                z['exposure']=e[z.index,i];z['pnl']=d[z.index,i]
                z['forecast_bp']=(z.a7+z.r7)*.5
                z['risk_units']=z.units.abs()*z.scale
                z['move_bp']=z.raw*np.sign(z.units)
                details.append(z['date slot policy a7 r7 forecast_bp scale units exposure risk_units move_bp pnl outage'.split()])
    pd.concat(tests).to_csv(ROOT/'diagnostic.csv',index=False)
    pd.DataFrame(parts).to_csv(ROOT/'days.csv',index=False)
    pd.DataFrame(by_year).to_csv(ROOT/'years.csv',index=False)
    pd.concat(details).to_csv(ROOT/'asia_orders.csv',index=False)


if __name__=='__main__':
    t=pd.read_parquet(ROOT/'predictions.parquet')
    execution(t)
    diagnose(t)
