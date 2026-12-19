"""One rolling or expanding fit per calendar year. Every label matures before fitting."""
from features import (ROOT,sys,Path,np,pd,build,FEATURES,BASE,SILVER,CAL,WINDOWS,PATH)
from sklearn.linear_model import Ridge
from sklearn.ensemble import HistGradientBoostingRegressor
from sklearn.impute import SimpleImputer
from sklearn.preprocessing import StandardScaler
from sklearn.pipeline import make_pipeline

SETTINGS={"earlier":("2010-01-01","2017-12-31",2013),
          "main":("2018-01-01","2026-11-06",2021),
          "transfer":("2006-03-01","2009-12-31",2009)}


def predict(train,test,cols):
    y=train.target_bp.clip(*train.target_bp.quantile([.01,.99]).values)
    lo,hi=train[cols].quantile(.01),train[cols].quantile(.99)
    X=train[cols].clip(lo,hi,axis=1)
    Z=test[cols].clip(lo,hi,axis=1)
    reg=make_pipeline(SimpleImputer(strategy="median"),StandardScaler(),Ridge(alpha=len(X)*.6))
    tree=HistGradientBoostingRegressor(max_leaf_nodes=4,max_iter=40,learning_rate=.04,
           min_samples_leaf=max(35,len(X)//20),l2_regularization=50,early_stopping=False,random_state=912)
    return reg.fit(X,y).predict(Z),tree.fit(X,y).predict(Z)


def fit(a,first,kind):
    result=[]
    audit=[]
    cols=FEATURES if kind=="anchor" else BASE
    years=a.date.dt.year
    for year in range(first,years.max()+1):
        cut=pd.Timestamp(f"{year}-01-01",tz="UTC")
        test=a[years==year].copy()
        if kind=="anchor":
            test=test.loc[test.v5.ne(0)]
        if test.empty:continue
        usable=a.settled.lt(cut)&years.lt(year)
        if kind=="anchor":usable &= a.still_open
        prev=a[usable]
        train=prev[prev.date.dt.year>=year-3]
        assert train.settled.max()<cut<=test.decision.min()
        audit.append([kind,year,len(train),len(prev),train.settled.max(),test.decision.min(),len(test)])
        test["linear"],test["boost"]=predict(train,test,cols)
        test["forecast"]=(test.linear+test.boost)/2
        test["expanding"]=np.mean(predict(prev,test,cols),axis=0)
        for name,omitted in [("no_silver",SILVER),("no_calendar",CAL)]:
            reduced=[c for c in cols if c.removeprefix("orig_") not in omitted]
            test[name]=np.mean(predict(train,test,reduced),axis=0)
        if kind=="anchor":
            reduced=[c for c in cols if c not in PATH[1:]]
            test["no_path"]=np.mean(predict(train,test,reduced),axis=0)
        result.append(test)
    return pd.concat(result,ignore_index=True),audit


def main(root,block):
    start,end,first=SETTINGS[block]
    print("Preparing",block,flush=True)
    anchor,marks,sessions=build(root,start,end,first,block=="transfer")
    anchor.to_parquet(ROOT/f"{block}_anchor.parquet",index=False)
    for name,table in [("marks",marks),("inputs",sessions)]:
        table.to_parquet(ROOT/f"{block}_{name}.parquet",index=False)
    selected,rows=fit(marks,first,"anchor")
    selected.to_parquet(ROOT/f"{block}_scores.parquet",index=False)
    windows=[]
    for name in WINDOWS:
        z,log=fit(sessions[sessions.window==name],first,name)
        windows.append(z)
        rows.extend(log)
    pd.concat(windows,ignore_index=True).to_parquet(ROOT/f"{block}_sessions.parquet",index=False)
    pd.DataFrame(rows,columns="window year rolling_n expanding_n last_outcome first_decision test_rows".split()).to_csv(ROOT/f"{block}_folds.csv",index=False)
    print("Done",block,len(anchor),len(selected),flush=True)


if __name__=="__main__":
    for name in sys.argv[2:]:main(Path(sys.argv[1]),name)
