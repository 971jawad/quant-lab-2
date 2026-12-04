"""Causal same-scale comparison of investor and tactical trader combinations."""
import hashlib
import json
from pathlib import Path

import numpy as np
import pandas as pd

from qlab.evidence import block_uncertainty
from qlab.improvements import UNIVERSE, _asof_target, apply_caps
from qlab.production import COST, MARKETS, PERIODS_PER_YEAR, simulate_targets
from qlab.scorecard import equity_benchmark, score
from qlab.team_models import TRADER, INVESTOR, rule_signals, scaled_targets
from run_improvements import sign_randomized
from run_kelly_study import INPUT, WINDOWS, kelly_multipliers, window
from run_quant_lab2 import ROOT, read_market, write_json
from run_team_ml import AS_OF, direction

NAMES = ("investor", "team_original", "trader", "blend_75_25", "blend_50_50",
         "blend_25_75", "long_only_75_25", "gated_75_25", "investor_half_kelly", "blend_half_kelly")


def run(data, target, stress=False):
    return simulate_targets(data, target, risk=True, rebalance_band=.03,
                            execution_lag=3 if stress else 2,
                            costs={k:2*v for k,v in COST.items()} if stress else None)


def build_targets(data, index):
    rules = {market:rule_signals(data[market],market) for market in UNIVERSE}
    raw = {name:pd.DataFrame({market:_asof_target(rules[market][name],index)
                             for market in UNIVERSE}) for name in (*TRADER,*INVESTOR)}
    tactical = sum(raw[name] for name in TRADER)/len(TRADER)
    investors = sum(raw[name] for name in INVESTOR)/len(INVESTOR)
    guard = raw["diversified_guard"]
    combined = .75*guard+.25*tactical
    signals = {
        "investor": guard, "team_original": (tactical+investors)/2, "trader": tactical,
        "blend_75_25": combined, "blend_50_50": (guard+tactical)/2,
        "blend_25_75": .25*guard+.75*tactical,
        "long_only_75_25": .75*guard+.25*tactical.clip(lower=0),
        "gated_75_25": combined.where(guard > 0, 0.)
    }
    active = pd.Series(index >= pd.Timestamp("2017-01-01"),index=index)
    frames = {name:scaled_targets(data, sig.mul(active,axis=0)) for name,sig in signals.items()}
    for source,destination in (("investor","investor_half_kelly"),("blend_75_25","blend_half_kelly")):
        past = run(data,frames[source]).returns
        multiplier = kelly_multipliers(past)["half_kelly"]
        frames[destination] = apply_caps(frames[source].mul(multiplier,axis=0),capped=True)
    return raw, signals, frames


def main():
    data = {name:read_market(INPUT,name,AS_OF) for name in MARKETS}
    index = pd.DatetimeIndex(sorted(set().union(*(d.index for d in data.values()))))
    raw, signals, frames = build_targets(data,index)
    dev_data = {k:v[v.index < "2022-07-01"] for k,v in data.items()}
    dev_index = index[index < "2022-07-01"]
    _, _, dev_frames = build_targets(dev_data, dev_index)
    for name in NAMES:
        pd.testing.assert_frame_equal(frames[name].loc[dev_index],dev_frames[name],rtol=1e-10,atol=1e-10)
    dev = {}
    for name in NAMES[2:]:
        r=window(run(dev_data,dev_frames[name]).returns,"development")
        m=score(r,None,PERIODS_PER_YEAR,10)
        if m["cagr_pct"] is not None and m["cagr_pct"]>0 and m["max_dd_pct"]>=-12 and (r.abs()>1e-10).sum()>=100:
            dev[name]=r.mean()*PERIODS_PER_YEAR
    selected=max(dev,key=dev.get) if dev else "investor"
    lock={"selected":selected,"development_annual_mean":dev,"input_commit":"f6a5efe",
          "protocol_sha256":hashlib.sha256((ROOT/"research/BLEND_META_PROTOCOL.md").read_bytes()).hexdigest(),
          "input_sha256":hashlib.sha256(pd.util.hash_pandas_object(pd.concat(data,names=["market","date"]),index=True).to_numpy().tobytes()).hexdigest()}
    write_json(ROOT/"docs/blend-selection.json",lock)
    print("Locked development selection:",selected,flush=True)
    reference=equity_benchmark(data,index)
    sims={name:run(data,frames[name]) for name in NAMES}
    result={}
    for name in NAMES:
        stress=run(data,frames[name],True)
        result[name]={}
        for w in WINDOWS:
            r=window(sims[name].returns,w)
            stats=score(r,reference,PERIODS_PER_YEAR,10,sims[name].fills)
            stats["direction"]=direction(data,sims[name],w)
            t=window(frames[name],w)
            stats["mean_gross_target"]=float(t.abs().sum(axis=1).mean())
            stats["pct_negative_market_targets"]=float((t.lt(-1e-12)).to_numpy().mean()*100)
            result[name][w]={"metrics":stats,"stress":score(window(stress.returns,w),reference,PERIODS_PER_YEAR,10,stress.fills)}
        print(name,result[name]["reused"]["metrics"]["sharpe"],flush=True)
    sub=window(pd.DataFrame({k:sims[k].returns for k in NAMES}),"reused")
    correlation=sub.corr().round(5).to_dict()
    rng=np.random.default_rng(77851)
    null={}
    for name in NAMES:
        dist=[]
        for _ in range(99):
            randomized=run(data,sign_randomized(frames[name],rng)).returns
            dist.append(float((1+window(randomized,"reused")).prod()-1))
        observed=float((1+window(sims[name].returns,"reused")).prod()-1)
        null[name]={"trials":99,"observed_return_pct":100*observed,
                    "null_95_interval_pct":(100*np.quantile(dist,[.025,.975])).tolist(),
                    "rank_p":(1+sum(r>=observed for r in dist))/100}
    intervals={name:block_uncertainty(window(sims[name].returns,"reused"),
                                      window(sims["investor"].returns,"reused")) for name in NAMES if name!="investor"}
    # Count how often the tactical sleeve points opposite the long investor guard.
    disagreement={}
    for w in WINDOWS:
        t=window(signals["trader"],w)
        g=window(signals["investor"],w)
        valid=(g>0)&(t!=0)
        disagreement[w]={"investor_active_and_trader_nonzero":int(valid.sum().sum()),
                         "opposed":int((valid & (t<0)).sum().sum()),
                         "fraction_opposed":float((valid & (t<0)).sum().sum()/valid.sum().sum()) if valid.any().any() else None}
    report={"selection":lock,"results":result,"correlation":correlation,"coin_flip":null,"intervals_vs_investor":intervals,
            "signal_disagreement":disagreement,"methods":"Portfolio correlations use simulated net daily returns. Trader/investor families are averaged before volatility scaling; shared holdings and sizing interact.",
            "limitations":["All windows reused and universe selected retrospectively.","Quarterly/account-level results are hypothetical, not independent live execution.","Coin-flip ranks are conditional and not corrected for candidate selection.","Half-Kelly assumptions and caps may cause identical outcomes to fixed exposure.","Treynor uses zero cash and ES beta; it is unstable near zero beta."]}
    write_json(ROOT/"docs/blend-study.json",report)
    pd.DataFrame([{"policy":name,"window":w,**r["metrics"],"coin_flip_rank_p":null[name]["rank_p"] if w=="reused" else None}
                  for name,vals in result.items() for w,r in vals.items()]).to_csv(ROOT/"docs/blend-scorecard.csv",index=False)
    print("Complete.",flush=True)


if __name__=="__main__":
    main()
