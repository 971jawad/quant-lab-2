"""Daily book, contemporaneous exposure constraints and paired resampling."""
from engine import (ROOT,pd,sys,np,PERIODS,BLOCKS,panels,primary,news,baseline,selected,
                    decompose,net_bp)
from evaluate import summary,weights

FEES=[0,.5,1,2,4,8]
FAM=["base","fade","hold_15","hold_30","hold_120","lag_0","lag_5","model","wide","confirm",
    "surprise","v8","merged","protected","agree","reverse","reaction"]


def paired(w,sample):
    x=w.copy()
    terms=[("base",k) for k in ["fade","lag_0","lag_5","confirm","hold_15","hold_120","gold_direction",
           "no_XAG","no_EUR","no_USD","no_USB"]]+[("model",k) for k in ["wide","local","no_activity","ridge"]]
    terms+=[("merged","v8"),("protected","v8"),("surprise","reaction"),("surprise","reverse")]
    for i,j in terms:
        if i in w and j in w:x[i+"_minus_"+j]=w[i]-w[j]
    b=sample@x.values
    mu=x.mean().to_numpy()
    sd=b.std(axis=0).clip(1e-8)
    null=((b-mu)/sd).max(axis=1)
    low,high=np.quantile(b,[.025,.975],axis=0)
    return pd.DataFrame(dict(model=x.columns,meanUSD=mu,lower=low,upper=high,
        adjusted_p=(1+(null[:,None]>=mu/sd).sum(axis=0))/(len(null)+1)))


def assess(orders,period,start,end,family):
    days=pd.bdate_range(start,end)
    requests={k:v[v.date.between(start,end)].copy() for k,v in orders.items()}
    trs={k:selected(v) for k,v in requests.items()}
    counts=pd.DataFrame({k:t.groupby("date").size() for k,t in trs.items()}).reindex(days).fillna(0.)
    active=counts.resample("W-FRI").sum().gt(0)
    sample=weights(len(active),seed=1011)
    scores=[];boot=[];times=[]
    for fee in FEES:
        daily=pd.DataFrame({k:net_bp(t.side,t.raw_bp,fee).groupby(t.date).sum() for k,t in trs.items()})
        daily=daily.reindex(days).fillna(0.)
        w=daily.resample("W-FRI").sum()
        stats=summary(daily,active,start,end)
        stats["trades"]=counts.sum().astype(int)
        stats["gross_bp"]=[(t.side*t.raw_bp).mean() for t in trs.values()]
        stats["net_bp"]=stats.totalUSD/stats.trades.replace(0,np.nan)
        stats["skipped"]=[int((~v.available).sum()) for v in requests.values()]
        stats["overlap"]=[int(v.available.sum()-len(trs[k])) for k,v in requests.items()]
        stats["gaps"]=[t.gap.sum() for t in trs.values()]
        stats["profitable_days"]=daily.gt(0).sum()
        stats["day10"]=daily.ge(10).sum()
        if fee==2:
            print(period,family)
            print(stats.loc[[k for k in FAM if k in w],["trades","gross_bp","net_bp","meanUSD","medianUSD",
                       "minus_best3","weekly100","lost","gaps"]].round(2).to_string())
        meta=dict(period=period,family=family,fee=fee)
        scores.append(stats.rename_axis("model").reset_index().assign(**meta))
        boot.append(paired(w,sample).assign(**meta))
        times.append(w.rename_axis("friday").reset_index().assign(**meta))
    t=pd.concat([trs[k].assign(model=k,family=family,period=period) for k in FAM if k in trs],ignore_index=True)
    return dict(stats=pd.concat(scores),bootstrap=pd.concat(boot),weekly=pd.concat(times),trades=t)


def run(block):
    a,prices,s=panels(block)
    choices,ml,folds=primary(a,prices,BLOCKS[block][2])
    folds.to_csv(ROOT/f"{block}_folds.csv",index=False)
    ml.to_parquet(ROOT/f"{block}_forecasts.parquet")
    event=news(a,prices)
    sets=[]
    diagnostics=[]
    for period in (["transfer"] if block=="transfer" else ["early","bridge","development","recent"]):
        start,end=PERIODS[period]
        orders=choices.copy()
        if period in ["early","development","recent"]:
            ref=baseline("earlier" if period=="early" else period,choices)
            orders.update(ref)
        sets.append(assess(orders,period,start,end,"cross"))
        if period!="recent":
            sets.append(assess(event,period,start,min("2025-03-31",end),"event"))
        diagnostics.append(decompose(a["base"],s,start,end).assign(period=period))
    pd.concat(diagnostics).to_csv(ROOT/f"{block}_decomposition.csv",index=False)
    for k in sets[0]:
        pd.concat([r[k] for r in sets],ignore_index=True).to_csv(ROOT/f"{block}_{k}.csv",index=False)

if __name__=="__main__":run(sys.argv[1])
