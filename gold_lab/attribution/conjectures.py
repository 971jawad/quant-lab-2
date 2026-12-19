"""Displaced-time falsification tests and independent entry/exit checks."""
import sqlite3
from trades import OUT, np, pd, weeks, FEES
from windows import SLOTS
from inference import blocks, stats, describe


def policies(x):
    large = x.gold.abs()>x.cut
    g, s = np.sign(x.gold),np.sign(x.silver)
    active = x[['gold','silver','cut']].notna().all(axis=1)&g.ne(0)&s.ne(0)
    agree = g==s
    follow = g.where(large&agree,0.)
    fade = -g.where(large&~agree,0.)
    both = follow+fade
    # The tempting conditional rule collapses to silver direction on the gold gate.
    assert both[active].equals(s.where(large,0.)[active])
    anchor = x.slot.isin(['am','pm'])
    drift = np.where(x.slot.isin(['tokyo','late']),1.,-1.)
    out = pd.DataFrame(dict(joined=both,opposite=-both,agreement=follow,
                       disagreement=fade,follow=g.where(large,0.),fade=-g.where(large,0.),
                       silver=s,gold=g,drift=drift,drift_reverse=-drift,long=1.,short=-1.,
                       benchmark_clock=both*anchor,clock_agreement=follow*anchor,
                       clock_disagreement=fade*anchor,clock_inverse=-both*anchor),index=x.index)
    for slot in SLOTS:
        out[slot]=both*x.slot.eq(slot)
    for name,shift in [('earlier',-60),('later',60)]:
        out[name]=both*x.shift_min.eq(shift)
    out.iloc[:,:-2] = out.iloc[:,:-2].mul(x.shift_min.eq(0),axis=0)
    return out.where(active,0.,axis=0)


def net(x,side,lag):
    filled = side.where(x[f'open{lag}'].notna(),0.,axis=0)
    raw = ((x[f'px{lag}']/x[f'open{lag}']-1)*1e4).fillna(0.)
    gross = filled.mul(raw,axis=0)
    costs = filled.abs().mul(2+raw/10000,axis=0)
    return filled,gross,costs


def tape(x,side):
    q = pd.read_csv(OUT/'book.csv',parse_dates=['date']).set_index('id')
    assert (q.slot==x.loc[q.index,'slot']).all() and (q.date==x.loc[q.index,'date']).all()
    rates = pd.DataFrame(index=q.index)
    request = side.loc[(x.date.isin(q.date))&(x.shift_min==0)]
    idx = pd.bdate_range(q.date.min(),q.date.max())
    assert len(idx)==q.date.nunique()
    logs, rows = [], []
    for key in side.columns[:-2]:
        f = side.loc[q.index,key]
        t = q[f!=0].copy()
        t['side'] = f.loc[t.index]
        t['entry'] = np.where(t.side>0,t.ask,t.bid)
        t['exit'] = np.where(t.side>0,t.end_bid,t.end_ask)
        ratio = t.exit/t.entry
        t['spread'] = 5000*(t.ask-t.bid+t.end_ask-t.end_bid)/t.entry
        t['net'] = t.side*(ratio-1)*10000-(1+ratio)
        t['stressed'] = t.net-t.spread-(1+ratio)
        logs.append(t.assign(model=key))
        w = t.groupby('date').net.sum().reindex(idx,fill_value=0).resample('W-FRI').sum()
        rows.append([key,len(idx),len(w),len(t),request[key].ne(0).sum()-len(t),
                     t.spread.mean(),t.net.sum(),w.mean(),t.stressed.sum()/len(w)])
    pd.concat(logs).to_csv(OUT/'quote_fills.csv',index_label='id')
    return pd.DataFrame(rows,columns='model dates weeks fills missed spread_bp total average doubled'.split())


def summarize(x):
    side = policies(x)
    t = tape(x,side)
    t.to_csv(OUT/'quote_summary.csv',index=False)
    dates, ix = weeks(x.date)
    mat = blocks(dates)
    frames, time_series, ceilings = [],[],[]
    marks = []
    for lag in [0,1]:
        filled,gross,cost = net(x,side,lag)
        for key in filled:
            a = x[filled[key]!=0]
            assert not (a[f'x{lag}']>a.entryUTC.shift(-1)+pd.Timedelta(minutes=lag)).any()
        for fee in FEES:
            value = gross-fee*cost
            groups = value.groupby(ix).sum().reindex(range(len(dates)),fill_value=0.)
            for other in ['earlier','later']:
                groups['clock_minus_'+other]=groups.benchmark_clock-groups[other]
            groups['gate_effect'] = groups.joined-groups.silver
            groups['switch_effect'] = groups.joined-groups.follow
            arr = groups.to_numpy()
            detail = describe(arr)
            bt = stats(arr,mat,both=True)
            for col in bt: detail[col] = bt[col]
            detail['model'] = groups.columns
            detail['lag'], detail['fee'] = lag,fee
            detail['trades'] = detail.model.map(filled.ne(0).sum())
            for label,start,end in [('old','2008','2015-03-19'),('electronic','2015-03-20','2026-11-06'),
                                    ('middle','2015-03-20','2020-12-31'),('modern','2021','2026-11-06')]:
                keep = x.date.between(start,end)
                d = value[keep].sum()/len(np.unique(ix[keep]))
                d['clock_minus_earlier']=d.benchmark_clock-d.earlier
                d['clock_minus_later']=d.benchmark_clock-d.later
                d['gate_effect']=d.joined-d.silver
                d['switch_effect']=d.joined-d.follow
                detail[label] = detail.model.map(d)
            frames.append(detail)
            time_series.append(groups.assign(friday=dates,lag=lag,fee=fee))
            if lag or fee!=2:
                continue
            for key in ['joined','opposite','drift','benchmark_clock','long','short']:
                active = filled[key].ne(0)
                keep = ['date','slot','clock','entryUTC','x0','open0','px0','gold','silver','cut','gap0']
                marks.append(x.loc[active,keep].assign(model=key,side=filled.loc[active,key],net2=value.loc[active,key]))
            common = x.shift_min.eq(0) & x[['gold','silver','cut','open0']].notna().all(axis=1)
            raw = (x.px0/x.open0-1)*1e4
            best = (raw.abs()-fee*(2+raw/10000)).clip(lower=0).where(common,0.)
            chosen = x[common]
            assert not (chosen.x0>chosen.entryUTC.shift(-1)).any()
            for label,eligible in [('all',common),('large',common&(x.gold.abs()>x.cut))]:
                w = np.bincount(ix,weights=best.where(eligible,0.),minlength=len(dates))
                ceilings.append(pd.DataFrame(dict(friday=dates,group=label,upper=w)))
    pd.concat(marks).to_parquet(OUT/'session_orders.parquet',index=False)
    pd.concat(frames,ignore_index=True).to_csv(OUT/'sessions.csv',index=False)
    pd.concat(time_series).to_parquet(OUT/'session_weeks.parquet',index=False)
    pd.concat(ceilings).to_csv(OUT/'session_bounds.csv',index=False)
    return pd.concat(frames,ignore_index=True)


if __name__=='__main__':
    results = summarize(pd.read_parquet(OUT/'clocks.parquet'))
    print(results[(results.lag==0)&(results.fee==2)][['model','trades','mean','low','high','p_max','hit100']].round(2).to_string(index=False))
