"""Check the frozen export against all historical decisions made with these fit vintages."""
from model import read,signal,features,regress,recheck,IV,VARS,np,ROOT,tier
from export import source,pd
from pathlib import Path
from datetime import timedelta
def verify():
    m=read()
    a=source('attribution/decisions')
    p=np.load(ROOT.parent/'gold_lab/attribution/predictions.npz')['pred']
    v=source('frontier/predictions')
    v=v[(v.slot=='core')&(v.date>='2026-07-01')].set_index('date')
    marks=source('continuation/main_scores')
    marks=marks[marks.date.dt.year==2026]
    for row in marks.to_dict('records'):
        if all(np.isfinite([row[k] for k in m['exit']['keys']])):
            np.testing.assert_allclose(regress(m['exit'],row),row['forecast'],atol=1e-8)
    for i,row in a[a.date.dt.year==2026].iterrows():
        dec=signal(m,{**row.to_dict(),**{k:0. for k in IV}},60)
        np.testing.assert_allclose(dec['directionBP'],p[i,-1],atol=1e-9)
        assert dec['side']==np.sign(p[i,-1])*(abs(p[i,-1])>8)
    def hist(key):
        paths=sorted(Path('/tmp/g7').glob('OANDA_'+key+'*2026*parquet'))
        z=pd.concat(pd.read_parquet(p) for p in paths)
        z.index=pd.to_datetime(z.time,unit='s',utc=True)
        z['ms']=z.time*1000
        return z[['ms','open','high','low','close']]
    gold=hist('XAU');silver=hist('XAG')
    n=0;checked=0
    def take(x,when,bars):return x.reindex(pd.date_range(end=when-timedelta(minutes=1),periods=bars,freq='min')).values.tolist()
    for day,r in v.iterrows():
        f=a[a.date==day].iloc[0]
        z,scale,initial=features(day,take(gold,r.clock,120),take(silver,r.clock,120),{'yield':f['yield'],'dollar':f.dollar,**r[IV].to_dict()})
        np.testing.assert_allclose([z[k] for k in VARS],f[VARS].values.astype(float),atol=1e-8)
        dec=signal(m,z,scale)
        expected=r.prior+.25*(r.a2+r.r2)
        np.testing.assert_allclose([dec['priorBP'],dec['gvzBP']],[r.prior,expected],atol=1e-7)
        assert dec['side']==r.side and dec['V12']==tier(r.prior) and dec['V13']==tier(expected)
        hold=240
        for h in range(90,240,30):
            when=r.entryUTC+timedelta(minutes=h-1)
            out=recheck(m,day,take(gold,when,max(120,h-1)),take(silver,when,60),initial,r.entry,h,r.side)
            old=marks[(marks.date==day)&(marks.elapsed==h)].iloc[0]
            np.testing.assert_allclose([out['moveBP'],out['edgeBP']],[old['move']*r.side,old.forecast*r.side],atol=1e-7)
            checked+=1
            if out['close']:hold=h;break
        assert r.exitUTC==r.entryUTC+timedelta(minutes=hold)
        n+=1
    print('Matched',len(a[a.date.dt.year==2026]),'direction predictions,',n,'paired sizing and exit decisions,',checked,'ordered M1 checkpoints.')
if __name__=='__main__':verify()
