"""Secondary clock discovery and conditional short attribution."""
from features import (ROOT,sys,np,pd,NY,clock,read,VARS,prepare,inputs,label,Path,DATES)
from train import SETTINGS
from primary import load,manage,combine,finalize,net_bp
from evaluate import summary,weights

# New York decision times in minutes from midnight. Evening belongs to next business date.
BLOCKS={"Asia":(-270,120),"Europe":(150,510),"Morning":(525,765),"PM":(780,960)}
N=5000


def panels(root,block):
    start,end,first=SETTINGS[block]
    g,s=read(root,start,end,block=="transfer")
    days=pd.bdate_range(start,end)
    f=inputs(g,s,days,525,prepare(g)[["vol","range15"]])
    f["last"]=g.close.reindex(clock(days,NY,524)).values
    f["bull"]=f["last"]>f["last"].shift().rolling(200,min_periods=175).mean()
    high=f[f.expansion].dropna(subset=VARS)
    candidates=label(high,g.open,[240])
    candidates=candidates[candidates.date.dt.year>=first]
    candidates.to_parquet(ROOT/f"{block}_eligible.parquet",index=False)
    frames=[]
    for region,(begin,finish) in BLOCKS.items():
        for m in range(begin,finish,30):
            lengths=[h for h in [60,90,120,150,180,210,240] if m+h<=finish]
            if not lengths:continue
            decision=clock(days,NY,m)
            valid=g.close.reindex(decision-pd.Timedelta(minutes=1)).notna().to_numpy()
            a=pd.DataFrame(dict(date=days,window=region,minute=m,entryUTC=decision+pd.Timedelta(minutes=1)))
            z=label(a[valid],g.open,lengths)
            for h in lengths:
                part=z[["date","window","minute","entryUTC","entry","first_gap"]].copy()
                part["hold"]=h
                part["exitUTC"]=z[f"x{h}"]
                part["exit"]=z[f"px{h}"]
                part["raw_bp"]=z[f"r{h}"]
                frames.append(part)
    pd.concat(frames,ignore_index=True).to_parquet(ROOT/f"{block}_grid.parquet",index=False)


def choose(q,first):
    audit=[]
    selected={"walk":[],"unrestricted":[]}
    for year in range(first,q.date.dt.year.max()+1):
        cut=pd.Timestamp(f"{year}-01-01",tz="UTC")
        # Include only prior trading dates, including for Sunday evening entries.
        training=q[(q.date.dt.year>=year-3)&(q.date.dt.year<year)&
                   (q.exitUTC<cut-pd.Timedelta(days=1))]
        test=q[q.date.dt.year==year]
        assert training.exitUTC.max()<test.entryUTC.min()
        for region in BLOCKS:
            hist=training[training.window==region]
            r=hist.pivot(index="date",columns=["minute","hold"],values="raw_bp")
            size=r.count()
            r=r.reindex(pd.bdate_range(f"{year-3}-01-01",f"{year-1}-12-31"))
            scores=[]
            for side in [1,-1]:
                val=net_bp(side,r,2).fillna(0)
                weeks=val.resample("W-FRI").sum()
                floor=weeks.mean()-1.645*weeks.sem()
                robust=weeks.sum()-np.sort(weeks.clip(lower=0),axis=0)[-3:].sum(axis=0)
                agree=(val.groupby(val.index.year).sum()>0).sum()
                frame=pd.DataFrame(dict(n=size,side=side,meanUSD=weeks.mean(),floor=floor,
                                       trimmed=robust,positive_years=agree))
                frame["allowed"]=(size>=400)&(floor>0)&(robust>0)&(agree>=2)
                scores.append(frame.reset_index())
            table=pd.concat(scores,ignore_index=True)
            table["selection"]="none"
            for k,col in [("unrestricted","meanUSD"),("walk","floor")]:
                ok=table if k=="unrestricted" else table[table.allowed]
                if ok.empty:continue
                idx=ok[col].idxmax()
                table.loc[idx,"selection"]=k if table.loc[idx,"selection"]=="none" else "both"
                pick=table.loc[idx]
                orders=test[(test.window==region)&test.minute.eq(pick.minute)&test.hold.eq(pick.hold)]
                selected[k].append(finalize(orders.assign(side=pick.side,signal=pick[col])))
            audit.append(table.assign(year=year,window=region))
    return {k:combine(*frames) if len(frames) else selected["unrestricted"][0].iloc[:0].copy()
            for k,frames in selected.items()},pd.concat(audit,ignore_index=True)


def build_rules(block):
    a=load(block,"anchor")
    eligible=load(block,"eligible")
    base=manage(a,None,rule="static")
    base["signal"]=base.side
    short=base[base.side<0].copy()
    bull=base.entryUTC.map(eligible.set_index("entryUTC").bull)
    assert bull.notna().all()
    sell=eligible.assign(side=-1.,exit=eligible.px240,exitUTC=eligible.x240,
                         hold=240,signal=-1.,window="anchor")
    sell=finalize(sell)
    always_short=base.assign(side=-1.,net2=net_bp(-1.,base.raw_bp,2))
    z,audit=choose(load(block,"grid"),SETTINGS[block][2])
    x=z["walk"][z["walk"].window!="Morning"]
    # PM is the only supplementary block later than the 08:45 decision.
    pm_idle=x[x.window.eq("PM")&~x.date.isin(base.date)]
    policies=dict(fixed=base,short=short,long=base[base.side.gt(0)],
                  all_high_short=sell,flip_long=always_short,
                  trend=base[base.side.lt(0)|bull],**z,extra=x,
                  plus_grid=combine(base,x),plus_idle_pm=combine(base,pm_idle))
    return {k:combine(t) for k,t in policies.items()},audit


def matched(short,universe,period,nweeks):
    rng=np.random.default_rng(918)
    totals=np.zeros(N)
    for year,side in short.groupby(short.date.dt.year):
        available=universe.loc[universe.date.dt.year==year,"net2"].to_numpy()
        assert side.entryUTC.isin(universe.entryUTC).all()
        picks=rng.random((N,len(available))).argsort(axis=1)[:,:len(side)]
        totals+=available[picks].sum(axis=1)
    actual=short.net2.sum()/nweeks
    totals/=nweeks
    return dict(period=period,selected=len(short),high_vol_days=len(universe),meanUSD=actual,
                random_mean=totals.mean(),low=np.quantile(totals,.025),high=np.quantile(totals,.975),
                empirical_p=(1+(totals>=actual).sum())/(N+1))


def evaluation(block):
    choices,audit=build_rules(block)
    audit.to_csv(ROOT/f"{block}_schedules.csv",index=False)
    scores,all_weeks,bts,checks,ledgers=[],[],[],[],[]
    for period in (["development","recent"] if block=="main" else [block]):
        start,end=DATES[period]
        days=pd.bdate_range(start,end)
        t={k:v[v.date.between(start,end)] for k,v in choices.items()}
        counts=pd.DataFrame({k:v.groupby("date").size() for k,v in t.items()}).reindex(days).fillna(0.)
        active=counts.resample("W-FRI").sum().gt(0)
        sample=weights(len(active),seed=937)
        checks.append(matched(t["short"],t["all_high_short"],period,len(active)))
        for k in ["trend","walk","unrestricted","short","all_high_short"]:
            ledgers.append(t[k].assign(policy=k,period=period))
        for cost in [1,2,4,8]:
            daily=pd.DataFrame({k:net_bp(v.side,v.raw_bp,cost).groupby(v.date).sum()
                                for k,v in t.items()}).reindex(days).fillna(0.)
            w=daily.resample("W-FRI").sum()
            table=summary(daily,active,start,end)
            table["trades"]=counts.sum().astype(int)
            table["gaps"]=[v.gap.sum() for v in t.values()]
            scores.append(table.assign(period=period,bp=cost).rename_axis("policy").reset_index())
            all_weeks.append(w.assign(period=period,bp=cost).rename_axis("friday").reset_index())
            for k in ["short","trend","plus_grid","plus_idle_pm","walk"]:
                w[k+"_minus_fixed"]=w[k]-w.fixed
            mu=w.mean().values
            bt=sample@w.values
            err=bt.std(axis=0).clip(1e-10)
            mx=((bt-mu)/err).max(axis=1)
            lo,hi=np.quantile(bt,[.025,.975],axis=0)
            bts.append(pd.DataFrame(dict(comparison=w.columns,meanUSD=mu,low=lo,high=hi,bp=cost,
                     period=period,adjusted_p=(1+(mx[:,None]>=mu/err).sum(axis=0))/(N+1))))
            if cost==2:print(period,table[["trades","meanUSD","medianUSD","minus_best3","weekly100","gaps"]].round(2).to_string(),sep="\n")
    for key,frames in [("secondary_stats",scores),("secondary_weekly",all_weeks),
                       ("secondary_bootstrap",bts),("secondary_trades",ledgers)]:
        pd.concat(frames,ignore_index=True).to_csv(ROOT/f"{block}_{key}.csv",index=False)
    pd.DataFrame(checks).to_csv(ROOT/f"{block}_matched.csv",index=False)


if __name__=="__main__":
    for block in sys.argv[2:]:
        panels(Path(sys.argv[1]),block)
        evaluation(block)
