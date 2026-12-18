from pathlib import Path
import pandas as pd,numpy as np,sys
from sklearn.preprocessing import StandardScaler
from sklearn.linear_model import Ridge
from sklearn.pipeline import make_pipeline
root=Path(sys.argv[1])
out=Path("specialists")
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
from sklearn.ensemble import GradientBoostingRegressor
from sklearn.tree import DecisionTreeRegressor
q=pd.read_csv(out/'quotes.csv',parse_dates=['date'])
events=pd.read_csv(root/'forex_factory_cache.csv',usecols=['Currency','Event','Actual','Forecast','DateTime'])
events=events[events.Currency=='USD'].copy()
events['date']=pd.to_datetime(events.DateTime.str[:10])
def val(k):return pd.to_numeric(events[k].str.replace('[K%,]','',regex=True),errors='coerce')
events['surprise']=val('Actual')-val('Forecast')
E={'CPI':'CPI m/m','core':'Core CPI m/m','NFP':'Non-Farm Employment Change','unemployment':'Unemployment Rate','earnings':'Average Hourly Earnings m/m'}
idx=D[D.year>=2021]
tapes={};quoted={};targets={};meta=[];orders=[]
vol=g.close.pct_change().rolling(60).std()
for m in (240,525,630,780):
    # Inputs end before decision. 60 seconds to route.
    f=pd.DataFrame(index=D)
    f['fast']=pre(m)/at(m-15)-1
    f['slow']=pre(m)/at(m-120)-1
    f['silver']=f.slow-(pre(m,silver)/at(m-120,silver)-1)
    f['vol']=vol.reindex(stamp(m-1)).values
    f['dollar']=macro('DTWEXBGS')
    f['yield']=macro('DGS10')
    f['speed']=f.fast/(f.vol*np.sqrt(15)+1e-8)
    f['accel']=f.fast-f.slow/8
    entry=at(m+1)
    exitp=g.open.reindex(stamp(m+91),method='bfill').values
    y=pd.Series(exitp/entry-1,index=D)
    ok=f.notna().all(axis=1)&np.isfinite(entry)
    expanding=f.vol>f.vol.rolling(60,min_periods=30).quantile(.75).shift()
    flip=(f.fast*f.slow<0)&(f.speed.abs()>.7)&~expanding
    trending=(f.slow.abs()>f.vol*np.sqrt(120))&~flip&~expanding
    masks={'trend':trending,'range':~(trending|expanding|flip),'expansion':expanding,'reversal':flip,'all':ok}
    z=q[q.window==m].set_index('date')
    def add(key,signal):
        name=f'{m}_{key}'
        s=signal.where(ok,0).reindex(idx).fillna(0)
        assert y.reindex(idx)[s!=0].notna().all()
        targets[name]=s
        r=y.reindex(idx).fillna(0)
        for fee in (1,2,4,8):
            tapes.setdefault(fee,{})[name]=s*r-s.abs()*fee*.0001*(2+r)
        if 'event_' not in key:
            side=s.reindex(z.index).fillna(0)
            buy=z.bid_out/z.ask-1
            sell=1-z.ask_out/z.bid
            gross=pd.Series(np.where(side==1,buy,np.where(side==-1,sell,0)),index=z.index)
            for mode in ['mid','spread','observed','gated','double']:
                used=side.where((z.spread<=.3) | (mode=='observed'),0)
                drag=((z.ask-z.bid)+(z.ask_out-z.bid_out))/(2*z.bid)
                ret=gross.where(used!=0,0)-used.abs()*(.0002+(drag+.0002 if mode=='double' else 0))
                if mode=='mid':ret=side*((z.ask_out+z.bid_out)/(z.ask+z.bid)-1)
                if mode=='spread':ret=gross
                quoted.setdefault(mode,{})[name]=ret
    add('long',pd.Series(1.,index=D))
    for regime,mask in masks.items():
        for kind in ['tree','boost','rule']:
            if kind=='rule':
                pred=np.sign(f.slow if regime!='reversal' else f.fast)
                if regime=='range':pred=-np.sign(f.fast)
                add(regime+'_rule',pred.where(mask,0))
                continue
            pred=pd.Series(0.,index=D)
            for yr in range(2021,2027):
                fit=ok&mask&(D.year<yr)&y.notna()
                test=ok&mask&(D.year==yr)
                if fit.sum()<60 or not test.any():continue
                model=DecisionTreeRegressor(max_depth=2,min_samples_leaf=30,random_state=17) if kind=='tree' else GradientBoostingRegressor(n_estimators=35,learning_rate=.04,max_depth=2,min_samples_leaf=25,random_state=17)
                model.fit(f[fit],y[fit].clip(-.02,.02))
                pred.loc[test]=model.predict(f[test])
            for gate in [2,8]:add(regime+'_'+kind+str(gate),np.sign(pred)*(pred.abs()>gate/10000))
    if m>=525:
        for k,label in E.items():
            surprise=events[events.Event==label].groupby('date').surprise.last().reindex(D)
            surprise.loc[D>'2025-03-31']=np.nan
            raw=pd.concat([surprise.rename('delta'),f.fast.rename('reaction'),(f.fast*surprise).rename('cross')],axis=1)
            for version in ['delta','response']:
                a=raw[['delta']] if version=='delta' else raw
                pred=pd.Series(0.,index=D)
                for yr in range(2021,2026):
                    fit=ok&surprise.notna()&(D.year<yr)&y.notna()
                    test=ok&surprise.notna()&(D.year==yr)
                    if fit.sum()<20 or not test.any():continue
                    model=make_pipeline(StandardScaler(),Ridge(alpha=20)).fit(a[fit],y[fit])
                    pred.loc[test]=model.predict(a[test])
                add('event_'+k+'_'+version,np.sign(pred)*(pred.abs()>.0002))
pd.DataFrame(targets).to_csv(out/'directions.csv')
tapes={k:pd.DataFrame(v) for k,v in tapes.items()}
# At each quarter select using only earlier prediction records. Limit to one sleeve per window.
all_weights={}
for base in (4,1):
    returns=tapes[base]
    weights={k:pd.DataFrame(0.,index=idx,columns=returns.columns) for k in ['equal','K0625','K125','K25']}
    for period in idx.to_period('Q').unique():
        if period.year<2023:continue
        h=returns.loc[idx<period.start_time].tail(756)
        score=h.mean()-.75*h.std()/np.sqrt(len(h))
        eligible=(score>0)&(h.ne(0).sum()>=20)&(tapes[2*base].loc[h.index].sum()>0)
        picks=[]
        for m in (240,525,630,780):
            for name in score[eligible].filter(regex=f'^{m}_').sort_values(ascending=False).index:
                if 'event_' in name and period.start_time>pd.Timestamp('2025-03-31'):continue
                if all(abs(h[name].corr(h[p]))<.5 for p in picks):
                    picks.append(name);break
        meta.append([base,str(period),';'.join(picks)])
        if not picks:continue
        cov=h[picks].cov().values
        cov=.5*cov+.5*np.diag(cov.diagonal())+np.eye(len(picks))*1e-6
        edge=np.linalg.solve(cov,score[picks].values)
        for k,fraction in zip(weights,[0,.0625,.125,.25]):
            w=np.clip(edge*fraction,0,.5) if fraction else np.ones(len(picks))/len(picks)
            weights[k].loc[idx.to_period('Q')==period,picks]=w/max(w.sum(),1)
    all_weights.update({k+str(base):w for k,w in weights.items()})
weights=all_weights
pd.DataFrame(meta,columns=['selection_bp','quarter','selected']).to_csv(out/'selection.csv',index=False)
def portfolios(a):
    a=a.copy()
    for k,w in weights.items():
        sub=w.loc[a.index]
        assert sub.sum(axis=1).max()<=1.000001
        a[k]=(sub*a).sum(axis=1)
    return a
rows=[]
def report(a,mode,period):
    for k,r in a.items():
        r=r.dropna()
        if k in weights:r=r[r.index.year>=2023]
        if 'event_' in k:r=r[r.index<='2025-03-31']
        if r.empty:continue
        eq=(1+r).cumprod()
        dd=(eq/eq.cummax().clip(lower=1)-1).min()
        weeks=r.resample('W-FRI').sum()
        years=((r.index[-1]-r.index[0]).days+1)/365.25
        cg=eq.iloc[-1]**(1/years)-1
        rows.append([period,mode,k,len(r),r.ne(0).sum(),r.mean()*1e4,weeks.mean()*1e4,sum(weeks>=.01),len(weeks),sum(r>=.001),sum(r>=.01),sum(r<0),dd,cg,cg/-dd if dd else None,r.mean()*252/-dd if dd else None])
for fee,a in tapes.items():
    a=portfolios(a)
    a.to_csv(out/f'daily{fee}.csv')
    report(a.loc[:'2025'],fee,'history')
    report(a.loc['2026-02':],fee,'later')
for mode,data in quoted.items():
    a=pd.DataFrame(data)
    common=a.dropna()
    report(portfolios(common),mode,'quotes')
    portfolios(common).to_csv(out/f'{mode}.csv')
r=pd.DataFrame(rows,columns='period cost name days active dailyUSD weekUSD weeks100 weeks days10 days100 losses DD CAGR Calmar annual_DD'.split())
r.to_csv(out/'results.csv',index=False)
print(meta)
