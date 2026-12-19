# Gold V11 | Can small gains be combined?

This research simulation has no brokerage connection. Start with [the interactive report](report.html), [the weekly results](portfolio_weeks.csv) or [the actual allocations](allocations.csv.gz). The main portfolio comparison uses a shared $10,000 starting balance, 196 Friday weeks from January 2023 through September 2026 and a common cap of $10,000 or the available opening balance, whichever is lower. The last week is partial. No profit was realized in a live or paper account by this study.

## Did the archive influence decisions?

Yes. The original inventory held 400,847 records across 228 sources. For example, 74,219 rows in one trade file represent 61,106 distinct entry, exit and direction combinations on 3,508 dates. Previous scripts read individual research files, and some already used earlier results. A database import by itself did not ensure that an allocation read those results.

The new archive.py reads dated JSON from the evidence table in memory.sqlite. Its 19 source files contributed 95,441 dated records for 2021 through September 2026. It produced 87,871 comparable timestamped orders and 391 distinct strategy series with activity, including wide daily tapes. See archive_sources.csv. The separate directions file is used to verify execution of the two additional specialist windows. The normalized tables retain original order IDs. The full database includes the original source JSON. Older daily-only, incomplete calendar and quote records, previously constructed portfolios, duplicate exports and summary-only rows are excluded from the main selector where their execution, coverage or independence could not be reconciled. The coverage is deliberately narrower than the inventory. Stream names can still describe highly correlated exposures.

The quarterly selector in pool.py queries v11_archive_daily before each quarter with a seven-day settlement buffer. It retains losses, scores all observed alternatives and writes v11_allocations. Each decision uses data beginning in 2021. The M15 dual series retire after 2025. The evaluation joins future fills only after weights are set. Removing later observations from a copy left the 2025 Q1 weights unchanged. Removing the leader's training history changed the selected rule from horizon/timing/hold_210 to continuation/combined. See pool_check.py.

The prior-positive pool selected 57 to 110 alternatives per quarter. In 1,305 selections of 139 distinct strategies, the following quarter was positive 547 times, negative 661 times and zero 97 times. These are correlated observations. The contribution breakdown in families.csv uses fixed portfolio notional so the numbers add directly. The next-quarter record for every selection is in survival.csv. The 391 strategies are research variants, many of them responding to the same move.

## Shared account results

All dollar figures in the next table are weekly means after the balance cap. The cost columns specify basis points on each side. Drawdown and threshold counts use 2 bp. The fee includes a proportional exit charge. These are cost scenarios, with a separate historical quote replay below.

| Allocation | 2 bp | 4 bp | 8 bp | Max drawdown | Weeks ≥ $100 |
|---|---:|---:|---:|---:|---:|
| Every prior positive | $2.99 | $0.10 | −$5.36 | 3.14% | 5 |
| Quarterly leader | $9.14 | $5.09 | −$2.99 | 6.22% | 16 |
| Quarter Kelly | $2.90 | −$0.36 | −$4.38 | 5.2% | 7 |
| Reuse after double-cost filter | $6.74 | −$0.85 | −$13.66 | 7.6% | 24 |
| Existing short rule | $8.48 | $4.97 | −$1.90 | 6.3% | 15 |

The quarterly leader held the 08:46 New York entry for 210 minutes from 2023 to 2025. In 2026 it switched to a rule that rechecks profitable positions starting after 90 minutes. The label winners_only refers to open positions then in profit. All realized outcomes, including losses, are counted. Its base-cost median was zero, with 61 winning, 55 losing and 80 flat weeks. The worst week lost $273.88. It averaged $9.14 with a pointwise 95% four-week block interval from −$3.26 to $22.81. The first nine months of 2026 provided about 71% of the net gain. The leadership advantage over the old short rule is too uncertain to establish improvement. No portfolio reached $1,000 in any week.

The first available order policy took 750 trades and rejected 6,946 overlaps. The double-cost version took 362 and rejected 3,995. Rejected orders include variations of the same signal. Independent earlier and later 90-minute windows were then tested without displacing the leader. All four additions reduced the base-cost mean, by $0.03 to $1.13 a week. See incremental.csv. This was a follow-up motivated by the leader's schedule. The clock and fills were checked against raw opens.

The basket of all previously profitable variants in the new grid averaged $1.64. Splitting capital equally between that basket and the archive winners averaged $2.32. See [POOL.md](POOL.md) for the ranking, correlation screen and Kelly details. The inverse-volatility comparison is an approximation to equal risk. A 5% or 8% drawdown halves or quarters the Kelly budget on the following day. Drawdown is measured at daily closes or sequential fills. It can understate intraday losses. The capped portfolio is a daily capital-allocation model. Intraday capital reuse is tested separately on timestamped positions. M15 dual returns use the measured linear fee change from 4 to 8 bp to extrapolate the same frozen fills at 2 bp.

## What the features and execution rules contributed

The [original grid protocol](PROTOCOL.md) covers 2008–09 and 2013 through 6 November 2026. Calendar weeks include no-trade periods. One bp equals $1 on the fixed $10,000 notional. All 400 legacy entries, exits, scores and net outcomes reconciled. Across 966 opportunities and 828 weeks, 256 feature subsets and 64 execution variants generated 16,384 configurations but only 14,679 distinct signed exit-price paths. At 2, 4 and 8 bp, respectively 3,138, 250 and zero configurations had positive full-sample returns. No base-cost strategy met the family-adjusted evidence standard.

Volatility added as a predictor alone reduced the weekly mean by $2.53. Its addition to the otherwise complete reference increased the weekly mean by $2.60. The dollar index's reference contribution was $5.10, with much of the gain in 2008–09 and 2026. The 1R initial stop reduced the reference by $2.21 and break-even reduced it by $0.94. The trailing change was −$0.04. These are measured conditional differences. They do not justify eliminating risk protection.

See effects.csv for isolated, reference and exact Shapley contributions. Interactions are second differences averaged equally across subset sizes. All variants share a high-volatility gate and the same complete-case sample. Speed and other derived inputs reuse some of the underlying information. The grid file gives every variant and cost. The 14 low-to-high bits in trades.py define the configuration. Hold 240 is on for the reference, the last three risk bits are off. The top-down path removes active switches from that reference. The bottom-up path begins at the historical mean and adds switches. The separate exhaustive path can replace any set. Neither greedy path cleared the double-cost stability hurdle in the annual test. The unrestricted anchored path averaged $1.60 versus $3.38 for the reference over the same 567 weeks. See choices.csv and accounts.csv. Annual model training follows the three legacy origins, while the strategy ranking compares expanding and rolling history.

## An attainable-movement check and new windows

A second, scalar simulator independently reproduced 30,912 exits from the same M1 candles. Even picking the best side, permitted exit or cash each morning with hindsight yielded $70.52 per week at base cost and $75.17 with no costs. The $100 target was reachable in only 188 of 828 weeks at base costs under this constraint. The bound applies exclusively to these historical opportunities, exposure and exit choices.

[CONJECTURES.md](CONJECTURES.md) describes the new tests and external sources. I adapted the public claim, critique and reproduction process described by [Anthropic](https://www.anthropic.com/conjectures). Claude was unavailable and did not contribute analysis. The London benchmarks use the published [LBMA schedule](https://www.lbma.org.uk/prices-and-data/lbma-precious-metal-prices) as time anchors, without assuming a verified event on every weekday.

The six-window large-move upper bound reached $160.04 per week with perfect direction and skipping. The actual rule lost $34.02 per week and its inverse lost $19.71. Following gold on agreement and reversing on disagreement is algebraically equivalent to using silver's direction. The identity held on all 5,561 positions. Moving the London clocks by an hour did not reveal a reliable incremental effect. Across 129 quote dates, 200 combined positions filled and one was missed. The average was $6.40 a week using observed bid and ask with a one-second delay and one additional bp per side. Double friction produced −$10.67. That limited replay spans 26 weeks, with a different feed, period and cost convention.

## Statistical and data limits

Each bootstrap resamples the same four-week circular blocks across policies, with separate historical panels where appropriate. Intervals are pointwise. Centered maximum statistics adjust for comparisons within each family and cost level. Policy tests are one-sided in the main portfolio and grid. Feature, interaction and incremental tests use both tails. The named benchmark in the grid is an unconditional four-hour short on every eligible date. Adjustments cannot remove selection from earlier projects, post hoc follow-ups or prior observation of these markets. Data include OANDA-labelled candles, Tickmill-labelled quotes, and lagged macro series that may contain revisions. The prior-only selector cannot retrospectively make every underlying experiment prospective. There is no fresh holdout, verified market capacity, broker fill guarantee or deployment. The weekly target is evaluated on net profit, including losing and idle weeks, without increasing leverage.

## Reproduction

In the research download use Python 3.12 from gold_lab. The full standalone run uses the packaged ledger, derived decision inputs, archived M1 paths and specialist clock checks. It makes no network requests.

    python -m pip install -r horizon/requirements.txt
    python attribution/refresh.py --standalone

To update from the repository evidence and local market data, the inputs for the V10 procedure in [crossflow](../crossflow/README.md) must already exist in /tmp/g7, /tmp/g9 and /tmp/metals. The raw build also uses the original FRED snapshots in data/external. Run from gold_lab.

    python attribution/refresh.py --raw

The dated archive selector alone can be refreshed with memory.py, attribution/archive.py and attribution/pool.py in sequence after generating the grid. The package includes ledger.sqlite with the normalized evidence, dated scores and decision records. The separate memory download includes the historical JSON evidence and allocation tables. The raw panels and SQLite files are excluded from Git. Earlier evidence rows are retained by content hash. The typed replay tables are replaceable snapshots for this study.
