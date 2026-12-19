"""Build paid-exit labels, then make year-ahead magnitude and sign forecasts."""
from pathlib import Path
import sys
import numpy as np
import pandas as pd
from sklearn.ensemble import HistGradientBoostingClassifier, HistGradientBoostingRegressor

ROOT = Path(__file__).resolve().parent
sys.path.insert(0, str(ROOT.parent / "reaction"))
from study import SPECS
from get_data import jobs

H = np.array([15, 30, 60, 90, 120])
NY = "America/New_York"
MINUTE = 60_000_000_000
FEATURES = SPECS["full"]
PARAMS = dict(max_iter=45, learning_rate=.05, max_leaf_nodes=5, min_samples_leaf=60,
              l2_regularization=2., early_stopping=False, random_state=810)


def label(events, gold, horizons=H):
    """An unavailable entry cannot fill. An interruption liquidates at first observed open."""
    events = events.sort_values("entryUTC").reset_index(drop=True)
    clock = gold.index.as_unit("ns").asi8
    start = pd.DatetimeIndex(events.entryUTC).as_unit("ns").asi8
    grid = start[:, None] + MINUTE * np.arange(horizons[-1]+1)
    loc = clock.searchsorted(grid)
    assert (loc < len(clock)).all()
    missing = clock[loc] != grid
    first = np.where(missing.any(axis=1), missing.argmax(axis=1), horizons[-1])
    idx = np.flatnonzero(first > 0)
    a = events.iloc[idx].copy()
    a["entry"] = gold.values[loc[idx, 0]]
    a["first_gap"] = np.where(missing[idx].any(axis=1), first[idx], -1)
    for h in horizons:
        j = loc[idx, np.minimum(first[idx], h)]
        a[f"x{h}"] = gold.index[j]
        a[f"px{h}"] = gold.values[j]
        a[f"r{h}"] = 10000 * (a[f"px{h}"] / a.entry - 1)
    assert a.entryUTC.is_monotonic_increasing and a.entryUTC.is_unique
    if 120 in horizons and 60 in horizons:
        assert (a.x120 >= a.x60).all()
    return a.reset_index(drop=True)


def load(root, block):
    lo, hi = (2010, 2017) if block == "old" else (2018, 2026)
    files = sorted(p for p, url in jobs(root) if p.name.startswith("OANDA_XAU")
                   and lo <= int(p.name.split("_")[-1][:4]) <= hi)
    assert len(files) == (hi-lo+1)*12
    g = pd.concat(pd.read_parquet(p, columns=["time", "open"]) for p in files)
    g.index = pd.to_datetime(g.time, unit="s", utc=True)
    assert g.index.is_unique and g.index.is_monotonic_increasing and (g.open > 0).all()
    panel = pd.read_parquet(ROOT.parent / "reaction" / f"{block}.parquet")
    p = label(panel.loc[panel.available], g.open)
    assert len(p) == panel.available.sum() and (p.x60 == p.exitUTC).all()
    np.testing.assert_allclose(p.r60 * p.break_side, p.outcome * 10000)
    prior = pd.read_parquet(ROOT.parent / "reaction" / f"{block}_forecast.parquet")
    p["v7"] = p.entryUTC.map(prior.set_index("entryUTC").side)
    if block == "main":
        v = pd.read_csv(ROOT.parent / "expansion/signals_extended.csv", parse_dates=["date"])
        v = v.loc[v.clock.isin([240,525,630,780]) & v.v5.ne(0) &
                  (v.date <= "2026-11-06"), ["date","clock","v5","width"]].copy()
        v.columns = ["date", "slot", "v5", "width"]
        clock = v.date + pd.to_timedelta(v.slot + 1, unit="min")
        v["entryUTC"] = clock.dt.tz_localize(NY).dt.tz_convert("UTC")
        v5 = label(v, g.open)
        print("Reference signals and available entries", len(v), len(v5))
        v5.to_parquet(ROOT / "reference.parquet", index=False)
    return p


def fit(p, anchored=False):
    runs, audit = [], []
    years = p.date.dt.year
    for year in range(years.min()+3, years.max()+1):
        cutoff = pd.Timestamp(f"{year}-01-01", tz="UTC")
        start = years.min() if anchored else year-3
        train = p[(years >= start) & (years < year) & (p.x120 < cutoff)]
        test = p.loc[years == year].copy()
        assert train.x120.max() < cutoff <= test.trigger.min()
        assert test.v7.notna().all()
        audit.append([year, anchored, len(train), len(test), train.date.min(),
                      train.x120.max(), test.trigger.min()])
        cols = train[FEATURES]
        target = test[FEATURES]
        for h in H:
            ret = train[f"r{h}"] * train.break_side
            pos = ret > 0
            mag = ret.abs().clip(upper=ret.abs().quantile(.995))
            base = mag.groupby(train.slot).mean()
            test[f"base{h}"] = test.slot.map(base)
            model = HistGradientBoostingClassifier(**PARAMS).fit(cols, pos)
            prob = test[f"p{h}"] = model.predict_proba(target)[:,1]
            for mask, key in [(pos, "gain"), (~pos, "loss")]:
                reg = HistGradientBoostingRegressor(**PARAMS).fit(cols[mask], mag[mask])
                test[f"{key}{h}"] = np.maximum(reg.predict(target), 0)
            up = prob * test[f"gain{h}"]
            down = (1-prob) * test[f"loss{h}"]
            test[f"mag{h}"] = up + down
            test[f"edge{h}"] = (up-down) * test.break_side
        runs.append(test)
    return pd.concat(runs, ignore_index=True), pd.DataFrame(audit, columns=
        "year anchored training_n test_n first_train last_label first_trigger".split())


if __name__ == "__main__":
    folds, output = [], []
    for block in ["old","main"]:
        p = load(Path(sys.argv[1]), block)
        print(block, len(p), flush=True)
        for anchored in [False, True]:
            a, log = fit(p, anchored)
            folds.append(log)
            if not anchored:
                panel = a
            else:
                assert a.entryUTC.equals(panel.entryUTC)
                for k in ("edge", "mag"):
                    for h in H:
                        panel[f"anch_{k}{h}"] = a[f"{k}{h}"]
        output.append(panel)
    pd.concat(folds).to_csv(ROOT / "folds.csv", index=False)
    pd.concat(output, ignore_index=True).to_parquet(ROOT / "breaks.parquet", index=False)
