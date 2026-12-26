"""Fixed calendar comparisons, exposure attribution, and block-based inference."""
import json,sys
from math import comb
from engine import ROOT,pd,np,BASE,REVIEW,CHECK,MAIN,EXT,EARLY,FEES,TAGS,GROUPS
from engine import panel,quarterly,orders,account,stats
sys.path.insert(0,str(ROOT.parent/'attribution'))
from inference import stats as resample,blocks
SPLIT='split_full_full'
PERIODS={'review':REVIEW,'challenge':CHECK,'main':MAIN,'extension':EXT,'earlier':EARLY}
REPORT=[BASE,'V12_filtered','V11_leader','tilt_options','asia_all','add_all','tilt_all','both_all',
        'split_half_half','split_half_full','split_full_half',SPLIT,'split_am','split_pm']


def subset(f,span):
    return f[f.date.between(*span)].reset_index(drop=True)


def contrasts(w):
    effects={}
    for name in ['asia','tilt','both']:
        if name=='asia':grid=[w['asia_'+tag] for tag in TAGS]
        elif name=='tilt':grid=[w[BASE]]+[w['tilt_'+tag] for tag in TAGS[1:]]
        else:grid=[w.add_none]+[w['both_'+tag] for tag in TAGS[1:]]
        total=np.zeros(len(w))
        for k,group in enumerate(GROUPS):
            effect=np.zeros(len(w))
            for mask in range(8):
                if mask&(1<<k):continue
                scale=1/(3*comb(2,mask.bit_count()))
                effect+=(grid[mask|(1<<k)]-grid[mask]).values*scale
            total+=effect
            effects[name+'_'+group]=effect
        np.testing.assert_allclose(total,grid[7]-grid[0],atol=1e-8)
    effects.update(asia_increment=w[SPLIT]-w.tilt_options,ny_increment=w[SPLIT]-w.add_all,
             separate_vs_shared=w[SPLIT]-w.both_all,am_contribution=w[SPLIT]-w.split_pm,
             pm_contribution=w[SPLIT]-w.split_am,interaction=w[SPLIT]-w.tilt_options-w.add_all+w[BASE])
    return pd.DataFrame(effects,index=w.index)


def run():
    pick=json.loads((ROOT/'nomination.json').read_text())
    assert pick['through']==REVIEW[-1] and pick['choice']==BASE and pick['followup']==SPLIT
    scores=[];histories=[];robust=[];anchors=[];book=[];contributions=[];audits=[]
    for lag,shift in [(2,0),(1,0),(3,0),(2,10)]:
        primary=lag==2 and shift==0
        t,audit=quarterly(panel(lag,shift))
        audits.append(audit.assign(lag=lag,minute_shift=shift))
        if primary:t.to_parquet(ROOT/'predictions.parquet',index=False)
        for period,span in PERIODS.items():
            if not primary and period not in ('main','challenge'):continue
            x=subset(t,span)
            p,_=orders(x)
            for fee in FEES:
                for delay in ([False,True] if primary and period in ['main','challenge'] else [False]):
                    w,f=stats(x,p,span,fee,delay)
                    robust.append(f[f.policy.isin(REPORT)].assign(period=period,delay=int(delay),lag=lag,shift_min=shift))
                    if delay or not primary:continue
                    f['period']=period
                    delta=w.sub(w[BASE],axis=0)
                    f['delta']=delta.mean().values
                    f['delta_ex3']=np.sort(delta.values,axis=0)[:-3].mean(0)
                    if period!='extension':
                        for length in ([4,8,13] if period in ['main','challenge'] else [4]):
                            mat=blocks(w.index,length)
                            test=resample(np.column_stack([w,delta]),mat,both=True)
                            for label,start in [('',0),('d_',len(f))]:
                                for col in ['low','high','p_max']:
                                    f[label+col+str(length)]=test[col].values[start:start+len(f)]
                        e=contrasts(w)
                        c=resample(e.values,blocks(w.index),both=True)
                        contributions.append(c.assign(period=period,fee=fee,contrast=e.columns))
                    scores.append(f)
                    histories.append(w.reset_index(names='friday').assign(period=period,fee=fee))
                    if period=='main' and fee==2:
                        net,used,_,_=account(x,p,fee)
                        z=x[['date','slot','entryUTC','exitUTC','entry','exit','outage']].copy()
                        for name in REPORT:
                            j=p.columns.get_loc(name)
                            a=z[used[:,j]>0].copy()
                            a['policy']=name;a['side']=np.sign(p.loc[a.index,name])
                            a['exposure']=used[a.index,j];a['pnl']=net[a.index,j]
                            a['balance']=1e4+a.pnl.cumsum()
                            book.append(a)
                        d=x[['date','slot','entryUTC','exitUTC','entry','exit','outage']].copy()
                        d['v12_units']=p[BASE];d['new_units']=p[SPLIT]
                        d['v12_pnl']=net[:,p.columns.get_loc(BASE)]
                        d['new_pnl']=net[:,p.columns.get_loc(SPLIT)]
                        d['new_exposure']=used[:,p.columns.get_loc(SPLIT)]
                        d['old_forecast']=np.where(d.slot.eq('core'),x.prior,np.nan)
                        d['new_forecast']=np.where(d.slot.eq('core'),x.prior+.25*(x.a2+x.r2),.5*(x.a7+x.r7))
                        d.to_csv(ROOT/'opportunity_audit.csv',index=False)
    for key,rows in [('scores',scores),('weekly',histories),('sensitivity',robust),('effects',contributions),('training',audits)]:
        pd.concat(rows,ignore_index=True).to_csv(ROOT/f'{key}.csv',index=False)
    pd.concat(book,ignore_index=True).to_parquet(ROOT/'positions.parquet',index=False)
    s=pd.concat(scores)
    print(s[(s.fee==2)&s.period.isin(['challenge','main'])&s.policy.isin(REPORT)][
      ['period','policy','trades','mean','median','positive','negative','dd','delta','delta_ex3','d_p_max4']].round(3).to_string(index=False))

if __name__=='__main__':run()
