"""Extract the V10 decision universe and the following M1 bars separately."""
from pathlib import Path
import sys
import numpy as np
import pandas as pd

OUT = Path(__file__).resolve().parent
sys.path.insert(0, str(OUT.parent / "crossflow"))
from shorts import SETS, jobs, early, inputs, prepare, label, VARS


def extract(root, dates):
    start, end, first = dates
    iterator = early if first == 2008 else jobs
    def load(symbol, cols):
        paths = sorted(p for p, _ in iterator(root) if p.name.startswith('OANDA_'+symbol)
                       and start[:4] <= p.name.split('_')[-1][:4] <= end[:4])
        t = pd.concat(pd.read_parquet(p, columns=['time', *cols]) for p in paths)
        t.index = pd.to_datetime(t.pop('time'), unit='s', utc=True)
        assert t.index.is_unique and t.index.is_monotonic_increasing and (t > 0).all().all()
        return t
    gold = load("XAU", ["open", "high", "low", "close"])
    silver = load("XAG", ["open", "close"])
    df = inputs(gold, silver, pd.bdate_range(start, end), 525,
                prepare(gold)[["vol", "range15"]]).dropna(subset=VARS)
    df = label(df[df.expansion], gold.open, [90, 120, 240]).assign(origin=first)
    before = df.date.dt.year < first
    t = df[~before]
    idx = gold.index.get_indexer(t.entryUTC)
    # Pack only bars at or before the first outage, repeating the liquidation open thereafter.
    last = gold.index.get_indexer(t.x240)
    assert (idx >= 0).all() and (last >= idx).all() and (last-idx <= 240).all()
    positions = np.minimum(idx[:, None]+np.arange(241), last[:, None])
    paths = gold[['open', 'high', 'low']].to_numpy()[positions]
    assert (last-idx == np.where(t.first_gap < 0, 240, t.first_gap)).all()
    print(first, len(df), len(t), flush=True)
    return df, paths


if __name__ == '__main__':
    data, bars = zip(*(extract(Path('/tmp/g9' if s[2]==2008 else '/tmp/g7'), s) for s in SETS))
    pd.concat(data, ignore_index=True).to_parquet(OUT/'inputs.parquet',index=False)
    np.savez_compressed(OUT/'paths.npz',bars=np.concatenate(bars))
