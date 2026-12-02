"""LIVE PRICE FEED — extends the HistData history with fresh daily bars.

Why this exists: the 15-minute HistData archive is published with a ~2 month lag
and requires a multi-hour scrape, so without this the dashboard would freeze on
stale positions forever. This appends recent bars from Yahoo so the book keeps
rolling on its own.

CRITICAL detail, verified before building: Yahoo's DAILY bars close at a
different time than our ET-day convention, which destroys day-over-day return
alignment (EURUSD correlation 0.07, USDJPY 0.00). Rebuilding ET-day bars from
Yahoo HOURLY data fixes it completely:

    market   naive daily corr    ET-day-from-hourly corr
    XAUUSD        0.761                   0.973
    MNQ           0.868                   0.990
    ES            0.868                   0.989
    EURUSD        0.070                   0.991
    USDJPY        0.002                   0.984
    JPXJPY        0.142                   0.803

So the feed always resamples hourly -> ET day, and REFUSES to append if the
overlap correlation falls below MIN_CORR (a guard against the vendor silently
changing a contract, which has already bitten this project once).
"""
import json
import sys
from pathlib import Path

import numpy as np
import pandas as pd
import yfinance as yf
from qlab.production import completed_bars, validate_bars

ROOT = Path(__file__).parent
LIVE = ROOT / "data" / "live"
ET = "America/New_York"
MIN_CORR = 0.70
MIN_OVERLAP = 30

# our instrument -> Yahoo symbol. Futures where possible, cash index for Nikkei.
YMAP = {"XAUUSD": "GC=F", "MNQ": "NQ=F", "ES": "ES=F", "EURUSD": "EURUSD=X",
        "USDJPY": "USDJPY=X", "WTIUSD": "CL=F", "JPXJPY": "^N225"}


def hist_daily(inst):
    """The frozen daily series (committed to the repo, so CI works without the
    multi-hundred-MB 15-minute archive)."""
    f = ROOT / "data" / "daily" / f"{inst}.csv"
    if f.exists():
        d = pd.read_csv(f, index_col=0, parse_dates=True)
        d.index = pd.to_datetime(d.index).tz_localize(None).normalize()
        return d
    from run_research import load_15m, to_tf
    PSER = {"XAUUSD": "XAUUSD", "MNQ": "NSXUSD", "ES": "SPXUSD",
            "EURUSD": "EURUSD", "USDJPY": "USDJPY", "WTIUSD": "WTIUSD",
            "JPXJPY": "JPXJPY"}
    d = to_tf(load_15m(PSER[inst]), "1d")
    d.index = d.index.tz_convert(ET).tz_localize(None).normalize()
    return d


def yahoo_daily_fallback(symbol):
    """Plain daily bars. Hourly only reaches back ~730 days, so a series whose
    frozen history ended long ago (WTI ended 2023-12) has NO hourly overlap to
    verify against. Daily reaches back years, so it is the correct fallback for
    the OVERLAP CHECK even though hourly is preferred for bar-convention match."""
    d = yf.download(symbol, start="2015-01-01", interval="1d",
                    auto_adjust=False, progress=False)
    if d is None or len(d) == 0:
        return None
    if isinstance(d.columns, pd.MultiIndex):
        d.columns = d.columns.get_level_values(0)
    d = d.rename(columns=str.lower)[["open", "high", "low", "close"]].dropna()
    d.index = pd.to_datetime(d.index).tz_localize(None).normalize()
    return d


def yahoo_et_daily(symbol, period="730d"):
    """Yahoo hourly -> ET-day OHLC, matching the HistData bar convention."""
    d = yf.download(symbol, period=period, interval="1h",
                    auto_adjust=False, progress=False)
    if d is None or len(d) == 0:
        return None
    if isinstance(d.columns, pd.MultiIndex):
        d.columns = d.columns.get_level_values(0)
    d = d.rename(columns=str.lower)[["open", "high", "low", "close"]].dropna()
    d.index = pd.to_datetime(d.index, utc=True).tz_convert(ET)
    g = d.resample("1D")
    out = pd.DataFrame({"open": g["open"].first(), "high": g["high"].max(),
                        "low": g["low"].min(), "close": g["close"].last()}).dropna()
    out.index = out.index.tz_localize(None).normalize()
    return completed_bars(out)


def append_closed_extension(path, incoming, now=None):
    """Never rewrite completed history or truncate it to Yahoo's rolling window."""
    incoming = completed_bars(validate_bars(incoming), now)
    if incoming.empty:
        raise ValueError("No completed extension bars")
    original_text = None
    if path.exists():
        original_text = path.read_text()
        original = validate_bars(pd.read_csv(path, index_col=0, parse_dates=True, float_precision="round_trip"))
        old = completed_bars(original, now)
        added = incoming[incoming.index > old.index[-1]] if len(old) else incoming
        if len(old) and len(added) and (added.index[0] - old.index[-1]).days > 7:
            raise ValueError("Refusing an unexplained gap in the live extension")
        incoming = pd.concat([old, added])
    temp = path.with_suffix(".tmp")
    validate_bars(incoming)
    if original_text is not None and len(old) == len(original):
        # Keep the original bytes, avoiding repeated CSV float round trips.
        if added.empty:
            return incoming
        temp.write_text(original_text.rstrip("\n") + "\n" + added.to_csv(header=False))
    else:
        incoming.to_csv(temp)
    temp.replace(path)
    return incoming


def main():
    LIVE.mkdir(parents=True, exist_ok=True)
    report = []
    for inst, sym in YMAP.items():
        if inst == "WTIUSD":
            report.append({"market": inst, "status": "retired",
                           "reason": "Legacy CFD cannot be joined to CL=F. Fresh futures reference is published separately."})
            continue
        try:
            hist = hist_daily(inst)
        except Exception as e:
            print(f"  {inst:8} SKIP (no base history: {str(e)[:40]})")
            report.append({"market": inst, "status": "failed", "reason": str(e)[:160]})
            continue
        try:
            y = yahoo_et_daily(sym)
        except Exception as e:
            report.append({"market": inst, "status": "failed", "reason": str(e)[:160]})
            continue
        if y is None or y.empty:
            print(f"  {inst:8} SKIP (no Yahoo data for {sym})")
            report.append({"market": inst, "status": "failed", "reason": "empty Yahoo response"})
            continue

        j = pd.concat([hist["close"], y["close"]], axis=1,
                      keys=["h", "y"]).dropna()
        src = "hourly->ET-day"
        if len(j) < MIN_OVERLAP:
            # hourly could not reach back far enough; verify against daily instead
            try:
                y2 = yahoo_daily_fallback(sym)
            except Exception as e:
                report.append({"market": inst, "status": "failed", "reason": str(e)[:160]})
                continue
            if y2 is not None and not y2.empty:
                j2 = pd.concat([hist["close"], y2["close"]], axis=1,
                               keys=["h", "y"]).dropna()
                if len(j2) >= MIN_OVERLAP:
                    y, j, src = y2, j2, "daily-fallback"
        if len(j) < MIN_OVERLAP:
            print(f"  {inst:8} REFUSED — overlap only {len(j)} bars (hourly and daily)")
            report.append({"market": inst, "status": "refused", "reason": "overlap"})
            continue
        corr = float(j["h"].pct_change().corr(j["y"].pct_change()))
        lvl = float(((j["h"] - j["y"]).abs() / j["y"]).median() * 100)
        if not (corr >= MIN_CORR):
            print(f"  {inst:8} REFUSED — return corr {corr:.3f} < {MIN_CORR} "
                  f"(vendor mismatch?)")
            report.append({"market": inst, "status": "refused",
                           "reason": f"corr {corr:.3f}"})
            continue

        # LEVEL BACK-ADJUSTMENT. Yahoo's symbol is often a different contract
        # from the frozen series (e.g. our XAUUSD is SPOT but GC=F is FUTURES,
        # which carries a basis). Returns match, LEVELS do not — and a level jump
        # at the seam corrupts every momentum lookback that spans it. So rescale
        # the appended bars by the overlap ratio to make the splice continuous.
        adj = float((j["h"] / j["y"]).tail(60).median())
        if not (0.5 < adj < 2.0):
            print(f"  {inst:8} REFUSED — implausible level adjustment {adj:.3f}")
            report.append({"market": inst, "status": "refused",
                           "reason": f"level adj {adj:.3f}"})
            continue
        y = y.mul(adj)

        # keep only bars strictly newer than the frozen history
        new = y[y.index > hist.index[-1]]
        if new.empty:
            print(f"  {inst:8} up to date (hist ends {hist.index[-1].date()}, "
                  f"corr {corr:.3f})")
            report.append({"market": inst, "status": "current",
                           "hist_end": str(hist.index[-1].date()),
                           "corr": round(corr, 3)})
            continue
        try:
            path = LIVE / f"{inst}_ext.csv"
            previous_count = 0
            # Keep already-published levels immutable. Anchor subsequent bars
            # to the existing extension, rather than revising its entire past.
            if path.exists():
                previous = validate_bars(pd.read_csv(path, index_col=0, parse_dates=True))
                previous_count = len(previous)
                overlap = previous.index.intersection(new.index)
                if not len(overlap):
                    raise ValueError("No overlap with existing live extension")
                anchor = overlap[-1]
                new = new * (previous.loc[anchor, "close"] / new.loc[anchor, "close"])
            new = append_closed_extension(path, new)
            added = len(new) - previous_count
        except ValueError as e:
            report.append({"market": inst, "status": "refused", "reason": str(e)})
            continue
        print(f"  {inst:8} +{added:>3} bars -> {new.index[-1].date()}  "
              f"(corr {corr:.3f}, raw level diff {lvl:.2f}%, x{adj:.4f} adj, {src})")
        report.append({"market": inst, "status": "extended" if added else "current", "added": added,
                       "extension_bars": len(new),
                       "hist_end": str(hist.index[-1].date()),
                       "live_end": str(new.index[-1].date()),
                       "corr": round(corr, 3), "level_diff_pct": round(lvl, 3),
                       "level_adjustment": round(adj, 5), "overlap_source": src})

    report_path = ROOT / "research" / "live_feed.json"
    temp = report_path.with_suffix(".tmp")
    temp.write_text(json.dumps({"checked_utc": pd.Timestamp.now(tz="UTC").isoformat(),
                    "min_corr_guard": MIN_CORR, "markets": report},
                   indent=2, default=str))
    temp.replace(report_path)
    ok = sum(1 for r in report if r["status"] in ("extended", "current"))
    active_count = len(YMAP) - 1
    print(f"\n{ok}/{active_count} supported markets healthy -> research/live_feed.json")
    return 0 if ok == active_count else 1


if __name__ == "__main__":
    print("LIVE PRICE FEED — Yahoo hourly resampled to ET-day\n")
    sys.exit(main())
