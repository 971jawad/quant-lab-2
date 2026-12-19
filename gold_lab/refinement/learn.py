"""Forecast signed continuation and adverse movement with disjoint inputs and labels."""
from pathlib import Path
import sqlite3
import numpy as np
import pandas as pd
from sklearn.ensemble import GradientBoostingRegressor
from sklearn.linear_model import Ridge
from sklearn.preprocessing import StandardScaler

HERE=Path(__file__).resolve().parent
BASE='side conviction'.split()
DIVERSITY='consensus strong_consensus deletion_vote dispersion no_macro_vote'.split()
TAPE='gold5 gold15 gold60 metal5 metal15 metal60 relative turn pulse abs15 efficiency vol weekday'.split()
MACRO=['dollar','yield']
FULL=BASE+DIVERSITY+MACRO+TAPE
GROUPS={'model':FULL,'no_votes':BASE+MACRO+TAPE,'no_tape':BASE+DIVERSITY+MACRO,
        'no_macro':BASE+DIVERSITY+TAPE,'seed':BASE}
IDLE=TAPE+['us_gold','us_silver','late']
HISTORIES=['anchored','rolling']
LOCK=pd.Timestamp('2026-07-01')


def estimate(train,now,keys):
    med=train[keys].median().fillna(0.)
    norm=StandardScaler()
    x=norm.fit_transform(train[keys].fillna(med)).clip(-4,4)
    z=norm.transform(now[keys].fillna(med)).clip(-4,4)
    target=(train.target/train.scale).clip(-2,2).values
    linear=Ridge(alpha=.6*len(x)).fit(x,target)
    tree=GradientBoostingRegressor(n_estimators=24,learning_rate=.035,max_depth=2,
                min_samples_leaf=max(20,len(x)//12),random_state=1701,loss='squared_error').fit(x,target)
    return np.column_stack((linear.predict(z),tree.predict(z)))*now.scale.values[:,None]


def adverse(train,now):
    # No directional forecast enters the risk forecast. Historical adverse movement
    # is normalized by the volatility observed before each past entry.
    local=(train.mae/train.scale).values
    change=(train.target/train.scale).values.clip(-4,4)
    tail=np.quantile(local,.85)
    sigma=np.std(change,ddof=1)
    test=now.scale.values
    return np.maximum(20,test*tail), np.maximum(20,test*sigma)


def quarter(panel,cut,is_core):
    flagged=panel.slot.eq('core')==is_core
    test=panel[flagged&(panel.date>=cut)&(panel.date<cut+pd.DateOffset(months=3))].copy()
    # For the short extension leave all forecasts and selection states frozen from Q3.
    origin=min(cut,LOCK)
    end=origin-pd.Timedelta(days=7)
    pool=panel[flagged&(panel.settled<end.tz_localize('UTC'))&(panel.date<end)]
    if test.empty:return None,[]
    audits=[]
    modes=GROUPS if is_core else {'model':IDLE}
    for mode in HISTORIES:
        train=pool if mode=='anchored' else pool[pool.date>=origin-pd.DateOffset(years=5)]
        assert len(train)>=60 and train.settled.max()<test.entryUTC.min()
        audits.append([cut,origin,'core' if is_core else 'extra',mode,len(train),len(test),
                       train.date.min(),train.settled.max(),test.entryUTC.min()])
        for name,keys in modes.items():
            pair=estimate(train,test,keys)
            test[name+'_'+mode]=pair.mean(axis=1)
            if name=='model':
                test['ridge_'+mode]=pair[:,0]
                test['boost_'+mode]=pair[:,1]
        for slot,g in test.groupby('slot'):
            a=train[train.slot==slot]
            assert len(a)>=40
            test.loc[g.index,'risk_'+mode],test.loc[g.index,'sigma_'+mode]=adverse(a,g)
    for k in [*modes,'ridge','boost','risk','sigma']:
        test[k]=(test[k+'_anchored']+test[k+'_rolling'])/2
    test['quarter']=str(cut.to_period('Q'))
    test['origin']=origin
    return test,audits


def predict(panel):
    batches=[];audit=[]
    for cut in pd.date_range('2016-01-01','2026-10-01',freq='QS'):
        for primary in [True,False]:
            t,rows=quarter(panel,cut,primary)
            if t is not None:
                batches.append(t);audit.extend(rows)
    forecasts=pd.concat(batches).sort_values('entryUTC').reset_index(drop=True)
    assert forecasts.model.notna().all() and forecasts.entryUTC.is_unique
    return forecasts,pd.DataFrame(audit,columns='cut origin universe fit train test first_date last_label first_entry'.split())


def memory(db,t):
    # Store hypothetical outcomes even for vetoed decisions. Use only matured rows.
    records=[]
    for slot,g in t.groupby('slot'):
        both=(g.model_anchored*g.model_rolling>0)&(g.model_anchored.abs()>8)&(g.model_rolling.abs()>8)
        for rule,direction in ([('baseline',g.side),('filter',g.side*(g.model>4)),
                                ('rejected',g.side*(g.model<=4))] if slot=='core' else
                               [('extra',np.sign(g.model)*both)]):
            pnl=g.raw*direction-4*(2+g.raw/10000)*direction.abs()
            records.append(pd.DataFrame(dict(slot=slot,rule=rule,entry=g.entryUTC.astype(str),
                                 settled=g.exitUTC.astype(str),direction=direction,pnl4=pnl)))
    r=pd.concat(records)
    r.to_sql('observations',db,if_exists='replace',index=False)
    db.execute('CREATE UNIQUE INDEX obs_ix ON observations(slot,rule,entry)')
    log=[]
    t=t.copy()
    for (q,slot),a in t.groupby(['quarter','slot']):
        end=a.origin.iloc[0]-pd.Timedelta(days=7)
        start=a.origin.iloc[0]-pd.DateOffset(years=2)
        prior=db.execute("""SELECT rule, sum(direction!=0),sum(pnl4),max(settled)
                FROM observations WHERE slot=? AND entry>=? AND settled<? GROUP BY rule""",
                (slot,str(start.date()),str(end.date()))).fetchall()
        totals={name:(n,net) for name,n,net,last in prior}
        for name,n,net,last in prior:
            assert pd.Timestamp(last)<end.tz_localize('UTC')
            log.append([q,slot,start,end,name,n,net,last])
        if slot=='core':
            n,delta=totals.get('rejected',(0,0))
            switch=(n>=20 and delta<0)
        else:
            n,pnl=totals.get('extra',(0,0))
            switch=(n>=20 and pnl>0)
        t.loc[a.index,'admit']=int(switch)
    log=pd.DataFrame(log,columns='quarter slot since cutoff rule trades pnl4 last_label'.split())
    t.admit=t.admit.astype(int)
    return t,log


if __name__=='__main__':
    x=pd.read_parquet(HERE/'panel.parquet')
    t,a=predict(x)
    a.to_csv(HERE/'training.csv',index=False)
    with sqlite3.connect(HERE/'study.sqlite') as db:
        t,log=memory(db,t)
        log.to_sql('prior_decisions',db,index=False,if_exists='replace')
        a.to_sql('training',db,index=False,if_exists='replace')
    t.to_parquet(HERE/'forecasts.parquet',index=False)
    log.to_csv(HERE/'feedback.csv',index=False)
    print('Quarterly forecasts',len(t),'audit records',len(a),'policy feedback',len(log))
