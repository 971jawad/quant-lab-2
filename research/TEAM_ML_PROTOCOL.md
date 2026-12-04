# Trader, investor and machine-learning study

Protocol declared December 4, 2026. Reproduce using the committed dataset through December 3, 2026. Research only. The paper strategy is outside this experiment.

The objective is incremental net performance over fixed momentum and the published baseline. Report losses and inactive days. The six-market universe is inherited from the previous operational study. Its availability-based construction does not establish survivorship-free history. Features are derived from dated OHLC. No news, proxy fills from chat, revised macro releases, or purported investor fundamentals enter the model.

## Declare the alternatives before scoring

| Family | Candidate | Rule |
|---|---|---|
| Trader | Dual momentum | Average signs of 20- and 60-session returns, both sides |
| Trader | Breakout | 55-session channel entry, 20-session opposite channel exit, both sides, no intrabar fills |
| Trader | Trend pullback | Three-session reversal conditional on the 100-session trend, both sides |
| Investor | Slow trend | Long-only average of 126- and 252-session momentum indicators across all six markets |
| Investor | Equity drift | Long-only ES, MNQ and Nikkei, with a 200-session price guard |
| Investor | Diversified guard | Long-only 200-session price guard across all six markets |
| ML | Logistic 1, logistic 5 | Regularized pooled logistic models, one- and five-session direction labels |
| ML | Boosted 1, boosted 5 | Shallow pooled histogram gradient boosting, one- and five-session labels |
| Team | Trader + investor | Equal weights across the two family-average signed signals |
| Team | Trader + investor + ML | Equal weights across the three family-average signed signals |
| Team | Agreement | Use the three-family blend only when the persistent investor signal and tactical/ML blend agree in direction |

13 configurations. Logistic uses L2 regularization with C=0.1. Boosting uses 60 rounds, 7 leaves, minimum 100 observations per leaf, learning rate 0.05, and L2=3. Map probability to 2p−1 with a dead zone at ±0.04 and clip four times the remaining signed score to ±1. No parameter grids after seeing results. Use OHLC-derived past returns, prior-price trend, realized ranges and volatility, and one-hot market indicators. Do not give the models the future date's prices, missingness, or label duration as features.

## Train, select and evaluate

- Fit pooled models at calendar-quarter boundaries using a trailing five-year window. Features are observed at the decision date's close. Labels use the second available open, then the close of the first or fifth holding session. Training outcomes must have ended strictly before the boundary, with an additional five calendar day embargo. Only refit on information then observable, including in the evaluation periods.
- Simulate from 2017. Select one policy by 2017–June 2022 modeled net Sharpe, requiring positive CAGR, maximum drawdown no worse than 20%, and at least 100 non-flat return observations. Freeze selection before processing the other periods. Report all 13 policies regardless of outcome. Development selection scores do not validate the winner.
- Evaluate July 2022–November 13, 2026 as reused historical evidence. Show November 14–December 3 separately as a small recent replay. Both samples were available before this experiment. A genuinely untouched test begins after this protocol and code are published. Do not promote a model to the paper book from these results.
- Scale each candidate to an 8% trailing portfolio target, then cap per market, equity group, and gross exposure at 35%, 60%, and 120%. Apply the same three-point resize band and priced turnover, two-available-open lag and book halt to new candidates and matched-universe 313-session momentum. Compare also with the published baseline at the same lag, costs, and band. Stress with double costs and a third-available-open lag.
- Report matched-date CAGR, Sharpe, Sortino, Calmar, maximum drawdown, trade-cycle PF, HAC t, Treynor if meaningful, DSR sensitivity to 13 and 4,572 trials, directional accuracy and coverage, matched always-long accuracy, and a paired 20-session block interval against fixed momentum. PBO describes these 13 alternatives on development, with a rank-by-Sharpe CSCV estimate. It does not account for every historical research choice.

The development-selected policy is also compared with 99 fixed-seed portfolios
that randomly assign a long or short direction to each original non-flat
market episode. They retain decision dates and magnitudes and run through the
same lag, costs, resize band, and halt. The comparison uses a one-sided
empirical rank on net cumulative return. It is conditional on the selected
policy and does not correct for all policy selection.
