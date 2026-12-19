"""Account-level diagnostics, dated decision replays and unattainable historical bounds."""
import sqlite3
from trades import OUT, REF, FEES, pd, np, weeks, matrix
from inference import blocks, describe, stats


def bound(events, paths, grid, ix):
    # Loosen the predictor completely. Choose among every permitted side and exit ex post.
    result = []
    for fee in FEES:
        t = paths.assign(net=paths.side*paths.raw-fee*(2+paths.raw/1e4))
        for name,allowed in [('timed_240',t.code==1),('timed_both',t.code<2),('all_exits',t.code>=0)]:
            best = t[allowed].groupby('date').net.max().clip(lower=0).reindex(events.date)
            assert best.notna().all()
            w = np.bincount(ix,weights=best,minlength=len(grid))
            result.append(pd.DataFrame(dict(group=name,fee=fee,friday=grid,upper=w)))
    f = pd.concat(result)
    f.to_csv(OUT/'bounds.csv',index=False)
    return f


def replay(gross,units,t,plan):
    active = plan>=0
    idx = np.arange(len(t))
    value = np.where(active,gross[idx,plan],0.)
    cost = np.where(active,units[idx,plan],0.)
    return value,cost


def capped(profit,years):
    equity = high = 1.e4
    dd = 0.
    dollars = []
    for p in profit:
        amount = min(1.e4,max(equity,0.))*p/1.e4
        dollars.append(amount)
        equity += amount
        high = max(high,equity)
        dd = max(dd,1-equity/high)
    cagr = (equity/10000)**(1/years)-1
    annual = (equity/10000-1)/years
    return dollars,dict(capped_equity=equity,drawdown=dd,cagr=cagr,annual=annual,
                        calmar=cagr/dd if dd else np.nan,annual_over_dd=annual/dd if dd else np.nan)


def analyze():
    db = sqlite3.connect(OUT/'ledger.sqlite')
    scores = pd.read_sql('SELECT * FROM scores',db)
    winners = dict(scores.groupby('fee')['mean'].idxmax())
    t = pd.read_parquet(OUT/'decisions.parquet')
    sides = np.load(OUT/'predictions.npz')['sides']
    paths = pd.read_parquet(OUT/'exits.parquet')
    g,u = matrix(t,sides,paths)
    dates, ix = weeks(t.date)
    bound(t,paths,dates,ix)
    log = pd.read_csv(OUT/'choices.csv')
    models = {'reference':REF,'base_best':int(scores.loc[winners[2],'mask']),
              'stress_best':int(scores.loc[winners[4],'mask']),
              'with_stop':REF+2048,'with_be':REF+4096,'with_trail':REF+8192,
              'with_all':REF+14336}
    display = pd.DataFrame([dict(model=k,mask=v) for k,v in models.items()])
    display.merge(scores,on='mask').to_csv(OUT/'fixed.csv',index=False)
    frames, traces, orders = [], [], []
    for sequential in [False,True]:
        if sequential:
            plans = {}
            for (memory,method),section in log.groupby(['memory','method']):
                for col,label in [('mask','gated'),('candidate','ungated')]:
                    lookup = section.set_index('year')[col]
                    plans['_'.join((memory,method,label))] = t.date.dt.year.map(lookup).fillna(-1).to_numpy(int)
            plans['reference'] = np.where(t.date.dt.year>=2016,REF,-1)
            keep = dates>=pd.Timestamp('2016-01-01')
        else:
            plans = {key:np.repeat(mask,len(t)) for key,mask in models.items()}
            keep = np.ones(len(dates),bool)
        returns = {}
        for name,plan in plans.items():
            raw,cost = replay(g,u,t,plan)
            returns[name] = raw,cost
            rows = np.flatnonzero(cost)
            sid = sides[rows,plan[rows]%1024]
            keys = pd.DataFrame(dict(date=t.date.iloc[rows].values,side=sid,code=plan[rows]//1024,
                                     mask=plan[rows],model=name,sequential=sequential))
            fills = keys.merge(paths,on=['date','code','side'],validate='one_to_one')
            assert len(fills)==len(rows)
            np.testing.assert_allclose(fills.raw*fills.side,raw[rows])
            fills['net2'] = raw[rows]-2*cost[rows]
            fills['net_R'] = fills.net2/fills.risk_bp
            orders.append(fills)
        for fee in FEES:
            ar,cap,detail = [],[],[]
            for name,(raw,cost) in returns.items():
                delta = raw-fee*cost
                dollars,risk = capped(delta,keep.sum()/52.1775)
                f = np.bincount(ix,weights=delta,minlength=len(dates))[keep]
                c = np.bincount(ix,weights=dollars,minlength=len(dates))[keep]
                ar.append(f)
                cap.append(c)
                detail.append(dict(**risk,model=name,trades=(cost>0).sum(),cap_mean=c.mean(),
                                    cap_100=(c>=100).sum(),cap_1000=(c>=1000).sum(),cap_median=np.median(c)))
                traces.append(pd.DataFrame(dict(model=name,sequential=sequential,friday=dates[keep],
                                            fee=fee,fixed=f,capped=c)))
            a = np.column_stack(ar)
            report = pd.concat([pd.DataFrame(detail),describe(a)],axis=1)
            for size in [4,1,8,13]:
                b = stats(a,blocks(dates[keep],size))
                report[f'low{size}'],report[f'high{size}'] = b.low,b.high
                if size==4 and sequential:
                    report['p_max'] = b.p_max
            frames.append(report.assign(fee=fee,sequential=sequential))
    results = pd.concat(frames,ignore_index=True)
    results.to_csv(OUT/'accounts.csv',index=False)
    pd.concat(traces).to_parquet(OUT/'weeks.parquet',index=False)
    pd.concat(orders).to_parquet(OUT/'orders.parquet',index=False)
    # A second test on the small bid/ask panel, using its own 26-week calendar.
    log = pd.read_csv(OUT/'quote_fills.csv',parse_dates=['date'])
    q = log.pivot_table(index='date',columns='model',values='net',aggfunc='sum').resample('W-FRI').sum()
    z = pd.concat([describe(q.values),stats(q.values,blocks(q.index),both=True).drop(columns='mean')],axis=1)
    z.assign(model=q.columns).to_csv(OUT/'quote_intervals.csv',index=False)
    for key in ['accounts','sessions','quote_summary','quote_intervals','fits','bounds','session_bounds']:
        pd.read_csv(OUT/f'{key}.csv').to_sql(key,db,index=False,if_exists='replace')
    db.close()
    print(results[results.fee==2][['model','trades','weeks','mean','low4','high4','cap_mean','hit100',
                              'drawdown','cagr','calmar']].round(3).to_string(index=False))

if __name__=='__main__':
    analyze()
