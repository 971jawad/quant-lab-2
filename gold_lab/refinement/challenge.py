"""Local stability and stress checks. These cannot select the main policy."""
from results import sample,summarize,returns,execute,strategies,blocks,stats,HERE,pd,np,MAIN,FEES

KEYS=['base','filter_no_tape','conviction','sizing','combined','reduced_tiers','reduced_joint','learned','fixed_2x']


def monte_carlo(t,plans,fee,n=5000):
    # Resample entire sequences of adjacent trading weeks. Replay sizing on each
    # simulated balance. Keep all original trained predictions fixed.
    weeks=pd.date_range('2023-01-06','2026-10-02',freq='W-FRI')
    x=t.loc[t.slot=='core'].copy()
    assert len(x)==195 and x.date.is_unique
    wk=weeks.get_indexer(x.date.dt.to_period('W-FRI').dt.end_time.dt.normalize())
    assert min(wk)>=0
    d=x.date.dt.dayofweek.values
    bp=x.raw*x.side-fee*(2+x.raw/1e4)
    amounts=np.zeros((len(weeks),5))
    amounts[wk,d]=bp/1e4
    rng=np.random.default_rng(861)
    draws=(rng.integers(len(weeks),size=(n,13,1))+np.arange(4)).reshape(n,52)%len(weeks)
    results=[]
    for name in KEYS:
        desired,brake,_=plans[name]
        assert (desired[x.index]*x.side>=0).all()
        units=np.zeros_like(amounts)
        units[wk,d]=abs(desired[x.index])
        brake_flag=np.zeros_like(amounts,dtype=bool)
        brake_flag[wk,d]=brake if np.isscalar(brake) else brake[x.index]
        cash=np.full(n,1e4)
        peak=cash.copy()
        mdd=np.zeros(n); hits=np.zeros(n)
        for i in range(52):
            idx=draws[:,i]
            start=cash.copy()
            for day in range(5):
                fraction=np.where(brake_flag[idx,day],np.where(cash<=.92*peak,.25,np.where(cash<=.95*peak,.5,1.)),1.)
                cash+=np.minimum(10000.,cash)*units[idx,day]*amounts[idx,day]*fraction
                peak=np.maximum(peak,cash)
                mdd=np.maximum(mdd,1-cash/peak)
            hits+=(cash-start>=1000)
        results.append([name,fee,n,*np.quantile(cash-1e4,[.05,.5,.95]),(cash<1e4).mean(),
                       np.median(mdd),np.quantile(mdd,.95),(mdd>.1).mean(),(hits>0).mean()])
    return pd.DataFrame(results,columns='policy fee samples p05 median p95 loss dd50 dd95 dd10plus any_week1000'.split())


def stability(t,days,fee):
    rows=[];trace=[]
    base=returns(execute(t,strategies(t,pd.read_csv(HERE/'choices.csv'))['base'],fee),days)[1]
    side=np.where(t.slot.eq('core'),t.side,0.)
    pred=t.no_tape.values
    for cut in [3.,4.,5.]:
        for mid in [6.,8.,10.]:
            for high in [12.,16.,20.]:
                for cap in [1.,1.5,2.]:
                    units=side*np.minimum(cap,np.select([pred<=cut,pred<mid,pred<high],[0.,1.,1.5],default=2.))
                    f=execute(t,(units,False,False),fee)
                    record=summarize(f,days)
                    rows.append(dict(cut=cut,middle=mid,high=high,cap=cap,fee=fee,**record))
                    trace.append(returns(f,days)[1])
    x=pd.concat(trace,axis=1)
    b=stats(x.values,blocks(x.index),benchmark=base.values,both=True)
    out=pd.DataFrame(rows)
    out['p_adjusted']=b.p_max
    out['p_against_original']=b.p_vs_short
    return out


def decompose(t,plans,days,fee):
    rows=[]
    for name in KEYS:
        f=execute(t,plans[name],fee)
        d,w=returns(f,days)
        positive=w.nlargest(3).sum()
        weeks_before=d.loc[:'2025'].resample('W-FRI').sum()
        byyear=d.groupby(d.index.year).sum()
        ytd=byyear.loc[2026]
        rows.append([name,fee,w.sum(),positive,d.loc[:'2025'].sum(),weeks_before.mean(),ytd,
                   int((byyear>0).sum()),int((w>0).sum()),int((w==0).sum()),int((w<0).sum()),
                   w.abs().sum(),d.abs().sum()])
    return pd.DataFrame(rows,columns=('policy fee total best3 pre26 pre26_avg ytd26 positive_years '
                                     'won flat lost absolute_week absolute_day').split())


def main():
    t,cal=sample(pd.read_parquet(HERE/'forecasts.parquet'),MAIN)
    plans=strategies(t,pd.read_csv(HERE/'choices.csv'))
    pd.concat([monte_carlo(t,plans,fee) for fee in FEES]).to_csv(HERE/'simulations.csv',index=False)
    pd.concat([decompose(t,plans,cal,fee) for fee in FEES]).to_csv(HERE/'concentration.csv',index=False)
    r=pd.concat([stability(t,cal,fee) for fee in FEES])
    r.to_csv(HERE/'sensitivity.csv',index=False)
    print(r.groupby(['fee','cap'])['mean'].agg(['min','median','max']).round(2))


if __name__=='__main__':
    main()
