"""Evaluate the full prespecified family. Every policy uses disjoint positions."""
from features import ROOT,np,pd,DATES,WINDOWS,DURATIONS,sys
from policies import net_bp,reserve
from evaluate import summary,weights

PREDICTORS=["forecast","linear","boost","no_silver","no_calendar","expanding"]
PRIMARY=["combined","hold","yearly","fixed240","extras","restricted","winners_only","drift"]
def load(block,name):
    return pd.read_parquet(ROOT/f"{block}_{name}.parquet")


def finalize(z):
    z=z.copy()
    z["raw_bp"]=(z.exit/z.entry-1)*10000
    z["net2"]=net_bp(z.side,z.raw_bp,2)
    z["actual_min"]=(z.exitUTC-z.entryUTC).dt.total_seconds()/60
    z["gap"]=z.first_gap.ge(0)&z.first_gap.le(z.hold)
    return z[["date","window","entryUTC","entry","exitUTC","exit","side","hold","actual_min","gap",
              "raw_bp","net2","signal"]].sort_values("entryUTC").reset_index(drop=True)


def manage(a,m,model="forecast",rule="both"):
    duration=pd.Series(240,index=a.index)
    signal=pd.Series(np.nan,index=a.index)
    if rule=="yearly":duration=a.yearly.copy()
    elif rule=="static":pass
    elif rule=="fixed90":duration[:]=90
    else:
        for h in range(90,240,30):
            rows=m[m.elapsed==h].set_index("entryUTC").reindex(a.entryUTC)
            move=rows["move"].to_numpy()*a.v5
            edge=rows[model].to_numpy()*a.v5
            stop=(move>0)&(edge < -2)
            if rule=="both":stop |= (move<=0)&(edge<0)
            if rule=="cut_losers":stop=move<=0
            if rule=="bank":stop=move>0
            take=stop&(duration==240)
            duration.loc[take]=h
            signal.loc[take]=edge[take]
    t=a[["date","entryUTC","entry","first_gap"]].copy()
    t["side"]=a.v5
    t["window"]="anchor"
    t["hold"]=duration
    t["signal"]=signal
    t["exitUTC"]=a.x240
    t["exit"]=a.px240
    for h in DURATIONS:
        use=duration.eq(h)
        t.loc[use,"exit"]=a.loc[use,f"px{h}"]
        t.loc[use,"exitUTC"]=a.loc[use,f"x{h}"]
    return finalize(t)


def trade(s,model="forecast",threshold=8,invert=False,drift=False):
    t=s.copy()
    t["signal"]=t[model]
    t["side"]=np.sign(t[model])*t[model].abs().ge(threshold)
    if invert:t["side"]*=-1
    if drift:t["side"]=t.window.map({"asia":1,"london":-1,"afternoon":1})
    t["exitUTC"]=t.settled
    return finalize(t[t.side.ne(0)])


def combine(*frames):
    t=pd.concat(frames,ignore_index=True).sort_values("entryUTC")
    assert not t.entryUTC.duplicated().any()
    return reserve(t).reset_index(drop=True)


def approved(extra):
    active=pd.Series(False,index=extra.index)
    logs=[]
    for year in sorted(extra.date.dt.year.unique()):
        cut=pd.Timestamp(f"{year}-01-01",tz="UTC")
        for w,frame in extra.groupby("window"):
            old=frame[frame.exitUTC<cut]
            weekly=old.groupby("date").net2.sum().resample("W-FRI").sum()
            value=weekly.sum()-weekly.clip(lower=0).nlargest(3).sum()
            enabled=len(old)>=30 and value>1e-8
            logs.append([year,w,len(old),old.exitUTC.max(),value,enabled])
            if enabled:active.loc[frame.index[frame.date.dt.year==year]]=True
    return extra[active],pd.DataFrame(logs,columns="year window n latest_exit trimmed_prior approved".split())


def policies(a,m,s):
    hold=manage(a,m)
    x=trade(s)
    chosen,log=approved(x)
    z=dict(yearly=manage(a,m,rule="yearly"),fixed240=manage(a,m,rule="static"),
           fixed90=manage(a,m,rule="fixed90"),hold=hold,winners_only=manage(a,m,rule="winners"),
           bank=manage(a,m,rule="bank"),cut_losers=manage(a,m,rule="cut_losers"),
           extras=combine(x),combined=combine(hold,x),restricted=combine(hold,chosen),
           drift=trade(s,drift=True),inverse=trade(s,invert=True))
    for name in [*PREDICTORS[1:],"no_path"]:
        z["hold_"+name]=manage(a,m,name)
        if name!="no_path":
            z["extra_"+name]=trade(s,name)
    for cut in [6,10]:
        z["extra_"+str(cut)]=trade(s,threshold=cut)
    for w in WINDOWS:
        single=x[x.window.eq(w)]
        z[w]=single
        z["with_"+w]=combine(hold,single)
        z["without_"+w]=combine(hold,x[x.window.ne(w)])
    return {k:combine(v) for k,v in z.items()},log


def resample(w,sample):
    paired=w.copy()
    for a,b in [("combined","yearly"),("combined","hold"),("hold","yearly"),("hold","fixed240"),
                ("hold","winners_only"),("hold","hold_no_path"),("hold","hold_no_silver"),
                ("hold","hold_no_calendar"),("extras","extra_no_silver"),("extras","extra_no_calendar"),
                ("extras","drift"),("combined","restricted")]+[("combined","without_"+k) for k in WINDOWS]:
        paired[a+"_minus_"+b]=w[a]-w[b]
    boot=sample@paired.values
    mu=paired.mean().values
    err=boot.std(axis=0).clip(1e-10)
    maximum=np.max((boot-mu)/err,axis=1)
    low,high=np.quantile(boot,[.025,.975],axis=0)
    adj=(1+(maximum[:,None]>=mu/err).sum(axis=0))/(1+len(boot))
    return pd.DataFrame(dict(meanUSD=mu,low=low,high=high,adjusted_p=adj,
               lower_than_goal=high<100),index=paired.columns).rename_axis("comparison").reset_index()


def evaluate(plans,period,start,end):
    dates=pd.bdate_range(start,end)
    selected={k:t[t.date.between(start,end)] for k,t in plans.items()}
    counts=pd.DataFrame({k:t.groupby("date").size() for k,t in selected.items()}).reindex(dates).fillna(0)
    active=counts.resample("W-FRI").sum().gt(0)
    sample=weights(len(active),seed=913)
    tab,intervals,ledger=[],[],[]
    for bp in [1,2,4,8]:
        by_day=pd.DataFrame({k:net_bp(t.side,t.raw_bp,bp).groupby(t.date).sum()
                               for k,t in selected.items()}).reindex(dates).fillna(0.)
        w=by_day.resample("W-FRI").sum()
        stats=summary(by_day,active,start,end)
        stats["trades"]=counts.sum().astype(int)
        stats["gaps"]=[t.gap.sum() for t in selected.values()]
        stats["q25"]=w.quantile(.25)
        stats["avg_shortfall"]=(100-w).clip(lower=0).mean()
        stats["fraction100"]=w.ge(100).mean()
        stats["days10"]=by_day.ge(10).sum()
        stats["grossUSD"]=[(t.side*t.raw_bp).sum() for t in selected.values()]
        stats["costsUSD"]=stats.grossUSD-stats.totalUSD
        stats["mean_active"]=w.where(active).mean()
        tab.append(stats.assign(period=period,bp=bp).rename_axis("policy").reset_index())
        intervals.append(resample(w,sample).assign(period=period,bp=bp))
        ledger.append(w.assign(period=period,bp=bp).rename_axis("friday").reset_index())
        if bp==2:
            report=stats.loc[PRIMARY+list(WINDOWS),["trades","meanUSD","medianUSD","minus_best3","weekly100","lost","gaps"]]
            print(period,report.round(2).to_string(),sep="\n")
    trades=pd.concat([selected[k].assign(period=period,policy=k) for k in PRIMARY+["fixed90"]],ignore_index=True)
    return {"stats":pd.concat(tab),"bootstrap":pd.concat(intervals),"weekly":pd.concat(ledger),"trades":trades}


def diagnostic(a,m,s,period,start,end):
    d=pd.bdate_range(start,end)
    f=a[a.date.between(start,end)]
    gross=f[[f"r{h}" for h in DURATIONS]]
    net=gross.mul(f.v5,axis=0)-2*(2+gross/10000)
    v=pd.DataFrame(dict(exit_only=net.max(axis=1).clip(lower=0),
                        direction_and_exit=(gross.abs()-2*(2+gross/10000)).max(axis=1).clip(lower=0)))
    w=v.groupby(f.date).sum().reindex(d,fill_value=0).resample("W-FRI").sum()
    ceiling=w.assign(period=period).rename_axis("friday").reset_index()
    rows=[]
    def analyze(x,kind,side):
        y=x.target_bp*side
        p=x.forecast*side
        if not len(x):return
        rows.append([kind,len(x),y.mean(),p.mean(),y.corr(p,method="spearman"),
                     (y*p>0).mean(),y[p<0].mean(),y[p>=0].mean(),y[p.abs()>=8].mean()])
    m=m[m.date.between(start,end)&m.still_open]
    for h,t in m.groupby("elapsed"):
        analyze(t,f"anchor_{h}",t.v5)
        winners=t[t["move"]*t.v5>0]
        analyze(winners,f"winners_{h}",winners.v5)
    for kind,t in s[s.date.between(start,end)].groupby("window"):
        analyze(t,kind,1)
    return {"hindsight":ceiling,"quality":pd.DataFrame(rows,columns=
          "sample n gross forecast rank_corr hit realized_negative_call realized_positive_call realized_abs_score8".split()).assign(period=period)}


def run(name):
    a=load(name,"anchor")
    m=load(name,"scores")
    s=load(name,"sessions")
    plans,selection=policies(a,m,s)
    selection.to_csv(ROOT/f"{name}_eligibility.csv",index=False)
    for period in (["development","recent"] if name=="main" else [name]):
        start,end=DATES[period]
        results=evaluate(plans,period,start,end)
        results.update(diagnostic(a,m,s,period,start,end))
        for key,result in results.items():
            result.to_csv(ROOT/f"{period}_{key}.csv",index=False)


if __name__=="__main__":
    for name in sys.argv[1:]:run(name)
