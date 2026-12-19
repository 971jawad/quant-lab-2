# Gold lab 10 | What survived execution costs?

**Decision.** Retain the existing 08:45 short signal as a research comparator. Reject the cross-market catch-up rule, its inverse, and the tested announcement and quote overlays for deployment. No rule produced a dependable $100 weekly income on the $10,000 base. No live or prospective paper rules changed.

Open [the interactive report](report.html) locally to switch rules, costs and exposure assumptions. Read [the protocol](PROTOCOL.md) for the ordering of tests. The main cross-market test was specified before scoring. The release reconstruction, time and side attribution, quote bursts and limit entries were exploratory follow-ups. The original V5 signal predates this work. We selected its short side after reviewing history.

## Results

Pool 2008–09 with 2013 through November 6, 2026. The periods are separated by a gap. Equity carries across it with no imposed return. The 828 Friday weeks include inactive weeks and partial boundaries. Weeks split at year-end are reunited. Costs are per side on each fill's notional. The account simulation risks at most the smaller of the current balance and $10,000 in notional, one position at a time. There is no additional leverage. At 2 bp per side the following results apply.

| Rule | Trades | Weekly mean | Median | $100 weeks | Ending equity | Drawdown |
|---|---:|---:|---:|---:|---:|---:|
| All original 08:45 shorts, four hours | 400 | $2.81 | $0 | 32 | $12,322.83 | 11.60% |
| Both directions, four hours | 630 | $1.71 | $0 | 42 | $11,413.74 | 20.08% |
| Shorts outside three BLS release families | 256 | $1.80 | $0 | 19 | $11,492.33 | 10.20% |
| Gold catch-up | 7,724 | −$11.47 | −$6.20 | 9 | $501.64 | 95.07% |
| Reverse catch-up | 7,724 | −$11.62 | −$4.20 | 9 | $380.65 | 96.36% |
| BLS continuation | 352 | −$2.76 | $0 | 12 | $7,716.47 | 23.68% |
| BLS reversal | 352 | −$0.41 | $0 | 20 | $9,664.61 | 12.71% |

Drawdown is measured at trade closes. Intratrade drawdown can be larger. The short rule's capped mean was $0.77 at double costs and −$2.76 at quadruple costs. It had 546 flat, 138 profitable and 144 losing weeks at 2 bp. No $1,000 week occurred. The worst week lost $341.56. Removing the top three profitable weeks left $1.24 a week.

The fixed $10,000 diagnostic uses constant dollar positions even after losses. An exhausted account would need recapitalization for this diagnostic. Its short-only weekly average of $2.84 had a 95% four-week block-bootstrap interval from −$1.18 to $6.97. A positive historical average is compatible with no expected profit. The corresponding 400 short trades averaged $5.88 each after costs. A $100 average over 828 weeks would require $207 net per trade at that frequency. The largest income problem is sparse opportunities combined with little net return per entry.

## What the experiments taught us

1. **Distinguish convergence from profit.** At the first qualifying dislocation in each two-hour window, measure the next gold move and the move of the basket independently. In the 600 fully observed 2026 one-hour pairs, average closure of the signed gap was 0.106 normalized units. Gold contributed −0.002 and basket reversal contributed 0.109, subject to rounding. A visible closing gap did not imply a gold profit. The entire pooled catch-up trade averaged $1.67 weekly before fees at fixed size, then −$35.64 after 2 bp per side. Entering in the opposite direction lost $38.99. This is the main prespecified negative result.
2. **Repair the release clock.** The forecast archive frequently assigns midnight to components issued together. The strict surprise sample uses only explicit 08:30 New York stamps. For the secondary study match dates to the [BLS annual schedules](https://www.bls.gov/schedule/2025/home.htm) recorded in bls_schedule.csv. Read the first five completed post-release minutes and route for one minute. A published schedule is not an exact historical news-delivery timestamp. Actual and forecast fields can reflect edits. The reconstructed macro test is distinct from the price-only release strategy. Only the latter extends past March 2025. The 08:30 price rule's net result ranged from −15.71 bp per trade in January 2021–March 2025 to +2.79 from April 2025 through November 6, 2026. The matched test compares eligible nonrelease observations in the same year and weekday, resampled with replacement. It omits dates with no match.
3. **Test the fills, including missed winners.** Fading the first five minutes on 352 qualifying release dates and exiting after another 15 minutes generated +3.14 bp gross per trade but −0.86 bp net at 2 bp per side. A four-bp limit filled 220 requests. Its P&L was $458.51 worse on the filled subset than taking the market, and skipped trades would have earned $706.83. Net loss grew from $302.00 to $1,467.34. The limit is placed relative to the 08:35 mark and starts at 08:36. Gold can already have moved past it. The bar approximation assumes a fill at the limit only after two further bp of penetration. It does not estimate queue priority. The observed quote subset filled 7 of 14 corresponding limits. This is too small for a capacity inference.
4. **Use genuine quote sides.** On 129 dates from June through November 2025, the original catch-up rule lost $28.14 per week after the actual bid/ask and an additional 1 bp per side. The original 08:45 shorts made $4.82 a week from only 27 observations and lost $12.27 a week excluding the best three. A separate 5-second quote-burst experiment reserved June and July for warm-up. In 13,291 one-minute fades in August–November the midpoint gain of 0.051 bp per trade became a loss of 0.133 bp after crossing quotes, before added commission. Holding bursts in their original direction for 15 minutes earned $8.00 weekly with spreads alone, but lost $23.57 with just 0.1 bp more per side. The feed had no usable trade sizes. Quote changes are not trade imbalance or market depth.
5. **Check missing years.** Rebuilding the old 08:45 tree with the original 2010 training origin through 2020 closed the previously omitted 2018–20 test interval. The apparent nonrelease short edge lost $4.52 weekly there. The full short leg lost $2.26 weekly there. It made $27.42 in 2026. The 2008–09 test uses training from March 2006 and no data from 2010 onward. The tree resets in 2018 for 2021 onward. Checks reconcile the original V9 decisions, including 2009. These are backtests using previously examined market history. There is no unobserved prospective period or validated increase in deployable capital.

## Implementation and files

- The original 08:45 New York model fits a shallow tree on high-volatility mornings using past gold, silver and lagged macro inputs. The short comparison sells at the 08:46 open only if the forecast is below −8 bp, then exits at 12:46. There is no protective stop. All minute-bar studies close at the first available open when a gap interrupts a position. Unavailable entries are skipped. The replay can cross a session break. It excludes taxes, financing, size-dependent impact and order rejection.
- Clock checks compare raw same-endpoint five-minute changes with shifted changes. The strongest absolute correlations for silver and both FX pairs were at zero shift each year. The Treasury-note proxy showed a weak or shifted peak in some older years. No series was moved to improve prediction. All predictors use completed bars; the confirmation control uses one additional minute followed by routing. The zero-minute lag is a diagnostic.
- pooled.csv and pooled_weekly.csv compare the families with common full coverage at fixed notional. The first two years and the later block are resampled separately in 5,000 circular four-week draws. Confidence intervals are pointwise. Adjusted one-sided probabilities use the maximum centered standardized mean across policies and included contrasts at a fee level. They cannot undo all prior selection. Period-specific score files use the same approach within each family. Calendar consensus, quote data and incomplete comparator periods stay separate.
- capped.csv and capped_weekly.csv use the equity restriction. years.csv uses fixed exposure. The standard and transfer prefixes cover regular and earlier samples. The bls files use reconstructed calendars. The short files use the V5 signal and controls. Tick files reprice frozen decisions with a one-second delay, using the historical file clock of New York plus seven hours. Burst files cover the quote-only experiment. In burst files short denotes the 15-second duration. A fade prefix reverses direction. limit_trades.csv, limit_ticks.csv and fill_attribution.csv cover the execution test. A fixed trade's net2 is both dollars and basis points at the $10,000 reference exposure. Rows across alternatives reuse opportunities and must not be summed.
- Raw bar sources are the pinned bunqi OANDA-labelled Hugging Face revisions in reaction/get_data.py. Quote files come from Snail000/Tickmill-XAUUSD-Ticks and calendar surprises from Ehsanrs2/Forex_Factory_Calendar. The calendar file is verified by SHA-256. The date-by-date BLS URLs and hashes are stored with the schedules. DGS10 and DTWEXBGS use the earlier research snapshots with seven calendar days of lag and possible subsequent revisions. Neither macro nor tick history establishes executable broker performance.

## Reproduce

Use Python 3.12 inside gold_lab. In the download the derived panels support the offline checks and report. The separate SQLite archive holds the cumulative evidence, including failures. Individual quote-burst paths are retained as parquet in the research package. The repository excludes regenerated parquet and SQLite files.

    python -m pip install -r horizon/requirements.txt
    export OMP_NUM_THREADS=1 OPENBLAS_NUM_THREADS=1 MKL_NUM_THREADS=1
    python crossflow/verify.py
    python crossflow/view.py

To rebuild from raw archives, use the existing V9 trade ledgers and download the market inputs. The public quote source and public schedules may change.

    python reaction/get_data.py /tmp/g7
    python crossflow/prepare.py /tmp/g9
    python get_ticks.py /tmp/metals
    curl -fL https://huggingface.co/datasets/Ehsanrs2/Forex_Factory_Calendar/resolve/5cf3d34732b7995b3bc455139495257e64b2e1b4/forex_factory_cache.csv -o /tmp/metals/forex_factory_cache.csv
    python crossflow/get_schedule.py /tmp/g10
    bash crossflow/run.sh /tmp/g7 /tmp/g9 /tmp/metals /tmp/g10
