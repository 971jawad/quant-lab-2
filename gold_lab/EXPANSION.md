# V6 Gold expansion experiment

## Decision rules fixed before reading extension prices

The goal is at least $100 per calendar week on $10,000 without leverage. Report $10 and $100 days, $100 weeks, losses, drawdown and weekly sensitivity excluding the top three weeks. Do not size to a profit target. This is a historical study with no order submission or paper promotion.

Use 2018–20 for initial fitting, annual expanding refits, 2021–25 discovery and February–September 2026 for a previously examined comparison. Keep Oct 1–Dec 10 2026 separate until rules are locked. These are additional OANDA minute files. Other gold research has seen parts of this calendar period. They are not a live forward test. Calendar data is incomplete after March 2025 so this round does not impute any later surprises. Stop using the original V5 model after Nov 6 (last available dollar observation plus seven days). Compare the original 08:45 model and a refit excluding both macro inputs over matching dates. Only macro-free models are eligible for the extended evaluation beyond Nov 6.

### Discovery

Use New York decision clocks 04:00, 08:25, 08:35, 08:45, 10:30 and 13:00. Treat the three nearby morning times as alternatives, not independent bets. Model the chance of sustained or emerging high volatility from past data. Compare early entries, both directions, separate positive and negative excursion models, countertrend and momentum rules, pullbacks and one- and five-minute confirmation. Compare a 90-minute timed exit with fixed risk, fee recovery, 3R, a trailing stop, and a longer trend exit. Only tighten after a completed bar. Assess a 1 bp per side scenario at 2, 4 and 8 bp and a separate bid/ask sample with 1 bp per side extra and a doubled friction scenario. Apply paired block resampling across weeks. Missing minutes must not create profitable synthetic stop fills.

For each window group choose up to one research candidate using 2021–25 alone. Require 60 trades and a positive average after removing three best weeks at 2 bp per side. Require positive net at 2 bp in at least three calendar years. Rank by weekly mean minus one standard error at 2 bp. Exclude same-day return correlations of magnitude over 0.5 across winners. Use static equal capital or uncertainty-adjusted fractional Kelly from discovery only. Keep empty allocations in cash. Hold selections fixed after 2025. If none passes, evaluate only predeclared references on new data. Benchmark the best of the grid separately as a retrospective maximum, not a deployed result. No fitting to the extension.

## Supplemental experiment after V6 extension

This study is exploratory throughout, including all dates used by V6. Measure separate probabilities of touching +0.50% and −0.50% within 90 minutes before looking at any bar in that outcome. Both can occur. Use four distinct windows (04:00, 08:45, 10:30 and 13:00 New York). Compare pre-expansion, established expansion and established plus persistence. Alert when stronger side is at least 30% probable and leads by 10 percentage points. Use 35% as the volatility persistence threshold. Include no-alert dates when scoring. No new optimization on the 2026 extension.

Replay the original 08:45 tree, directional alerts and the V6 directional forecast on tick data. Compare waiting for one completed minute with immediate routing, and timed, trailing and conditional 180-minute exits. At 90 minutes extend the runner only if the trade still holds at least 0.75R in open profit and the volatility persistence forecast was at least 35%. Use a 2R trail after a completed minute gains 1R. Keep the initial adverse stop throughout the protected variants. No simultaneous overlapping positions. Size from pre-entry forecasts and the first eligible quote, and simulate entry at least one second later. Compare fixed notional, volatility budget and spread-aware fractions. Reserve 0.25% of equity at the initial stop, with a 1x notional cap. Use the independently forecast signed terminal return as expected directional move. Multiply risk size by the fraction of expected move remaining after the current spread plus two one-bp fees, floored at zero. Keep size unchanged in double-cost stress. The forecast can disagree with the barrier signal. This is a test of execution sensitivity, not an assertion that quotes are executable.

## Results and interpretation

View expansion/weekly.html locally. The reference is V5's 08:45 expansion tree with an 8 bp prediction threshold. Its 90-minute baseline reconciled to the previous four windows within 1e-12. On identical trade dates, the reference earned $3.86 per week in 2021–25 at 2 bp per side, compared with −$2.62 from always shorting. V5 had seven trades in the six matching extension weeks and no $100 week. Its dollar inputs expire November 6. Do not extrapolate the short sample.

The two selected entries at 08:45 and 10:30 were separate upside/downside partial-mean models with a 4 bp direction hurdle. They use a one-minute confirmation with 3R target, and a five-minute counter-move with break-even, respectively. No familywise significant result emerged. The equally weighted pair lost $2.56 per week at 2 bp in the 11-week extension. The only new performance period for this selection is the extension, not the June–November 2025 quote replay. The most attractive inverted barrier signal on quotes was a post-hoc control. It had only 27 trades and lost money in the longer candle history. No live account change.

## Mechanics and files

- Clock codes are minutes after midnight in New York. The trailing 60-minute volatility threshold uses the same clock over 60 earlier weekdays. Expansion probabilities use gradient boosting, shallow depth 2, lagged gold/silver features and a label for exceeding the rolling upper quartile of forward 90-minute volatility. The sign of predicted upside minus downside partial mean selects direction. The two barrier classifiers in the supplemental study ask a different question, the probability of a 0.5% high or low excursion. Both labels can be true. The barrier scorers require complete price paths for outcome measurement only. Incomplete outcomes are excluded from training, but trading signals remain independent of outcome availability.
- For minute fills use a one-minute routing delay after the decision or confirmation. If the entry open is absent skip. Exit at next available open on a missing bar. R is 1.5 times the last 15-minute range bounded at 0.25% to 0.8% of entry. The stop acts before the target when ambiguous. Break-even covers the reference 1 bp charges after 1R. Trail locks in at least break-even and follows by 2R. Runner holds for at most 180 minutes. Timed controls have no stop. Trade times are UTC. All dollar means use $10,000 constant notional, including idle dates. Holidays count as flat, weeks end on Friday and can be partial. Compound CAGR and peak drawdown use daily marks, not worst intraday equity. Calmar uses CAGR. Annual_DD uses 252 times mean daily return over absolute drawdown.
- Search.csv has 1,584 variants at four fee levels. Eligibility uses everything in the protocol, with stale macro models restricted to controls. The best rule by score in each clock group is checked in descending score order for diversification. Kelly uses half diagonal covariance shrinkage, one standard error of mean shrinkage, a 50% individual cap and 100% gross limit. Portfolio trades in periods.csv count active dates. Common four-week circular resamples give pointwise intervals and a one-sided centered maximum t diagnostic over discovery rules at 2 bp only. Path stress uses 3,000 circular 20-day draws. Intervals omit refitting and prior discovery rounds. Eleven weeks or fewer give very weak uncertainty estimates.
- Quote_summary.csv uses first available quotes for the frozen selections. Execution.csv is the later delayed execution study. Ret means crossing historical quotes plus 1 bp per side. Stress adds one more spread and another fee pair. Lag 1 means route at the next minute. Lag 2 requires a favorable completed one-minute candle, then the same delay. Timed style has no protective stop. Risk sizing uses the notional equivalent of a 0.25% stop risk even for the timed control, not a loss guarantee. Spread sizing requires agreement with the independent move model. Fees_only removes just the spread term, agreement removes both spread and fee deductions, absolute uses unsigned edge. Opposite direction and these sizing controls were added after inspecting the first results. Tick times use broker wall-clock milliseconds, New York plus seven hours validated in V5. No order book or volume guarantees. The largest within-trade gap was 69.1 seconds. On observed stops, assumed fill at the triggering tick is optimistic. Distinct windows need not be statistically independent. A position still open blocks a new window. No account is levered.

## Replay

Run from gold_lab with numpy, pandas, scikit-learn, pyarrow and curl. Files under specialists provide V5 directions, daily1 and quote dates. Use two separate raw directories. Archive revisions can change results. The package contains computed paths and sufficient inputs to run verify_v6.py without raw files. The SQLite snapshot includes historical experiments and rejected configurations. Never overwrite frozen.csv to reinterpret extension outcomes.

    export OPENBLAS_NUM_THREADS=1
    python get_metals.py /tmp/metals
    python get_reserve.py /tmp/metals
    python get_ticks.py /tmp/metals
    python get_extension.py /tmp/ext6
    python build_inputs.py /tmp/metals
    python replay_expansion.py /tmp/metals
    python select_expansion.py
    python build_inputs.py /tmp/metals /tmp/ext6
    python replay_expansion.py /tmp/metals /tmp/ext6
    python expansion_report.py
    python expansion_audit.py
    python expansion_ticks.py /tmp/metals
    python barrier_signals.py /tmp/metals /tmp/ext6
    python dynamic_quotes.py /tmp/metals
    python expansion_contrasts.py
    python verify_v6.py
    python expansion_view.py
    python memory.py
