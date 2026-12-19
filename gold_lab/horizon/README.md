# Gold Lab V8 | How much movement can an intraday strategy capture?

**A longer hold helped the 08:45 New York signal. Most of the recent gain came from three weeks.** No portfolio met the $100 weekly average or recorded a $1,000 week. These simulations do not place orders. No paper or live settings changed.

[Open the weekly report locally](weekly.html) to compare the distributions, adjust costs, exclude partial weeks and export any displayed series. [Protocol and exploratory additions](PROTOCOL.md) describe how earlier results informed later tests.

## What counts toward the weekly goal

Use a $10,000 reference account with up to $10,000 of fixed exposure at a time. Net profit is the sum of winning trades less losses and modeled execution costs, before tax. Each New York trading date belongs to a week ending Friday. Include holidays, weeks without trades and boundary weeks, with a separate check for complete weeks. There is no assumption of five equal daily profits. A $100 week earns 1% and a $1,000 week earns 10% on this base. A $1,100 week clears both thresholds but lies outside the literal $100–$1,000 band. A $500 week followed by four flat weeks averages $100 and reaches $100 once in five weeks.

At 2 basis points per side, a roughly flat $10,000 round trip costs about $4. Fees apply to the actual opening and closing notionals. Dollar figures do not compound. Drawdown and growth metrics use a separate compounded daily return series. The dashboard includes all nontrading weeks when computing mean and median.

## What changed

### Scheduled exits on the original 08:45 signal

Decide using bars closed before 08:45. Wait one minute and enter at the 08:46 open. For each year choose from 30 through 240 minutes in 30-minute increments. Start at 90 minutes. After 30 prior trades, compare net returns on each duration with the same prior entries held 90 minutes. Switch only if the largest mean improvement after subtracting one paired standard error is positive. Reset history between the two panels. No decision uses current-year outcomes. The set of longer durations was added after examining earlier results, so the replay is exploratory.

| Interval | Weekly mean at 90 min | Annual choice | Weekly median | $100+ weeks | $1,000+ | Without best three | Worst week |
|---|---:|---:|---:|---:|---:|---:|---:|
| 2013–17 | −$3.90 | −$2.95 | $0 | 5/261 | 0 | −$4.72 | −$141.06 |
| 2021–25 | $3.86 | $4.33 | $0 | 20/262 | 0 | $1.43 | −$234.46 |
| 2026 through Nov 6 | $11.26 | $27.49 | $0 | 6/45 | 0 | $1.26 | −$273.88 |

In 2026 the rule chose 240 minutes, exiting at 12:46. The 64 trades earned a simulated $1,237.03. There were 17 profitable, 12 losing and 16 idle weeks. The weeks ending January 30, February 6 and March 6 contributed 95.7% of the total. Using only 44 complete weeks gives $28.11 per week. Doubling costs reduces the 45-week mean to $21.81 and the mean excluding the three best positive weeks to −$3.50. The corresponding 2021–25 means at double cost were $0.31 and −$2.43.

The recent 95% block-bootstrap interval for the weekly mean spans −$7.18 to $71.85. The paired improvement over 90 minutes was $16.23, with an interval of −$1.09 to $41.57. Selecting the largest observed mean among many comparisons inflates expectations. The analysis provides no guarantee of future gains.

Holding from 08:46 until 10:46 beat holding until 10:16 on average in all three intervals. Opening a fresh position at 10:16 with the same direction and closing at 10:46 earned −$0.28, −$1.75 and $4.32 per week respectively. A second set of fills consumed much of the late move.

### Forecasting movement and direction

The breakout dataset contains 7,672 walk-forward forecasts. The four New York windows start at 03:00, 08:30, 10:15 and 13:00. The first qualifying five-minute break of the prior hour is followed by one minute for confirmation and one minute for routing. The trade is scheduled before observing the entry open. A new entry is skipped while a position is open. Missing entry bars cannot be filled. Missing bars after entry trigger a close at the first observed open, which can be earlier or later than the planned exit. These gap trades stay in the results.

For each of 15, 30, 60, 90 and 120 minutes, estimate continuation probability p and the mean remaining absolute return for continuation G and failure L. Expected magnitude is pG + (1−p)L. Signed edge along the breakout is pG − (1−p)L. This values movement at scheduled exits. Intrabar extremes cannot be assumed realizable. The primary rule picks maximum absolute signed edge, requires 6 bp projected gross advantage and 12 bp movement, then follows or reverses. It averaged −$13.23, −$6.66 and $1.17 weekly in the three periods. Breakout samples extend through Dec 10 in 2026.

Two-hour movement in the highest forecast fifth averaged 56.28 bp versus 22.98 in the lowest fifth during 2026. The model underpredicted average size, with a forecast of 27.96 bp against 38.73 observed. Full-period quantiles are a diagnostic only. A separate rule uses only the preceding 100 to 500 forecasts in each window and the current predicted direction. At 120 minutes it earned $25.16 weekly in 2026, median −$10.78, with 12 of 50 weeks at $100 or more and 26 losing weeks. It lost $8.62 weekly in 2013–17 and $12.08 in 2021–25. Double costs reduced the 2026 mean to −$1.72. Matching all 336 filled trades and sides and shortening exits to 60 minutes brought the recent mean to $1.74. The paired difference interval includes zero.

### Multiple windows and allocation

The six scheduled decisions are 02:00, 04:15, 06:30, 08:45, 11:00 and 13:15. Each retains V5's price, silver and lagged macro inputs and depth-two direction tree. The 327 modern 08:45 signals match the archived decisions. Using up to 120 minutes per trade avoids schedule overlap. Separate clocks can still share economic risks. The combined prior-duration rule earned −$12.22, $1.16 and $10.54 per week. The corresponding 08:45-only rule earned −$2.90, $4.03 and $21.03.

Of the 42 quarterly decisions with prior data, 30 admitted no sleeve and 12 admitted one. There was never a pair of qualifying clocks to diversify. The 2026 quarterly fixed rule averaged $0.33 weekly and one-sixteenth Kelly $0.39. No fractional Kelly variant met the target. Covariance is shrunk halfway toward its diagonal. Kelly subtracts one standard error from expected weekly returns, limits each position to 1x, and halves exposure the day after drawdown passes 5% while it remains above 5%. Equal risk, 8% volatility targeting and fixed sizing use the same eligibility and brake. The stress tests preserve the sizes chosen at 2 bp.

## Evidence and limitations

- **Files.** Unprefixed CSVs cover breakout forecasts and the four original V5 clocks. The grid, rank, segments, timing, sizing and ticks prefixes mark separate studies. See stats for cost and risk metrics, weekly for the cash flows, bootstrap for paired comparisons and trades for selected timestamped ledgers. In timing files, yearly is the annual choice and adaptive labels the 120-minute reference. In segments files, adaptive is the 10:16 entry. In rank files, adaptive means a pooled two-hour rank, local_120 uses per-window rankings. The primary studies use adaptive for the pre-entry duration choice. All qualifying rules, including failed ones, are retained.
- **Units.** One bp of $10,000 is $1. For a fixed position, net2 gives both net bp and net dollars at two bp per side. netR2 divides by the pre-entry risk distance in bp. Timed exits have no protective stop and one R is only a reference unit. maxDD is positive peak-to-trough drawdown at daily closes, CAGR is compound annual growth, calmar is CAGR divided by drawdown, and annual_over_DD uses 252 times mean daily return as the numerator. Intraday losses can be larger.
- **Inference.** Each held-out year uses earlier observations. Rolling training uses three prior years, with expanding history as a control. Five thousand circular four-week resamples preserve paired comparisons. Intervals are pointwise. Adjusted one-sided probabilities use the maximum centered standardized statistic per family, interval and cost. They cannot correct for all earlier research. No data here are an untouched or prospective holdout. A fixed gold instrument avoids choosing a surviving basket but data-source and coverage bias remain.
- **Quotes.** The 129 Tickmill-labelled dates from June 2 through November 27, 2025 overlap a development sample. The file clock equals New York plus seven hours in this archive. Observe a quote, wait at least a second, enter and exit on opposite sides of the book, then add one bp per side. Stress adds another estimated spread and fee pair. The annual 08:45 rule chose 210 minutes in 2025. Its 36 trades averaged $13.65 weekly and $10.62 under stress. This cannot verify 2026 fills. Other years use OANDA-labelled minute bars and fee scenarios. Data gaps, quote delays, revisions in macro data, financing, queue position and market impact limit the estimates. No capacity claim is made.
- **Research memory.** The SQLite evidence table includes V8 and prior experiments. Row hashes deduplicate repeated observations. The raw forecast and opportunity panels are bundled separately as parquet. The hindsight_only file gives loose ceilings with impossible direction knowledge, optional abstention and no occupancy restrictions. These values do not enter any strategy.

## Reproduction

Use Python 3.12 in gold_lab. The package contains the generated panels for verification. The repository omits large parquet and SQLite files. The scripts expect the existing expansion signals, specialist quote calendar and the two macro series under data/external.

    python -m pip install -r horizon/requirements.txt
    export OMP_NUM_THREADS=1 OPENBLAS_NUM_THREADS=1 MKL_NUM_THREADS=1
    python horizon/verify.py
    python horizon/view.py

For a rebuild from raw data, retrieve the pinned monthly bars and the Tickmill quote archive. The latter uses the original file list and is not version pinned. Run the V7 preparation if the reaction parquet files are missing.

    python reaction/get_data.py /tmp/g7
    bash reaction/run.sh /tmp/g7
    python get_ticks.py /tmp/metals
    bash horizon/run.sh /tmp/g7 /tmp/metals

The public sources are bunqi's OANDA-labelled Hugging Face datasets, Snail000's Tickmill-XAUUSD-Ticks and the repository's DGS10 and DTWEXBGS series from FRED. The two macro differences are lagged by seven calendar days and may reflect subsequent revisions. No upstream tick or minute archive is bundled.
