"""Declared fractional Kelly sizing study, using frozen completed price history."""
import hashlib
from pathlib import Path

import numpy as np
import pandas as pd

from qlab.evidence import block_uncertainty
from qlab.improvements import UNIVERSE, _asof_target, apply_caps
from qlab.production import COST, MARKETS, PERIODS_PER_YEAR, simulate_targets
from qlab.scorecard import equity_benchmark, score
from qlab.team_models import rule_signals, scaled_targets
from run_quant_lab2 import ROOT, read_market, write_json
from run_team_ml import AS_OF

INPUT = Path("/workspace/quant-lab-team-input")
WINDOWS = {"development": ("2019-01-01", "2022-07-01"),
           "reused": ("2022-07-01", "2026-11-14"),
           "recent": ("2026-11-14", "2026-12-04")}
FRACTIONS = {"quarter_kelly": .25, "half_kelly": .5, "full_kelly": 1.}


def run(data, target, stress=False):
    return simulate_targets(data, target, rebalance_band=.03, risk=True,
                            execution_lag=3 if stress else 2,
                            costs={market: 2*cost for market, cost in COST.items()} if stress else None)


def kelly_multipliers(returns):
    mean = returns.rolling(756).mean()
    variance = returns.rolling(756).var().clip(lower=(.02**2/PERIODS_PER_YEAR))
    estimate = (.5 * mean.clip(lower=0) / variance).clip(0, 8)
    return {name: (estimate * fraction).clip(0, 2).fillna(1.)
            for name, fraction in FRACTIONS.items()}


def window(series, name):
    start, end = WINDOWS[name]
    return series[(series.index >= start) & (series.index < end)]


def main():
    data = {name: read_market(INPUT, name, AS_OF) for name in MARKETS}
    index = pd.DatetimeIndex(sorted(set().union(*(v.index for v in data.values()))))
    signal = pd.DataFrame({market: _asof_target(rule_signals(data[market], market)["diversified_guard"], index)
                           for market in UNIVERSE})
    signal = signal.mul(pd.Series(index >= pd.Timestamp("2017-01-01"), index=index), axis=0)
    base = scaled_targets(data, signal)
    base_returns = run(data, base).returns
    multipliers = kelly_multipliers(base_returns)
    multipliers["fixed_1_25"] = pd.Series(1.25, index=index)
    frames = {"base":base}
    for name, multiplier in multipliers.items():
        frames[name] = apply_caps(base.mul(multiplier, axis=0), capped=True)

    # Verify each sizing decision matches a computation using only prior history.
    prefix = base_returns.loc[base_returns.index < "2022-07-01"]
    prefix_multipliers = kelly_multipliers(prefix)
    for name in FRACTIONS:
        pd.testing.assert_series_equal(multipliers[name].loc[prefix.index], prefix_multipliers[name])

    data_hash = hashlib.sha256(pd.util.hash_pandas_object(
        pd.concat(data, names=["market","date"]), index=True).to_numpy().tobytes()).hexdigest()
    benchmark = equity_benchmark(data, index)
    simulations = {name: run(data, target) for name, target in frames.items()}
    dev = {}
    for name in multipliers:
        r = window(simulations[name].returns, "development")
        m = score(r, benchmark, PERIODS_PER_YEAR, 4, simulations[name].fills)
        if m["cagr_pct"] is not None and m["cagr_pct"] > 0 and m["max_dd_pct"] >= -12 and (r.abs()>1e-10).sum()>=100:
            dev[name] = r.mean() * PERIODS_PER_YEAR
    selected = max(dev, key=dev.get) if dev else None
    selection = {"selected":selected, "selection_annual_mean":dev, "input_commit":"f6a5efe",
                 "input_sha256":data_hash,
                 "protocol_sha256":hashlib.sha256((ROOT/"research/KELLY_PROTOCOL.md").read_bytes()).hexdigest()}
    write_json(ROOT/"docs/kelly-selection.json",selection)
    print("Selected using development only:", selected, flush=True)
    stress = {name:run(data,target,True) for name,target in frames.items()}
    result = {}
    for name, sim in simulations.items():
        result[name] = {}
        for period in WINDOWS:
            r = window(sim.returns, period)
            s = score(r, benchmark, PERIODS_PER_YEAR, 4, sim.fills)
            delayed = score(window(stress[name].returns,period), benchmark, PERIODS_PER_YEAR,4,stress[name].fills)
            if name in multipliers:
                multiplier = window(multipliers[name],period)
                s["mean_multiplier"] = float(multiplier.mean())
                s["pct_at_2x_cap"] = float((multiplier >= 2).mean()*100) if name != "fixed_1_25" else None
            result[name][period] = {"metrics":s, "double_cost_extra_delay":delayed}
        print(name, result[name]["reused"]["metrics"], flush=True)
    uncertainty = None
    if selected:
        uncertainty = block_uncertainty(window(simulations[selected].returns,"reused"),
                                        window(simulations["base"].returns,"reused"))
    report = {"selection":selection, "results":result, "comparison_to_base":uncertainty,
              "note":"Reused historical tests and hypothetical fills. Kelly is estimated from lagged base returns and does not establish a durable edge."}
    write_json(ROOT/"docs/kelly-study.json",report)
    rows = [{"policy":name,"window":period,**details["metrics"]}
            for name, periods in result.items() for period,details in periods.items()]
    pd.DataFrame(rows).to_csv(ROOT/"docs/kelly-scorecard.csv",index=False)


if __name__=="__main__":
    main()
