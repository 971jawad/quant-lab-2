from expansion_data import OUT,pd,np
from select_expansion import weights,metrics

def signal(sig,paths,name):
    m,k,trigger,style=name.split(':')
    # Clip the macro-free tree when running a single-sided diagnostic.
    key='nomacro' if k in ['long','short'] else k
    d=sig[sig.clock==int(m)].set_index('date')[key]
    if k=='long':d=d.clip(lower=0)
    if k=='short':d=d.clip(upper=0)
    a=paths[(paths.clock==int(m))&(paths.entry==trigger)&(paths['style']==style)&paths.allowed].copy()
    a=a[a.side==a.date.map(d)]
    assert a.date.is_unique
    a['model']=name
    a['R']=(a.px-a.initial).abs()
    a['netR2']=(a.side*(a.exitPx-a.px)-.0002*(a.exitPx+a.px))/a.R
    return a

def portfolio(r,frozen):
    sel=frozen.index
    v=r[sel].copy()
    for k in frozen.columns[1:]:
        v[k]=r[sel]@frozen[k]
    return v

def report():
    frozen=pd.read_csv(OUT/'frozen.csv',index_col=0)
    signals=pd.read_csv(OUT/'signals_extended.csv',parse_dates=['date'])
    paths=pd.concat(pd.read_parquet(OUT/('paths'+s+'.parquet')) for s in ['','_extended'])
    a=pd.concat([signal(signals,paths,name) for name in frozen.index])
    a=a[~((a.model.str.contains(':v5:'))&(a.date>'2026-11-06'))]
    gross,cost=[pd.concat(pd.read_parquet(OUT/(k+s+'.parquet'))[frozen.index] for s in ['','_extended']) for k in ['gross','cost']]
    for k in frozen.index:
        b=a[a.model==k].set_index('date')
        ii=gross.index[gross.index<='2026-11-06'] if ':v5:' in k else gross.index
        np.testing.assert_allclose(b.eval('side*(exitPx/px-1)').reindex(ii,fill_value=0),gross.loc[ii,k],atol=1e-12)
        assert (b.exitUTC>=b.entryUTC).all()
    a.sort_values('entryUTC').to_csv(OUT/'trades.csv',index=False)
    summaries=[];weeks=[];monte=[]
    for period,start,end in [('discovery','2021-01-01','2025-12-31'),('reused','2026-02-01','2026-09-30'),
                  ('extension','2026-10-01','2026-12-10'),('matched','2026-10-01','2026-11-06')]:
        for fee in [1,2,4,8]:
            r=portfolio((gross-fee*cost).loc[start:end],frozen)
            c=portfolio(cost.loc[start:end],frozen)
            if period=='extension':r=r.drop(columns='525:v5:now:time')
            m=metrics(r,c[r.columns])
            w=r.resample('W-FRI').sum()*10000
            w.index.name='week'
            weeks.append(w.assign(period=period,fee=fee))
            d=weights(len(w))@w.values
            m['lo'],m['hi']=np.quantile(d,[.025,.975],axis=0)
            summaries.append(m.assign(period=period,bp=fee))
            if fee!=2:continue
            rng=np.random.default_rng(552)
            i=(rng.integers(len(r),size=(3000,(len(r)+19)//20,1))+np.arange(20)).reshape(3000,-1)[:,:len(r)]%len(r)
            for k in r:
                eq=np.cumprod(1+r[k].values[i],axis=1)
                drawdown=(eq/np.maximum.accumulate(np.maximum(1,eq),axis=1)-1).min(axis=1)
                monte.append([period,k,np.mean(eq[:,-1]<1),np.quantile(drawdown,.05)])
    pd.concat(summaries).to_csv(OUT/'periods.csv',index_label='model')
    pd.concat(weeks).to_csv(OUT/'weeks.csv')
    pd.DataFrame(monte,columns=['period','model','negative_fraction','DD05']).to_csv(OUT/'path_stress.csv',index=False)
    print(pd.concat(summaries).query('bp==2 and period=="extension"')[['trades','weekly','hit100','ex_top3','DD','lo','hi']].round(2))
if __name__=='__main__':report()
