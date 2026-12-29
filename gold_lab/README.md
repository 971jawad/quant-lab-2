# Gold intraday research

This is a research simulator. It cannot submit orders or modify the DIV6, DIV8 or DIV9 accounts. The separate Pages repair is in commit 75b1080.

[New York paper comparison](NY_PAPER.md) tracks two separate simulated accounts on live quotes. [Paper dashboard](https://971jawad.github.io/quant-lab-2/gold-ny/)

[V13 gold research](frontier/README.md) tests volatility-based sizing, two Shanghai windows, tick execution and quarterly portfolio weights. [Interactive report](frontier/report.html)

[V12 gold research](refinement/README.md) measures the separate and combined effects of entry selection and variable exposure. [Interactive report](refinement/report.html)

[V11 gold research](attribution/README.md) tests whether earlier winners add up under one shared account limit. [Interactive report](attribution/report.html)

[V10 gold research](crossflow/README.md) covers cross-market signals, official BLS release dates, quote bursts, and limit orders. [Offline report](crossflow/report.html)

[V9 gold research](continuation/README.md) tests the next 30 minutes, new entry windows and the feasibility of the weekly target. Open the [offline dashboard](continuation/weekly.html) to compare results.

[V8 gold research](horizon/README.md) covers attainable movement, timed exits, multiple windows and the weekly profit goal. The [offline report](horizon/weekly.html) includes weekly cash flows and cost comparisons.

## Reproduction

Use Python 3.12, pandas, numpy and pyarrow. From gold_lab run

```sh
curl -fL https://huggingface.co/datasets/zaidsheikh0315/xauusd-historical-candles-2004-2026/resolve/main/15m.parquet -o /tmp/gold.parquet
python checks.py
python engine.py /tmp/gold.parquet
python selective.py /tmp/gold.parquet
python review.py /tmp/gold.parquet
```

The main program pins the archive by SHA256. The final check also reads the rolling XAUUSD candle cache from the sibling docs/gold-m15/state.json, so results there depend on the checkout. The original run used the ledger updated 2026-12-18 09:20:21 UTC. No secondary price verification. Epoch values interpreted as bar opens in the vendor clock. The session timezone needs verification before any prospective use.

## Decision process

The original ledger is filtered by XAUUSD into prior_gold.csv for audit. Different timeframes and outcome definitions preclude pooling those records as training labels. Signals compare EMA trend breakouts, pullback retests, morning long, midday reversal, PM breakouts and a clock control. Static variants retain the initial stop and time exit. A second exploratory pass compares wider stops with 1800-bar highs, two-sided extremes, dips, afternoon continuation and a daily long control. These are multiple comparisons. The 2012–18, 2019–22 and 2023–25 calendar blocks are retrospective. January 2026 was examined separately and the data-gap rule was revised after inspection.

The high rule takes the first eligible long after a candle closes above all prior 1800 highs. Enter next contiguous open from 01:15 through 20:45. Risk distance R is twice the larger of the last 20 bars' mean high-low range and 0.25% of signal close. Exit at the stop or 21:30 open. If a completed candle reached +1R, move protection to fee-adjusted break-even starting on the next bar. Trail two R behind the best price once tighter. Stops are tested before any tightening, and adverse gaps fill at open. A missing bar forces liquidation at the next available open, possibly overnight. No fresh entries for 1800 bars after gaps over four days. The engine handles at most one trade per model per day. No pyramiding. The daily control enters after the first eligible 02:00-hour bar with the same wider risk rule.

## Sizing and evidence

One unit of exposure represents $10,000 notional. Dollar columns use constant notional. CAGR and drawdown compound net daily exit returns, excluding intraday excursions. Flat includes zero-return days and skipped sessions. Only dates with candles count. Plus10 and plus100 are inclusive thresholds. One, four and eight basis points per side are illustrative all-in charges. No separate observed spread, order queue, market impact or account-specific commission simulation.

The allocator uses the previous 504 days of five strategy returns, shrinks the mean by half and covariance halfway toward its diagonal, then takes one eighth Kelly with nonnegative weights, 50% sleeve and 100% aggregate caps. Cash earns zero. This is a daily portfolio approximation, especially across gaps. The equal allocation provides a control. The selective pass is independent of this allocator.

The decision register screens at double the four-basis-point assumption. Any nonpositive block or drawdown over 12% disqualifies a model. Passing would only justify prospective review. No tested candidate cleared that screen. No scalable capacity estimate is supported by these bars.
