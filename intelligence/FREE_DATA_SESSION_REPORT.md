# Free-data research and paper session audit

This review starts from main at `54b254a`. The live paper strategy, the
approved five views, recorder and real-money lock remain in place. The
new exit variants are offline research. This branch does not start a new
recorder, retrain the active strategy, or require a new 30-day wait.

## Data and timeline

The existing genuine 60-day public cache has **79,735 minute observations**
from **5,696 of 5,760** expected KXXRP15M markets, with public official
settlement labels. **54,192** observations carry the required one-contract
quote proxy and **25,543** do not. No depth is synthesized. The official
market result is the label, with strike and published expiration value
checked where available. XRP/USDT from Binance is an external spot
feature. It does not replace Kalshi's official benchmark.

A bounded higher-resolution collection sampled eight contracts at
deterministic quantile positions throughout those 60 days. All eight
Kalshi trade cursors exhausted. The collector retrieved **38,837**
microsecond-stamped trade prints and **7,200** one-second XRP candles.
**38,834** trade prints paired with a strictly earlier, fully closed spot
candle no older than two seconds. Three trades had no qualifying prior
spot candle. The same windows also had **30,434** native millisecond
Binance aggregate trades. **33,577** Kalshi trades matched a strictly
earlier native print within two seconds. The remaining 5,260 were left
unmatched for that join. Raw trading prices are preserved where the source supplied
them. Trade prints describe executions and reveal neither the live
bid/ask nor the depth available to a hypothetical order. Source time
does not recover historical transport latency or when the feed reached
a particular trader. The sample is a source and alignment check.
It is too small to fit or validate a high-resolution candidate.

The quote APIs expose one-minute historical candles and public live
order books. The free higher-resolution collection is bounded by an
explicit number of contracts and pages. The branch does not claim
complete tick coverage for all 60 days. The raw sampled gzip has SHA-256
`7b1a4f66d5ee5eebcd3571ea9a1979fac233997ae768a446b8560ceeee9ffb28`.
[Sample manifest](results/public-resolution-dec11.json). The completed hosted 24-hour
order-book dataset is intentionally excluded from this update.

## Chronological research

Contracts were grouped by opening and split chronologically, using
only earlier resolved labels for fit/calibration. The terminal sample
was 855 previously inspected contracts and 11,970 scored rows. Day-block
intervals reflect time dependence and do not correct for selecting a
candidate after reading these results.

| Model | Terminal metric |
| --- | ---: |
| Kalshi midpoint | 0.15917 settlement Brier |
| Market-only ridge | 0.15896 settlement Brier |
| Combined midpoint/XRP model with Platt calibration | 0.15932 settlement Brier |
| Midpoint-persistence sale-price baseline | 15.99¢ sale-price MAE |
| Ridge attainable-price model | 14.99¢ sale-price MAE |
| Boosted attainable-price model | 14.70¢ sale-price MAE |

The combined model's paired Brier difference versus midpoint was
+0.00015 (95% interval −0.00016 to +0.00041). The boosted sale-price model's
contract-level calibration radius was 49.76¢. Better mean absolute
error does not make the attainable-price forecast precise enough
for trading. Full horizon, volatility, calibration and evidence-gate
results are in [the diagnostics](results/evidence-dec11.json).

| Exit after experimental below-40¢ entry | Primary fills | Primary net | Stress net |
| --- | ---: | ---: | ---: |
| Sell immediately, earliest later qualifying quote | 760 | −$42.57 | −$57.26 |
| Hold for fixed 80¢ | 759 | +$5.15 | −$6.67 |
| Adaptive earlier sale | 760 | −$8.46 | −$19.66 |
| Hold until settlement | 759 | +$2.70 | −$7.39 |
| Evidence-filtered fixed/adaptive/immediate | 0 | $0.00 | $0.00 |
| Approved baseline rule proxy | 2 | +$0.86 | +$0.82 |
| No-trade control | 0 | $0.00 | $0.00 |

These are retrospective minute-quote proxies with simulated fees and
delay. The unfiltered rows are sensitivity controls. For the immediate
rule, a buy can submit a sell intent at the fill quote and must wait for
the next qualifying quote for execution. No qualifying exit leaves the
position to settle. The 95% day-block interval for its primary net
was −$54.84 to −$32.09. The fixed target interval was −$37.97 to +$45.01.
Changing costs and allowable slippage can change the fills as well as
P&L. The approved rule proxy is too sparse to rank against other rules.
None of these runs establishes a sustainable trading edge. The evidence
gate was retained. [Full output](results/attainable-dec11.json)

## Paper reports

- In Balance, open **Filter and sort** and choose **Export paper session
  report** for the selected paper account. This exports JSON. The five
  views and stylesheet are unchanged.
- Authenticated, read-only worker route
  `GET /paper-session-report?account=baseline`. Use `every_market` or
  `selective` for the isolated accounts. Add `list=1` to discover archived
  identifiers and `session_id=ID` to fetch one. Prefer the existing private
  route and configured credential when verifying after approval.
- Reports include authorization, executed prices, fees, limits and fill
  assumptions, signal probability and reason, outcome if officially known,
  starting/current/final cash, net and return, win rate across closed
  positions, largest win/loss, participation, sampled executable-equity
  drawdown, and skipped windows. Profit metrics are fee-inclusive. Unsettled
  sessions have no ending cash or final return. Marks with stale or missing
  executable depth are excluded. Drawdown is the maximum observed metric.
- Legacy checkpoints lack some metadata, so those values remain empty.
  The current audit shares the existing checkpoint and is retained across
  restarts. Previous reports are archived before the next timed session
  replaces them. Missing or partially observed windows are disclosed. The
  baseline may combine no qualifying signal and no executable fill in the
  same reason because the original strategy does not expose finer audit
  detail.
- Official results observed on settlement are recorded by the worker.
  For early exits, resolve later outcomes on an **exported copy** using
  `python -m intelligence.resolve_session input.json reconciled.json`.
  This makes public reads only and leaves unknown outcomes empty. The
  recorded exit proceeds and P&L remain the original paper results.

The live paper worker already enforces the approved duration and budget
limits, checks freshness and time before and after entry requests, avoids
duplicate market entries, and persists histories independent of the phone.
Execution still uses a later public book, half the displayed best-level depth,
price movement within the original limit, and the original fee estimator.
The baseline accepts partial entries; exits still require full executable
size. There is no exchange queue priority simulation. No thresholds or
trading strategy were changed.

## Reproduce

Use the existing 60-day public minute cache built by the historical collector.
Its SHA-256 is
`54124b2df12905486a207b6e226754687fa15bb102610cea9414a18ab03439d9`.

```sh
OPENBLAS_NUM_THREADS=1 OMP_NUM_THREADS=1 python -m intelligence.public_resolution xrp-history.json.gz public-resolution.json.gz public-resolution-summary.json --markets 8 --pages 16
OPENBLAS_NUM_THREADS=1 OMP_NUM_THREADS=1 python -m intelligence.evidence_audit xrp-history.json.gz evidence.json
OPENBLAS_NUM_THREADS=1 OMP_NUM_THREADS=1 python -m intelligence.attainable xrp-history.json.gz attainable.json
```

No data was purchased. No production setting, active recorder process, or
existing recorder database was touched. Integration of the hosted journal
and production deployment remain pending review.
