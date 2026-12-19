"""Join boundary weeks once. Stratify four-week blocks over disjoint historical panels."""
from engine import ROOT,np,pd,net_bp,PERIODS
from evaluate import weights
from score import FEES


def series():
    all_sets={}
    for family,prefix in [("cross",""),("repricing","bls_"),("shorts","short_")]:
        files=[ROOT/"short_weekly.csv"] if family=="shorts" else [ROOT/f"{b}_{prefix}weekly.csv" for b in ["standard","transfer"]]
        x=pd.concat(pd.read_csv(p,parse_dates=["friday"]) for p in files)
        x=x[x.family==family].drop(columns=["family","period"])
        x=x.drop(columns=["merged","protected","v8"],errors="ignore")
        x=x.dropna(axis=1,how="all")
        assert not x.isna().any().any()
        w=x.groupby(["fee","friday"]).sum()
        w.columns=[family+"_"+key for key in w]
        all_sets[family]=w
    weeks=pd.concat(all_sets.values(),axis=1)
    assert not weeks.isna().any().any()
    limits=pd.read_csv(ROOT/"limit_trades.csv",parse_dates=["date"])
    additions=[]
    for fee in FEES:
        g=limits.copy()
        g["ret"]=net_bp(g.side,g.raw_bp,fee).fillna(0)
        x=g.pivot(index="date",columns="model",values="ret")
        w=x.resample("W-FRI").sum().reindex(weeks.loc[fee].index,fill_value=0)
        w.columns=["execution_"+c for c in w]
        additions.append(w.rename_axis("friday").reset_index().assign(fee=fee))
    return weeks.join(pd.concat(additions).set_index(["fee","friday"]))


def analyze(w):
    rows=[]
    for cost in FEES:
        x=w.loc[cost].sort_index()
        n=len(x)
        pre=(x.index<"2012").sum()
        assert n==len(x.index.unique())
        mat=np.hstack([pre/n*weights(pre,1061),(n-pre)/n*weights(n-pre,1062)])
        for c in ["execution_limit_2","execution_limit_4","execution_limit_8","execution_late"]:
            x[c+"_effect"]=x[c]-x.execution_market
        mu=x.mean().values
        bt=mat@x.values
        sd=bt.std(axis=0).clip(1e-9)
        mx=np.max((bt-mu)/sd,axis=1)
        lo,hi=np.quantile(bt,[.025,.975],axis=0)
        r=pd.DataFrame(dict(model=x.columns,fee=cost,weeks=n,meanUSD=mu,low=lo,high=hi,
            adjusted_p=(1+(mx[:,None]>=mu/sd).sum(axis=0))/5001,medianUSD=x.median().values,
            total=x.sum().values,minus_best3=(x.sum().values-np.sort(x.clip(lower=0),axis=0)[-3:].sum(axis=0))/
            (n-(x>0).sum().clip(upper=3).values),worst=x.min().values,best=x.max().values,
            lost=x.lt(0).sum().values,won=x.gt(0).sum().values,flat=x.eq(0).sum().values,
            weekly100=x.ge(100).sum().values,weekly1000=x.ge(1000).sum().values))
        rows.append(r)
    return pd.concat(rows,ignore_index=True)


if __name__=="__main__":
    w=series()
    w.to_csv(ROOT/"pooled_weekly.csv")
    result=analyze(w)
    result.to_csv(ROOT/"pooled.csv",index=False)
    print(result[(result.fee==2)&result.model.isin(["cross_base","repricing_base","shorts_all_shorts",
          "shorts_base","execution_market","execution_limit_4","execution_limit_4_effect"])].round(3).to_string(index=False))
