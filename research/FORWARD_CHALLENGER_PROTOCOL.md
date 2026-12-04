# Quant Lab 2 walk-forward challenger protocol

The comparison uses the frozen f6a5efe price snapshot ending December 3, 2026. The six markets are the pre-existing proxy universe. The study reports every declared policy. Dates from July 2022 through December 3, 2026 have been inspected by earlier studies. Walk-forward validation tests the timing of selection on these dates. The forward paper ledger starts with newly recorded orders.

## Candidate rules

1. Half Kelly with the volatility brake is the incumbent.
2. Investor half Kelly without the volatility brake is a compounding reference.
3. The concentration cap limits combined ES and MNQ exposure to 30%. It scales the incumbent's two targets proportionally and leaves the freed exposure in cash.
4. Slow trend is a long-or-flat ensemble. Each market receives one-half signal weight for a positive 126-market-bar return and one-half for a positive 252-market-bar return. Use the existing risk scaler, source expiry and portfolio caps. Trading targets begin in 2017 as in the incumbent.
5. The hybrid averages half the incumbent exposure and half the slow-trend exposure before applying the common caps.

Use the existing daily OHLC execution simulator. The standard scenario skips one available market open, models per-side costs and uses a 3 percentage-point same-direction rebalance band and the existing portfolio circuit breaker. The stress scenario skips two market opens and doubles costs. Neither scenario models financing, market impact, executable contract rolls or an intraday stop.

## Historical comparison

Score development (January 2019–June 2022) and reused walk-forward evaluation (July 2022–December 2026 snapshot). Also show the portion after November 13, 2026 as a previously inspected short window. The annual selector uses the fixed candidate set and expanding development data beginning in 2019. Its decisions start on July 1, 2022 and refresh on January 1 each year. For each selection, exclude the last five observed portfolio rows before the cutoff. Rank strategies by calendar CAGR divided by absolute max drawdown, after requiring positive calendar CAGR and max drawdown of 12% or less. Ties keep declared order. Use the incumbent if none qualify. Simulate the resulting target stream with one continuous account, allowing switching costs. Fixed policies retain their own historical account and all comparisons use identical market data and costs within each scenario.

Report calendar CAGR, max drawdown, Sharpe, Sortino, calendar Calmar, HAC t-statistic, daily and closed-cycle profit factors, ES beta and Treynor, directional accuracy against always-long on the same market-days, against randomized directional target signs and an approximate DSR. Show local DSR accounting for five fixed policies and the annual selector, plus the existing 4,572-trial sensitivity. The actual lifetime trial count is unknown.

Repeat the standard walk-forward simulation without ES and MNQ. This checks dependence on two markets and does not reconstruct a point-in-time investable or delisted-contract universe.

## Monte Carlo

On the entire common evaluation window, sample contiguous 10- and 30-session circular blocks with replacement. Use the same sampled dates for all policies on each path. Use 5,000 paths per scenario and block size, fixed seeds 202610 and 202630. Compound from $100,000 and measure drawdown from a running peak including starting capital. Report median and fifth-percentile ending equity, median and 95th-percentile absolute drawdown, paired probability-of-ranking as an empirical fraction of paths beating the incumbent, and fraction ending in loss or crossing 10% drawdown. Run standard and stressed paths separately. This resamples completed net returns; it does not regenerate regimes, reselect models, or forecast live probabilities.

## Forward shadow accounts

Record daily time-stamped targets for each policy and the selector on the first successful refresh of an ET calendar day. Select using only completed committed prices. Orders are eligible two ET calendar dates after recording at the earliest, to leave time for the GitHub commit to publish. Mark and settle using the existing separate raw proxy daily paper feed and fee model, the same 3 percentage-point rebalance band and a 12% close-to-close circuit breaker with a 60-observed-date cool-off. Past orders and settlements are retained. This prospective execution convention differs from the historical market-open schedule and includes no broker connection. Any gaps or stale targets follow the published paper ledger policy. Begin accounts at $100,000 in cash. There are no retrospective orders or fills.
