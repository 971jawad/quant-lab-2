"""Paired OOS comparisons. Weekly stats include flat and partial calendar weeks."""
import sys
from positions import pd,np,HERE,MAIN,EXT,EARLY,FEES,execute
from choices import strategies
sys.path.insert(0,str(HERE.parent/'attribution'))
from inference import stats,blocks


def sample(t,span):
    x=t[t.date.between(*span)].copy().reset_index(drop=True)
    cal=pd.bdate_range(*span)
    assert x.date.isin(cal).all()
    return x,cal


def returns(orders,days):
    if orders.empty:
        daily=pd.Series(0.,index=days)
        return daily,daily.resample('W-FRI').sum()
    d=orders.groupby('date').pnl.sum().reindex(days,fill_value=0.)
    return d,d.resample('W-FRI').sum()


def summarize(f,days):
    d,w=returns(f,days)
    active=(d!=0).sum()
    yrs=len(days)/260.8875
    end=1e4+w.sum()
    DD=f.dd.max() if len(f) else 0.
    annual=(end/1e4-1)/yrs
    cagr=(end/1e4)**(1/yrs)-1 if yrs>.75 and end>0 else np.nan
    return dict(trades=len(f),active=active,weekdays=len(d),weeks=len(w),
        average_position=f.exposure.mean() if len(f) else 0.,max_position=f.exposure.max() if len(f) else 0.,
        mean=w.mean(),median=w.median(),mean_day=d.mean(),hit100=(d>=100).sum(),loss100=(d<=-100).sum(),
        hit1000=(w>=1000).sum(),loss1000=(w<=-1000).sum(),positive=(w>0).sum(),negative=(w<0).sum(),
        flat=(w==0).sum(),worst_day=d.min(),best_day=d.max(),worst=w.min(),best=w.max(),
        ex3=w.sort_values().iloc[:-3].mean(),ending=end,dd=DD,
        adverse_dd=f.adverse_dd.max() if len(f) else 0.,worst_dip=f.dip.min() if len(f) else 0.,
        cagr=cagr,annual=annual if yrs>.75 else np.nan,calmar=cagr/DD if DD>0 else np.nan,
        annual_over_dd=annual/DD if DD>0 and yrs>.75 else np.nan)


def diagnostics(t,plans,w,orders,fee):
    # Matched exposure comparator redistributes total realized notional across
    # exactly the same opportunities. It is an ex post accounting check only.
    rows=[];attributes={}
    j=t.slot.eq('core')
    years=t.loc[j,'date'].dt.year.to_numpy()
    pnl=(t.loc[j,'side']*t.loc[j,'raw']-fee*(2+t.loc[j,'raw']/1e4)).values/1e4
    rng=np.random.default_rng(837)
    ids=[]
    for year in np.unique(years):
        ix=np.flatnonzero(years==year)
        ids.append(ix[rng.random((5000,len(ix))).argsort(axis=1)])
    swaps=np.hstack(ids)
    size=np.column_stack([f.exposure.reindex(t.index[j],fill_value=0.).values for f in orders.values()])
    simulated=pnl[swaps]@size/len(w)
    for k,(name,f) in enumerate(orders.items()):
        if (f.slot!='core').any():continue
        exposure=size[:,k]
        per_year=np.array([exposure[years==y].mean() for y in years])
        net=exposure*pnl
        np.testing.assert_allclose(net.sum(),w[name].sum(),atol=1e-7)
        constant=exposure.mean()*pnl
        uniform=per_year*pnl
        delta=pd.Series(net-constant,index=t.loc[j,'date']).resample('W-FRI').sum().reindex(w.index,fill_value=0.)
        attributes['same_budget_'+name]=delta
        average=net.sum()/len(w)
        rows.append([name,fee,exposure.mean(),average,constant.sum()/len(w),uniform.sum()/len(w),
                     (net-uniform).sum()/len(w),np.quantile(simulated[:,k],.025),np.quantile(simulated[:,k],.975),
                     (1+(simulated[:,k]>=average-1e-10).sum())/5001])
    def diff(name,one,two):
        attributes[name]=w[one]-w[two]
    diff('filter_given_sizing','combined','sizing')
    diff('sizing_given_filter','combined','filter')
    diff('cap_and_brake','sizing','conviction')
    diff('risk_cap','no_brake','conviction')
    diff('brake','sizing','no_brake')
    diff('add_votes','filter','filter_no_votes')
    diff('add_tape','filter','filter_no_tape')
    diff('add_macro','filter','filter_no_macro')
    diff('add_idle','expanded','combined')
    diff('add_history','learned','base')
    attributes['interaction']=w.combined-w['filter']-w.sizing+w.base
    return pd.DataFrame(rows,columns='policy fee exposure mean same_budget same_year within_year shuffled_low shuffled_high permutation_p'.split()),pd.DataFrame(attributes)


def evaluate(t,calendar,picks,fee,period,late=False):
    plans=strategies(t,picks)
    book={key:execute(t,plan,fee,late) for key,plan in plans.items()}
    w=pd.DataFrame({k:returns(f,calendar)[1] for k,f in book.items()})
    report=pd.DataFrame([dict(policy=k,**summarize(f,calendar)) for k,f in book.items()])
    report['fee'],report['period'],report['delayed']=fee,period,int(late)
    if period=='main' and not late:
        benchmarks=pd.read_csv(HERE/'benchmark.csv')
        np.testing.assert_allclose(w.base,benchmarks.loc[benchmarks.fee==fee,'best_prior'],atol=1e-7)
        assert len(w)==196 and len(book['base'])==195 and len(calendar)==978
    return w,book,report


def run():
    total=pd.read_parquet(HERE/'forecasts.parquet')
    picks=pd.read_csv(HERE/'choices.csv')
    scores=[];weeks=[];logs=[];shuffles=[];paired=[];breakdown=[];audit=[]
    for period,span in [('main',MAIN),('earlier',EARLY),('extension',EXT)]:
        t,cal=sample(total,span)
        for fee in FEES:
            w,book,r=evaluate(t,cal,picks,fee,period)
            if period!='extension':
                for length in ([4,8,13] if period=='main' else [4]):
                    draws=blocks(w.index,length)
                    differences=w.sub(w.base,axis=0)
                    matrix=pd.concat([w,differences.add_prefix('paired_')],axis=1)
                    tests=stats(matrix.values,draws,both=True)
                    for start,key in [(0,''),(len(w.columns),'delta_')]:
                        b=tests.iloc[start:start+len(w.columns)].reset_index(drop=True)
                        for field in ['low','high','p_max']:
                            r[key+field+str(length)]=b[field]
                        if start:r['delta']=b['mean']
            scores.append(r)
            weeks.append(w.reset_index(names='friday').assign(period=period,fee=fee))
            if period=='main':
                diag,attrs=diagnostics(t,strategies(t,picks),w,book,fee)
                shuffles.append(diag)
                difference=stats(attrs.values,blocks(w.index),both=True)
                paired.append(difference.assign(contrast=attrs.columns,fee=fee))
                for key,f in book.items():
                    daily,_=returns(f,cal)
                    for year,d in daily.groupby(daily.index.year):
                        breakdown.append([key,fee,year,d.sum(),(d!=0).sum(),(d>0).sum(),(d>=100).sum()])
                # Directional and risk calibration on the original trades, without size changes.
                x=t[t.slot=='core'].copy()
                x['per_unit']=x.side*x.raw-fee*(2+x.raw/1e4)
                x['adverse']=np.where(x.side>0,-x.live_lo,x.live_hi)
                for label,g in x.groupby(pd.cut(x.model,[-np.inf,4,8,16,np.inf],right=False),observed=True):
                    audit.append([fee,str(label),len(g),g.model.mean(),g.per_unit.mean(),g.per_unit.median(),
                                g.per_unit.gt(0).mean(),g.per_unit.sum(),(g.adverse>g.risk).mean()])
                _,_,delay=evaluate(t,cal,picks,fee,period,True)
                delay[['adverse_dd','worst_dip']]=np.nan
                scores.append(delay)
            if fee==2:
                logs.extend(f.assign(policy=key,period=period) for key,f in book.items() if len(f))
    full=pd.concat(scores,ignore_index=True)
    full.to_csv(HERE/'scores.csv',index=False)
    pd.concat(weeks,ignore_index=True).to_csv(HERE/'weekly.csv',index=False)
    pd.concat(logs,ignore_index=True).to_parquet(HERE/'orders.parquet',index=False)
    pd.concat(shuffles,ignore_index=True).to_csv(HERE/'matched.csv',index=False)
    pd.concat(paired,ignore_index=True).to_csv(HERE/'attribution.csv',index=False)
    pd.DataFrame(breakdown,columns='policy fee year pnl active profitable hit100'.split()).to_csv(HERE/'annual.csv',index=False)
    pd.DataFrame(audit,columns='fee tier trades prediction realized median win total breached'.split()).to_csv(HERE/'calibration.csv',index=False)
    print(full[(full.period=='main')&(full.delayed==0)&(full.fee==2)][['policy','mean','ex3','hit100','dd','delta','delta_p_max4']].round(3).to_string(index=False))


if __name__=='__main__':
    run()
