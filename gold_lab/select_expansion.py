from expansion_data import OUT,np,pd

def weights(n,seed=1801):
    rng=np.random.default_rng(seed)
    i=(rng.integers(n,size=(3000,(n+3)//4,1))+np.arange(4)).reshape(3000,-1)[:,:n]%n
    return np.array([np.bincount(x,minlength=n) for x in i])/n

def metrics(r,cost):
    eq=(1+r).cumprod()
    weekly=r.resample('W-FRI').sum()*10000
    worst=(eq/eq.cummax().clip(lower=1)-1).min()
    cg=eq.iloc[-1]**(365.25/((r.index[-1]-r.index[0]).days+1))-1
    return pd.DataFrame(dict(days=len(r),trades=(cost>0).sum(),daily=r.mean()*1e4,
          weekly=weekly.mean(),weeks=len(weekly),median=weekly.median(),hit100=(weekly>=100).sum(),
          down_weeks=(weekly<0).sum(),flat_weeks=(weekly==0).sum(),worst_week=weekly.min(),
          ex_top3=(weekly.sum()-np.sort(weekly.values,axis=0)[-3:].sum(0))/(len(weekly)-3),
          day10=(r>=.001).sum(),day100=(r>=.01).sum(),CAGR=cg,DD=worst,Calmar=cg/-worst.replace(0,np.nan),
          annual_DD=r.mean()*252/-worst.replace(0,np.nan)))
def run():
    gross=pd.read_parquet(OUT/'gross.parquet').loc[:'2025']
    cost=pd.read_parquet(OUT/'cost.parquet').loc[:'2025']
    allstats=[]
    for fee in [1,2,4,8]:
        r=gross-fee*cost
        m=metrics(r,cost)
        m['bp']=fee
        allstats.append(m)
        if fee!=2:continue
        w=r.resample('W-FRI').sum()*1e4
        draws=weights(len(w))@w.values
        m['positive_years']=(r.groupby(r.index.year).sum()>0).sum()
        m['rank_score']=w.mean()-w.sem()
        m['eligible']=(m.trades>=60)&(m.ex_top3>0)&(m.positive_years>=3)&~m.index.str.contains(':v5:')
        m['low'],m['high']=np.quantile(draws,[.025,.975],axis=0)
        # Max-statistic with common circular draws preserves cross-model dependence.
        se=np.maximum(draws.std(axis=0),1e-10)
        maximum=((draws-w.values.mean(axis=0))/se).max(axis=1)
        m['adj_p']=(1+(maximum[:,None]>=w.values.mean(axis=0)/se).sum(axis=0))/(len(draws)+1)
        ranking=m[m.eligible].sort_values('rank_score',ascending=False,kind='stable')
        selected=[];used=set()
        for name in ranking.index:
            slot=name.split(':')[0]
            if slot in ['505','515','525']:slot='USopen'
            if slot in used or any(abs(r[name].corr(r[k]))>=.5 for k in selected):continue
            selected.append(name)
            used.add(slot)
        print('eligible',len(ranking),'significant',sum(m.adj_p<.05),'selected',selected)
        fixed=['525:v5:now:time','525:nomacro:now:time']
        frozen=pd.DataFrame(index=list(dict.fromkeys(fixed+selected)))
        frozen['winner']=frozen.index.isin(selected)
        frozen['equal']=frozen.winner.astype(float)/max(1,len(selected))
        for f in [.0625,.125,.25]:
            col='Kelly'+str(f)
            frozen[col]=0.
            if selected:
                h=r[selected]
                cov=h.cov().values
                cov=.5*cov+.5*np.diag(cov.diagonal())+np.eye(len(h.columns))*1e-6
                mu=np.maximum(0,h.mean()-h.sem())
                a=np.clip(f*np.linalg.solve(cov,mu),0,.5)
                frozen.loc[selected,col]=a/max(1,a.sum())
        frozen.to_csv(OUT/'frozen.csv',index_label='model')
        print(m.loc[frozen.index,['weekly','ex_top3','DD','adj_p']])
        print(m.nlargest(2,'weekly')[['weekly','ex_top3','DD','adj_p']])
    pd.concat(allstats).to_csv(OUT/'search.csv',index_label='model')
if __name__=='__main__':run()
