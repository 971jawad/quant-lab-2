"""Rules use forecasts and past completed observations only. Times are New York minutes."""
from forecast import H, ROOT, pd, np

BREAKS = [("earlier","2013-01-01","2017-12-31"),
          ("discovery","2021-01-01","2025-12-31"),
          ("recent","2026-01-01","2026-12-10")]
REFERENCE = [BREAKS[1], ("recent","2026-01-01","2026-11-06")]


def matrix(a, name):
    return a[[f"{name}{h}" for h in H]].to_numpy()


def make(a, sign, duration):
    result = a[["date","slot","entryUTC","width"]].copy()
    result["side"] = np.asarray(sign, dtype=int)
    result["hold_min"] = duration
    return result[result.side.ne(0)].copy()


def breaks(a):
    # Build independent requests. Subsequent allocation uses first-come, first-served.
    idx = np.arange(len(a))
    policies = {}
    edge, mag = matrix(a,"edge"), matrix(a,"mag")
    def choose(e=edge, m=mag, cutoff=6, floor=12, fixed=None):
        best = abs(e).argmax(axis=1) if fixed is None else np.full(len(a),fixed)
        score, move = e[idx,best], m[idx,best]
        take = (abs(score) >= cutoff) & (move >= floor)
        return make(a, np.sign(score)*take, H[best])
    main = policies["adaptive"] = choose()
    policies["anchored"] = choose(matrix(a,"anch_edge"), matrix(a,"anch_mag"))
    policies["same_calls_60"] = main.assign(hold_min=60)
    policies["inverted"] = main.assign(side=-main.side)
    policies["no_floor"] = choose(floor=0)
    policies["move_only_gate"] = choose(cutoff=0)
    prob = (matrix(a,"p")*2-1) * a.break_side.to_numpy()[:,None]
    base = matrix(a,"base")
    policies["sign_only"] = choose(prob*base, base)
    policies["edge5"] = choose(cutoff=5)
    policies["edge7"] = choose(cutoff=7)
    for j,h in enumerate(H):
        policies[f"fixed_{h}"] = choose(fixed=j)
    policies["v7"] = make(a, a.v7, 60)
    for slot in sorted(a.slot.unique()):
        policies[f"slot_{slot}"] = main[main.slot.eq(slot)]
        policies[f"without_{slot}"] = main[main.slot.ne(slot)]
    return policies


def net_bp(side, raw, fee):
    return side*raw - fee * (2 + raw/10000)


def clocks(a, log=True):
    # Direction comes from the frozen archive. Only duration and eligibility can change.
    a = a.copy()
    a["choice"], a["approved"] = 90, False
    audit = []
    for year in sorted(a.date.dt.year.unique()):
        cutoff = pd.Timestamp(f"{year}-01-01", tz="UTC")
        for slot, frame in a.groupby("slot"):
            past = frame[frame.x120 < cutoff]
            test = frame.index[frame.date.dt.year == year]
            ret = pd.DataFrame(net_bp(past.v5.to_numpy()[:,None], matrix(past,"r"), 2),
                               columns=H, index=past.date)
            chosen, use, trimmed, gain = 90, False, np.nan, np.nan
            if len(past) >= 30:
                delta = ret.sub(ret[90], axis=0)
                gain_by_hold = delta.mean() - delta.sem()
                if gain_by_hold.max() > 0:
                    chosen = int(gain_by_hold.idxmax())
                gain = gain_by_hold[chosen]
                weekly = ret[chosen].resample("W-FRI").sum()
                trimmed = weekly.sum() - weekly.clip(lower=0).nlargest(3).sum()
                use = trimmed > 0
            a.loc[test,"choice"] = chosen
            a.loc[test,"approved"] = use
            audit.append([year,slot,len(past),past.x120.max(),chosen,gain,trimmed,use])
    if log:
        pd.DataFrame(audit,columns="year slot prior_n last_label minutes paired_bound_bp trimmed_prior_USD enabled".split()).to_csv(ROOT / "clock_choices.csv",index=False)
    main = make(a,a.v5,a.choice)
    policies = {"adaptive":main, "approved":main[a.approved],
                "v5":make(a, a.v5*(a.slot==525), 90),
                "v5_adaptive":main[main.slot.eq(525)]}
    for h in H:
        fixed = policies[f"fixed_{h}"] = make(a,a.v5,h)
        policies[f"v5_{h}"] = fixed[fixed.slot.eq(525)]
    for slot in sorted(a.slot.unique()):
        policies[f"slot_{slot}"] = main[main.slot.eq(slot)]
        policies[f"without_{slot}"] = main[main.slot.ne(slot)]
    return policies


def reserve(req):
    # A later signal cannot cancel an open trade, even if the close was delayed.
    take = []
    busy = None
    for i, entry, leave in zip(req.index, req.entryUTC, req.exitUTC):
        if busy is None or entry >= busy:
            take.append(i)
            busy = leave
    return req.loc[take].copy()


def execute(a, req):
    t = req.copy()
    t["entry"] = a.loc[t.index,"entry"]
    t["exitUTC"] = t.entryUTC
    t["exit"] = t.entry
    for h in t.hold_min.unique():
        ids = t.index[t.hold_min == h]
        t.loc[ids,"exitUTC"] = a.loc[ids,f"x{h}"]
        t.loc[ids,"exit"] = a.loc[ids,f"px{h}"]
    t = reserve(t)
    t["held"] = (t.exitUTC-t.entryUTC).dt.total_seconds()/60
    t["gap"] = (a.loc[t.index,"first_gap"] >= 0) & (a.loc[t.index,"first_gap"] <= t.hold_min)
    t["raw_bp"] = (t.exit/t.entry-1)*10000
    t["net2"] = net_bp(t.side,t.raw_bp,2)
    t["netR2"] = t.net2/(10000*t.width)
    return t
