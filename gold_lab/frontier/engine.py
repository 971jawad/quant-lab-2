"""Two discovery paths, quarterly cutoffs, and a booking function with no future prices in orders."""
from pathlib import Path
import numpy as np
import pandas as pd
from itertools import product

ROOT=Path(__file__).resolve().parent
GROUPS={'fund':'flow flow5 premium activity flow_volume'.split(),
        'options':'iv_level iv_change iv_spread'.split(),
        'shanghai':'basis pressure rotation persistent'.split()}
LOCAL='local10 local120 fx10 fx120 cny_move pulse'.split()
SIGNED='flow flow5 premium flow_volume basis pressure rotation persistent'.split()
BASE='V12_all'
TAGS=['none','fund','options','fund_options','shanghai','fund_shanghai','options_shanghai','all']
REVIEW=('2023-01-01','2025-12-31')
CHECK=('2026-01-01','2026-09-30')
MAIN=('2023-01-01','2026-09-30')
EXT=('2026-10-01','2026-11-06')
EARLY=('2021-01-01','2022-12-31')
FEES=[2,4,8]


def panel(lag=2,shift=0,until=EXT[-1]):
    a=pd.read_parquet(ROOT/'opportunities.parquet')
    context=pd.read_parquet(ROOT/f'context{lag}_{shift}.parquet')
    a=a[a.date<=until].join(context,on='date').sort_values('entryUTC').reset_index(drop=True)
    assert a.entryUTC.is_unique
    for family in GROUPS:
        assert (a[family+'_asof']<a.date).all()
    return a


def quarterly(data):
    out=[]; audit=[]
    for slot,x in data.groupby('slot'):
        core=slot=='core'
        x=x.copy().reset_index(drop=True)
        x[SIGNED]=x[SIGNED].mul(x.side,axis=0)
        cols=([] if core else LOCAL)+sum(GROUPS.values(),[])
        arr=x[cols].to_numpy()
        assert np.isfinite(arr).all()
        y=((x.target-x.prior)/x.scale).clip(-2,2).to_numpy()
        size=x.scale.to_numpy()
        estimates=np.zeros((len(x),2,8))
        for quarter in pd.period_range('2021Q1',x.date.max().to_period('Q'),freq='Q'):
            start=quarter.start_time
            origin=min(start,pd.Timestamp('2026-07-01'))
            end=origin-pd.Timedelta(days=7)
            test=np.flatnonzero(x.date.dt.to_period('Q')==quarter)
            if not len(test):continue
            for k,method in enumerate(['anchor','rolling']):
                eligible=(x.date<end)&(x.settled<end.tz_localize('UTC'))
                if k:eligible&=x.date>=origin-pd.DateOffset(years=3)
                train=np.flatnonzero(eligible)
                assert len(train)>=30 and x.settled.iloc[train].max()<x.clock.iloc[test].min()
                audit.append([slot,str(quarter),origin,method,len(train),len(test),
                              x.date.iloc[train].min(),x.settled.iloc[train].max(),x.clock.iloc[test].min()])
                avg=arr[train].mean(0)
                std=arr[train].std(0).clip(.05)
                z=((arr-avg)/std).clip(-3.,3.)
                for mask in range(8):
                    use=([] if core else LOCAL)+sum([v for i,v in enumerate(GROUPS.values()) if mask&(1<<i)],[])
                    if not use:continue
                    idx=[cols.index(c) for c in use]
                    design=z[train][:,idx]
                    response=y[train]
                    # No free level shift on the original predictor.
                    intercept=0. if core else response.mean()
                    coef=np.linalg.solve(design.T@design+.75*len(train)*np.eye(len(idx)),
                                         design.T@(response-intercept))
                    estimates[test,k,mask]=(intercept+z[test][:,idx]@coef)*size[test]
        # Reconstruct the original signs for the independent rule-based arm.
        x[SIGNED]=x[SIGNED].mul(x.side,axis=0)
        for j in range(8):
            x['a'+str(j)]=estimates[:,0,j]
            x['r'+str(j)]=estimates[:,1,j]
        out.append(x[x.date>='2021'])
    return (pd.concat(out).sort_values('entryUTC').reset_index(drop=True),
            pd.DataFrame(audit,columns='slot quarter origin history train test first_date last_label first_order'.split()))


def tiers(s):
    return np.select([s<4,s<8,s<16],[.5,1.,1.5],default=2.)


def orders(x):
    core=x.slot.eq('core').values
    morning=x.slot.eq('am').values
    later=x.slot.eq('pm').values
    side=np.where(core,x.side.to_numpy(),0.)
    strength=x.prior.to_numpy()
    v12=side*tiers(strength)
    candidates={BASE:v12,'V12_filtered':v12*(strength>4),'V11_leader':side}
    selectable=[]
    for j,tag in enumerate(TAGS):
        a,b=x['a'+str(j)].values,x['r'+str(j)].values
        correction=(a+b)*.5
        revised=strength+correction*.5
        new=side*tiers(revised)
        asia=np.where((~core)&(a*b>0)&(abs(correction)>8),np.sign(correction),0.)
        candidates['asia_'+tag]=asia
        candidates['add_'+tag]=v12+asia
        selectable.append('add_'+tag)
        if j:
            candidates['tilt_'+tag]=new
            candidates['filter_'+tag]=new*(revised>4)
            candidates['both_'+tag]=new+asia
            selectable+=['tilt_'+tag,'filter_'+tag,'both_'+tag]
        if j==7:
            for label,m in [('full',1.),('invert',-.5)]:
                candidates['dose_'+label]=side*tiers(strength+m*correction)
            candidates['gate_only']=side*(revised>4)
            candidates['asia_reverse']=-asia
            candidates['asia_am']=asia*morning
            candidates['asia_pm']=asia*later
            for threshold in [4,12]:
                candidates['asia_cut'+str(threshold)]=np.where(
                    (~core)&(a*b>0)&(abs(correction)>threshold),np.sign(correction),0.)
    # Rule-driven counter-hypotheses. No entry uses same-day auction prints.
    p=x.basis.to_numpy()
    impulse=np.sign(p)*(abs(p)>=1)
    flow=np.sign(x.flow5.to_numpy())
    rules={'premium':impulse,'reverse':-impulse,'confirmed':impulse*(impulse*flow>0),
           'high_vol':impulse*(x.iv_level.values>0),'low_vol':impulse*(x.iv_level.values<=0),
           'long':np.ones(len(x)),'short':-np.ones(len(x))}
    for key,d in rules.items():
        for slot,mask in [('am',morning),('pm',later),('two',~core)]:
            policy='rule_'+key+'_'+slot
            candidates[policy]=d*mask
            if key in ['premium','confirmed','reverse']:
                candidates['plus_'+policy]=v12+d*mask
                selectable.append('plus_'+policy)
    for ny_part,asian_part in product([.5,1.],[.5,1.]):
        key='split_'+('full' if ny_part==1 else 'half')+'_'+('full' if asian_part==1 else 'half')
        candidates[key]=v12+ny_part*(candidates['tilt_options']-v12)+asian_part*candidates['asia_all']
    candidates['split_am']=candidates['tilt_options']+candidates['asia_am']
    candidates['split_pm']=candidates['tilt_options']+candidates['asia_pm']
    assert all(np.isfinite(v).all() and abs(v).max()<=2 for v in candidates.values())
    return pd.DataFrame(candidates),selectable


def account(x,plan,fee=2,delay=False,quoted=False,brake=None):
    """One intraday account. Reuse only after closure. Realized losses reduce the next order."""
    start=x.entryUTC+pd.to_timedelta(int(delay),unit='min')
    entry=x.late_entry if delay else x.entry
    if quoted:
        longs=x.ask
        shorts=x.bid
        long_pnl=1e4*(x.close_bid/longs-1)-fee*(1+x.close_bid/longs)
        short_pnl=1e4*(1-x.close_ask/shorts)-fee*(1+x.close_ask/shorts)
        assert (x.close_ask>=x.close_bid).all() and x.ask.isna().equals(x.bid.isna())
        available=longs.notna().values
    else:
        ratio=x.exit/entry
        long_pnl=1e4*(ratio-1)-fee*(1+ratio)
        short_pnl=-1e4*(ratio-1)-fee*(1+ratio)
        available=entry.notna().values
    P=plan.values
    dollars=np.zeros_like(P); exposure=np.zeros_like(P)
    blocked=np.zeros_like(P,dtype=bool)
    free=np.zeros(P.shape[1],dtype='int64')
    balance=np.full(P.shape[1],10000.)
    peak=balance.copy()
    starts=pd.DatetimeIndex(start).as_unit('ns').asi8
    exits=pd.DatetimeIndex(x.exitUTC).as_unit('ns').asi8
    a,b=long_pnl.to_numpy(),short_pnl.to_numpy()
    day=x.date.values
    for i,row in enumerate(P):
        if i==0 or day[i]!=day[i-1]:opening=balance.copy()
        if not available[i]:continue
        blocked[i]=(free>starts[i])&(row!=0.)
        active=(row!=0.)&~blocked[i]
        free[active]=exits[i]
        exposure[i]=np.where(active,abs(row)*np.minimum(np.minimum(balance,opening),1e4).clip(0),0)
        if brake is not None:
            draw=1-balance/peak
            exposure[i]*=np.where(brake,np.where(draw>=.10,.25,np.where(draw>=.05,.5,1.)),1.)
        dollars[i]=exposure[i]*np.where(row>0,a[i],b[i])/1e4
        balance+=dollars[i]
        if brake is not None:peak=np.maximum(peak,balance)
    equity=1e4+dollars.cumsum(axis=0)
    dd=1-equity/np.maximum.accumulate(equity.clip(min=1e4),axis=0)
    assert np.isfinite(dollars).all() and exposure.max()<=2e4
    return dollars,exposure,dd,blocked


def stats(x,plan,span,fee=2,delay=False,quoted=False,brake=None):
    d,exposure,dd,blocked=account(x,plan,fee,delay,quoted,brake)
    cal=pd.bdate_range(*span)
    day=pd.DataFrame(d,index=x.date,columns=plan.columns).groupby(level=0).sum().reindex(cal,fill_value=0)
    week=day.resample('W-FRI').sum()
    w=week.values
    t=day.values
    length=(cal[-1]-cal[0]).days/365.25
    total=w.sum(0)
    risk=dd.max(0)
    cagr=np.maximum(0,1+total/10000)**(1/length)-1 if length>.75 else np.full(w.shape[1],np.nan)
    frame=pd.DataFrame(dict(policy=plan.columns,fee=fee,weeks=len(w),days=len(t),trades=(exposure>0).sum(0),
            blocked=blocked.sum(0),mean=w.mean(0),median=np.median(w,axis=0),net=total,dd=risk,cagr=cagr,
            calmar=np.divide(cagr,risk,out=np.full_like(risk,np.nan),where=risk>0),
            positive=(w>0).sum(0),negative=(w<0).sum(0),idle=(w==0).sum(0),worst=w.min(0),best=w.max(0),
            hit100=(t>=100).sum(0),loss100=(t<=-100).sum(0),hit1000=(w>=1000).sum(0),
            ex3=np.sort(w,axis=0)[:-3].mean(0),ex_trade=(total-np.maximum(0,d.max(0)))/len(w)))
    return week,frame
