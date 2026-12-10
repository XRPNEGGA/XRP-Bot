# XRP below-40¢ entry and attainable-price paper research

## Decision

Keep the audited application's approved baseline and session strategies.
This branch adds separately run research and read-only paper replay.
It does not change the live paper engine or enable exchange orders.
The evidence-filtered below-40¢ / 80¢ strategy did not find a qualifying fill
in the terminal retrospective comparison. All price thresholds in this
study are **Kalshi contract cents**. The XRP spot price and the official
CF Benchmarks USD settlement threshold are different inputs.

## Data and models

The existing authoritative rule audit, historical data coverage, feature
ablations, and settlement model comparison are in the [previous research
report](REPORT.md). For this study the same cache and the same chronological
fit, calibration, development and terminal evaluation boundaries are used.
Contracts stay grouped, labels must have resolved before the fitting
boundary and the entire terminal cohort follows calibration. The terminal
slice overlaps previously inspected historical data, so it is a retrospective
validation of implementation and hypotheses. It is not an independent
prospective trial.

The settlement target is Kalshi's official YES/NO result. Market midpoint,
threshold/time ridge and a separately calibrated XRP/market challenger are
compared on matched observations. The prior research includes separately
fit random forest, boosted, horizon-bucket, empirical and ablation results.
Both YES and NO enter the new replay with the corresponding settlement
probability, fee-inclusive expected edge, and observed quote constraints.
The evidence variant subtracts the earlier calibration sampling buffer and
requires at least 3¢ per contract of remaining estimated settlement edge.
The buffer measures sample support. It is not a validated interval for
one trade.

The new forecast target is the highest supported *later* sell price in the
same pre-expiry market. It requires an eligible trigger quote and a later
quote satisfying the modeled delay and sell limit. This hindsight label is
for model fitting and evaluation only. The replay never selects a market's
later maximum as its exit. Samples without a later eligible pair have no
target and are excluded from forecast accuracy. Ridge and median gradient
boosting use displayed bid and ask, time remaining, settlement estimate,
threshold distance, recent volatility and momentum. The current midpoint is
a simple price persistence baseline. A separate calibration period
estimates a conservative absolute-error buffer by market. The bound remains
a retrospective diagnostic, with no coverage guarantee under drift.

The cache has no matched BTC or ETH history, synchronized cross-venue
spot data, second-level book imbalance, or independently licensed
point-in-time benchmark series. Those features were not manufactured
or included. Quote reversals, indicative volume, and changing spread
are present only at minute resolution. Kalshi's published benchmarks and
settlement labels are authoritative. Binance XRP/USDT is a separate
underlying proxy. In the previously recorded public smoke journal, the
read-only adapter accepted 11 book snapshots across one market and
found zero official outcomes. This supports the input format. It does
not provide a live model evaluation or fills.

## Below-40¢ path frequencies

Each side is a separate diagnostic. Within a side and market, the first
hypothetical later executable entry below 40¢ contributes once. Both
sides can qualify at different times in one contract, so the side counts
must not be added to estimate strategy participation. Threshold columns
count whether a future simulated sell opportunity reached that level.
These are minute-quote proxies with a one-contract cap, 1¢ adverse cost
per simulated fill, a next-minute limit check, and fee-inclusive P&L.
They are not second-level execution or queue evidence.

| Side | Entry proxies | Future quote pair missing | ≥50¢ | ≥60¢ | ≥70¢ | ≥80¢ | ≥90¢ | Official winning settlements |
| --- | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: |
| YES | 487 | 120 | 83 | 54 | 27 | 8 | 0 | 120 |
| NO | 413 | 86 | 110 | 82 | 46 | 16 | 0 | 126 |

The 80¢ count was **8/367 for YES** and **16/327 for NO** among paths
with a valid future quote pair. Missing paths stay explicitly unknown.
The unchanged approved exit-rule proxy uses the prior entry filter and
legacy exits under this replay's execution assumptions. This is not a
reproduction of live approved account results. Real approved controls
can be imported read-only from copies of the matching future ledgers.

## Forecast comparison

| Forecast | Evaluation metric |
| --- | ---: |
| Settlement, Kalshi midpoint | 0.15917 Brier |
| Settlement, threshold/time ridge | 0.17638 Brier |
| Settlement, calibrated combined | 0.15932 Brier |
| Later sale price, midpoint persistence | 15.99¢ MAE |
| Later sale price, ridge | 14.99¢ MAE |
| Later sale price, median boosted | 14.70¢ MAE |

The settlement challenger did not beat the midpoint. The paired Brier
difference interval for the challenger includes zero. The boosted later
price forecast improves the point estimate of average error on **13,026**
known-target side observations. Its empirical calibration radius is
**49.76¢**, and its retrospective row coverage is **99.1%**.
That interval is too wide to support precise targets. It is not
evidence that the regression produces a tradable price, a reliable
80¢ hit probability, or positive net returns in unseen markets.

## Strategy results

These are paper replays of minute-resolution historical quotes. Dollar
results are net of simulated fees. Primary and stress settings can admit
different fills. The approved exit proxy is a historical comparator, with
the hosted baseline and Every Market ledgers reserved for forward comparison.

| Policy | Primary fills | Primary net | Stress fills | Stress net |
| --- | ---: | ---: | ---: | ---: |
| Fixed 80¢, evidence filter | 0 | $0.00 | 0 | $0.00 |
| Adaptive exit, evidence filter | 0 | $0.00 | 0 | $0.00 |
| Fixed 80¢, no value filter | 759 | $5.15 | 747 | −$6.67 |
| Adaptive exit, no value filter | 760 | −$8.46 | 748 | −$19.66 |
| Hold to settlement, no value filter | 759 | $2.70 | 747 | −$7.39 |
| Approved exit rule proxy | 2 | $0.86 | 2 | $0.82 |
| Threshold/time signal | 79 | −$2.05 | 56 | −$1.94 |
| No trade | 0 | $0.00 | 0 | $0.00 |

The adaptive paper rule targets 80¢ first and considers an earlier exit on
an already profitable executable quote when the projected later resale
price is below target and close to or below the current liquidation price,
or settlement belief has materially weakened. Historical fills still need a
later qualifying book. For the unfiltered adaptive primary run, the mean
forecast at the sale decision was 30.57¢ across 201 simulated sales and the
mean matched fill was 65.14¢. This selected exit sample reflects the rule's
preference to sell when the current bid is favorable versus its future-sale
forecast. It is not a general calibration sample.

The [machine-readable results](results/attainable.json) include alternate
price thresholds, session durations from 45 minutes through 48 hours, fees,
ROI, confidence, market conditions, win/loss, drawdown, missed executions,
and day-block uncertainty. The evidence filter generated zero fills across
all tested durations. There is no basis here to promote the candidate or
relax the filter to manufacture participation.

## Reproduction and independent paper validation

Install application and intelligence dependencies, then run from the
repository root against the documented historical cache. The result records
the input fingerprint for verification.

```sh
python -m pip install -r requirements.txt -r intelligence/requirements.txt
OPENBLAS_NUM_THREADS=1 OMP_NUM_THREADS=1 python -m intelligence.attainable /path/to/xrp-history.json.gz /tmp/attainable.json
```

1. After deployment approval, follow the
   [prospective recorder runbook](https://github.com/XRPNEGGA/XRP-Bot/blob/prospective/paper-validation/prospective/README.md).
   Verify observed quote depth, timestamps, storage and official settlement
   coverage before setting the study start. A short existing connectivity
   journal contained 11 usable order books, one contract and no official
   outcomes. It provides no forward performance evidence.
2. Build and freeze the shadow model artifacts and paper rules before the
   window. Record UTC `frozen_at`, `start`, `end`, `model_sha256` and
   `challengers` in the manifest. Allow at least 30 days. One candidate's
   policy is
   `{"entry_below":40,"price_target":80,"require_buffer":true,"edge":3,"exit":"adaptive_price"}`.
   Freeze a matching fixed-target and settlement variant and log every
   prediction, including abstentions in a separate audit. Use isolated virtual
   accounts, identical observations and a no-trade control.
3. Supply append-only JSONL predictions with `ticker`, `observation_ms`,
   `latest_input_ms`, `decision_ms`, `model_hash`, `p_yes`, and, for the
   candidate, `attainable_yes`, `attainable_no` and `buffer`. The timestamps
   must reflect when data was actually available. Do not substitute the minute
   proxy when depth or forecast data is missing. Preserve read-only baseline and
   Every Market ledger exports independently of the challenger accounts.
4. Evaluate frozen rules against observed depth and official settlements.

   ```sh
   python -m intelligence.study forward-report journal.sqlite frozen.json forward.json \
     --prediction-log predictions.jsonl --baseline-export baseline.json \
     --comparison-export every-market.json
   ```

5. Review coverage, skipped opportunities, unresolveds, timing and price
   calibration, fees, drawdown, participation and paired net returns. Extend
   the study if events or statistical evidence are insufficient. Any model
   or rule revisions need a newly frozen prospective window.
