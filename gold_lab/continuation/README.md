# Gold Lab V9 | How much can better exits and more trades add?

**Keep the prior strategy as a research benchmark. The new portfolio fell short of $100 a week.** It cleared $100 more often in 2026, at the cost of more losing weeks, more drawdown and less total profit. No trading configuration changed.

Open [the weekly report](weekly.html) locally to compare the experiments, dates, fees and complete weeks. The [protocol](PROTOCOL.md) separates the main experiment from the later short and schedule comparisons. The 2009 backward check used newly sourced minute bars and was run after the code was frozen.

## Results on the $10,000 account

Dollar P&L assumes at most $10,000 fixed notional open, with no reinvestment. Each entry and exit pays 2 basis points on its own notional. Weeks are labeled by Friday and include inactivity and boundary weeks. In the evening schedule tests the business date is the following New York session. A daily-close return series is compounded separately for CAGR and drawdown.

| Combined portfolio | Trades | Mean per week | Median | $100 or more | Without top three | 95% interval for mean |
|---|---:|---:|---:|---:|---:|---:|
| 2009 backward check | 40 | $6.39 | $0 | 2/53 | −$1.05 | −$5.53 to $17.94 |
| 2013–17 | 266 | −$2.27 | $0 | 9/261 | −$5.78 | −$9.22 to $5.11 |
| 2021–25 | 269 | $7.42 | $0 | 23/262 | $3.74 | −$0.73 to $16.35 |
| 2026 to Nov 6 | 131 | $23.00 | $0.13 | 10/45 | −$2.84 | −$19.80 to $67.72 |

No combined week reached $1,000. The 44 full 2026 weeks averaged $23.53. At 4 bp per side the 45-week average fell to $11.36 and at 8 bp it fell to −$11.92. The compounded daily path had a 7.21% drawdown at 2 bp. The worst week lost $237.59. A larger intraday drawdown is possible. There is no protective stop in these timed-exit simulations.

### Where the money went

In 2026 the V8 annual duration rule earned $1,237.03. Re-evaluating positions reduced it to $1,047.28. The 67 additional trades all came from the Asian window and lost $12.06 net. London and New York afternoon passed no 8 bp forecast threshold. Combined profit was $1,035.22 after $523.85 of modeled costs. Against V8 the new rule added four $100 weeks, six losing weeks and 3.11 percentage points of daily-close drawdown. The paired 95% interval for the change in weekly mean ran from −$29.39 to $20.98.

The 2021–25 result improved from V8's $4.33 to $7.42 a week. Simply holding all original entries four hours earned $7.86. Rechecking only winners earned $8.22. The differences do not establish reliable forecasting skill. Neither blindly following the three directional session hypotheses nor reversing the signals solved the problem. No additional window met the prior-profit and minimum-count rule. With no pair of independently profitable added windows, there was no new basis for portfolio Kelly sizing.

### The target requires more than lower fees

The 2026 combined trades earned 11.90 bp gross per trade. At the observed frequency the $100 average needed 38.35 bp gross per trade. Even zero fees would have given only $34.65 per week. The model captured the correct direction on 59.15% of absolute price movement, weighted by move size. The target would have required 79.47% if every selected trade remained in place. This is a magnitude-weighted share, distinct from the fraction of winning trades.

For a necessary feasibility check, freeze both the filled time and exit for each opportunity. Give an imaginary trader the better direction and free abstention if neither side covers expenses. In 2021–25 the resulting upper bound was $50.70 per week. With those 269 trades even perfect foresight would be insufficient. In 2026 the bound rose to $178.05, but only 23 of 45 weeks could clear $100. The bound applies only to that exact list of times at fixed exposure. It cannot rank novel trades or forecast realizable income. The separate hindsight files allow switching among all eight exits on the older V5 entries. These computations are isolated from every model.

### Exploratory checks

- **Short signals.** The 52 short positions among 64 fixed four-hour trades earned $1,233.93 in 2026. Sampling the same number of equally eligible high-volatility dates in each year, without replacement, yielded a mean of $18.02 a week versus the model's $27.42. In 5,000 randomizations, about 9.4% matched or exceeded the observed total. In 2021–25 it was 4.4%, and in 2013–17 it was 48.1%. These are post-selection diagnostics, unadjusted for discovering the short leg. They condition on the counts per year and do not preserve clustering.
- **Trend filter.** Keep all shorts and require the 08:45 gold mark above its trailing 200-session mean for longs, with at least 175 marks. The 2026 result of $30.09 per week had a zero median, 7 weeks above $100 and a bootstrap interval of −$7.08 to $75.81. It lost $2.05 a week in 2013–17 and earned $6.88 in 2021–25. At double costs, excluding the three strongest recent weeks left −$0.14 per week. This filter was investigated after seeing the side split.
- **Clock search.** Each year compares 324 start, duration and side combinations in four nonoverlapping blocks. Each candidate needs 400 prior fills, at least two profitable years, positive net excluding three best weeks and a positive weekly mean less 1.645 standard errors. Consider only earlier outcomes with a one-day year-end embargo. The strict version found no qualifying schedules in 2021–26. Forcing the strongest historical schedule in every block lost $86.17 weekly in 2021–25 and $78.82 weekly in 2026. The calendar search is evaluated as a procedure. The in-sample floor is a screening heuristic and is not a selection-adjusted confidence interval.
- **Observed quotes.** On 129 dates during June 2–November 27, 2025 the combined rule had 36 trades, all in the original window. Observed opposite-side quotes plus one extra bp each way yielded $19.46 per week and $16.43 under double friction. The former fell to −$3.42 without the three strongest weeks. Keep V9 candle decisions fixed, observe the first quote within ten seconds, wait at least a second and use the first qualifying fill. The close uses the next quote at the planned time. Only the fixed-direction control had missed entries or late holiday exits. Two late exits were charged the reopening gap. The quote archive uses New York time plus seven hours. The partial sample cannot validate 2026 execution or incremental window liquidity.

## Research design

The V5 base signal uses the same frozen tree and lagged macro series as V8. A decision at 08:45 New York enters at 08:46. At 90, 120, 150, 180 and 210 minutes review the next 30 minutes. Use a completed-bar gold path, silver context, calendar, range and volatility information through the minute before routing. The average of ridge regression and a shallow boosted tree estimates the next signed gross change. A position showing a gross profit exits when the forecast in its direction falls below −2 bp. Flat or losing positions exit below zero. The last permitted exit is 12:46. The original annual-duration strategy remains unchanged as a comparator.

The additional windows decide at 01:00 UTC, 08:00 London and 13:00 New York and enter a minute later for 240, 210 and 165 minutes. Model the signed endpoint change independently for each window. Select either direction when the forecast magnitude reaches 8 bp. Train annually on three earlier years with resolved labels, with an expanding-history check. Clip predictors and labels to training percentiles only. Never stack positions. Earlier results may reflect macro revisions, data coverage and research selection. One missing bar after entry triggers liquidation at the first observed open. This affected 9 of 40 combined trades in 2009 and 59 of 266 in 2013–17. No combined trade in either modern block had this gap. The 2009 check is a historical transfer experiment, with March 2006–December 2008 training data, not a prospective trial.

Weekly uncertainty uses 5,000 paired circular resamples of four-week blocks. The intervals are pointwise. One-sided adjusted p values use the largest centered standardized statistic within each experiment family, period and fee level. Neither adjustment accounts for every previous research choice. There is no financing, tax, order queue, market impact or leverage model. Actual fills and tradable capacity remain uncertain.

## Evidence guide

- [feasibility.csv](feasibility.csv) and [cashflows.csv](cashflows.csv) contain the target arithmetic, gross and net weekly P&L, stress cases, activity and impossible directional ceiling. In the cash flows, net_bp2 means dollars at two basis points per side.
- [selected_trades.csv](selected_trades.csv) records combined entries, exits, direction, costs and interrupted paths. Timestamps are UTC. The signal on a managed exit is the forecast that triggered it. A blank denotes no model exit.
- Period-prefixed files contain the main stats, full weekly curves, paired bootstrap results, quality measures and selected trades. The main prefix on secondary files covers both modern periods. Calendar schedules retain rejections and the matched files contain randomization results. Training cutoffs are in folds files. The repeated rows across alternative policies represent different simulations and must never be summed.
- V9 adds its CSV results to the research history in memory.sqlite. The downloadable package includes intermediate panels and prior-model dependencies. The repository omits these large regenerable files.

## Reproduction

Use Python 3.12 inside gold_lab. The bundled panels support tests without retrieving raw archives.

    python -m pip install -r horizon/requirements.txt
    export OMP_NUM_THREADS=1 OPENBLAS_NUM_THREADS=1 MKL_NUM_THREADS=1
    python continuation/verify.py
    python continuation/view.py

A raw rebuild needs the V8 timing panel, supplied in the package or built according to horizon/README.md. Use the pinned bunqi OANDA-labelled monthly releases, Snail000 Tickmill-labelled quote file list, and repository FRED series DGS10 and DTWEXBGS. The quote archive is not revision pinned. Gold and silver monthly data for March 2006 onward use the same revisions as V7.

    python reaction/get_data.py /tmp/g7
    python continuation/archive.py /tmp/g9
    python get_ticks.py /tmp/metals
    bash continuation/run.sh /tmp/g7 /tmp/g9 /tmp/metals
