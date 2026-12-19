"""Decisions first. Fill and return columns are accessed only in the replay."""
from pathlib import Path
import pandas as pd
import numpy as np
HERE=Path(__file__).resolve().parent
MAIN=('2023-01-01','2026-09-30')
EXT=('2026-10-01','2026-11-06')
EARLY=('2018-01-01','2022-12-31')
FEES=[2,4,8]
NAMES=['base','filter','sizing','combined','adaptive','kelly_125','kelly_250','expanded','gated_extra','stress_5x']


def positions(t):
    core=t.slot.eq('core').values
    direction=np.where(core,t.side.values,0.)
    a,b=t.model_anchored.values,t.model_rolling.values
    score=t.model.values
    risk=t.risk.values
    sigma=t.sigma.values
    eligible=score>4
    scale=np.select([score<4,score<8,score<16],[.5,1.,1.5],default=2.)
    limit=150/(risk+8)
    size=np.minimum(scale,limit)
    gated=(t.admit.values==0)|eligible
    secondary=(~core)&(a*b>0)&(np.minimum(abs(a),abs(b))>8)
    side2=secondary*np.sign(score)
    added=side2*np.minimum(np.where(abs(score)>=16,2.,1.5),limit)
    policies={}
    def add(key,fraction,brake=False,full=False):
        positions=np.ascontiguousarray(fraction,dtype=float)
        assert np.isfinite(positions).all()
        policies[key]=(positions,brake,full)
    add('base',direction)
    add('filter',direction*eligible)
    add('sizing',direction*size,True)
    add('combined',direction*eligible*size,True)
    add('adaptive',direction*size*gated,True)
    add('adaptive_filter',direction*gated)
    add('stricter',direction*(score>8))
    add('reverse',direction*np.where(score>4,1,np.where(score < -8,-1,0)))
    for feature in ['model_anchored','model_rolling','ridge','boost','no_votes','no_tape','no_macro','seed']:
        add('filter_'+feature,direction*(t[feature].values>4))
    add('half',direction*.5)
    add('equity',direction,full=True)
    add('fixed_1_5x',direction*1.5)
    add('fixed_2x',direction*2.)
    add('stress_5x',direction*5.)
    add('conviction',direction*scale)
    add('risk_only',direction*np.minimum(2.,limit),True)
    add('vol_target',direction*np.minimum(2.,75/sigma),True)
    add('no_brake',direction*size)
    for k,f in [('kelly_125',.125),('kelly_250',.25)]:
        edge=np.maximum(0.,score-8.)*.5
        kelly=f*1e4*edge/sigma**2
        add(k,direction*np.minimum.reduce([kelly,limit,np.full(len(t),2.)]),True)
    add('pm_extra',side2*(t.slot=='pm').values)
    add('late_extra',side2*(t.slot=='late').values)
    add('extra_only',side2)
    add('extra_reverse',-side2)
    add('extra_prior',side2*t.admit.values)
    add('base_extra',direction+side2)
    add('base_prior_extra',direction+side2*t.admit.values)
    add('expanded',direction*eligible*size+added,True)
    add('gated_extra',direction*eligible*size+added*t.admit.values,True)
    return policies


def execute(t,plan,fee,late=False,marked=None):
    units,brake,full=plan
    idx=np.flatnonzero(units!=0)
    f=t.iloc[idx].copy()
    if late:
        f=f[f.late_open.notna()].copy()
        idx=f.index.to_numpy()
        f['entry']=f.late_open
        f['entryUTC']=f.entryUTC+pd.Timedelta(minutes=1)
    assert f.entryUTC.is_monotonic_increasing
    assert not (f.entryUTC.shift(-1)<f.exitUTC).any()
    sign=np.sign(units[idx])
    net=sign*1e4*(f.exit.values/f.entry.values-1)-fee*(1+f.exit.values/f.entry.values)
    if marked is not None:
        net=marked[idx]
    if late or marked is not None:
        worst=np.minimum(0,net)
    else:
        bad=np.where(sign>0,f.live_lo.values,f.live_hi.values)
        worst=np.minimum(0,sign*bad-fee*(2+bad/1e4))
    capital=peak=1e4
    last=None
    rows=[]
    for j,(day,k) in enumerate(zip(f.date,idx)):
        if day!=last:
            opening=capital
            last=day
        budget=max(0.,min(opening,capital,np.inf if full else 1e4))
        dd=1-capital/peak
        enabled=brake if np.isscalar(brake) else brake[k]
        factor=(.25 if dd>=.08 else .5 if dd>=.05 else 1.) if enabled else 1.
        exposure=abs(units[k])*factor*budget
        dip=exposure*worst[j]/1e4
        adverse_dd=1-(capital+dip)/peak
        delta=exposure*net[j]/1e4
        capital+=delta
        peak=max(peak,capital)
        rows.append([exposure,delta,capital,1-capital/peak,dip,adverse_dd,factor])
    cols='exposure pnl balance dd dip adverse_dd brake'.split()
    result=f[['date','slot','entryUTC','exitUTC','entry','exit','choice','model','risk','sigma','admit','outage']].copy()
    result['side']=sign
    result['desired']=abs(units[idx])
    result['net_bp']=net
    result[cols]=np.array(rows).reshape(-1,len(cols))
    return result
