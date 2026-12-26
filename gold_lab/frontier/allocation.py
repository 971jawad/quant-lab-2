"""Dated evidence for a three-sleeve portfolio. Fit quarterly using only closed weeks."""
import sqlite3
from scipy.optimize import minimize
from execution import (ROOT,BASE,SPLIT,MAIN,PERIODS,FEES,pd,np,plans,subset,
                       account,stats,blocks,enrich)
SLEEVES=['core','am','pm']
DB=ROOT/'study.sqlite'
PORT=['fixed_brake','equal_risk','vol_target','eligible','kelly125','kelly250','raw125','raw250']
COMPARE=[BASE,'tilt_options',SPLIT,'split_pm','risk_cap']


def ledger(db,t):
    """Store unlevered sleeve-unit returns before any portfolio-level balance adjustments."""
    z=plans(t)[SPLIT]
    ratio=t.exit/t.entry
    assert (t.exitUTC.dt.tz_localize(None).dt.normalize()==t.date).all()
    data=[]
    fridays=pd.date_range('2021-01-08',t.date.max(),freq='W-FRI')
    for k in SLEEVES:
        m=t.slot.eq(k)
        v=pd.DataFrame({'date':t.date,'n':(z!=0).astype(int),'settled':t.exitUTC})
        for fee in (2,4):
            v['net'+str(fee)]=z*(ratio-1)-z.abs()*fee*(1+ratio)/1e4
        f=v[m].set_index('date').resample('W-FRI').agg({'n':'sum','settled':'max','net2':'sum','net4':'sum'})
        f=f.reindex(fridays)
        f[['n','net2','net4']]=f[['n','net2','net4']].fillna(0)
        f['slot']=k
        f['settled']=f.settled.dt.strftime('%Y-%m-%d')
        f['friday']=fridays.strftime('%Y-%m-%d')
        data.append(f)
    mem=pd.concat(data,ignore_index=True)
    mem.to_sql('sleeves',db,index=False,if_exists='replace')
    db.execute('CREATE UNIQUE INDEX sleeve_day ON sleeves(friday,slot)')
    db.commit()
    mem.to_csv(ROOT/'sleeves.csv',index=False)


def weights(db,origin):
    end=(origin-pd.Timedelta(days=7)).date().isoformat()
    a=pd.read_sql("""SELECT * FROM sleeves WHERE friday < ? AND
                (settled IS NULL OR settled < ?) ORDER BY friday DESC,slot LIMIT 468""",db,params=(end,end))
    assert len(a)%3==0 and len(a)>=52*3 and a.friday.max()<end
    def read(col):
        data=a.pivot(index='friday',columns='slot',values=col)[SLEEVES]
        assert data.notna().all().all()
        return data.values
    net=read('net2'); n=read('n').sum(0)
    stress=read('net4').mean(0)
    cov=np.cov(net.T)
    cov=.5*cov+.5*np.diag(np.diag(cov))
    cov+=np.diag(np.maximum(0,1e-6-np.diag(cov)))
    std=np.sqrt(cov.diagonal())
    ones=np.ones(3)
    se=(blocks(pd.to_datetime(sorted(a.friday.unique())))@net).std(axis=0)
    avg=net.mean(0)
    adj=avg-.5*se
    ok=(n>=12)&(stress>0)&(adj>0)
    def kelly(fraction):
        if not ok.any():return np.zeros(3)
        # Maximize discounted mean minus quadratic risk under box constraints.
        def fun(w):return 1e6*(.5*w@cov@w-fraction*w@adj)
        fit=minimize(fun,np.zeros(3),method='L-BFGS-B',jac=lambda w:1e6*(cov@w-fraction*adj),
                    bounds=[(0.,float(v)) for v in ok],options={'ftol':1e-13,'gtol':1e-9})
        assert fit.success,fit.message
        return fit.x
    out=dict(fixed_brake=ones,equal_risk=np.minimum(1.,.005/(np.sqrt(3)*std)),
             vol_target=ones*min(1.,.005/np.sqrt(ones@cov@ones)),
             eligible=ok.astype(float),kelly125=kelly(.125),kelly250=kelly(.25))
    out.update(raw125=out['kelly125'],raw250=out['kelly250'])
    frame=pd.DataFrame(out,index=SLEEVES)
    audit=frame.assign(last=a.friday.max(),first=a.friday.min(),weeks=len(net),count=n,base=avg,
                       stress=stress,stderr=se,adjusted=adj,sigma=std)
    for i,k in enumerate(SLEEVES):audit['cov_'+k]=cov[:,i]
    return frame,audit


def portfolio(db,x,save=False):
    p=plans(x)[COMPARE].copy()
    p[PORT]=0.
    logs=[]
    for q,ix in x.groupby(x.date.dt.to_period('Q')).groups.items():
        origin=min(q.start_time,pd.Timestamp('2026-07-01'))
        w,a=weights(db,origin)
        logs.append(a.reset_index(names='slot').assign(quarter=str(q),origin=origin))
        p.loc[ix,PORT]=w.loc[x.loc[ix,'slot'],PORT].values*p.loc[ix,SPLIT].values[:,None]
    if save:pd.concat(logs).to_csv(ROOT/'weights.csv',index=False)
    brake=p.columns.isin(PORT[:-2])
    assert (p.abs().max()<=2).all() and p.notna().all().all()
    return p,brake


def drawdown(x,p,brake,fee):
    net,used,dd,_=account(x,p,fee,brake=brake)
    e=pd.read_parquet(ROOT/'extrema.parquet')
    idx=e.opportunity.to_numpy()
    assert np.array_equal(np.unique(idx),np.flatnonzero(p[SPLIT]))
    assert (np.sign(p.values[idx])*e.direction.values[:,None]>=0).all()
    # Ordered M1 peaks and subsequent troughs. Simultaneous high and low assume peak first.
    before=1e4+net.cumsum(0)-net
    def mark(move):
        val=move-fee*(2+move*e.direction/1e4)
        return before[idx]+used[idx]*val.to_numpy()[:,None]/1e4
    peak=np.maximum.accumulate(np.maximum(1e4,mark(e.peak_bp)),axis=0)
    adverse=(1.-mark(e.low_bp)/peak).max(0)
    assert (adverse>=dd.max(0)-1e-10).all()
    return adverse


def simulation(x,p,brake,fee):
    # Circular blocks of realized return opportunities. Reset capital and recompute the
    # account, cap and drawdown brake for each path, retaining historical quarter weights.
    rng=np.random.default_rng(1303)
    fri=pd.bdate_range(*MAIN).to_period('W-FRI').unique()
    n=5000
    rows=[]
    widx=x.date.dt.to_period('W-FRI')
    byweek=[np.flatnonzero((widx==w).values&p.ne(0).any(axis=1).values) for w in fri]
    size=max(map(len,byweek))
    ids=np.full((len(fri),size),len(x))
    first=np.zeros_like(ids,dtype=bool)
    for j,ind in enumerate(byweek):
        ids[j,:len(ind)]=ind
        first[j,:len(ind)]=~x.date.iloc[ind].duplicated()
    ratio=(x.exit/x.entry).values[:,None]
    unit=p.values
    ret=unit*(ratio-1)-abs(unit)*fee*(1+ratio)/1e4
    ret=np.vstack([ret,np.zeros(len(p.columns))])
    samples=(rng.integers(len(fri),size=(n,13,1))+np.arange(4)).reshape(n,52)%len(fri)
    balance=np.full((n,len(p.columns)),1e4)
    opening=balance.copy();peak=balance.copy()
    worst=np.zeros_like(balance); hits=np.zeros_like(balance)
    for w in samples.T:
        start=balance.copy()
        for j in range(size):
            i=ids[w,j]
            if (i==len(x)).all():continue
            opening=np.where(first[w,j,None],balance,opening)
            draw=1-balance/peak
            factor=np.where(brake,np.where(draw>=.10,.25,np.where(draw>=.05,.5,1.)),1.)
            balance+=np.minimum(np.minimum(balance,opening),1e4).clip(min=0)*factor*ret[i]
            peak=np.maximum(peak,balance)
            worst=np.maximum(worst,1-balance/peak)
        hits+=balance-start>=1000
    for i,k in enumerate(p):
        net=balance[:,i]-1e4
        rows.append(dict(policy=k,fee=fee,paths=n,p05=np.quantile(net,.05),median=np.median(net),
                         p95=np.quantile(net,.95),loss=(net<0).mean(),dd95=np.quantile(worst[:,i],.95),
                         chance10=(worst[:,i]>=.10).mean(),any1000=(hits[:,i]>0).mean()))
    return pd.DataFrame(rows)


def attribution(x,p,brake):
    net,used,_,_=account(x,p,brake=brake)
    q=x.date.dt.to_period('Q')
    rows=[]
    for (quarter,k),idx in x.groupby([q,'slot']).groups.items():
        for j,name in enumerate(p):
            orders=used[idx,j]
            rows.append(dict(quarter=str(quarter),slot=k,policy=name,executed=(orders>0).sum(),
                 proposed=p.loc[idx,SPLIT].ne(0).sum(),notional=orders.sum(),pnl=net[idx,j].sum()))
    pd.DataFrame(rows).to_csv(ROOT/'realized.csv',index=False)


def main():
    t=pd.read_parquet(ROOT/'predictions.parquet')
    all_scores=[];sims=[];weeks=[]
    with sqlite3.connect(DB) as db:
        ledger(db,t)
        for period in ['main','challenge','review','extension']:
            span=PERIODS[period]
            x=subset(t,span)
            p,brake=portfolio(db,x,period=='main')
            if period=='main':attribution(x,p,brake)
            for fee in FEES:
                w,f=stats(x,p,span,fee,brake=brake)
                if period=='main':
                    f['marked_dd']=drawdown(x,p,brake,fee)
                    sims.append(simulation(x,p,brake,fee))
                weeks.append(w.reset_index(names='friday').assign(period=period,fee=fee))
                all_scores.append(enrich(w,f,BASE).assign(period=period))
    r=pd.concat(all_scores)
    r.to_csv(ROOT/'allocation.csv',index=False)
    pd.concat(weeks).to_csv(ROOT/'allocation_weeks.csv',index=False)
    pd.concat(sims).to_csv(ROOT/'simulation.csv',index=False)
    print(r[(r.period=='main')&(r.fee==2)]['policy trades mean dd marked_dd positive negative hit100 loss100 ex3 delta_low delta_high'.split()].round(4).to_string(index=False))

if __name__=='__main__':main()
