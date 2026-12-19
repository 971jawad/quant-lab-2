"""Trade at the opposite quote. No use of future quote quality to choose trades."""
import sys
from forecast import pd, np, ROOT, NY, Path
from policies import clocks, breaks, reserve
from grid import rules
from extensions import ranks
from timing import segments, requests as segment_requests, timed
from evaluate import summary


def tape(root):
    info = pd.read_csv(ROOT.parent/"specialists/quotes.csv",parse_dates=["date"])
    dates = pd.DatetimeIndex(info.date.unique()).sort_values()
    assert info.correlation.min()>.8
    groups = []
    for family, file, method, keys in [
        ("ranks","breaks",ranks,["adaptive","local_120","rank_90","rank_60"]),
        ("breaks","breaks",breaks,["adaptive","same_calls_60","v7","fixed_120"]),
        ("reference","reference",clocks,["adaptive","v5","v5_adaptive","v5_120","approved"]),
        ("grid","grid",rules,["adaptive","fixed_90","fixed_120","above","below","switch"])]:
        decisions = method(pd.read_parquet(ROOT/f"{file}.parquet"))
        for key in keys:
            subset = decisions[key]
            groups.append(subset[subset.date.isin(dates)].assign(family=family,policy=key))
    full = pd.read_parquet(ROOT/"grid.parquet")
    for family, chosen in [("timing",timed(pd.read_parquet(ROOT/"timing.parquet"))),("segments",segment_requests(segments(full)))]:
        for key, subset in chosen.items():
            groups.append(subset[subset.date.isin(dates)].assign(family=family,policy=key))
    requests = pd.concat(groups,ignore_index=True)
    results = []
    for day,part in requests.groupby("date"):
        q = pd.read_parquet(root/f"XAUUSD_{day:%Y%m%d}.parquet",columns=["time_msc","bid","ask"])
        q = q[(q.ask>=q.bid)&(q.bid>0)].sort_values("time_msc",kind="stable")
        stamps = q.time_msc.to_numpy()
        for i,r in part.iterrows():
            wall = r.entryUTC.tz_convert(NY).tz_localize(None)+pd.Timedelta(hours=7)
            start = wall.value//1000000
            j = stamps.searchsorted(start)
            if j==len(q) or stamps[j]-start>10000:
                continue
            k = stamps.searchsorted(stamps[j]+1000)
            if k==len(q) or stamps[k]-stamps[j]>9000:
                continue
            target = start+int(r.hold_min)*60000
            z = stamps.searchsorted(target)
            if z>=len(q):
                raise ValueError(f"No liquidation for {r.entryUTC}")
            results.append((i,start,stamps[j],stamps[k],stamps[z],stamps[z]-target,
                            q.bid.iloc[k],q.ask.iloc[k],q.bid.iloc[z],q.ask.iloc[z]))
    observed = pd.DataFrame(results,columns="index start seen routing closed exit_delay bid ask exit_bid exit_ask".split()).set_index("index")
    got = requests.join(observed,how="inner").sort_values("entryUTC")
    got["exitUTC"] = got.entryUTC+pd.to_timedelta(got.closed-got.start,unit="ms")
    got["entry"] = np.where(got.side>0,got.ask,got.bid)
    got["exit"] = np.where(got.side>0,got.exit_bid,got.exit_ask)
    got["spread_bp"] = .5*(got.ask-got.bid+got.exit_ask-got.exit_bid)/got.entry*10000
    ratio = got.exit/got.entry
    got["observed"] = got.side*(ratio-1)*10000-(1+ratio)
    got["double"] = got.observed-got.spread_bp-(1+ratio)
    assert (got.routing-got.seen>=1000).all() and (got.double<=got.observed).all()
    got["filled"] = False
    summaries = []
    for (family,key), req in requests.groupby(["family","policy"]):
        valid = got[got.index.isin(req.index)]
        trades = reserve(valid)
        got.loc[trades.index,"filled"] = True
        daily = trades.groupby("date")[["observed","double"]].sum().reindex(dates,fill_value=0.)
        active = trades.groupby("date").size().reindex(dates,fill_value=0).resample("W-FRI").sum().gt(0)
        s = summary(daily,pd.DataFrame({col:active for col in daily}),dates[0],dates[-1])
        summaries.append(s.assign(family=family,policy=key,dates=len(dates),trades=len(trades),
                          missed=len(req)-len(valid),blocked=len(valid)-len(trades),
                          delayed_exits=(trades.exit_delay>60000).sum(),spread_bp=trades.spread_bp.mean()))
    requests[~requests.index.isin(observed.index)].to_csv(ROOT/"ticks_missing.csv",index=False)
    got.to_csv(ROOT/"ticks.csv",index=False)
    out = pd.concat(summaries).rename_axis("cost").reset_index()
    out.to_csv(ROOT/"ticks_stats.csv",index=False)
    print(out[["family","policy","cost","trades","missed","delayed_exits","meanUSD","medianUSD","weekly100"]].round(2).to_string(index=False))

if __name__ == "__main__":
    tape(Path(sys.argv[1]))
