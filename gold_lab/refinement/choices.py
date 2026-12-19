"""Evaluate dated policy alternatives using only previously settled counterfactuals."""
import sqlite3
from positions import np,pd,HERE,positions
from learn import LOCK

CANDIDATES=['filter','sizing','combined','conviction','risk_only','vol_target','kelly_125','kelly_250',
            'filter_no_tape','filtered_tiers','reduced_tiers','reduced_joint']


def alternatives(t):
    out=positions(t)
    tier=out['conviction'][0]
    side=out['base'][0]
    z=t.no_tape.values
    reduced=side*np.select([z<4,z<8,z<16],[.5,1,1.5],default=2.)
    out['filtered_tiers']=(tier*(t.model>4).values,False,False)
    out['braked_tiers']=(tier,True,False)
    out['reduced_tiers']=(reduced,False,False)
    out['reduced_joint']=(reduced*(z>4),False,False)
    return out


def prior_test(df):
    # Compare risk budgets on a common set of opportunities, with no future data.
    k=df['weight'].to_numpy()
    pnl=df.paid.to_numpy()
    count=int(np.count_nonzero(k))
    net=float(k@pnl)
    if count<30:
        return [count,net,np.nan,np.nan,'sample']
    paired=(k-k.mean())*pnl
    improvement=paired.sum()/k.sum()
    err=paired.std(ddof=1)*np.sqrt(len(paired))/k.sum()
    score=improvement-.5*err
    reason='loss' if net<=0 else 'uncertain' if score<=0 else 'pass'
    return [count,net,improvement,score,reason]


def select(db,t):
    f=t[t.slot=='core'].reset_index(drop=True)
    policies=alternatives(f)
    # All alternatives here keep the original direction. Test intended units before
    # any account-level scaling, so comparison is independent of the equity path.
    fr=f[['entryUTC','exitUTC']].astype(str).copy()
    fr['paid']=f.side*f.raw-4*(2+f.raw/1e4)
    records=[]
    for name in CANDIDATES:
        w=policies[name][0]
        assert (w*f.side>=0).all()
        records.append(fr.assign(variant=name,weight=abs(w)))
    pd.concat(records).to_sql('trial',db,index=False,if_exists='replace')
    db.execute('CREATE UNIQUE INDEX trial_dates ON trial(variant,entryUTC)')
    picks=[];evidence=[]
    for cut in pd.date_range('2018-01-01','2026-10-01',freq='QS'):
        origin=min(cut,LOCK)
        end=origin-pd.Timedelta(days=7)
        q=str(cut.to_period('Q'))
        winner='base';best=0.
        for name in CANDIDATES:
            scores=[]
            for mode,start in [('anchored',pd.Timestamp('2016-01-01')),('rolling',origin-pd.DateOffset(years=3))]:
                old=pd.read_sql("""SELECT * FROM trial WHERE variant=? AND entryUTC>=? AND exitUTC<?
                                   ORDER BY entryUTC""",db,params=[name,str(start.date()),str(end.date())])
                result=prior_test(old)
                evidence.append([q,name,mode,start,end,old.exitUTC.max(),*result])
                if result[-1]=='pass': scores.append(result[-2])
            if len(scores)==2 and min(scores)>best:
                winner,best=name,min(scores)
        picks.append([q,winner,best])
    return (pd.DataFrame(picks,columns=['quarter','variant','lower_score']),
            pd.DataFrame(evidence,columns='quarter variant history start cutoff last_outcome trades total4 edge4 score status'.split()))


def strategies(t,decisions):
    p=alternatives(t)
    selected=t.quarter.map(decisions.set_index('quarter').variant).fillna('base')
    weight=np.zeros(len(t))
    brakes=np.zeros(len(t),dtype=bool)
    for key in selected.unique():
        j=(selected==key).values
        weight[j]=p[key][0][j]
        brakes[j]=p[key][1]
    p['learned']=(weight,brakes,False)
    return p


def hurdles(t):
    x=t[t.slot!='core']
    rows=[]
    for label,g in [('both',x),*list(x.groupby('slot'))]:
        for cut in [0,2,4,6,8]:
            a,b=g.model_anchored,g.model_rolling
            sign=np.sign(a)*((a*b>0)&(a.abs()>cut)&(b.abs()>cut))
            for flip in [1,-1]:
                pnl=sign*flip*g.raw
                drag=abs(sign)*(2+g.raw/1e4)
                weeks=len(pd.Series(0,index=pd.bdate_range('2023-01-01','2026-09-30')).resample('W-FRI').sum())
                rows.append([label,cut,flip,int(sign.ne(0).sum()),*(float((pnl-drag*f).sum()/weeks) for f in [0,2,4,8])])
    return pd.DataFrame(rows,columns='slot threshold direction orders gross mean2 mean4 mean8'.split())


if __name__=='__main__':
    t=pd.read_parquet(HERE/'forecasts.parquet')
    with sqlite3.connect(HERE/'study.sqlite') as db:
        picks,test=select(db,t)
        picks.to_sql('choices',db,index=False,if_exists='replace')
        test.to_sql('comparison',db,index=False,if_exists='replace')
    picks.to_csv(HERE/'choices.csv',index=False)
    test.to_csv(HERE/'comparison.csv',index=False)
    h=hurdles(t[t.date.between('2023-01-01','2026-09-30')])
    h.to_csv(HERE/'hurdles.csv',index=False)
    print(h.head(10).round(3).to_string(index=False))
    print(picks.tail(16).to_string(index=False))
