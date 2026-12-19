# V13 | External gold demand and Asian price discovery

## Question and comparison

Can information outside the original candle and dollar features improve V12, or add profitable weeks without changing the New York signal? Keep existing exits. Preserve the existing direction for the main overlay. Compare with the all-entry V12 reduced tiers, with the filtered V12 variant and with the original V11 single leader. Preserve a $10,000 starting balance, account cap and maximum 2× position. No trading instructions or orders.

Freeze the tests before measuring the new return series. January 2023 through December 2025 is the review period. Freeze any nomination before inspecting the 2026 results. Use January through September 2026 as the chronological challenge and report the whole V12 period separately. Freeze the last fit for October 1 through November 6. Previous research used these prices, so this checks new hypotheses on reused history. No untouched-market claim.

## Three new families

* Fund demand. Changes in gold ounces held by SPDR Gold Shares, midpoint premium relative to indicative value, and unusual share volume. Holdings changes are a proxy for net demand.
* Options. Cboe GVZ change and level relative to recent history, plus its difference from realized volatility. Check common closes against FRED.
* Shanghai. Compare the Shanghai Gold Exchange's morning and afternoon benchmarks with simultaneous dollar gold converted to yuan per gram at offshore USD/CNH. Use persistent and changing local premia. Offshore and domestic yuan need not match. Treat these as noisy signals, never as executable arbitrage prices.

Use only previous data. Primary signals exclude the latest completed publication day, taking the second prior available observation for each data family. Test one and three observations of lag. Shift Shanghai reference times later by 10 minutes in a separate robustness test. Never use the current day's published auction result. Use historical standardization only. A market snapshot can contain later revisions.

## Top down

Use fixed session starts inspired by Shanghai's 10:15 and 14:15 local benchmarks. Trade XAUUSD only. First slot enters at 10:26 Shanghai and exits at 14:06. Second enters at 14:26 and exits at 08:16 New York. Inputs end before the routing minute. Check availability and abandon interrupted paths at their next open. No simultaneous trades. Test high local premium pressure, its reversal, confirmation with changes in holdings, a volatility regime split, single-window legs and unconditional controls. Do not use knowledge of whether a New York trade will occur later.

## Bottom up

Use ridge forecasts with clipped volatility-normalized training targets, expanding and trailing three-year fits, seven-day label embargo, and quarterly refreshes. Use all eight combinations of the three new families on identical dates and cutoffs. For the earlier sessions, estimate the signed return alongside local gold and yuan context. Require both fits to favor the same direction with average absolute forecast above 8 bp. Test reversal and the 4 and 12 bp thresholds. The New York overlay estimates the residual of the V12 reduced forecast and adds half of the correction, using the original 0.5, 1, 1.5 and 2× size tiers at 4, 8 and 16 bp. Test the full and half correction, sign reversal, exclusion of weak forecasts and constant exposure.

## Promotion and counterchecks

Test overlays, new sessions and combinations in one capped account, recomputing exposure after realized losses. Cap the additional windows at one unit. Compare portfolio changes using the same calendar weeks, including idle weeks. Nominate one variant by review-period double-cost advantage over V12 after deleting the three largest weekly gains in the paired difference. Require positive remaining improvement, no fewer profitable weeks, and maximum closed drawdown within two percentage points of the control at base cost. Otherwise retain V12. Report the predetermined all-input tests even if no variant passes.

Check 2, 4 and 8 bp costs each way, mean and median, positive and losing weeks, $100 days and $1,000 weeks, worst week, drawdown, annual results and sensitivity to individual trades. Run 5,000 paired four-week block resamples with centered max-statistic adjustments. Measure contributions of inputs separately and jointly. Reprice on the overlapping historical bid/ask sample where possible. No increase in the exposure cap to meet the income target.
