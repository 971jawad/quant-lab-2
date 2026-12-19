"""Measure whether the incremental 90–120 minute return pays two fresh fills."""
from forecast import ROOT, label, jobs, pd, np, Path, sys
from grid import PERIODS, SLOTS
from policies import make, net_bp
from evaluate import score

DURATIONS = list(range(30,241,30))


def shifted(a, delay):
    b = a[["entryUTC","date","width","slot","v5"]].copy()
    b["entryUTC"] += pd.Timedelta(minutes=delay)
    b["delay"] = delay
    return b


def segments(a):
    early = a[a.slot==525]
    frames = [shifted(a,90)]+[shifted(early,m) for m in range(0,240,30) if m!=90]
    return pd.concat(frames).sort_values("entryUTC").reset_index(drop=True)


def requests(a):
    main = make(a,a.v5,30)
    half = main[a.delay.eq(90)]
    out = {"adaptive":half[half.slot==525],"all_windows":half}
    for m in SLOTS:
        out[f"slot_{m}"] = half[half.slot==m]
    for d in range(0,240,30):
        out[f"from_{d}"] = main[(a.slot==525)&(a.delay==d)]
    return out


def timed(a):
    a = a[a.slot==525]
    result = {f"hold_{h}":make(a,a.v5,h) for h in DURATIONS}
    result["adaptive"] = result.pop("hold_120")
    # For raw tick requests the horizon is supplied by the frozen candle panel.
    if "x240" in a:
        duration = pd.Series(90,index=a.index)
        for year in sorted(a.date.dt.year.unique()):
            cutoff = pd.Timestamp(f"{year}-01-01",tz="UTC")
            start = 2021 if year>=2021 else 2013
            prior = a[(a.date.dt.year>=start)&(a.x240<cutoff)]
            if len(prior)<30:
                continue
            ret = pd.DataFrame({h:net_bp(prior.v5,prior[f"r{h}"],2) for h in DURATIONS})
            delta = ret.sub(ret[90],axis=0)
            bound = delta.mean()-delta.sem()
            if bound.max()>0:
                duration.loc[a.date.dt.year==year] = bound.idxmax()
        result["yearly"] = make(a,a.v5,duration)
    return result


def run(root):
    a = pd.read_parquet(ROOT/"grid.parquet")
    files = sorted(p for p,url in jobs(root) if p.name.startswith("OANDA_XAU"))
    g = pd.concat(pd.read_parquet(p,columns=["time","open"]) for p in files)
    g.index = pd.to_datetime(g.time,unit="s",utc=True)
    assert g.index.is_monotonic_increasing and g.index.is_unique
    raw = segments(a)
    anchor = a[a.slot==525][["entryUTC","date","width","slot","v5"]]
    for name,b,plan in [("segments",label(raw,g.open,[30]),requests),
                         ("timing",label(anchor,g.open,DURATIONS),timed)]:
        print(name,len(b),"available of",len(raw) if name=="segments" else len(anchor))
        b.to_parquet(ROOT/f"{name}.parquet",index=False)
        result = score(name,b,plan(b),PERIODS)
        for key,frame in result.items():
            if not frame.empty and key!="durations":
                frame.to_csv(ROOT/f"{name}_{key}.csv",index=False)
        print(result["stats"].query("bp==2").pivot(index="policy",columns="period",
            values=["meanUSD","minus_best3"]).round(2).to_string())

if __name__=="__main__":
    run(Path(sys.argv[1]))
