from pathlib import Path
import pandas as pd,numpy as np,sys
from sklearn.preprocessing import StandardScaler
from sklearn.linear_model import Ridge
from sklearn.pipeline import make_pipeline
root=Path(sys.argv[1])
out=Path("stress")
out.mkdir(exist_ok=True)
def load(s):
    files=sorted(p for p in root.glob('OANDA_'+s+'*.parquet'))
    assert len(files)==105
    a=pd.concat([pd.read_parquet(f,columns=['time','open','high','low','close']) for f in files])
    a.index=pd.to_datetime(a.pop('time'),unit='s',utc=True)
    assert a.index.is_unique and a.index.is_monotonic_increasing
    return a
g=load('XAU')
silver=load('XAG')
D=pd.bdate_range('2018-01-01','2026-09-30')
def stamp(m,zone='America/New_York'):return (D+pd.Timedelta(minutes=m)).tz_localize(zone).tz_convert('UTC')
def at(m,asset=g,zone='America/New_York'):
    return asset.open.reindex(stamp(m,zone)).values
def pre(m,asset=g):
    return asset.close.reindex(stamp(m-1)).values
def macro(k):
    s=pd.read_csv('../data/external/'+k+'.csv',index_col=0,parse_dates=True).iloc[:,0].dropna()
    return s.diff().reindex(D-pd.Timedelta(days=7),method='ffill').values
f=pd.DataFrame(index=D)
f['momentum']=pre(600)/at(360)-1
f['silver']=f.momentum-(pre(600,silver)/at(360,silver)-1)
f['dollar']=macro('DTWEXBGS')
f['yield10']=macro('DGS10')
f['london']=at(660,g,'Europe/London')/at(480,g,'Europe/London')-1
f['ny']=pre(600)/at(510)-1
f['interaction']=f.london*f.ny
def extreme(col,m,n):
    a=g[col].rolling(n)
    return (a.max() if col=='high' else a.min()).reindex(stamp(m-1)).values
for col,sign in [('high',-1),('low',1)]:
    level=extreme(col,585,105)
    f['failed_'+col]=sign*((sign*(extreme(col,600,15)-level)<0)&(sign*(pre(600)-level)>0)).astype(float)
from scipy.stats import norm
f['vol']=g.close.pct_change().rolling(120).std().reindex(stamp(599)).values
f['breakout']=((pre(600)>extreme('high',585,120))&(pre(600)>at(585))&(pre(600)>pre(360))).astype(int)
f['opposite']=((pre(600)<extreme('low',585,120))&(pre(600)<at(585))&(pre(600)<pre(360))).astype(int)
f['width']=np.maximum(.004*pre(600),2*(g.high-g.low).rolling(120).mean().reindex(stamp(599)).values)
f['entry']=at(601)
f['label']=at(900)/f.entry-1
cols=list(f.columns[:-5])
assert 'entry' not in cols and 'label' not in cols
eligible=f[cols+['entry','width']].notna().all(axis=1)
dates=D[eligible & (D.year>=2021) & ~((D.year==2026)&(D.month==1))]
# Features close through 09:59, decision 10:00, one minute latency.
pred=pd.DataFrame(index=dates)
sessions=['london','ny','interaction']
models={'full':cols,'omit':[k for k in cols if k not in sessions]}
for k in cols:models['without_'+k]=[j for j in cols if j!=k]
for window in ['anchor','rolling']:
 for y in range(2021,2027):
    fit=eligible & f.label.notna() & (D.year<y) & (D.year>=(2018 if window=='anchor' else y-4))
    test=dates[dates.year==y]
    assert D[fit].max()<test.min()
    for name,keys in models.items():
        if window=='rolling' and name not in ['full','omit']:continue
        m=make_pipeline(StandardScaler(),Ridge(alpha=100)).fit(f.loc[fit,keys],f.label[fit])
        pred.loc[test,name+('_roll' if window=='rolling' else '')]=m.predict(f.loc[test,keys])
pred['reflect']=2*pred.omit-pred.full
pred['reverse']=-pred.full
pred['session_only']=pred.full-pred.omit
pred['session_inverse']=-pred.session_only
sig=np.sign(pred)*(pred.abs()>.0008)
v=f.loc[dates]
sig['breakout']=v.breakout
sig['candles']=v.breakout-v.opposite
sig['joint']=sig.candles*(sig.candles*pred.omit>0)
sig['joint_full']=sig.candles*(sig.candles*pred.full>0)
sig['sweep']=v.failed_low+v.failed_high
sig['clock']=1
assert sig.abs().max().max()<=1
times=stamp(601)[D.isin(dates)]
px=g[['open','high','low']].to_numpy()
starts=g.index.get_indexer(times)
assert min(starts)>=0
ng=g.index.asi8
paths=[]
for i in starts:
    j=i+1
    while j<i+299 and j<len(px) and ng[j]-ng[j-1]==60000000000:j+=1
    assert j<len(px)
    paths.append((i,j))
def replay(i,j,d,R,style):
    e=px[i,0];stop=e-d*R
    tp=e+d*3*R
    for k in range(i,j):
        o,h,l=px[k]
        if d*(o-stop)<=0:return k,o,'gap_stop',stop
        if style=='3R' and d*(o-tp)>=0:return k,o,'gap_tp',stop
        if (l<=stop if d==1 else h>=stop):return k,stop,'stop',stop
        if style=='3R' and (h>=tp if d==1 else l<=tp):return k,tp,'tp',stop
        gain=(h-e if d==1 else e-l)
        if style in ['BE','trail1','trail2','trail3'] and gain>=R:
            lock=.0008*e/(1-d*.0004)
            trail=gain-int(style[-1])*R if style.startswith('trail') else 0
            stop=e+d*max(d*(stop-e),lock,trail)
    return j,px[j,0],'time' if ng[j]-ng[i]==299*60000000000 else 'missing',stop
styles=['static','3R','BE','trail1','trail2','trail3']
pnl={};logs=[]
for style in styles:
    for d in [-1,1]:
        moves=[]
        for date,(i,j),R in zip(dates,paths,v.width):
            k,p,why,stop=replay(i,j,d,R,style)
            e=px[i,0]
            logs.append([date,style,d,g.index[i],e,e-d*R,g.index[k],p,stop,why])
            moves.append(p/e-1)
        pnl[style,d]=np.array(moves)
pd.DataFrame(logs,columns='date style direction entryUTC entry initialStop exitUTC exit finalStop reason'.split()).to_csv(out/'fills.csv',index=False)
sig.to_csv(out/'signals.csv')
def net(name,style,bp):
    d=sig[name].values
    a=np.where(d>0,pnl[style,1],pnl[style,-1])
    return np.round(d*a-abs(d)*(2+a)*bp/10000,14)
train=dates.year<=2025
rng=np.random.default_rng(2026)
def sample(n,b):
    return (rng.integers(n,size=(3000,(n+b-1)//b,1))+np.arange(b)).reshape(3000,-1)[:,:n]%n
def weights(i):
    return np.array([np.bincount(row,minlength=i.shape[1]) for row in i])/i.shape[1]
w=weights(sample(sum(train),20))
def stats(r,years):
    eq=np.cumprod(1+r)
    dd=min(eq/np.maximum.accumulate(np.maximum(eq,1))-1)
    cagr=eq[-1]**(1/years)-1
    ann=r.mean()*252
    return [len(r),sum(r!=0),r.mean()*1e4,sum(r>=.001),sum(r>=.01),sum(r<0),dd,cagr,ann,cagr/-dd if dd else None,ann/-dd if dd else None]
headers='days nonflat dailyUSD hit10 hit100 losses DD CAGR annual Calmar annual_over_DD'.split()
fees=[1,2,4,8,16]
rows=[];passed=[];effects=[]
for name in sig:
 for style in styles:
    for bp in fees:
        r=net(name,style,bp)[train]
        boot=w@r*1e4
        lo,hi=np.quantile(boot,[.025,.975])
        adj=min(1,norm.sf(r.mean()*1e4/max(boot.std(),1e-12))*len(sig.columns)*len(styles)*len(fees))
        rows.append([name,style,bp,*stats(r,5),lo,hi,adj])
        if bp==4 and sum(sig[name].values[train]!=0)>=30 and r.mean()>0 and np.quantile(w@net(name,style,1)[train],.1)>0:passed.append((name,style))
        if bp in [4,8]:
            for k,s in [('full',style),(name,'static')]:
                diff=r-net(k,s,bp)[train]
                effects.append([name,style,bp,k,s,diff.mean()*1e4,*np.quantile(w@diff*1e4,[.025,.975])])
pd.DataFrame(rows,columns=['model','exit','bp',*headers,'low','high','adjusted_p']).to_csv(out/'discovery.csv',index=False)
pd.DataFrame(effects,columns='model exit bp reference reference_exit deltaUSD low high'.split()).to_csv(out/'paired.csv',index=False)
print('screen',passed)
reserved=[]
for name,style in sorted(set(passed+[(n,'trail2') for n in ['full','omit','reflect','reverse','breakout','joint']])):
    for bp in fees:
        r=net(name,style,bp)[~train]
        reserved.append([name,style,bp,(name,style) in passed,*stats(r,242/365.25)])
pd.DataFrame(reserved,columns=['model','exit','bp','qualified',*headers]).to_csv(out/'later.csv',index=False)
# Common block paths for feature, interaction and execution contrasts.
mc=[];factor=[]
for b in [5,20,60]:
    ids=sample(sum(train),b)
    wt=weights(ids)
    def contrast(label,style,bp,a):
        dist=wt@a*10000
        factor.append([b,label,style,bp,a.mean()*10000,*np.quantile(dist,[.025,.975])])
    for bp in [4,8]:
        for style in styles:
            full=net('full',style,bp)[train]
            omitted=net('omit',style,bp)[train]
            for k in ['omit','reflect','reverse','session_inverse',*['without_'+key for key in cols]]:
                a=net(k,style,bp)[train]
                contrast(k+' minus full',style,bp,a-full)
                contrast(k+' x exit',style,bp,a-full-(net(k,'static',bp)-net('full','static',bp))[train])
            contrast('reflect minus omit',style,bp,net('reflect',style,bp)[train]-omitted)
            if b==20:
                for k in ['full','omit','reverse','reflect','session_inverse','breakout','joint']:
                    a=net(k,style,bp)[train]
                    eq=np.cumprod(1+a[ids],axis=1)
                    dd=(eq/np.maximum.accumulate(np.maximum(1,eq),axis=1)-1).min(1)
                    mc.append([k,style,bp,*np.quantile(eq[:,-1]-1,[.05,.5,.95]),np.quantile(dd,.05),np.mean(eq[:,-1]<1)])
pd.DataFrame(mc,columns='model exit bp p05 median p95 DD05 loss_probability'.split()).to_csv(out/'monte.csv',index=False)
pd.DataFrame(factor,columns='block effect exit bp deltaUSD low high'.split()).to_csv(out/'interactions.csv',index=False)
# Original V3 control. Preserves original panel selection and news assumptions.
old=pd.read_csv('metals/predictions.csv',index_col=0,parse_dates=True)
old['reflect']=2*old.remove_sessions-old['all']
old['reverse']=-old['all']
ratio=pd.Series(at(900)/at(600),index=D).loc[old.index].values
ref=pd.read_csv('metals/daily.csv',index_col=0)
audit=[]
wt=weights(sample(len(old),20))
for bp in fees:
    for k in ['all','remove_sessions','reverse','reflect']:
        d=old[k].values
        d=np.sign(d)*(abs(d)>.0008)
        r=d*(ratio-1)-abs(d)*(1+ratio)*bp/10000
        if k=='all': original=r
        if bp==4 and k in ['all','remove_sessions']:np.testing.assert_allclose(r,ref[k+'_0_False'],atol=1e-12)
        audit.append([k,bp,*stats(r,5),*np.quantile(wt@(r-original)*1e4,[.025,.975])])
pd.DataFrame(audit,columns=['model','bp',*headers,'delta_low','delta_high']).to_csv(out/'original.csv',index=False)
