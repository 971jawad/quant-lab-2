"""Run the declared study. Selection reads the frozen checkout first."""
import argparse
import hashlib
from pathlib import Path

import numpy as np
import pandas as pd

from qlab.daily_stops import simulate_daily_stops
from qlab.evidence import block_uncertainty
from qlab.improvements import (CANDIDATES, UNIVERSE, candidate_targets, choose_candidate, policy,
                               walk_forward_targets, _asof_target, apply_caps)
from qlab.production import COST, MARKETS, PERIODS_PER_YEAR, execution_schedule, simulate_targets
from qlab.scorecard import equity_benchmark, score
from run_quant_lab2 import ROOT, build, read_market, write_json

START = "2013-03-29"
SPLIT = "2022-07-01"
RESERVED = "2026-11-14"
WINDOWS = {"development": (START, SPLIT), "validation": ("2017-01-01", "2022-01-01"),
           "reused_oos": (SPLIT, RESERVED), "reserved": (RESERVED, "2100-01-01")}


def segment(series, window):
    start, end = WINDOWS[window]
    return series[(series.index >= start) & (series.index < end)]


def benchmark_targets(data, index):
    target = pd.DataFrame(0., index=index, columns=UNIVERSE)
    for market in UNIVERSE:
        close = data[market].close
        vol = close.pct_change().rolling(60).std().replace(0, np.nan)
        value = np.sign(close.pct_change(313)) * (.10 / np.sqrt(PERIODS_PER_YEAR) / vol).clip(0, 3)
        target[market] = _asof_target(value / len(UNIVERSE), index)
    raw = simulate_targets(data, target).returns
    vol = raw.rolling(20).std() * np.sqrt(PERIODS_PER_YEAR)
    return apply_caps(target.mul((.10 / vol.replace(0, np.nan)).clip(0, 2).fillna(0.), axis=0))


def sign_randomized(frame, rng):
    """Draw one fair direction per active episode. Keep amplitudes and timing."""
    randomized = frame.copy()
    for name in frame:
        values = frame[name].to_numpy()
        signs = np.sign(values)
        ids = np.cumsum(np.r_[True, signs[1:] != signs[:-1]]) - 1
        random_signs = rng.choice([-1., 1.], size=ids[-1]+1)
        randomized[name] = np.abs(values)*random_signs[ids]
    return randomized


def direction_score(data, frame, window):
    dates = frame.index
    opening = pd.DataFrame({name: data[name].open.reindex(dates) for name in frame})
    closing = pd.DataFrame({name: data[name].close.reindex(dates) for name in frame})
    labels = np.sign(closing-opening)
    rows, _ = execution_schedule(dates, opening.to_numpy(), 1)
    choices = np.take_along_axis(np.sign(frame.to_numpy()), rows.clip(min=0), axis=0)
    choices[rows < 0] = 0
    active = labels.ne(0) & labels.notna() & (choices != 0)
    correct = labels.eq(choices) & active
    upward = labels.gt(0) & active
    totals = segment(active, window)
    hits = segment(correct, window)
    longs = segment(upward, window)
    n = int(totals.sum().sum())
    by_market = {k: {"correct": int(hits[k].sum()), "total": int(totals[k].sum())} for k in frame}
    interval = None
    if len(hits) >= 60 and n:
        rng = np.random.default_rng(3409)
        length = len(hits)
        starts = rng.integers(0, length, size=(2000, int(np.ceil(length/20))))
        ix = ((starts[...,None]+np.arange(20))%length).reshape(2000,-1)[:,:length]
        numer = hits.sum(axis=1).to_numpy()[ix].sum(axis=1)
        denom = totals.sum(axis=1).to_numpy()[ix].sum(axis=1)
        interval = np.percentile(numer[denom > 0]/denom[denom > 0]*100, [2.5,97.5]).tolist()
    return {"observations": n, "correct": int(hits.sum().sum()),
            "accuracy_pct": float(hits.sum().sum()*100/n) if n else None,
            "always_long_accuracy_pct": float(longs.sum().sum()*100/n) if n else None,
            "coverage_pct": 100*n/int(segment(labels.ne(0)&labels.notna(),window).sum().sum()) if n else None,
            "accuracy_block_ci95_pct": interval, "by_market": by_market,
            "definition": "Requested direction versus open-to-close price move on the next bar. Ignores skipped rebalances and risk halts."}


def main(frozen):
    build(root=frozen, now="2026-11-14T20:00Z")
    old_targets = pd.read_csv(frozen/"artifacts/target_history.csv", index_col=0, parse_dates=True)
    frozen_data = {k: read_market(frozen, k, "2026-11-14T20:00Z") for k in MARKETS}
    dev_index = old_targets.index[old_targets.index < SPLIT]
    dev_data = {k: v[v.index < SPLIT] for k,v in frozen_data.items()}
    dev_frames = {name:candidate_targets(dev_data,dev_index,name) for name in CANDIDATES}
    training = {name:simulate_targets(dev_data, frame, risk=True, **policy(name)).returns.loc[START:]
                for name,frame in dev_frames.items()}
    selected = choose_candidate(training)
    if selected is None:
        raise RuntimeError("No policy qualified on development data")
    lock = {"selected":selected, "trained_before":SPLIT, "reserved_start":RESERVED,
            "protocol_sha256":hashlib.sha256((ROOT/"research/IMPROVEMENT_PROTOCOL.md").read_bytes()).hexdigest()}
    write_json(ROOT/"research/improvement_selection.json",lock)
    print(f"Candidate locked before scoring later prices: {selected}",flush=True)

    build()
    targets = pd.read_csv(ROOT/"artifacts/target_history.csv",index_col=0,parse_dates=True)
    data = {k:read_market(ROOT,k) for k in MARKETS}
    index = targets.index
    reference = equity_benchmark(data,index)
    frames = {name:candidate_targets(data,index,name) for name in CANDIDATES}
    for name in CANDIDATES:
        pd.testing.assert_frame_equal(frames[name].loc[dev_index],dev_frames[name])
    all_returns = {name:simulate_targets(data,frame,risk=True,**policy(name)).returns
                   for name,frame in frames.items()}
    wf,bands,weekly,folds = walk_forward_targets(frames,all_returns,index)
    frames.update(baseline=targets,benchmark=benchmark_targets(data,index),selector=wf)
    overrides = {"selector":{"weekly":weekly,"rebalance_band":bands}}
    comparisons = {w:{} for w in WINDOWS}
    stress = {}
    for name,frame in frames.items():
        opts = policy(name) if name in CANDIDATES else overrides.get(name,{})
        sim = simulate_targets(data,frame,risk=True,**opts)
        for window in comparisons:
            if name == "selector" and window != "validation":
                continue
            comparisons[window][name] = score(segment(sim.returns,window),reference,PERIODS_PER_YEAR,6,sim.fills)
        if name != "selector":
            delayed = simulate_targets(data,frame,risk=True,execution_lag=2,costs={k:2*v for k,v in COST.items()},**opts)
            stress[name] = {w:score(segment(delayed.returns,w),reference,PERIODS_PER_YEAR,6,delayed.fills)
                            for w in ("validation","reused_oos","reserved")}
    baseline = comparisons["validation"]["baseline"]
    selector = comparisons["validation"]["selector"]
    post = comparisons["reused_oos"]
    promotion = (selector["sharpe"] >= baseline["sharpe"]+.10 and selector["calmar"] >= baseline["calmar"]
                 and selector["cagr_pct"] >= baseline["cagr_pct"] and selector["max_dd_pct"] > baseline["max_dd_pct"]
                 and stress[selected]["validation"]["cagr_pct"] > 0
                 and post[selected]["sharpe"] >= post["baseline"]["sharpe"]
                 and post[selected]["calmar"] >= post["baseline"]["calmar"]
                 and post[selected]["max_dd_pct"] > post["baseline"]["max_dd_pct"])
    selected_sim = simulate_targets(data,frames[selected],risk=True,**policy(selected))
    rng = np.random.default_rng(5907)
    null = {w:[] for w in ("reused_oos","reserved")}
    for _ in range(199):
        path = simulate_targets(data, sign_randomized(frames[selected],rng), risk=True, **policy(selected))
        for w in null:
            observations = segment(path.returns,w)
            null[w].append(float((1+observations).prod()-1))
    randomization = {}
    for w, values in null.items():
        actual = float((1+segment(selected_sim.returns,w)).prod()-1)
        randomization[w] = {"trials":len(values),"observed_return_pct":actual*100,
                            "null_return_interval_pct":(100*np.percentile(values,[2.5,97.5])).tolist(),
                            "rank_p_value":(1+sum(x>=actual for x in values))/(1+len(values))}
    stops = {}
    for market in ("EURUSD","USDJPY"):
        bars = data[market]
        signals = np.sign(sum(np.sign(bars.close.pct_change(lag)).fillna(0.) for lag in (40,80,160,240)))
        signals.iloc[:240] = 0.
        for tp in (None,3):
            sim = simulate_daily_stops(bars,signals,COST[market],take_profit_multiple=tp,market=market)
            stops[f"{market} {'trailing' if tp is None else '3R target'}"] = {
                "ambiguous_bars_full_history":sim.ambiguous_count,
                **{w:score(segment(sim.returns,w),reference,PERIODS_PER_YEAR,4,sim.fills)
                   for w in ("reused_oos","reserved")}}
    for w,results in comparisons.items():
        results["selected"] = results[selected]
    direction = {w:direction_score(data,frames[selected],w) for w in ("reused_oos","reserved")}
    windows = {w:{"start":s,"end_exclusive":e if e!="2100-01-01" else None} for w,(s,e) in WINDOWS.items()}
    output = {"as_of":str(index[-1].date()),"selected":selected,"promoted":bool(promotion),"windows":windows,
              "comparisons":comparisons,"stress":stress,"direction":direction,"episode_coin_flip":randomization,
              "stops_fx":stops,"folds":folds,"specification":lock,
              "uncertainty":block_uncertainty(segment(selected_sim.returns,"reused_oos"),
                                             segment(all_returns[selected],"reused_oos")*0),
              "model_descriptions":{
                  "multispeed":"Equal allocation to average momentum sign over 40, 80, 160 and 240 sessions.",
                  "buffered":"Multispeed with a five point position resize band.",
                  "weekly":"Multispeed reset at the first available open each ISO week.",
                  "capped":"Buffered trend with market, equity group and gross exposure limits.",
                  "smooth":"Volatility scaled EMA50 minus EMA200 with resize and concentration limits.",
                  "pullback_mix":"80% capped multi-horizon trend and 20% ES/MNQ pullback rule."},
              "notes":["Validation reports the annual selector as well as retrospective candidate rows.",
                       "The reserved period is a short historical replay of a development-locked rule.",
                       "WTI exclusion reflects current availability. Historical comparisons carry universe selection risk.",
                       "Treynor uses cash rate zero and aligned ES buy-and-hold beta. Values omitted for absolute beta below 0.05.",
                       "Approximate DSR is shown for six trials and a 4,572-trial sensitivity. Archived tests overlap and the true effective trial count is unknown.",
                       "Randomization matches target magnitude and episode length. Cost and risk rules are rerun. The rank is descriptive and does not correct for policy selection." ]}
    write_json(ROOT/"docs/experiment.json",output)
    for w,results in comparisons.items():
        print(w, {k:(v["total_return_pct"],v["sharpe"],v["max_dd_pct"]) for k,v in results.items()},flush=True)
    print("Promoted:", promotion, "Direction:",direction, "Randomization:",randomization, flush=True)


if __name__=="__main__":
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--frozen",type=Path,required=True,help="Clean checkout at 2ef8ca6")
    main(parser.parse_args().frozen)
