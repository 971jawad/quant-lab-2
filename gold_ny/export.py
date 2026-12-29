"""One-time export of V11-V13 final fitted functions. No serialized Python objects."""
from model import ROOT,json,VARS,BASE,IV,EXIT,np
import pandas as pd
from sklearn.tree import DecisionTreeRegressor
from sklearn.ensemble import GradientBoostingRegressor,HistGradientBoostingRegressor
from sklearn.linear_model import Ridge
from sklearn.preprocessing import StandardScaler
LAB=ROOT.parent/'gold_lab'
def source(file):return pd.read_parquet(LAB/(file+'.parquet'))

def tree(t,cols,i=0):
    if t.children_left[i]<0:return float(t.value[i,0,0])
    return [cols[t.feature[i]],float(t.threshold[i]),tree(t,cols,t.children_left[i]),tree(t,cols,t.children_right[i])]

def hist(nodes,i=0):
    n=nodes[i]
    if n['is_leaf']:return float(n['value'])
    return [int(n['feature_idx']),float(n['num_threshold']),hist(nodes,n['left']),hist(nodes,n['right'])]

def fits(k):
    q=pd.Timestamp('2026-07-01')
    stop=q-pd.Timedelta(days=7)
    panel=source('refinement/panel') if k=='sizing' else source('frontier/opportunities').join(source('frontier/context2_0'),on='date')
    a=panel[(panel.slot=='core')&(panel.date<stop)&(panel.settled<stop.tz_localize('UTC'))]
    rows=[]
    for n in [None,5 if k=='sizing' else 3]:
        t=a if not n else a[a.date>=q-pd.DateOffset(years=n)]
        keys=BASE if k=='sizing' else IV
        x=t[keys].values
        assert np.isfinite(x).all()
        model=dict(keys=keys,count=len(t),last=str(t.date.max().date()))
        if k=='sizing':
            y=(t.target/t.scale).clip(-2,2).values
            norm=StandardScaler().fit(x)
            z=norm.transform(x).clip(-4,4)
            reg=Ridge(alpha=.6*len(x)).fit(z,y)
            boost=GradientBoostingRegressor(n_estimators=24,learning_rate=.035,max_depth=2,min_samples_leaf=max(20,len(x)//12),random_state=1701).fit(z,y)
            model.update(bound=4,coef=reg.coef_.tolist(),intercept=reg.intercept_,center=norm.mean_.tolist(),std=norm.scale_.tolist(),
                         trees=[tree(u[0].tree_,list(range(len(keys)))) for u in boost.estimators_],
                         rate=.035,bias=float(boost.init_.constant_[0,0]))
        else:
            y=((t.target-t.prior)/t.scale).clip(-2,2).values
            mu=x.mean(0);std=x.std(0).clip(.05)
            z=((x-mu)/std).clip(-3.,3.)
            coef=np.linalg.solve(z.T@z+.75*len(z)*np.eye(3),z.T@y)
            model.update(bound=3,center=mu.tolist(),std=std.tolist(),coef=coef.tolist(),intercept=0.)
        rows.append(model)
    return rows

def build():
    cut=pd.Timestamp('2026-01-01',tz='UTC')
    a=source('attribution/inputs')
    train=a[(a.origin==2021)&(a.settled<cut)&(a.x120<cut)]
    assert len(train)==490
    trees=[]
    for j in range(1,256):
        cols=[i for i in range(8) if (1<<i)&j]
        t=DecisionTreeRegressor(max_depth=2,min_samples_leaf=30,random_state=17)
        t.fit(train[VARS].values[:,cols],train.target.clip(-.02,.02).values)
        trees.append(tree(t.tree_,cols))
    a=source('continuation/main_marks')
    t=a[(a.settled<cut)&a.still_open&(a.date.dt.year>=2023)&(a.date.dt.year<2026)]
    assert len(t)==5417
    y=t.target_bp.clip(*t.target_bp.quantile([.01,.99]).values)
    lo,hi=t[EXIT].quantile(.01),t[EXIT].quantile(.99)
    X=t[EXIT].clip(lo,hi,axis=1)
    b=HistGradientBoostingRegressor(max_leaf_nodes=4,max_iter=40,learning_rate=.04,min_samples_leaf=max(35,len(X)//20),
                                   l2_regularization=50,early_stopping=False,random_state=912).fit(X,y)
    x=X.fillna(X.median()).values
    norm=StandardScaler().fit(x)
    reg=Ridge(alpha=len(X)*.6).fit(norm.transform(x),y)
    exit_model=dict(keys=EXIT,lo=lo.tolist(),hi=hi.tolist(),center=norm.mean_.tolist(),std=norm.scale_.tolist(),
              coef=reg.coef_.tolist(),intercept=reg.intercept_,rate=1.,bias=float(b._baseline_prediction[0,0]),
              trees=[hist(r[0].nodes) for r in b._predictors])
    out=dict(version='gold-ny-1',direction=trees,sizing=fits('sizing'),overlay=fits('overlay'),exit=exit_model)
    (ROOT/'frozen.json').write_text(json.dumps(out,separators=(',',':'),allow_nan=False)+'\n')
if __name__=='__main__':build()
