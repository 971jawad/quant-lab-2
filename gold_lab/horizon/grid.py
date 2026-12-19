"""Exploratory temporal transfer of the 08:45 model. No planned overlap."""
import sys
from forecast import ROOT, pd, np, label, Path, H, PARAMS, HistGradientBoostingRegressor
from policies import BREAKS, REFERENCE, clocks, make, net_bp
from sklearn.tree import DecisionTreeRegressor
sys.path.insert(0,str(ROOT.parent))
from expansion_data import stamp, macro, prepare

SLOTS = [120,255,390,525,660,795]
PERIODS = [BREAKS[0],*REFERENCE]
VARS = "fast slow silver vol dollar yield speed accel".split()


def inputs(g, silver, days, m, st):
    def before(offset, series):
        return series.reindex(stamp(days,m+offset)).values
    end = before(-1,g.close)
    f = pd.DataFrame(index=days)
    f["fast"] = end/before(-15,g.open)-1
    f["slow"] = end/before(-120,g.open)-1
    f["silver"] = f.slow-(before(-1,silver.close)/before(-120,silver.open)-1)
    f["vol"] = before(-1,st.vol)
    f["dollar"] = macro(days,"DTWEXBGS")
    f["yield"] = macro(days,"DGS10")
    f["speed"] = f.fast/(f.vol*np.sqrt(15)+1e-8)
    f["accel"] = f.fast-f.slow/8
    f["width"] = np.clip(before(-1,st.range15)/end*1.5,.0025,.008)
    f["expansion"] = f.vol > f.vol.rolling(60,min_periods=30).quantile(.75).shift()
    f["slot"], f["weekday"] = m, days.weekday
    f["entryUTC"] = stamp(days,m+1)
    # Reconstruct the V5 training target only. Exits for realized returns use label().
    target = g.open.reindex(stamp(days,m+91),method="bfill")
    f["target"] = target.values/before(1,g.open)-1
    f["settled"] = g.index[g.index.searchsorted(stamp(days,m+91))]
    return f.rename_axis("date").reset_index()


def build(root, start, end):
    from get_data import jobs
    lo, hi = int(start[:4]),int(end[:4])
    def bars(symbol,cols):
        files = sorted(p for p,url in jobs(root) if p.name.startswith("OANDA_"+symbol)
                       and lo<=int(p.name.split("_")[-1][:4])<=hi)
        assert len(files)==12*(hi-lo+1)
        data = pd.concat(pd.read_parquet(f,columns=["time",*cols]) for f in files)
        data.index = pd.to_datetime(data.pop("time"),unit="s",utc=True)
        assert data.index.is_unique and data.index.is_monotonic_increasing
        return data
    g = bars("XAU",["open","high","low","close"])
    silver = bars("XAG",["open","close"])
    # Never consume the future columns in the legacy feature library.
    st = prepare(g)[["vol","range15"]]
    days = pd.bdate_range(start,end)
    panel = pd.concat([inputs(g,silver,days,m,st) for m in SLOTS],ignore_index=True)
    panel = panel.dropna(subset=VARS)
    panel = label(panel,g.open)
    out = []
    features = VARS+["slot","weekday"]
    for year in range(lo+3,hi+1):
        cut = pd.Timestamp(f"{year}-01-01",tz="UTC")
        train = panel[(panel.x120<cut) & (panel.settled<cut)]
        test = panel[panel.date.dt.year==year].copy()
        test["v5"] = 0.
        for m in SLOTS:
            rows = train[(train.slot==m) & train.expansion]
            use = (test.slot==m) & test.expansion
            if len(rows)<60 or not use.any():
                continue
            tree = DecisionTreeRegressor(max_depth=2,min_samples_leaf=30,random_state=17)
            tree.fit(rows[VARS],rows.target.clip(-.02,.02))
            score = tree.predict(test.loc[use,VARS])
            test.loc[use,"v5"] = np.sign(score)*(np.abs(score)>.0008)
        test = test.loc[test.v5!=0].copy()
        for h in H:
            y = train[f"r{h}"].abs()
            fit = HistGradientBoostingRegressor(**PARAMS)
            fit.fit(train[features], y.clip(upper=y.quantile(.995)))
            test[f"est{h}"] = fit.predict(test[features])
            test[f"q80_{h}"] = test.slot.map(y.groupby(train.slot).quantile(.8))
        out.append(test)
    return pd.concat(out,ignore_index=True)


def rules(a, log=True):
    series = []
    audit = []
    for frame in (a[a.date.dt.year<2018], a[a.date.dt.year>=2021]):
        plan = clocks(frame,log=False)
        t = plan["adaptive"].copy()
        t["gate"] = 0
        for year in sorted(t.date.dt.year.unique()):
            cutoff = pd.Timestamp(f"{year}-01-01",tz="UTC")
            for slot in SLOTS:
                use = (t.date.dt.year==year) & (t.slot==slot)
                if not use.any():
                    continue
                h = int(t.loc[use,"hold_min"].iloc[0])
                prev = frame[(frame.slot==slot)&(frame.x120<cutoff)]
                legs = []
                for sign in [1,-1]:
                    ret = net_bp(sign*prev.v5,prev[f"r{h}"],2)
                    wk = ret.groupby(prev.date).sum().resample("W-FRI").sum()
                    legs.append(wk.sum()-wk.clip(lower=0).nlargest(3).sum())
                gate = (1 if legs[0]>0 else -1 if legs[1]>0 else 0) if len(prev)>=30 else 0
                t.loc[use,"gate"] = gate
                audit.append([year,slot,len(prev),prev.x120.max(),h,*legs,gate])
        series.append(t)
    if log:
        pd.DataFrame(audit,columns="year slot prior last_label minutes follow_trim fade_trim signal".split()).to_csv(ROOT/"grid_choices.csv",index=False)
    t = pd.concat(series)
    assert t.index.equals(a.index)
    hi = np.zeros(len(a),dtype=bool)
    for h in H:
        hi |= (t.hold_min==h) & (a[f"est{h}"] >= a[f"q80_{h}"])
    anchor = t.slot==525
    main = t.drop(columns="gate")
    signed = make(a,t.side*t.gate,t.hold_min)
    result = dict(adaptive=main,v5_adaptive=main[anchor],v5=main[anchor].assign(hold_min=90),
                  fixed_90=main.assign(hold_min=90),fixed_120=main.assign(hold_min=120),
                  above=main[hi],below=main[~hi],above_0845=main[anchor & hi],
                  below_0845=main[anchor & ~hi],switch=signed,approved=main[t.gate>0],
                  fade=main.assign(side=-main.side))
    for h in H:
        result[f"v5_{h}"] = main[anchor].assign(hold_min=h)
    for m in SLOTS:
        result[f"slot_{m}"] = main[t.slot==m]
    return result


if __name__=="__main__":
    root = Path(sys.argv[1])
    a = pd.concat([build(root,"2010-01-01","2017-12-31"),
                   build(root,"2018-01-01","2026-11-06")],ignore_index=True)
    gold = pd.read_parquet(ROOT/"reference.parquet")
    ref = gold[gold.slot==525].set_index("entryUTC").v5
    now = a[(a.slot==525)&(a.date.dt.year>=2021)].set_index("entryUTC").v5
    pd.testing.assert_series_equal(ref,now)
    a.to_parquet(ROOT/"grid.parquet",index=False)
    from evaluate import score
    for key,s in score("grid",a,rules(a),PERIODS).items():
        s.to_csv(ROOT/f"grid_{key}.csv",index=False)
