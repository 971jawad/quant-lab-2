"""Exploratory prior-only ranks and quarterly, unlevered capital allocation."""
from scipy.optimize import minimize
from evaluate import ROOT, FEES, summary, weights, bootstrap, score, pd, np, BREAKS
from grid import rules, SLOTS, PERIODS
from policies import make, execute, net_bp


def ranks(a):
    plans = {}
    blocks = (a.date.dt.year >= 2021).astype(int)
    for h in [60,90,120]:
        move = a[f"mag{h}"]
        edge = a[f"edge{h}"]
        for local in (False, True):
            key = [blocks,a.slot] if local else [blocks]
            cut = move.groupby(key).transform(lambda x: x.shift(1).rolling(500,min_periods=100).quantile(.80))
            side = np.sign(edge)*(move>=cut)
            if local:
                plans[f"local_{h}"] = make(a,side,h)
            else:
                plans[f"rank_{h}"] = make(a,side,h)
                plans[f"edge_{h}"] = make(a,side*(edge.abs()>=6),h)
                plans[f"inverse_{h}"] = make(a,-side,h)
    plans["adaptive"] = plans.pop("rank_120")
    # Match the exact side and the 120-minute reservations even on short holds.
    # For gaps, the reservation lasts until the first observed open.
    for label,key in [("pooled","adaptive"),("window","local_120")]:
        accepted = execute(a,plans[key]).index
        for shorter in [15,30,60,90]:
            plans[f"{label}_match_{shorter}"] = plans[key].loc[accepted].assign(hold_min=shorter)
    for slot in sorted(a.slot.unique()):
        t = plans["adaptive"]
        plans[f"slot_{slot}"] = t[t.slot==slot]
    return plans


SIZING = ["fixed","equal_risk","vol8","kelly16","kelly8","kelly4"]


def allocate(past, first, cutoff):
    decisions = pd.DataFrame(0.,index=SLOTS,columns=SIZING)
    audit = []
    daily = past.pivot(index="date",columns="slot",values="net2").reindex(
            index=pd.bdate_range(first,cutoff-pd.Timedelta(days=1)),columns=SLOTS).fillna(0.)
    weeks = daily.resample("W-FRI").sum()/10000
    count = past.groupby("slot").size().reindex(SLOTS,fill_value=0)
    trimmed = weeks.sum()-weeks.clip(lower=0).apply(lambda c:c.nlargest(3).sum())
    accepted = trimmed.index[(trimmed>1e-10)&(count>=30)]
    if len(accepted):
        sample = weeks[accepted]
        cov = sample.cov().to_numpy()
        cov = .5*cov + .5*np.diag(np.diag(cov))+1e-12*np.eye(len(cov))
        mean = sample.mean().to_numpy()-sample.sem().to_numpy()
        decisions.loc[accepted,"fixed"] = 1
        # Equalize risk contributions from the shrunk covariance.
        risk = np.ones(len(cov))/np.sqrt(np.diag(cov))
        for _ in range(80):
            risk /= np.sqrt(np.maximum(risk*(cov@risk),1e-12))
        risk /= risk.max()
        decisions.loc[accepted,"equal_risk"] = risk
        decisions.loc[accepted,"vol8"] = np.minimum(1, risk*.08/np.sqrt(52*(risk@cov@risk)))
        for div in [16,8,4]:
            # Long allocations only. Since times do not overlap, each can use at most 1x.
            def loss(x):
                return 1e6*(div*.5*x@cov@x-mean@x)
            def jac(x):
                return 1e6*(div*cov@x-mean)
            opt = minimize(loss,np.zeros(len(cov)),jac=jac,bounds=[(0.,1.)]*len(cov),method="L-BFGS-B")
            assert opt.success, opt.message
            decisions.loc[accepted,f"kelly{div}"] = opt.x.clip(0,1)
    for m in SLOTS:
        audit.append([cutoff,first,past.exitUTC.max(),m,count[m],trimmed[m]*10000,
                      len(accepted),*decisions.loc[m].values])
    return decisions,audit


def size_grid(a):
    t = execute(a,rules(a,log=False)["adaptive"])
    assert len(t)==len(a)
    allocation = pd.DataFrame(0.,index=t.index,columns=SIZING)
    evidence = []
    for start,stop in [("2013-01-01","2017-12-31"),("2021-01-01","2026-11-06")]:
        start = pd.Timestamp(start)
        for cut in pd.date_range(start,stop,freq="QS"):
            first = max(start, cut-pd.DateOffset(years=3))
            if first==cut:
                continue
            past = t[(t.date>=first)&(t.exitUTC<cut.tz_localize("UTC"))]
            decision, audit = allocate(past,first,cut)
            evidence.extend(audit)
            ids = t.index[(t.date>=cut)&(t.date<cut+pd.DateOffset(months=3))]
            allocation.loc[ids] = decision.loc[t.loc[ids,"slot"]].values
        peak = wealth = np.ones(len(SIZING))
        for _, group in t[t.date.between(start,stop)].groupby("date"):
            brake = np.where(wealth/peak<.95,.5,1.)
            x = allocation.loc[group.index].values*brake
            allocation.loc[group.index] = x
            wealth = wealth*(1+group.net2.to_numpy()@x/10000)
            peak = np.maximum(peak,wealth)
    assert allocation.ge(0).all().all() and allocation.le(1).all().all()
    pd.DataFrame(evidence,columns=["quarter","first","last_exit","slot","trades","trimmed_USD","eligible",*SIZING]).to_csv(ROOT/"sizing_choices.csv",index=False)
    t[["date","slot","net2"]].join(allocation).to_csv(ROOT/"sizing_weights.csv",index=False)
    tables, boots, weeks = [],[],[]
    for period,start,end in PERIODS:
        rows = t[t.date.between(start,end)]
        amounts = allocation.loc[rows.index]
        days = pd.bdate_range(start,end)
        active = amounts.groupby(rows.date).sum().reindex(days,fill_value=0).resample("W-FRI").sum().gt(0)
        wts = weights(len(active))
        for bp in FEES:
            pnl = amounts.mul(net_bp(rows.side,rows.raw_bp,bp),axis=0)
            daily = pnl.groupby(rows.date).sum().reindex(days,fill_value=0)
            stats = summary(daily,active,start,end)
            stats["trades"] = amounts.gt(0).sum()
            tables.append(stats.assign(period=period,bp=bp))
            w = daily.resample("W-FRI").sum()
            weeks.append(w.assign(period=period,bp=bp))
            bt = bootstrap(w.rename(columns={"fixed":"adaptive"}),wts,"sizing")
            bt.index = bt.index.str.replace("adaptive","fixed")
            boots.append(bt.assign(period=period,bp=bp))
    pd.concat(weeks).to_csv(ROOT/"sizing_weekly.csv",index_label="friday")
    pd.concat(tables).to_csv(ROOT/"sizing_stats.csv",index_label="policy")
    pd.concat(boots).to_csv(ROOT/"sizing_bootstrap.csv",index_label="comparison")


if __name__=="__main__":
    a = pd.read_parquet(ROOT/"breaks.parquet")
    result = score("ranks",a,ranks(a),BREAKS)
    for k,frame in result.items():
        frame.to_csv(ROOT/f"rank_{k}.csv",index=False)
    size_grid(pd.read_parquet(ROOT/"grid.parquet"))
