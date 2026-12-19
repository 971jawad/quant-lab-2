"""Paired weekly comparisons, cost sensitivity and trade ledger."""
from itertools import combinations
from sklearn.metrics import roc_auc_score
from policies import (H, ROOT, np, pd, BREAKS, REFERENCE, breaks, clocks, execute, net_bp)

FEES = [1,2,4,8]


def complete(weeks,start,end):
    return ((weeks - pd.Timedelta(days=4) >= pd.Timestamp(start)) &
            (weeks <= pd.Timestamp(end)))


def summary(daily, active, start, end):
    weekly = daily.resample("W-FRI").sum()
    wk = weekly[complete(weekly.index,start,end)]
    positive = (weekly>0).sum().clip(upper=3)
    ex = weekly.sum()-np.sort(weekly.clip(lower=0), axis=0)[-3:].sum(axis=0)
    eq = (1+daily/10000).cumprod()
    dd = 1-(eq/eq.cummax().clip(lower=1)).min()
    years = ((pd.Timestamp(end)-pd.Timestamp(start)).days+1)/365.25
    growth = eq.iloc[-1]**(1/years)-1
    annual = daily.mean()*252/10000
    return pd.DataFrame(dict(weeks=len(weekly),meanUSD=weekly.mean(),medianUSD=weekly.median(),
        totalUSD=weekly.sum(),won=(weekly>0).sum(),lost=(weekly<0).sum(),
        idle=(~active).sum(),flat=weekly.eq(0).sum(),
        weekly100=(weekly>=100).sum(),weekly1000=(weekly>=1000).sum(),
        in_band=((weekly>=100)&(weekly<=1000)).sum(),
        best=weekly.max(),worst=weekly.min(),minus_best3=ex/(len(weekly)-positive),
        complete_weeks=len(wk),complete_mean=wk.mean(),complete_median=wk.median(),
        complete100=wk.ge(100).sum(),complete1000=wk.ge(1000).sum(),
        maxDD=dd,CAGR=growth,annual=annual,calmar=growth/dd.replace(0,np.nan),
        annual_over_DD=annual/dd.replace(0,np.nan)))


def weights(n, seed=815, count=5000):
    starts = np.random.default_rng(seed).integers(n,size=(count,(n+3)//4,1))
    selections = (starts+np.arange(4)).reshape(count,-1)[:,:n] % n
    return np.array([np.bincount(i,minlength=n) for i in selections])/n


def bootstrap(w, wts, family):
    w = w.copy()
    for col in list(w):
        if col != "adaptive":
            w["adaptive_minus_"+col] = w.adaptive-w[col]
    if family in ("reference","grid"):
        w["timing_at_0845"] = w.v5_adaptive-w.v5
        w["adding_windows"] = w.adaptive-w.v5_adaptive
        w["approval_effect"] = w.approved-w.adaptive
    if family == "ranks":
        for short in [15,30,60,90]:
            w[f"local_120_minus_match_{short}"] = w.local_120-w[f"window_match_{short}"]
    if family in ("reference","grid"):
        w["120_minus_90_at_0845"] = w.v5_120-w.v5
    if family == "timing":
        w["yearly_minus_90"] = w.yearly-w.hold_90
        w["240_minus_90"] = w.hold_240-w.hold_90
    if family == "segments":
        w["other_windows"] = w.all_windows-w.adaptive
    boot = wts@w.to_numpy()
    mean = w.mean().to_numpy()
    se = boot.std(axis=0).clip(1e-10)
    null = np.max((boot-mean)/se,axis=1)
    lo,hi = np.quantile(boot,[.025,.975],axis=0)
    return pd.DataFrame(dict(meanUSD=mean,low=lo,high=hi,
        adjusted_p=(1+(null[:,None]>=mean/se).sum(axis=0))/(len(wts)+1)),index=w.columns)


def score(family, a, plans, periods):
    trades = {k:execute(a,req) for k,req in plans.items()}
    stats, ledger, boot, pnl, pairs, durations = [], [], [], [], [], []
    for period,start,end in periods:
        days = pd.bdate_range(start,end)
        subset = {k:t[t.date.between(start,end)] for k,t in trades.items()}
        count = pd.DataFrame({k:v.groupby("date").size() for k,v in subset.items()}).reindex(days).fillna(0)
        active = count.resample("W-FRI").sum().gt(0)
        wk_weights = weights(len(active))
        slots = [k for k in plans if k.startswith("slot_")]
        save = ["adaptive","v5_adaptive","approved","v5","v7","v5_120","local_120"]
        if family=="timing":
            save = list(subset)
        elif family=="segments":
            save += ["all_windows"]+[f"from_{m}" for m in range(0,240,30) if m!=90]
        for name in save:
            if name not in subset:
                continue
            t = subset[name].copy()
            t["period"],t["family"],t["policy"] = period,family,name
            ledger.append(t)
            for h in sorted(set(H) | set(t.hold_min.unique())):
                z = t[t.hold_min==h]
                durations.append([family,period,name,h,len(z),z.net2.sum(),z.net2.mean()])
        for fee in FEES:
            daily = pd.DataFrame({k:net_bp(t.side,t.raw_bp,fee).groupby(t.date).sum()
                         for k,t in subset.items()}).reindex(days).fillna(0.)
            weekly = daily.resample("W-FRI").sum()
            context = dict(family=family,period=period,bp=fee)
            table = summary(daily,active,start,end)
            table["trades"] = count.sum().astype(int)
            table["gaps"] = [int(t.gap.sum()) for t in subset.values()]
            table["blocked"] = [plans[k].date.between(start,end).sum()-len(t) for k,t in subset.items()]
            stats.append(table.assign(**context))
            boot.append(bootstrap(weekly,wk_weights,family).assign(**context))
            pnl.append(weekly.assign(complete=complete(weekly.index,start,end),**context))
            if fee==2:
                for x,y in combinations(slots,2):
                    both = active[x] & active[y]
                    pairs.append([family,period,x,y,both.sum(),weekly[x].corr(weekly[y]),
                       weekly.loc[both,x].corr(weekly.loc[both,y]) if both.sum()>=3 else np.nan])
                names = (["adaptive","same_calls_60","v7","anchored"] if family in ("breaks","ranks")
                         else ["adaptive","fixed_90","approved","v5","v5_adaptive"])
                print(family,period)
                print(table.loc[[k for k in names+slots if k in table.index], ["trades","meanUSD","medianUSD","lost","idle","weekly100",
                                             "weekly1000","minus_best3","blocked"]].round(2).to_string())
    return dict(stats=pd.concat(stats).rename_axis("policy").reset_index(),
                bootstrap=pd.concat(boot).rename_axis("comparison").reset_index(),
                weekly=pd.concat(pnl).rename_axis("friday").reset_index(),
                trades=pd.concat(ledger,ignore_index=True),
                correlations=pd.DataFrame(pairs,columns="family period a b both_active corr corr_active".split()),
                durations=pd.DataFrame(durations,columns="family period policy minutes trades netUSD perTrade".split()))


def skill(a):
    rows, diag, intervals = [],[],[]
    for period,start,end in BREAKS:
        b = a[a.date.between(start,end)]
        weeks = pd.bdate_range(start,end)
        wts = weights(len(pd.Series(0,index=weeks).resample("W-FRI").sum()))
        for h in H:
            real = b[f"r{h}"]
            magnitude = real.abs()
            est = b[f"mag{h}"]
            baseline = b[f"base{h}"]
            signed = b[f"edge{h}"]
            hi = est >= est.quantile(.8)
            lo = est <= est.quantile(.2)
            actual_edge = real*np.sign(signed)
            correct = actual_edge>0
            continuation = real*b.break_side>0
            err = (magnitude-est).abs()
            naive = (magnitude-baseline).abs()
            rows.append([period,h,len(b),magnitude.mean(),est.mean(),err.mean(),naive.mean(),
                np.sqrt(((magnitude-est)**2).mean()),np.sqrt(((magnitude-baseline)**2).mean()),
                est.corr(magnitude,method="spearman"),magnitude[hi].mean(),magnitude[lo].mean(),
                roc_auc_score(continuation,b[f"p{h}"]),correct.mean(),correct[hi].mean(),
                actual_edge[hi].mean(),(magnitude[hi]>4).mean()])
            # Bootstrap the ratio of sums, keeping all untraded weeks in the sample.
            n = pd.DataFrame(dict(n=1,high=hi.astype(int),low=lo.astype(int),top=magnitude*hi,
                    bottom=magnitude*lo,delta=naive-err,direction=actual_edge*hi,hit=correct*hi))
            weekly = n.groupby(b.date).sum().reindex(weeks,fill_value=0).resample("W-FRI").sum()
            m = pd.DataFrame(wts@weekly.values,columns=n.columns)
            for name,val in {"MAE_improvement":m.delta/m.n,"top_minus_bottom_bp":m.top/m.high-m.bottom/m.low,
                             "top_gross_bp":m.direction/m.high,"top_hit_rate":m.hit/m.high}.items():
                intervals.append([period,h,name,*val.quantile([.025,.975])])
            # Impossible foreknowledge at a fixed duration. Ignore occupancy for an upper bound.
            net = (magnitude - 2*(2+real/10000)).clip(lower=0)
            w = net.groupby(b.date).sum().reindex(weeks,fill_value=0).resample("W-FRI").sum()
            diag.append([period,h,w.mean(),w.median(),w.ge(100).sum(),w.ge(1000).sum(),len(w)])
    pd.DataFrame(rows,columns=("period minutes n realized forecast MAE prior_MAE RMSE prior_RMSE rank_corr "
        "top20 bottom20 sign_AUC hit top_hit top_gross_bp top_above_4bp").split()).to_csv(ROOT/"quality.csv",index=False)
    pd.DataFrame(intervals,columns="period minutes metric low high".split()).to_csv(ROOT/"quality_intervals.csv",index=False)
    pd.DataFrame(diag,columns="period minutes impossible_mean impossible_median ge100 ge1000 weeks".split()).to_csv(ROOT/"hindsight_only.csv",index=False)


if __name__ == "__main__":
    a = pd.read_parquet(ROOT/"breaks.parquet")
    b = pd.read_parquet(ROOT/"reference.parquet")
    skill(a)
    first = score("breaks",a,breaks(a),BREAKS)
    second = score("reference",b,clocks(b),REFERENCE)
    for name in first:
        pd.concat([first[name],second[name]],ignore_index=True).to_csv(ROOT/f"{name}.csv",index=False)
