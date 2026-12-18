"""Diagnostics only. Future returns are never imported by study.py."""
from study import ROOT, rules, np, pd, PERIODS, metrics

def ceiling():
    rows=[]
    for panel in ['old','main']:
        a=pd.read_parquet(ROOT/f'{panel}_forecast.parquet')
        for period,start,end in PERIODS[panel]:
            days=pd.bdate_range(start,end)
            for base,b in [('selected',a[a.side!=0]),('all',a)]:
                t=b[b.date.between(start,end)]
                for fee in [1,2,4,8]:
                    realized=t.gross.abs()-(2+t.gross)*fee/10000
                    p=realized.clip(lower=0).groupby(t.date).sum().reindex(days,fill_value=0)
                    w=10000*p.resample('W-FRI').sum()
                    rows.append([period,base,fee,len(w),len(t),w.mean(),w.median(),sum(w>=100),sum(w==0)])
    out=pd.DataFrame(rows,columns='period opportunities bp weeks trades hindsight_mean hindsight_median possible100 zero_weeks'.split())
    out.to_csv(ROOT/'hindsight_only.csv',index=False)
    print(out.query('bp==2').round(2).to_string(index=False))

def overlay():
    f=pd.read_parquet(ROOT/'main_forecast.parquet')
    a=f[(f.slot==510)&(f.minute<=10)]
    v=pd.read_csv(ROOT.parent/'expansion'/'trades.csv',parse_dates=['date','entryUTC'])
    v=v[v.model=='525:v5:now:time'].set_index('date')
    assert v.index.is_unique
    prior=a.set_index('date').trigger+pd.Timedelta(minutes=2)
    common=prior.index.intersection(v.index)
    assert (prior.loc[common]<v.loc[common,'entryUTC']).all()
    signals=rules(a).set_axis(a.date).reindex(v.index).fillna(0)
    actions=pd.DataFrame({'unchanged':v.side})
    for k in ['full','prob_only']:
        oppose=signals[k]*v.side<0
        actions[k+'_veto']=v.side.where(~oppose,0)
        actions[k+'_flip']=v.side.where(~oppose,-v.side)
        actions[k+'_agree']=v.side.where(signals[k]==v.side,0)
    gross=v.exitPx/v.px-1
    stats=[]
    for period,start,end in PERIODS['main']:
        days=pd.bdate_range(start,min(end,'2026-11-06'))
        for fee in [1,2,4,8]:
            daily=(actions.mul(gross,axis=0)-actions.abs().mul(fee/10000*(2+gross),axis=0)).reindex(days,fill_value=0)
            m=metrics(daily,period,fee)
            m['trades']=actions.reindex(days).fillna(0).ne(0).sum()
            m['changed']=actions.sub(v.side,axis=0).reindex(days).fillna(0).ne(0).sum()
            stats.append(m)
    z=pd.concat(stats)
    z.to_csv(ROOT/'overlay.csv',index_label='policy')
    print(z.query('bp==2')[['period','meanUSD','minus_best3','trades','changed']].round(2).to_string())

def attribution():
    rs=[]
    for panel in ['main','old']:
        a=pd.read_parquet(ROOT/f'{panel}_forecast.parquet')
        for period,start,end in PERIODS[panel]:
            f=a[a.date.between(start,end)].copy()
            for group,b in [('kept',f[f.confirmed>=0]),('rejected',f[f.confirmed<0]),('widening',f[(f.hold>=0)&(f.reaction>=0)]),
                            ('failed',f[(f.hold>=0)&(f.confirmed<0)]),('reclaimed',f[(f.hold<0)&(f.confirmed>=0)])]:
                g=b[b.side!=0]
                rs.append([period,group,len(b),b.outcome.gt(0).mean(),len(g),g.net2.gt(0).mean(),g.net2.mean()*1e4,
                           b.mfe.median()*1e4,b.mae.median()*1e4])
    pd.DataFrame(rs,columns='period condition n continued selected net_win average_tradeUSD median_mfe_bp median_mae_bp'.split()).to_csv(ROOT/'levels.csv',index=False)
if __name__=='__main__':
    ceiling()
    overlay()
    attribution()
