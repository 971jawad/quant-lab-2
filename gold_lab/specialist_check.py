from pathlib import Path
import pandas as pd,numpy as np
p=Path('specialists')
def read(k):return pd.read_csv(p/(k+'.csv'),index_col=0,parse_dates=True)
def check():
    q=pd.read_csv(p/'quotes.csv')
    assert (q.ask>=q.bid).all() and (q.ask_out>=q.bid_out).all()
    assert not q.duplicated(['date','window']).any()
    s=read('directions')
    assert s.abs().max().max()<=1
    for k in ['daily1','daily2','daily4','daily8']:
        r=read(k)
        assert (r[s.columns].eq(0)==s.eq(0)).all().all()
    a=read('observed')
    b=read('spread')
    for c in b.columns.intersection(s.columns):
        np.testing.assert_allclose(b[c]-a[c],s.loc[a.index,c].abs()*.0002,atol=1e-12)
    summary=[]; weekly={}
    for k in ['daily1','daily2','daily4','daily8','observed','gated','double']:
        a=read(k)
        for name in ['525_expansion_tree8','525_range_boost2','equal1','K06251','K1251','K251']:
            periods={'quotes':a} if 'daily' not in k else {'history':a.loc[:'2025'],'later':a.loc['2026-02':]}
            for period,frame in periods.items():
                r=frame[name]
                if name[0] in 'eK':r=r.loc['2023':]
                w=r.resample('W-FRI').sum()*10000
                weekly[k+'_'+period+'_'+name]=w
                assert np.isclose(w.sum(),r.sum()*10000)
                summary.append([name,k,period,len(w),w.mean(),w.median(),w.max(),w.min(),w.drop(w.nlargest(3).index).mean(),(w>=100).sum(),(w<0).sum(),(w==0).sum()])
    t=pd.DataFrame(summary,columns='strategy cost period weeks average median best worst ex_top3 hit100 losses flat'.split())
    t.to_csv(p/'sensitivity.csv',index=False)
    pd.DataFrame(weekly).to_csv(p/'weekly.csv')
    print(t.query('strategy=="525_expansion_tree8"').round(2).to_string(index=False))
if __name__=='__main__':check()
