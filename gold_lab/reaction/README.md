# Gold Lab V7 | Can a breakout pay for the trade?

The conditional model missed the $100 weekly target in every period. On the 62 entries selected in 2026 through December 10, even hindsight-perfect directions and cost-free abstention would have earned only $32.24 per week at two basis points per side with the original times, one-hour exits and $10,000 notional. The other 619 opportunities did contain price movement. Always following all 681 lost $61.12 per week and always fading lost $47.83. The model's 2026 direction AUC was 0.497, close to chance.

The strongest practical constraint is the combination of infrequent entries and small one-hour moves. Leverage would scale losses too. Increasing frequency without better direction forecasts raised trading costs. No rule was promoted. The previous 08:45 reference still depends on exceptional weeks. Conditional veto and reversal changed only three trades from January through November 6, 2026. Neither kept average results positive after removing its three largest weeks.

## Reading the study

Open weekly.html locally to switch among the rule, costs and dates. PROTOCOL.md documents which tests were planned and which were added later. Main files cover 2021–25 and January 1–December 10, 2026. Old files are the separate 2013–17 check. The original V5 reference uses January through Nov 6 in 2026 so the denominator differs from the new model. The tick sample covers 129 dates, June–November 2025, and overlaps the discovery years.

- **Signals.** A completed five-minute expansion breaks a prior hourly extreme. The first additional minute tells whether the price remained beyond that level. Only then is direction determined, followed by 60 seconds of routing delay. The model forecasts whether price ends the next hour farther in the breakout direction. It predicts the median of the maximum favorable and adverse moves independently with separate quantile regressions. Both excursions use the breakout side as reference, even if the eventual position is reversed. Timestamps are UTC except for New York decision dates and window codes (minutes after midnight). Missing context data are handled natively by the trees.
- **Attribution.** Compare main_stats.csv with main_bootstrap.csv and the corresponding old files. Levels.csv separates a level that held, an immediate rejection, a failed hold and a late reclaim. Groups overlap. AUC measures ranking skill, not P&L. Intervals use 3,000 paired circular four-week resamples. Adjusted p values use the maximum centered standardized bootstrap statistic across alternatives and contrasts within one period and cost, not across all earlier research. Performance is historical, with reused periods, data gaps and research selection uncertainty.
- **Costs and risk.** Gross move is exit divided by entry minus one. Net returns charge each side on its own notional. Primary sizing is fixed. Protected exits test one initial risk unit against a two-unit target with adverse ties first. One unit is twice the median five-minute range divided by pre-confirmation price, bounded at 0.25% and 0.85%. Scaled size uses a 0.25% nominal account budget, never exceeds equity and is reduced further when the reference 4 bp round trip exceeds 10% of the initial risk distance. Cost stresses keep the same size. Only the protected test actually has a stop. Nominal risk budgets cannot guarantee loss limits. One selected 2021 trade and two selected earlier trades had delays above five minutes. Delayed closing marks are attributed to entry date and omit funding.
- **Quote replay.** Use observed Tickmill-labelled bid/ask sides and wait at least one second after the sizing quote. Include one extra bp per side. Double stress adds a second estimated spread and another fee pair. Inclusive sizing budgets for the nominal stop distance plus observable spread and two fees, independent of the direction score. The original spread threshold did not bind on the 51 selected quote entries. Three missing observations were outside the primary selection. No order queue, financing or size-dependent impact is inferred. The clock uses New York time plus seven hours, previously checked by quote/price correlation.
- **Ordinary weeks.** The decision table records prior-only quarterly lookbacks, including rejected directions. Strict filtering can leave very few trades. The hindsight table is an impossible upper bound for unchanged entry and exit times only. It is excluded from trade selection. Idle weeks are included everywhere. All dollars use $10,000 fixed notional and no compounding. Drawdown and growth columns use compounded daily returns. The worst intraday drawdown may be larger.

## Reproduction

From gold_lab, use Python 3.12 with pandas, numpy, scikit-learn and pyarrow. In the download, the intermediate parquet files allow verification without redownloading raw quotes. SQLite contains evidence from prior versions, including failures. Upstream files are not redistributed in the download.

    export OMP_NUM_THREADS=1 OPENBLAS_NUM_THREADS=1 MKL_NUM_THREADS=1
    python reaction/verify.py

For a full replay with fresh downloads, run these commands from gold_lab. Market files are from bunqi's OANDA-labelled Hugging Face archives, pinned by revision in get_data.py. Earlier cached gold and silver bars can be reused. Tickmill-labelled historical quotes are from Snail000. The scripts also use specialists/quotes.csv and expansion/trades.csv for alignment and the V5 comparison.

    python reaction/get_data.py /tmp/g7
    bash reaction/run.sh /tmp/g7
    python get_ticks.py /tmp/metals
    python reaction/quotes.py /tmp/metals
    python reaction/ordinary.py
    python reaction/diagnostics.py
    python reaction/verify.py
    python reaction/view.py
    python memory.py
