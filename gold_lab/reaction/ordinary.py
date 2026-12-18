from study import ROOT,PERIODS,metrics,np,pd
rows=[];choices=[]
for block,periods in PERIODS.items():
    x=pd.read_parquet(ROOT/f'{block}.parquet')
    x=x[x.available].copy()
    x['g']=x.slot.astype(str)+'_'+np.where(x.break_side>0,'up','down')+'_'+np.where(x.confirmed>=0,'holds','fails')
    x['ret']=x.exit/x.entry-1
    x['trimmed']=0.
    x['ordinary']=0.
    for q in x.date.dt.to_period('Q').unique():
        if q.year<x.date.dt.year.min()+3:continue
        cutoff=q.start_time.tz_localize('UTC')
        h=x[(x.exitUTC<cutoff)&(x.date>=q.start_time-pd.DateOffset(years=3))]
        for name,f in h.groupby('g'):
            if len(f)<40:continue
            for direction in [1,-1]:
                realized=direction*f.break_side*f.ret-.0002*(2+f.ret)
                w=realized.groupby(f.date.dt.to_period('W-FRI')).sum()
                clean=w.drop(w[w>0].nlargest(3).index).sum()
                win=(w>0).mean()
                choices.append([block,str(q),name,direction,len(f),len(w),clean,win])
                if clean<=0:continue
                take=x.g.eq(name)&(x.date.dt.to_period('Q')==q)
                x.loc[take,'trimmed']=direction*x.loc[take,'break_side']
                if win>.5:x.loc[take,'ordinary']=direction*x.loc[take,'break_side']
    for p,start,end in periods:
        a=x[x.date.between(start,end)]
        for fee in [1,2,4,8]:
            s=a[['ordinary','trimmed']]
            pnl=s.mul(a.ret,axis=0)-s.abs().mul((2+a.ret)*fee/10000,axis=0)
            d=pnl.groupby(a.date).sum().reindex(pd.bdate_range(start,end),fill_value=0)
            m=metrics(d,p,fee)
            m['trades']=s.ne(0).sum()
            rows.append(m)
stats=pd.concat(rows)
stats.to_csv(ROOT/'ordinary.csv',index_label='model')
pd.DataFrame(choices,columns='block quarter bucket direction observations active_weeks trimmed_return win_freq'.split()).to_csv(ROOT/'decisions.csv',index=False)
print(stats.query('bp==2')[['period','trades','meanUSD','medianUSD','minus_best3','weekly100','won','lost']].round(2).to_string())
