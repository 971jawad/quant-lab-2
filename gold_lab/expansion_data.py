"""New York session inputs. No signal uses an unfinished bar."""
from pathlib import Path
import numpy as np
import pandas as pd
from sklearn.tree import DecisionTreeRegressor
from sklearn.ensemble import GradientBoostingClassifier, GradientBoostingRegressor

CLOCKS = [240, 505, 515, 525, 630, 780]
OUT = Path('expansion')
ZONE = 'America/New_York'

def stamp(days, minute):
    return (days + pd.Timedelta(minutes=minute)).tz_localize(ZONE).tz_convert('UTC')

def read_pair(root, extension=None):
    def read(symbol):
        files = sorted(Path(root).glob('OANDA_'+symbol+'*.parquet'))
        assert len(files)==105
        if extension:
            latest = sorted(Path(extension).glob('OANDA_'+symbol+'*.parquet'))
            assert len(latest)==3
            files += latest
        fields = ['time','open','close'] + (['high','low'] if symbol=='XAU' else [])
        df = pd.concat(pd.read_parquet(f,columns=fields) for f in files)
        df.index = pd.to_datetime(df.pop('time'),unit='s',utc=True)
        assert df.index.is_unique and df.index.is_monotonic_increasing
        assert (df>0).all().all()
        return df
    return read('XAU'),read('XAG')

def macro(days,k):
    s = pd.read_csv('../data/external/'+k+'.csv', index_col=0, parse_dates=True).iloc[:,0].dropna()
    return s.diff().reindex(days-pd.Timedelta(days=7),method='ffill').values

def prepare(g):
    c = g.close
    h = g.high
    l = g.low
    r = c.pct_change()
    return pd.DataFrame(dict(vol=r.rolling(60).std(),burst=r.rolling(10).std(),
        hi=h.rolling(60).max(),lo=l.rolling(60).min(),
        range15=h.rolling(15).max()-l.rolling(15).min(),
        path=r.abs().rolling(60).sum(),future_vol=r.rolling(90).std().shift(-90)),index=c.index)

def signals(g,s,prepared,days,m):
    def op(offset,asset=g):
        return asset.open.reindex(stamp(days,m+offset)).values
    def cl(offset,asset=g):
        return asset.close.reindex(stamp(days,m+offset)).values
    close = cl(-1)
    st = prepared.reindex(stamp(days,m-1)).set_axis(days)
    f = pd.DataFrame(index=days)
    f['fast']=close/op(-15)-1
    f['slow']=close/op(-120)-1
    f['silver']=f.slow-(cl(-1,s)/op(-120,s)-1)
    f['vol']=st.vol
    f['dollar']=macro(days,'DTWEXBGS')
    f['yield']=macro(days,'DGS10')
    f['speed']=f.fast/(f.vol*np.sqrt(15)+1e-8)
    f['accel']=f.fast-f.slow/8
    price=f.drop(columns=['dollar','yield'])
    extra=price.assign(burst=st.burst/(st.vol+1e-8),efficiency=(close/op(-60)-1)/(st.path+1e-8),
        location=(close-st.lo)/(st.hi-st.lo+1e-8),impulse=close/op(-5)-1)
    threshold=f.vol.rolling(60,min_periods=30).quantile(.75).shift()
    expansion=f.vol>threshold
    # Only future columns are training labels, with a annual training cutoff.
    y=pd.Series(g.open.reindex(stamp(days,m+91),method='bfill').values/op(1)-1,index=days)
    quality=extra.notna().all(axis=1)&(st.hi>st.lo)
    risk=(st.range15/close*1.5).clip(.0025,.008)
    # Relative forward volatility against the lagged same-clock distribution.
    future_high=st.future_vol>st.future_vol.rolling(60,min_periods=30).quantile(.75).shift()
    output=pd.DataFrame(0.,index=days,columns=['v5','nomacro','persist','move','positive','negative','momentum','fade','early'])
    probabilities=pd.Series(np.nan,index=days)
    for year in range(2021,days.year.max()+1):
        train=(days.year<year)&y.notna()
        test=days.year==year
        for label,frame in [('v5',f),('nomacro',price)]:
            ok=frame.notna().all(axis=1)&expansion
            fit=train&ok
            use=test&ok
            if fit.sum()<60 or not use.any(): continue
            tree=DecisionTreeRegressor(max_depth=2,min_samples_leaf=30,random_state=17)
            tree.fit(frame[fit],y[fit].clip(-.02,.02))
            score=tree.predict(frame[use])
            output.loc[use,label]=np.sign(score)*(np.abs(score)>.0008)
        fit=train&quality&st.future_vol.notna()
        use=test&quality
        if not use.any():continue
        params=dict(max_depth=2,n_estimators=40,min_samples_leaf=35,learning_rate=.055,random_state=17)
        prob=GradientBoostingClassifier(**params).fit(extra[fit],future_high[fit])
        probabilities.loc[use]=prob.predict_proba(extra[use])[:,1]
        # Fit upside and downside partial means separately.
        for sign,key in [(1,'positive'),(-1,'negative')]:
            est=GradientBoostingRegressor(**params).fit(extra[fit],(sign*y[fit]).clip(0,.02))
            output.loc[use,key]=est.predict(extra[use])
    direction=output.positive-output.negative
    output['move']=np.sign(direction)*(direction.abs()>.0004)
    persists=probabilities.ge(.35)
    output['positive']=((output['move']>0)&persists).astype(float)
    output['negative']=-((output['move']<0)&persists).astype(float)
    output['persist']=output.nomacro*persists
    output['early']=output['move']*persists*(~expansion)
    output['momentum']=np.sign(price.fast.fillna(0))*persists
    output['fade']=-output['momentum']
    output.loc[days>'2026-11-06','v5']=0
    # No comparison of the 2026 synthetic "later" period during discovery.
    evidence=pd.DataFrame(dict(probability=probabilities,actual=future_high,already_high=expansion,
                               width=risk,expansion_score=direction),index=days)
    return output,evidence
