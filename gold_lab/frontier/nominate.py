"""The review script reads no post-2025 opportunities into model fitting."""
import json
from engine import ROOT,pd,np,panel,quarterly,orders,stats,BASE,REVIEW


def choose(t):
    x=t[t.date.between(*REVIEW)].reset_index(drop=True)
    p,eligible=orders(x)
    _,base=stats(x,p,REVIEW)
    w,stress=stats(x,p,REVIEW,4)
    delta=w.sub(w[BASE],axis=0)
    score=pd.Series(np.sort(delta.to_numpy(),axis=0)[:-3].mean(axis=0),index=p.columns)
    a=base.set_index('policy')
    a['double_cost']=stress.set_index('policy')['mean']
    a['paired_ex3']=score
    a['eligible']=a.index.isin(eligible)
    a['passes']=(a.eligible&(score>0)&(a.positive>=a.loc[BASE,'positive'])&(a.dd<=a.at[BASE,'dd']+.02))
    a['secondary']=a.index.str.match(r'^split_(full|half)_(full|half)$')&(score>0)&(a.positive>=a.loc[BASE,'positive'])&(a.dd<=a.at[BASE,'dd']+.02)
    pick=a[a.passes].sort_values('paired_ex3',ascending=False,kind='stable')
    winner=pick.index[0] if len(pick) else BASE
    return winner,a.reset_index()


if __name__=='__main__':
    t,log=quarterly(panel(until=REVIEW[-1]))
    assert t.exitUTC.max()<pd.Timestamp('2026-01-01',tz='UTC')
    winner,r=choose(t)
    r.to_csv(ROOT/'review.csv',index=False)
    extra=r[r.secondary].sort_values('paired_ex3',ascending=False,kind='stable')
    lock=dict(followup=extra.iloc[0].policy if len(extra) else BASE,through=REVIEW[1],choice=winner,passed=int(r.passes.sum()),latest_exit=str(t.exitUTC.max()))
    (ROOT/'nomination.json').write_text(json.dumps(lock,indent=2)+'\n')
    print(lock)
    print(r[r.eligible|r.policy.eq(BASE)].nlargest(9,'paired_ex3')[['policy','mean','double_cost','paired_ex3','dd','positive','passes']].round(3).to_string(index=False))
