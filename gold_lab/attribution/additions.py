"""Check incremental returns of earlier and later sessions without blocking the central order."""
import sqlite3
from archive import DATES,FEES,source
from trades import OUT, np, pd
from pool import OOS
from inference import describe,stats,blocks
from windows import NY,read


def extract(db):
    raw = source(db,'specialists/directions.csv').set_index('Unnamed: 0')
    raw.index = pd.to_datetime(raw.index)
    gold = read('/tmp/g7','XAU','2021','2026')
    legs = []
    for m in [240,780]:
        columns = [k for k in raw if k.startswith(str(m)+'_') and '_event_' not in k]
        directions = raw[columns].reindex(DATES).add_prefix('specialists/')
        entry = (DATES+pd.Timedelta(minutes=m+1)).tz_localize(NY).tz_convert('UTC')
        start = gold.open.reindex(entry).values
        target = entry+pd.Timedelta(minutes=90)
        end = gold.index[gold.index.searchsorted(target)]
        exit_px = gold.open.reindex(end).values
        ratio = np.divide(exit_px,start)
        observed = pd.read_sql("""SELECT date,name,p2,p4,p8 FROM v11_archive_daily WHERE name LIKE ?""",
                               db,params=[f'specialists/{m}_%'],parse_dates=['date'])
        assert (directions.abs()<=1).all().all()
        assert (directions.loc[np.isnan(ratio)]==0).all().all()
        for fee in FEES:
            check = (directions.mul(np.nan_to_num(ratio-1)*1e4,axis=0)
                     -directions.abs().mul(np.nan_to_num(1+ratio)*fee,axis=0))
            actual = observed.pivot(index='date',columns='name',values='p'+str(fee)).reindex_like(check).fillna(0.)
            np.testing.assert_allclose(check,actual,atol=2e-8)
        legs.append(pd.DataFrame(dict(date=DATES,slot=m,entryUTC=entry,exitUTC=end,entry=start,exit=exit_px)))
    pd.concat(legs).to_csv(OUT/'specialist_clock.csv',index=False)
    print('Verified specialist directions against raw gold opens at three cost levels.')


def compare(db):
    alloc = pd.read_sql('SELECT * FROM v11_allocations',db)
    clock = pd.read_csv(OUT/'specialist_clock.csv',parse_dates=['date','entryUTC','exitUTC'])
    daily = pd.read_sql('SELECT * FROM v11_archive_daily',db,parse_dates=['date'])
    orders = pd.read_sql('SELECT * FROM v11_archive_orders',db,parse_dates=['date','entryUTC','exitUTC'])
    schemes = ['leader','all','pick','all_stress','pick_stress']
    chosen,logs = [],[]
    for q,group in alloc.groupby('quarter'):
        idx = OOS[OOS.to_period('Q')==pd.Period(q)]
        leader = group.loc[group.best_prior==1,'name'].item()
        main = orders[orders.date.isin(idx)&orders.name.eq(leader)]
        assert main.date.is_unique and main.entryUTC.dt.tz_convert(NY).dt.strftime('%H:%M').eq('08:46').all()
        for method in schemes:
            chosen.append(main.assign(slot=525,model=method))
            if method=='leader':
                continue
            for slot in [240,780]:
                sub = group[group.name.str.startswith(f'specialists/{slot}_') &
                            group['stress' if 'stress' in method else 'eligible'].eq(1)]
                if sub.empty:
                    continue
                if method.startswith('pick'):
                    sub = sub.nlargest(1,'edge')
                live = daily[daily.date.isin(idx)&daily.name.isin(sub.name)]
                path = live.groupby('date')[['p2','p4','p8']].sum()/len(sub)
                logs.extend([[q,method,slot,k,1/len(sub)] for k in sub.name])
                p = clock[clock.slot==slot].merge(path.reset_index(),on='date')
                chosen.append(p.assign(model=method))
    fills = pd.concat(chosen).sort_values('entryUTC')
    for name,g in fills.groupby('model'):
        assert not (g.exitUTC>g.entryUTC.shift(-1)).any()
    rows,weekly = [],[]
    for fee in FEES:
        series,dd = {},[]
        for label in schemes:
            o = fills[fills.model==label]
            peak = cash = 1.e4
            depth = 0.
            ret = pd.Series(0.,index=OOS)
            for day,f in o.groupby('date'):
                start = cash
                for p in f['p'+str(fee)]:
                    cash += min(1.e4,cash,start)*p/1e4
                    peak = max(peak,cash)
                    depth = max(depth,1-cash/peak)
                ret[day] = cash-start
            series[label] = ret.resample('W-FRI').sum()
            dd.append(depth)
        w = pd.DataFrame(series)
        prior = pd.read_csv(OUT/'portfolio_weeks.csv')
        np.testing.assert_allclose(w.leader,prior.loc[prior.fee==fee,'best_prior'],atol=1e-8)
        delta = w.drop(columns='leader').sub(w.leader,axis=0)
        effect = stats(delta.values,blocks(w.index),both=True)
        detail = describe(w.values[:,1:]).assign(model=schemes[1:],fee=fee,mdd=dd[1:])
        rows.append(pd.concat([detail,effect.add_prefix('delta_')],axis=1))
        weekly.append(w.assign(fee=fee).rename_axis('friday').reset_index())
    result = pd.concat(rows,ignore_index=True)
    print(result[['model','fee','mean','hit100','mdd','delta_mean','delta_low','delta_high','delta_p_max']].round(3).to_string(index=False))
    result.to_csv(OUT/'incremental.csv',index=False)
    pd.DataFrame(logs,columns='quarter model slot name weight'.split()).to_csv(OUT/'added_weights.csv',index=False)
    pd.concat(weekly).to_csv(OUT/'added_weeks.csv',index=False)


if __name__=='__main__':
    import sys
    if '--standalone' not in sys.argv:
        with sqlite3.connect(OUT.parent/'memory.sqlite') as d:
            extract(d)
    with sqlite3.connect(OUT/'ledger.sqlite') as d:
        compare(d)
