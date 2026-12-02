"""Produce auditable per-market scores, archived results, and a development PBO."""
import argparse
from itertools import combinations
from pathlib import Path

import numpy as np
import pandas as pd

from qlab.improvements import CANDIDATES, UNIVERSE, candidate_targets, policy
from qlab.production import MARKETS, PERIODS_PER_YEAR, simulate_targets
from qlab.scorecard import equity_benchmark, score
from run_improvements import SPLIT, RESERVED, START
from run_quant_lab2 import ROOT, read_market, write_json


def pbo(returns, blocks=10):
    """CSCV rank of the training winner in its complementary contiguous blocks."""
    groups = np.array_split(returns.to_numpy(), blocks)
    log_odds = []
    for chosen in combinations(range(blocks), blocks // 2):
        train = np.concatenate([groups[i] for i in chosen])
        test = np.concatenate([groups[i] for i in range(blocks) if i not in chosen])
        winner = int(np.argmax(train.mean(axis=0)/np.maximum(train.std(axis=0, ddof=1),1e-12)))
        ranks = pd.Series(test.mean(axis=0)/np.maximum(test.std(axis=0, ddof=1),1e-12)).rank()
        rank = ranks.iloc[winner]/(1 + len(ranks))
        log_odds.append(np.log(rank/(1-rank)))
    return {"probability":float(np.mean(np.asarray(log_odds) <= 0)),
            "combinations":len(log_odds),"blocks":blocks,"strategies":list(returns.columns),
            "scope":"Development-only CSCV across six candidate policies. Includes related models and inherits historical universe selection."}


def archived(frozen):
    result = []
    es = read_market(frozen, "ES", "2026-11-14T20:00Z").close.rename("market")
    for directory in ("research","results","results2","results3","results_ict"):
        for path in sorted((frozen/directory).rglob("*.csv")):
            relative = str(path.relative_to(frozen))
            try:
                frame = pd.read_csv(path)
            except (ValueError, OSError):
                continue
            if frame.empty:
                continue
            if any(name in frame for name in ("sharpe","Sharpe","cagr_pct","expectancy_R")):
                for index,row in frame.iterrows():
                    reported = row.to_dict()
                    result.append({"source":relative,"line":index+2,
                                   "evidence":"Archived summary. Columns report original methodology; trial and fill assumptions vary.",
                                   **reported})
            elif "ret" in frame and len(frame.columns) >= 2:
                dates = pd.to_datetime(frame.iloc[:,0],format="mixed",errors="coerce",utc=True).dt.tz_convert(None).dt.normalize()
                daily = pd.Series(pd.to_numeric(frame.ret,errors="coerce").to_numpy(),index=dates).dropna()
                daily = daily[daily.index.notna()]
                # Retain source even when the frequency or dating is ambiguous.
                if daily.index.has_duplicates or not len(daily) or (daily <= -1).any():
                    continue
                result.append({"source":relative,"model":path.stem,
                               "evidence":"Archived return stream. Provenance and execution assumptions vary. Recomputed metrics withheld for synthetic weekly COT.",
                               **({"total_return_pct":100*((1+daily).prod()-1),"n_days":len(daily)}
                                  if "cot" in path.stem else score(daily.sort_index(),es.reindex(daily.index.union(es.index)).sort_index().ffill().reindex(daily.index.sort_values()).pct_change(),PERIODS_PER_YEAR,4572))})
    return pd.DataFrame(result)


def main(frozen):
    data = {k:read_market(ROOT,k) for k in MARKETS}
    target = pd.read_csv(ROOT/"artifacts/target_history.csv",index_col=0,parse_dates=True)
    index = target.index
    reference = equity_benchmark(data,index)
    result = []
    panel = {}
    frames = {"baseline":target}
    frames.update({name:candidate_targets(data,index,name) for name in CANDIDATES})
    for name,frame in frames.items():
        model = simulate_targets(data,frame,risk=True,**(policy(name) if name in CANDIDATES else {}))
        if name in CANDIDATES:
            panel[name] = model.returns.loc[START:].loc[lambda r:r.index<SPLIT]
        for window,limit,end in (("development",START,SPLIT),("reused_oos",SPLIT,RESERVED),("reserved",RESERVED,"2100-01-01")):
            for market in ("portfolio", *frame.columns):
                value = model.returns if market=="portfolio" else model.contributions[market]
                value = value[(value.index>=limit)&(value.index<end)]
                fills = model.fills if market=="portfolio" or model.fills.empty else model.fills[model.fills.market==market]
                result.append({"strategy":name,"market":market,"window":window,
                               "return_definition":"portfolio" if market=="portfolio" else "allocated contribution, not standalone trading",
                               **score(value,reference,PERIODS_PER_YEAR,6,fills)})
    pd.DataFrame(result).to_csv(ROOT/"docs/strategy-scorecard.csv",index=False)
    old = archived(frozen)
    old.to_csv(ROOT/"docs/legacy-scorecard.csv",index=False)
    study_path = ROOT/"docs/experiment.json"
    import json
    study = json.loads(study_path.read_text())
    study["pbo_development"] = pbo(pd.DataFrame(panel).dropna())
    study["archived_scorecard_rows"] = len(old)
    write_json(study_path,study)
    print(f"Scorecard rows {len(result)}. Archived rows {len(old)}. PBO {study['pbo_development']}")


if __name__=="__main__":
    cli = argparse.ArgumentParser(description=__doc__)
    cli.add_argument("--frozen",type=Path,required=True)
    main(cli.parse_args().frozen)
