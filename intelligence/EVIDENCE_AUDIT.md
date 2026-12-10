# XRP data, evidence filter and prospective readiness audit

## Decision

Keep the approved baseline and risk controls. This branch restores the
standalone prospective recorder and paper-account follower, adds diagnostics,
and keeps the below-40¢ rule in research. The terminal historical sample proves
neither durable incremental information nor attainable profit after costs.
No service was deployed or forward trial started.

## Source availability and alignment

Kalshi's public current and archival candle APIs support a minimum one-minute
interval. The live public trade and historical trade endpoints supply
timestamped executions, including fractional prices and sizes. They establish
what traded, with no nearby bid, ask, available size, cancellation sequence or
queue position. The public trade archive and cutoff endpoint returned data
during this audit. The cutoff reported October 11, 2026 for public trades and
settled markets. No publicly documented historical full-depth backfill was
identified. Obtain independent rights and confirm venue timestamps before
using any vendor-supplied order book history.

Kalshi offers real-time order book snapshots and sequenced deltas on its
authenticated WebSocket. This branch uses REST snapshots for executable depth
and optional authenticated ticker and trade streaming. Authenticated depth
reconstruction, sequence-gap handling on that channel and live credentials
remain outside the verified path. The raw Binance spot stream supplies
venue-timestamped XRP/USDT trades, separate from the XRP/USD official
settlement reference. A licensed benchmark relay is optional, and official
Kalshi settlement metadata remains the label.

The recorder keeps original spot trade fields, market discovery payloads with
quote and volume fields when supplied, individual trades, bid levels on both
sides, contract terms and settlement. The research view derives executable
asks from the opposing bid and retains exchange and host time separately.
Unusable books are excluded from replay and retained for inspection. The
quality report detects missing quarter-hour windows, coverage by observed
second, stale/misaligned requests, duplicate book requests, and append-order
receipt regressions. Stable venue IDs deduplicate retransmits across restarts.
Historical timestamps describe candle availability at minute precision. Exact
matching timestamps in the cache establish minute alignment, with no evidence
about whether venue updates were simultaneous or what the receiver knew
within that minute.

- [Kalshi archive candles](https://docs.kalshi.com/api-reference/historical/get-historical-market-candlesticks)
- [Kalshi archive trades](https://docs.kalshi.com/api-reference/historical/get-historical-trades)
- [Kalshi streaming order books](https://docs.kalshi.com/websockets/orderbook-updates)
- [Kalshi rate limits](https://docs.kalshi.com/getting_started/rate_limits)

## Historical coverage and price transitions

The original cache contains **79,735 rows across 5,696 of 5,760** expected
windows over 60 days. The existing genuine archived-market cache extends it to
**83,137 rows across 5,939 of 6,048** expected windows over 63 days, adding 243
resolved contracts and 3,402 rows. It includes 56,520 minute rows eligible for
the one-contract execution proxy and 26,617 without it. The historical
collection hit 429s and the earlier archive sample's market pagination was
bounded. This was an older training/calibration extension. The terminal
comparison remained at 855 contracts and 11,970 scored observations on the
same recent dates. A recent, mostly covered sample from a single venue and
contract spec cannot establish performance in future market regimes.

| Expanded coverage, first qualifying observation per side per contract | Below 40¢ | Reached 50¢ | 60¢ | 70¢ | 80¢ | 90¢ |
| --- | ---: | ---: | ---: | ---: | ---: | ---: |
| YES quoted midpoint | 4,318 | 2,146 | 1,795 | 1,537 | 1,323 | 1,110 |
| NO quoted midpoint | 4,268 | 2,149 | 1,813 | 1,570 | 1,365 | 1,177 |
| YES delayed, one-contract quote proxy | 3,173 | 603 | 418 | 249 | 79 | 0 |
| NO delayed, one-contract quote proxy | 3,034 | 666 | 460 | 263 | 67 | 0 |

The midpoint is derived from quoted bid/ask and serves as a displayed-price
proxy. The execution proxy applies adverse price adjustment, a later
qualifying quote and spread constraints. Reaching the target in retrospect
does not imply a decision could have selected that future quote. The 80¢ proxy
fractions were **2.49% YES** (two-day block 95% interval **2.00–2.93%**) and
**2.21% NO** (**1.72–2.75%**). Subsequent eligible quotes were unknown in 712
YES and 723 NO entries. Intervals use all proxy entries as denominators and
reflect observed frequencies, with unresolved quote paths retained. Both
sides can appear for one contract under different observations.

## Settlement and attainable-price model audit

Grouped chronological fit, calibration and evaluation use an embargo on
settlement labels. Fit and calibration had 3,144 and 821 unique contracts
respectively in the original data. Effective information is much closer to
the number of contracts or days than the 11,970 correlated terminal minute
rows. Detailed time, volatility, reliability and log loss panels are in the
JSON output. Candidate comparisons share the same observations.

| Settlement model | Original Brier | Expanded training Brier |
| --- | ---: | ---: |
| Quoted market midpoint | .15917 | .15917 |
| Market-only ridge | .15896 | .15890 |
| Combined ridge, Platt calibration | .15932 | .15897 |
| Combined ridge, isotonic calibration | .15988 | .16010 |
| Combined without market | .17621 | .17571 |
| Combined without threshold features | .15911 | .15886 |
| Forest | .16005 | .15981 |
| Boosted | .16088 | .16062 |
| Fixed 75% midpoint / 25% Platt blend | .15913 | .15902 |

In the original sample, the Platt model's paired Brier difference versus
midpoint was +.00015 (95% day-block interval −.00016 to +.00041). Original
midpoint log loss was .46420 versus .46446 for Platt. The high-volatility
Brier scores were .12827 midpoint and .12889 Platt, and the low-volatility
scores were .16311 and .16270. Platt also trailed at both ends of the time
range. Small advantages changed with model specification and calibration.
Market-only shrinkage performed as well or better than the full feature set
in these comparisons. Spot momentum and threshold distance were correlated
with the information already in quotes. The public XRP/USDT spot series
does not observe the official reference average, and minute candles miss
order flow, spot/quote latency and regime transitions. Extra model complexity
underperformed in this recent cohort. Expanded training reused the same
evaluation dates, so the pointwise intervals do not validate selection among
these models.

The 49.76¢ radius estimates a 90th percentile of the **largest error across
all observed times and both sides in each calibration contract**. This
captures within-market dependence and wide tails of the future-maximum
target. It is much larger than a typical per-row error. The target is
conditional on a later eligible pair being present. Late observations have
little or no qualifying future path, and the conservative delayed peak can
jump when a quote pair disappears. The original attainable-price learner
also stacked a settlement estimate fitted on its training rows. That creates
training/evaluation feature mismatch even though future evaluation labels did
not enter training or live features. Removing the stacked estimate in favor
of the point-in-time midpoint gave **14.69¢ MAE** versus **15.99¢** persistence,
with median absolute error **11.95¢**, 90th percentile row error **31.61¢**, and
a **49.75¢** market radius. It covered 91.8% of the 840 terminal markets with
known targets and 99.1% of their 13,026 rows. The radius persisted after the
ablation. A reliably predictable or capturable 80¢ exit remains unsupported.

## Evidence filter

Of **23,940 YES/NO side observations** in the original terminal cohort, the
first gate accounting was:

| First condition | Counts |
| --- | ---: |
| Missing executable quote proxy | 7,342 |
| Insufficient time for the required delayed recheck | 216 |
| Quote or spread constraint | 1,753 |
| Adjusted ask at or above the 40¢ cap | 9,334 |
| Edge below 3¢ after buffer, slippage and entry fees | 5,294 |
| Accepted | 1 |

No opportunity reached a missing model, missing buffer, depth or budget gate
in this count. Historical depth itself is unavailable. The replay's
one-contract size tests a proxy and cannot validate live liquidity. On the
5,295 observations reaching edge evaluation, side probability median was
26.1% (10th–90th percentile 13.8–36.1%). Median fee-adjusted edge before
buffer was **−2.89¢** (−6.04 to −0.49¢) and after buffer **−8.64¢**
(−12.24 to −5.98¢). The sampling buffer median was **5.50 percentage
points**. Nine observations passed raw edge and eight lost eligibility to
the buffer. The one remaining intent was for YES in
`KXXRP15M-26DEC041315-15`, with 660 seconds remaining and a **22¢** limit.
The next minute's ask was 34¢, or **35¢** after the 1¢ adverse adjustment.
The following quote arrived 120 seconds after the intent, beyond the
65-second wait cap. The replay therefore recorded one intent and one miss. In the full original replay, removing the buffer alone produced
eight intents, four proxy fills and **−$0.26**. The audit does not establish
better results from removing any safeguard. It does distinguish model edge,
uncertainty and execution effects. The archive-extended original rule
produced two primary intents, one proxy fill and **−$0.23**. These are
sensitivity experiments, with no automatic strategy change.

## Recorder check, hosting and forward trial

Two 24-second direct CLI starts, with the dashboard absent, retained
**32 Kalshi books, 886 Kalshi trades and 50 Binance trades** in the same
593,920-byte SQLite journal. There were two restart markers, zero duplicate
stored venue IDs and zero future source timestamps. The quality audit flagged
94 append-order timestamp regressions, all from trade pages stamped at the
REST response and committed while the spot stream continued writing. The
shadow model does not consume those trade pages as point-in-time inputs.
The three-second run
recorded eight books at a 3.011-second median interval. The one-second run
recorded 24 at a 1.000-second median. There were no settled contracts in this
short check. The bulk of the trade bytes came from the first startup backfill.
The results demonstrate short server-side independence from the phone and
restored state, without establishing steady storage, host uptime, rate
headroom under load, or 30-day execution quality.

The phone and dashboard have no role in either background process. Hosted
reliability requires a supervised always-on worker, persistent POSIX volume,
network access to both feeds, and an accurate host clock. The existing
Northflank volume is bound to the bot service. Neither free capacity for a
second worker/volume nor 24-hour uptime was verified. Streamlit can remain the
dashboard, with the recorder elsewhere. A disposable CI run can exercise the
recorder and export results but cannot guarantee continuous coverage across
timeouts and job handoffs. Keep the recorder journal separate from the
approved balances and checkpoints.

At 1,500 bytes per stored second for **books alone**, estimate 130 MB/day
and 3.89 GB per 30 days. Spot and venue trades, SQLite index and WAL growth,
and backups add to that. Six GB at the user's $0.15/GB-month is $0.90 monthly
for storage alone, with no demonstrated 30-day capacity. Measure at least a
full-day pilot, including restart/backfill and busy periods, before choosing
volume and cadence. At one second the client still spaces REST requests at
least 0.5 s apart and backs off on 429. Compute, backup and licensing price
depend on the selected host. [Recorder and freeze runbook](../prospective/README.md)

The forward harness is verified locally for restart and isolation. It freezes
the model, strategy revision and fee logic, maintains separate paper ledgers
for the midpoint, time-dependent venue-only, venue plus XRP, and no-trade
cases, and can read a copied baseline for P&L comparisons. Each day review
coverage, gaps, labeled markets, forecast calibration, execution and fees.
Collect development data sufficient for all horizons and freeze before
starting a separate minimum 30-day test. Extend with a preregistered follow-on
window if coverage or evidence is insufficient. The approved trading session
and real-money lock are outside this change.

## Reproduction

Run the commands against the original minute cache, then the genuine archived
extension. This report uses Python 3.12.14, NumPy 2.3.5 and scikit-learn 1.8.0.

```sh
OPENBLAS_NUM_THREADS=1 OMP_NUM_THREADS=1 python -m intelligence.evidence_audit xrp-history.json.gz original.json
OPENBLAS_NUM_THREADS=1 OMP_NUM_THREADS=1 python -m intelligence.evidence_audit xrp-history-plus-archive.json.gz archive.json --evaluation-start 1796030100
```

- [Aggregate output for the original cache](results/evidence-original.json)
- [Aggregate output for the expanded cache](results/evidence-archive.json)

The input cache SHA-256 values were
`54124b2df12905486a207b6e226754687fa15bb102610cea9414a18ab03439d9`
and `d4a82fdfbae4cd1a6d3fe2e2c7c07b51be2463e09590c88979d246eb61d75c3e`
respectively. The aggregate output contains no raw venue history.
