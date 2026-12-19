"""Quarterly prior-only portfolio construction with a single shared notional budget."""
import sqlite3
from scipy.optimize import minimize
from archive import DATES,FEES
from trades import OUT, np, pd, matrix
from inference import blocks,stats,describe

OOS = DATES[DATES.year>=2023]
WEIGHTS = ['any_gain','best_prior','pruned_equal','equal_risk','kelly125','kelly250','stress_equal']
SEQUENTIAL = ['reuse','stress_reuse']
MODELS = WEIGHTS+SEQUENTIAL+['grid_pool','half_each','reference']


def history(db,cut):
    end = cut-pd.Timedelta(days=7)
    days = DATES[DATES<end]
    past = pd.read_sql('SELECT date,name,p2,p4 FROM v11_archive_daily WHERE date < ? ORDER BY date,name',
                       db,params=[end.strftime('%Y-%m-%d')],parse_dates=['date'])
    if cut.year>=2026:
        past = past[~past.name.str.startswith('dual/')]
    assert past.date.max()<end
    def tape(key):
        return past.pivot(index='date',columns='name',values=key).reindex(days).fillna(0.)
    a,b = tape('p2'),tape('p4')
    return a,b


def allocate(a,b):
    w = a.resample('W-FRI').sum()
    sd = w.std()
    se = sd/np.sqrt(len(w))
    r = pd.DataFrame(dict(days=a.ne(0).sum(),net=a.sum(),double=b.sum(),weekly=w.mean(),
                          std=sd,edge=w.mean()-.5*se))
    r['eligible'] = (r.net>0)&(r['std']>0)
    r['stress'] = r.eligible & (r.double>0)
    for k in WEIGHTS:
        r[k]=0.
    ok = r.eligible
    if ok.sum()==0:
        return r
    r.loc[ok,'any_gain']=1/ok.sum()
    r.loc[r.loc[ok,'edge'].idxmax(),'best_prior']=1.
    ranked = r[ok&(r.days>=20)].sort_values('edge',ascending=False,kind='stable').index
    c = w[ranked].corr().abs()
    keep = []
    for k in ranked:
        if not keep or c.loc[k,keep].max()<.8:
            keep.append(k)
    if not keep:
        return r
    r.loc[keep,'pruned_equal'] = 1/len(keep)
    inv = 1/sd[keep]
    r.loc[keep,'equal_risk'] = inv/inv.sum()
    stressed = [k for k in keep if r.at[k,'stress']]
    if stressed:
        r.loc[stressed,'stress_equal']=1/len(stressed)
    cov = (w[keep]/10000).cov().values
    cov = (cov+np.diag(np.diag(cov)))*.5+np.eye(len(keep))*1e-10
    mu = r.loc[keep,'edge'].values/10000
    for frac,key in [(.125,'kelly125'),(.25,'kelly250')]:
        # f*Kelly solves max f*mu'w - 0.5*w'cov*w before constraints.
        def loss(v):
            return (v@cov@v/2-frac*mu@v)*1e4
        sol = minimize(loss,np.zeros(len(mu)),jac=lambda v:(cov@v-frac*mu)*1e4,
                       method='SLSQP',bounds=[(0,.35)]*len(mu),
                       constraints=dict(type='ineq',fun=lambda v:1-v.sum()),
                       options={'ftol':1e-12,'maxiter':750})
        assert sol.success,sol.message
        r.loc[keep,key]=sol.x
    assert (r[WEIGHTS].sum()<=1+1e-8).all() and (r[WEIGHTS]>=0).all().all()
    return r


def schedule(db,start,end,r,kind):
    eligible = r[r.stress if kind=='stress_reuse' else r.eligible]
    candidates = pd.read_sql("""SELECT * FROM v11_archive_orders
        WHERE date>=? AND date<=? ORDER BY entryUTC,name""",db,
        params=[str(start.date()),str(end.date())],parse_dates=['date','entryUTC','exitUTC'])
    ranked = candidates[candidates.name.isin(eligible.index)].copy()
    ranked['rank'] = ranked.name.map(eligible.edge)
    ranked = ranked.sort_values(['entryUTC','rank','name'],ascending=[True,False,True])
    next_free = pd.Timestamp.min.tz_localize('UTC')
    use = []
    for o in ranked.itertuples():
        if o.entryUTC>=next_free:
            use.append(o.Index)
            next_free = o.exitUTC
    return ranked.loc[use].assign(model=kind),len(ranked)-len(use)


def pool(db):
    events = pd.read_parquet(OUT/'decisions.parquet')
    sides = np.load(OUT/'predictions.npz')['sides']
    gross,units = matrix(events,sides,pd.read_parquet(OUT/'exits.parquet'))
    tapes = {fee:pd.DataFrame(0.,index=OOS,columns=MODELS) for fee in FEES}
    plans,summary,orders = [],[],[]
    for quarter in OOS.to_period('Q').unique():
        days = OOS[OOS.to_period('Q')==quarter]
        cut = quarter.start_time
        a,b = history(db,cut)
        r = allocate(a,b)
        plans.append(r.reset_index().assign(quarter=str(quarter),through=a.index[-1]))
        # All prior profitable V11 configurations get an equal share of a single basket.
        train = events.date.between(DATES.min(),a.index[-1])
        good = (gross[train]-2*units[train]).sum(axis=0)>0
        test = events.date.isin(days)
        # Evaluate using future rows only after allocations have been fixed.
        now = pd.read_sql('SELECT * FROM v11_archive_daily WHERE date BETWEEN ? AND ?',db,
                          params=[str(days[0].date()),str(days[-1].date())],parse_dates=['date'])
        counts = {}
        for method in SEQUENTIAL:
            fills,blocked = schedule(db,days[0],days[-1],r,method)
            counts[method+'_blocked'] = blocked
            counts[method+'_filled'] = len(fills)
            orders.append(fills)
            for fee,v in tapes.items():
                v.loc[days,method] = fills.groupby('date')['p'+str(fee)].sum().reindex(days,fill_value=0.)
        summary.append(dict(quarter=str(quarter),through=a.index[-1],streams=len(r),positive=r.eligible.sum(),
                        positive4=r.stress.sum(),pruned=(r.pruned_equal>0).sum(),grid_positive=good.sum(),**counts))
        for fee,v in tapes.items():
            panel = now.pivot(index='date',columns='name',values='p'+str(fee)).reindex(days).fillna(0.)
            v.loc[days,WEIGHTS] = panel.reindex(columns=r.index,fill_value=0.).values@r[WEIGHTS].values
            v.loc[days,'reference'] = panel.reindex(columns=['shorts/all_shorts'],fill_value=0.).values.ravel()
            if good.any():
                v.loc[events.date[test],'grid_pool'] = (gross[test][:,good]-fee*units[test][:,good]).mean(axis=1)
            v.loc[days,'half_each'] = (v.loc[days,'any_gain']+v.loc[days,'grid_pool'])/2
    p = pd.concat(plans,ignore_index=True)
    p.to_csv(OUT/'allocations.csv.gz',index=False,compression={'method':'gzip','mtime':0})
    stats_q = pd.DataFrame(summary)
    stats_q.to_csv(OUT/'quarterly.csv',index=False)
    executions = pd.concat(orders,ignore_index=True)
    executions.to_csv(OUT/'reuse.csv.gz',index=False,compression={'method':'gzip','mtime':0})
    for key in SEQUENTIAL:
        f = executions[executions.model==key]
        assert not (f.exitUTC>f.entryUTC.shift(-1)).any()
    return tapes,executions,p,stats_q


def account(tape,orders,fee):
    capped = tape*0.
    report = []
    for name in tape:
        cash=high=1e4
        depth=max_used=0.
        units = orders[orders.model==name].groupby('date')['p'+str(fee)].agg(list).to_dict()
        for date,gain in tape[name].items():
            start = cash
            brake = 1.
            if name.startswith('kelly'):
                brake = .25 if cash/high<.92 else .5 if cash/high<.95 else 1.
            for pnl in units.get(date,[gain]):
                size = max(0.,min(10000.,cash,start))*brake
                max_used = max(max_used,size)
                cash += size*pnl/1e4
                high = max(high,cash)
                depth = max(depth,1-cash/high)
            capped.at[date,name] = cash-start
        assert max_used<=10000 and cash>0
        years = (OOS[-1]-OOS[0]).days/365.25
        cagr = (cash/1e4)**(1/years)-1
        report.append(dict(model=name,ending=cash,mdd=depth,cagr=cagr,calmar=cagr/depth if depth else np.nan,
                     annual_over_dd=(cash/1e4-1)/years/depth if depth else np.nan))
    return capped,pd.DataFrame(report)


def main(db):
    tapes,orders,plans,quarters = pool(db)
    summaries,series = [],[]
    for fee,tape in tapes.items():
        cap,risk = account(tape,orders,fee)
        weekly = cap.resample('W-FRI').sum()
        paired = stats(weekly.values,blocks(weekly.index),benchmark=weekly.best_prior.values)
        paired = paired.rename(columns={'vs_short':'vs_best','p_vs_short':'p_vs_best'})
        detail = pd.concat([risk,describe(weekly.values).drop(columns='mean'),paired],axis=1)
        detail['fixed_mean'] = tape.sum().values/len(weekly)
        detail['days_10'] = cap.ge(10).sum().values
        detail['days_100'] = cap.ge(100).sum().values
        summaries.append(detail.assign(fee=fee))
        series.append(weekly.rename_axis('friday').reset_index().assign(fee=fee))
    result = pd.concat(summaries,ignore_index=True)
    history_w = pd.concat(series,ignore_index=True)
    for name,frame in [('portfolio',result),('portfolio_weeks',history_w)]:
        frame.to_csv(OUT/f'{name}.csv',index=False)
    print(result[result.fee==2][['model','weeks','mean','low','high','hit100','mdd','ending']].round(3).to_string(index=False))
    for target in [db,sqlite3.connect(OUT/'ledger.sqlite')]:
        for name,f in [('portfolio',result),('quarterly',quarters),('allocations',plans),('portfolio_weeks',history_w)]:
            f.to_sql('v11_'+name,target,index=False,if_exists='replace')
        target.commit()
        if target is not db:
            target.close()

if __name__=='__main__':
    import sys
    database = OUT/'ledger.sqlite' if '--standalone' in sys.argv else OUT.parent/'memory.sqlite'
    with sqlite3.connect(database) as db:
        main(db)
