# XRP settlement forecasting and adaptive-exit research

## Decision

**Keep Baseline, Selective and Every Market as the independent controls. No
challenger earned promotion.** On the 855-market terminal slice, the
predeclared calibrated challenger scored **0.15932 Brier** against **0.15917**
for the Kalshi midpoint. Its paired two-day-block interval for the Brier
difference was approximately **−0.00016 to +0.00041**, where a negative
difference favors the challenger. The best point estimate, market-only
ridge (0.15896), had a paired interval touching zero. The tested external
price features and added model complexity did not establish reliable
incremental predictive value.

The high-coverage policies lost money in the minute-quote sensitivity.
Trading **719 of 855 contracts (84.1%)** lost **$21.74** in the primary
cost case and **$18.12** under stress. Trading **778 (91.0%)** lost
**$4.68** and **$17.83**, respectively. The smaller positive exit
comparisons each relied on **seven** hypothetical fills. These are
retrospective sensitivities on the previously inspected cache. There
are no new forward returns or hosted observations for this study.

## Official contract and source audit

- For this series, the opening reference is the simple average of the
  **60 seconds of CF Benchmarks XRPUSDRTI immediately before market
  opening**. The closing reference is the simple average of the 60
  seconds immediately before the specified close. The market resolves
  YES when the closing value is **at least** the opening reference.
  A tie therefore resolves YES under this strike type. The published
  market rules describe the final value rounded to the nearest **four
  decimal places**. The supplied rounding text does not specify the
  exact half-way rounding convention. Decisions use each market's
  published threshold and timezone-qualified market times. The official
  result is the label, with the reported expiration value and payout
  reconciled when present. No private benchmark series or inferred
  Binance outcome substitutes for it. For example, public market
  `KXXRP15M-26DEC092315-15` declared a 04:00–04:15 UTC window, a
  $0.8102 threshold and 04:20 UTC expected expiration. Close governs
  trading; a later settlement receipt governs label availability. The
  general CRYPTO terms also describe the incomplete-data payout provision
  and outcome review. Incomplete label or inconsistent metadata stays
  out of the training cohort. [Kalshi crypto markets](https://help.kalshi.com/en/articles/13823838-crypto-markets) · [Series and rules metadata](https://external-api.kalshi.com/trade-api/v2/series/KXXRP15M) · [Example market record](https://external-api.kalshi.com/trade-api/v2/markets/KXXRP15M-26DEC092315-15) · [CRYPTO terms](https://assets.kalshi.com/contract_terms/CRYPTO.pdf)
- The linked CFTC filing certifies **XRPPERP**, a separate perpetual
  futures contract. It identifies the XRP reference index and includes
  index background, but its settlement, quotation precision and perpetual
  funding/mark-price mechanics do not govern KXXRP15M. Direct point-in-time
  RTI history and its licensing were not obtained. Use a permitted
  benchmark relay or official published market fields if made available.
  [CFTC filing](https://www.cftc.gov/filings/ptc/ptc0602265113.pdf) · [CF Benchmarks](https://www.cfbenchmarks.com/)
- Public series metadata reports quadratic fees with multiplier 1.
  The schedule effective July 7, 2026 specifies taker fees
  `round_up(0.07 × M × contracts × P × (1−P))` at centicent precision
  for fee plus position cost and zero settlement fee. The replay uses
  the existing conservative whole-cent paper implementation, which
  rounds each fee upward at whole-cent prices. It separately reprices the
  identical fills at the schedule's centicent formula, without expanding
  affordable size or pretending to reconcile account adjustments,
  rebates or fractional-tick orders. A one-contract 50¢ taker fill
  is 1.75¢ in that sensitivity and 2¢ in the paper implementation.
  Current market metadata may allow sub-cent price levels. The validator
  retains the existing whole-cent execution constraint and rejects a
  fractional best level rather than searching for a worse integer tick.
  [Kalshi fee schedule](https://kalshi.com/docs/kalshi-fee-schedule.pdf) · [Order book](https://docs.kalshi.com/api-reference/market/get-market-orderbook)
- Binary books expose YES and NO bids; opposite bids imply asks with
  matching size. A midpoint is a forecast baseline. It is not priced as
  a paper fill. Open listings, live history and historical endpoints have
  availability cutoffs, and archived minute candles do not reconstruct
  executable size, queue depth, intraminute price order or receiving
  latency. Authenticated rate limits use per-tier token budgets and
  endpoint costs. The current documentation describes limit headers on
  429 and recommends backoff. Verify the actual endpoint cost and account
  tier before planning any collection. [Historical data](https://docs.kalshi.com/getting_started/historical_data) · [API limits](https://docs.kalshi.com/getting_started/rate_limits)

### Research references and application

- Gneiting and Katzfuss, *Probabilistic Forecasting*, formalizes calibration
  and sharpness under proper scoring. Jordan's review of scoring rules for
  estimation and forecast evaluation motivates paired, proper scores on
  the same observations. These support assessing Brier, log loss, reliability
  and sharpness independently from the trading ledger. No paper win-rate
  figure is presented as settlement forecast accuracy.
  [Probabilistic Forecasting](https://doi.org/10.1146/annurev-statistics-062713-085831) · [Proper Scoring Rules for Estimation and Forecast Evaluation](https://doi.org/10.1146/annurev-statistics-042424-050626)
- Bailey, Borwein, López de Prado and Zhu's *The Probability of Backtest
  Overfitting* explains why ranking many backtests inflates apparent
  performance. This study records unfavorable variants, uses ordered,
  contract-level splits and a purge window, and reports pointwise
  block intervals. It does not claim a fitted PBO estimate or familywise
  significance from this sample. [Peer-reviewed paper](https://escholarship.org/uc/item/4w1110bb)
- Longstaff and Schwartz show how least-squares estimates can approximate
  conditional continuation value in a stopping problem. Our backward
  ridge screen is inspired by that method, using delayed paper exits,
  realized official outcomes and local quote constraints. Its objective
  and information set differ from American option pricing. Cont, Kukanov
  and Stoikov found a relation between order-flow imbalance and short-run
  price moves in their dataset. Measured book imbalance is therefore a
  candidate to test on future XRP depth, with no transfer claim.
  [Continuation-value reference](https://doi.org/10.1093/rfs/14.1.113) · [Order-flow reference](https://doi.org/10.1093/jjfinec/nbt003)

## Prior 92-specification evidence

The previous research found no validated profitable strategy. It reproduced
1,645 variable-entry trades at **−$800.55** on refreshed data, close to
the original **−$803.49**. **1,571** of those trades entered with over
ten minutes remaining. The late-trained model forecast **80.9%** for
those entries and the official outcomes won **56.8%**. The average
entry price was **58.45¢** before fees. Reported total fees were **$407.79**.
On the earlier 1,140-market terminal slice, the conservative original
variable strategy lost **$741.48**. The fixed-180 reference gained **$67.90**
with a two-sided interval of **−$122.49 to +$281.73**. The earlier
adaptive sell-versus-hold challenger lost **$101.76** and the boosted
challenger fell from **+$13.18** at nominal costs to **−$13.42** under
conservative costs. The midpoint beat the tested predictive challengers
on that report's paired sample. The earlier report restricted scoring to
its quote/replay sample, so its Brier scores are not directly comparable
with the broader paired forecast sample below. [92-specification report and complete matrices](https://github.com/XRPNEGGA/XRP-Bot/blob/research/strategy-validation/research/REPORT.md)

The current adaptive experiment improves the method by separating the forecast
sample from the execution sample, using the averaging-adjusted normalized
threshold distance, comparing bucket and shared-horizon models, fitting
calibrators in a separately purged period, and testing matched exits with
later observations, tighter execution assumptions and an isolated account.
This is a method comparison on previously used data, rather than a fresh
optimization result. The previous approved exit behavior is represented in
the new table only by a legacy **exit-rule proxy** paired with the new
challenger entry. That isolates the exit comparison. It does not reproduce
the full Baseline, Selective, or Every Market strategy on old minute data.
Those approved strategies stay unchanged and can be compared using
read-only copies of their ledgers from a future matched journal cohort.

## Dataset and frozen retrospective protocol

The existing 60-day cache contains **79,735** aligned observations from
**5,696** XRP contracts. **54,192** rows meet the fresh, positive-volume,
whole-cent quote-proxy gate; **25,543** lack that replay opportunity.
Fractional quotes still contribute to matched probability scoring when
valid. The historical rows contain the threshold, official outcome and
reported expiration benchmark, minute quotes and volume, and XRP/USDT
spot features. They do not supply independent second-level book depth,
counterparty queue position, raw closing RTI samples, cross-exchange
latency, quantity-weighted individual spot trades or BTC/ETH context.
Indicative minute volume is not depth. Binance is a single-exchange
proxy denominated in USDT. No invented cross-exchange, official RTI,
volume-weighted spot price, or data inside the last minute was added.

Features use only the candle and quote timestamps available at the
observation. Future timestamps, duplicate contract observations, invalid
settlement labels and missing spot features are rejected or audited.
There is one broad shared-horizon fit and one separate bucket fit, with
matched samples for model comparison. Chronological UTC boundaries were
Oct 10 09:00, Nov 12 13:30, Nov 21 05:15, Nov 30 09:15 and Dec 9 09:00
in 2026. The fit, calibration, development and evaluation sets contain
3,144 / 821 / 870 / 855 contracts, respectively. Markets remain atomic
and pre-boundary results unresolved within a 15-minute embargo are purged.
This is a retrospective comparison and the terminal interval overlaps
the historical research inspected before this assignment.

The averaging proxy normalizes log distance from the official threshold
by recent minute volatility and the idealized diffusion scale for a
60-second average. For more than 60 seconds remaining, the diffusion
variance factor is proportional to remaining seconds minus 40. We fit an
empirical residual distribution by horizon from published final benchmark
values and the earlier spot proxy rather than assuming a normal tail.
This is a modeling feature and distributional sensitivity. It does not
reconstruct the RTI path or validate a diffusion process. The observed
last bucket contains only the 60-second point, so sub-minute behavior
remains unavailable.

The experiment predeclares 15 forecast variants, nine development entry
thresholds and 21 reported strategy rows including duration and repeated
participation selections. Ridge candidates compare market price, threshold
and volatility, and recent momentum/acceleration, short moving-average
difference, RSI-style sign balance, standardized band position,
cumulative volume and time of day. The ablations remove market, threshold
or momentum blocks. Tree-based models include restricted gradient boosting
and a depth-limited random forest. The equal ensemble stays small.
No neural candidate was fitted. Platt and isotonic maps use the separate
calibration interval with contract-level weighting. All main paired
prediction scores use the same 11,970 evaluation observations and label
availability rules.

## Probability results

| Model | Brier | Log loss | ECE | Accuracy |
| --- | ---: | ---: | ---: | ---: |
| market_ridge | 0.15896 | 0.46382 | 0.03250 | 74.3% |
| minus_threshold | 0.15911 | 0.46393 | 0.03447 | 74.1% |
| market_midpoint | 0.15917 | 0.46420 | 0.03403 | 74.1% |
| combined_ridge_platt | 0.15932 | 0.46446 | 0.03471 | 74.1% |
| minus_momentum | 0.15942 | 0.46454 | 0.03793 | 74.3% |
| equal_ensemble | 0.15954 | 0.46494 | 0.03507 | 74.0% |
| combined_ridge | 0.15980 | 0.46541 | 0.03857 | 74.1% |
| combined_ridge_isotonic | 0.15988 | 0.46579 | 0.03946 | 73.7% |
| forest | 0.16003 | 0.46648 | 0.03440 | 73.8% |
| bucket_ridge | 0.16059 | 0.46818 | 0.04330 | 74.2% |
| boosted | 0.16103 | 0.46897 | 0.03293 | 73.8% |
| minus_market | 0.17621 | 0.53220 | 0.07461 | 73.4% |
| threshold_ridge | 0.17638 | 0.53624 | 0.07191 | 73.7% |
| empirical_average | 0.18710 | 0.55550 | 0.09587 | 71.9% |
| unconditional | 0.24983 | 0.69281 | 0.03196 | 53.5% |

| Seconds remaining | Market Brier | Calibrated challenger Brier | Threshold/time Brier |
| --- | ---: | ---: | ---: |
| 0–60 | 0.02876 | 0.02903 | 0.04525 |
| 61–180 | 0.07511 | 0.07520 | 0.08514 |
| 181–360 | 0.13033 | 0.13046 | 0.14147 |
| 361–600 | 0.18720 | 0.18746 | 0.20164 |
| 601–900 | 0.22741 | 0.22747 | 0.25572 |

Platt scaling improved the uncalibrated combined model in this replay but
fell short of the midpoint at each time bucket. Isotonic did not improve the
raw ridge's Brier score. Removing the market feature group materially
worsened the score; removing threshold features slightly improved the
raw combined point estimate. Removing the momentum/technical block also
helped the raw point estimate, with no credible advantage over market
prices. Group calibration by horizon, regime, predicted confidence and
contract ask, sharpness, reliability bins and paired score intervals
are included in the [machine-readable results](results/retrospective.json).

![Reliability, horizon accuracy, participation and exit comparison](results/retrospective.png)

## Paper replay and trade-off

Each candidate starts with $100 virtual cash in a separate ledger.
Each predeclared session caps cumulative spending at $100 including
fees, with the per-trade cap the smaller of $5 or the fee-inclusive
session amount divided by aligned slots. Allocations can make low-price
orders the only feasible choices in longer sessions. Cash carries into
the next session. Only the spending counter is session-specific.
No extra budget is used to catch up after a skip. Unresolved positions
block further entries. Tie-break and first-qualifying decisions are
deterministic. The target participation percentages choose among
development-period edge floors; no historical forecast can use the
cheapest future quote or guarantee that a slot fills.

The primary retrospective price sensitivity requires the **next** eligible
minute quote at least 60 seconds later, on the same market and before close.
It cancels if the price worsens relative to the limit, uses a one-contract
cap, adds 1¢ adverse price per simulated fill, and uses the whole-cent
paper fee. Stress uses 2¢ adverse price and a 9% fee coefficient; the
changed fill set means stress may sometimes improve net by screening
different trades. The archival journal mode instead requires a later
book request at least one second after intent, a five-second freshness
cap, and half the observed opposing top depth. It supports partial entries
and leaves an insufficient-depth exit open. Neither mode infers a queue
position or past exchange execution. Most near-close fallback windows
cannot be evaluated from the minute cache.

The continuation estimator fits on development only. Within time buckets
it estimates the next decision's policy cash flow and uses delayed
executable value to decide whether to exercise. The direct rule compares
scheduled sale proceeds after fees against estimated settlement value.
The buffered variant requires a margin tied to the number of distinct
calibration contracts in its horizon/probability cell and holds if that
information is insufficient. This margin is a sampling heuristic, not
an individual predictive interval. The research protocol also compares
holding to official settlement, a fixed 25% net target and the legacy
exit-rule proxy. No policy uses an observed future peak as an exit.

| Policy | Fills / 855 | Win rate | Net | Stress net | Marked drawdown |
| --- | ---: | ---: | ---: | ---: | ---: |
| No trade | 0 / 855 | — | $0.00 | $0.00 | $0.00 |
| Market-signal settlement | 0 / 855 | — | $0.00 | $0.00 | $0.00 |
| Threshold-signal settlement | 575 / 855 | 48.2% | −$27.79 | −$38.06 | $30.58 |
| Wait for confirmation | 0 / 855 | — | $0.00 | $0.00 | $0.00 |
| Legacy exit-rule proxy | 7 / 855 | 71.4% | $1.43 | $1.08 | $0.43 |
| Fixed 25% net target | 7 / 855 | 71.4% | $0.89 | $1.13 | $0.67 |
| Hold to official settlement | 7 / 855 | 71.4% | $1.17 | $1.29 | $0.67 |
| Sell versus settlement EV | 7 / 855 | 71.4% | $1.17 | $0.87 | $0.43 |
| Buffered direct EV | 7 / 855 | 71.4% | $1.17 | $1.29 | $0.67 |
| Fitted continuation value | 7 / 855 | 71.4% | $0.77 | $1.29 | $0.67 |
| Target 25% | 169 / 855 | 36.7% | −$11.37 | $0.84 | $14.19 |
| Target 50% | 169 / 855 | 36.7% | −$11.37 | $0.84 | $14.19 |
| Target 75% | 719 / 855 | 42.3% | −$21.74 | −$18.12 | $30.52 |
| Target 90% | 719 / 855 | 42.3% | −$21.74 | −$18.12 | $30.52 |
| Target 100% | 778 / 855 | 43.7% | −$4.68 | −$17.83 | $18.91 |

The 25% and 50% targets selected the same edge floor and realized 19.8%.
The 75% and 90% targets also selected the same floor and realized 84.1%.
The highest coverage candidate reached 91.0%, not 100%. These are
market-level fills, with only 853 of 855 contracts containing any
whole-cent executable-proxy row and further skips caused by selection,
timing, fill restrictions or budget. On the 84.1% policy the pointwise
two-day-block net interval was approximately **−$42.37 to −$3.69**.
For 91.0%, it was **−$27.10 to +$13.74**. The latter result was
negative under both cost cases and remained **−$1.58** when the same fills
were repriced at the documented centicent fee. Aggregate target attainment
was weak and net costs were material. Reverse differences between
participation settings are sensitivity evidence, not an instruction to
accept negative forecast expectancy.

On the matched seven-entry experiment, the legacy exit-rule proxy
made **$1.43** nominally and **$1.08** under stress. Holding made **$1.17**
and **$1.29**. Fitted continuation made **$0.77** and **$1.29**. The
legacy proxy had less marked drawdown ($0.43 vs. $0.67) in this slice.
The hold and legacy rows had four and five profitable sessions out of
215, respectively, including untouched sessions in the denominator.
The 91.0% policy had 103 of 215 profitable sessions, but only a
43.7% net win rate and negative net P&L. The seven-trade cohort's
71.4% profitable-trade fraction cannot validate a 60%, 70%, 80% or 90%
rate. There is no basis to promote fitted stopping, a fixed target, or
holding as a newly proven exit rule. The adjacent-observation confirmation
candidate managed one fill and lost 23¢. Only one fill remained at
the tighter per-window allocation of a 48-hour run. The comparison
contains gross and net costs, win/loss/break-even and unresolved counts,
average winning/losing trades, profit factor, adverse-cost results,
realized and liquidation-mark drawdown, longest losing streak,
session/day results, fill attempts and delays, and breakdowns by
remaining time, volatility, price, confidence and exit reason.
[Complete metrics](results/retrospective.json)

Intervals resample calendar days in circular two-day blocks and are
pointwise diagnostics. They do not correct the model or policy search,
and a seven-fill interval cannot establish a stable win rate. The prior
92-specification study and this cache already overlap. Do not use any
reported rank as the sole candidate selection criterion.

## Reproduction, resource envelope and prospective gate

The module is offline. The approved dashboard, execution safeguards, fees,
models, state files, standby policy, navigation and account controls were
not edited. This branch creates no background feed, runtime model or
automatic activation. A local Python 3.11 retrospective fit used about
459 MiB peak process RSS including loaded data and study bookkeeping.
Ridge singleton inference was about 0.31 ms, and the QTY-independent
continuation fit took about 0.33 seconds in this run. Tree training and
the full cache operate on the research machine, without changes to
worker memory, idle consumption or shutdown. These measurements do not
establish inference or warm-up times on Northflank. The local compressed
cache and generated results stay outside worker storage; the tracked
aggregate and image contain no raw market observations or private account
records.

Run the retrospective protocol on the existing cache. The output contains
the dataset, source and configuration SHA-256, precise model version,
result counts and local timings. The separate audit export logs example
per-trade and hold/exit decisions with forecast time and quote metadata.
A new cache or date split gets a new data hash. Set an explicit out-of-sample
cutoff only for a genuinely newly acquired cohort.

```sh
python3.11 -m venv /tmp/xrp-intelligence
/tmp/xrp-intelligence/bin/pip install -r intelligence/requirements.txt
OPENBLAS_NUM_THREADS=1 OMP_NUM_THREADS=1 /tmp/xrp-intelligence/bin/python -m intelligence.study historical \
  /path/to/xrp-history.json.gz /tmp/xrp-results.json --decision-output /tmp/xrp-decisions.json
/tmp/xrp-intelligence/bin/pip install matplotlib==3.10.9
/tmp/xrp-intelligence/bin/python -m intelligence.plot_results /tmp/xrp-results.json /tmp/xrp-study.png
```

The earlier 24-hour GitHub pilot was still active at inspection and
exposed no downloadable journal. The current workflow records and
validates segments without publishing a usable dataset as an artifact.
An ongoing recorder, additional authorized-session collection, and
data purchase were not started. [Existing recorder pilot](https://github.com/XRPNEGGA/XRP-Bot/actions/runs/48373951489)

After review, approve only a scoped, paper-only forward protocol. Freeze
a model artifact SHA-256, paper decision rules, execution settings,
matching authorized session schedule, and dates before collecting
outcomes. Record model issuance time, newest input time, quote request
and receipt, intent, delay, fill or rejection, and published settlement.
Keep Baseline, Selective, Every Market, the midpoint paper control and
zero-spend control separately funded. Use the same authorized observations.
Keep each export outside Git, preserve immutable logs and establish
clock/venue receipt provenance. At least 30 calendar days and adequate
filled and resolved markets are required. Extend if coverage, sample
size or paired interval precision is insufficient. This work does not
authorize recording outside owner-approved sessions.

The read-only journal reporter accepts the existing prospective recorder's
SQLite event schema and optional logged forecasts and approved ledger
copies. The manifest declares timezone-qualified `frozen_at`, `start`,
`end`, a `model_sha256` if scoring a logged challenger, and
`challengers` entries with a name and allowed paper `policy` object.
Keep the model artifact itself beside the manifest and verify its SHA
independently. The code verifies log/manifest version matching and time
bounds. It cannot prove that a retrospective log was actually issued
before settlement. Version or policy changes require a new forward period.
Continuation coefficients fitted for the minute proxy have not been
exported or approved for observed-depth inference.

```sh
python -m intelligence.study forward-report /path/to/authorized-events.sqlite /path/to/frozen-manifest.json \
  /tmp/forward-report.json --prediction-log /path/to/frozen-predictions.jsonl \
  --baseline-export /path/to/baseline-copy.json --comparison-export /path/to/paired-copy.json
```

Judge performance using matched session net after fees, observed execution
quality, realized and liquidation-mark drawdown, coverage, skip reasons,
probability calibration and block uncertainty. Preserve no-trade and
unfavorable results. Reject promotion if improvement depends on a few
exceptional trades, worse execution or missing market windows. Real-money
execution remains disabled regardless of a short-term gain.

## Verification

Python 3.11.18 passed **115** existing tests in **14.042 s**, including the
dashboard's JS syntax check. The offline research suite passed **9** tests,
and all **5** standalone ledger tests passed. Python compilation,
JavaScript syntax and local mobile Chromium fixture checks passed.
The accelerated 45-minute, 1-hour, 5-hour, 24-hour and 48-hour approved
session regression summary matched the prior fixtures byte-for-byte,
including **192/192** eligible Every Market completions in the 48-hour
synthetic run. No hosted, authenticated account, physical-device,
or independent prospective trading test ran as part of this study.
