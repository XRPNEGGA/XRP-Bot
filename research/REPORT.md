# Kalshi XRP 15-minute strategy research

**Decision: no validated profitable strategy was found.** The approved paper strategy remains at `d160e88`. The adaptive strategy in this branch is an offline challenger. The evidence does not support arming it, installing risk thresholds, or replacing the approved strategy. A no-trade policy is the appropriate comparison baseline.

## Why the original variable-entry replay lost money

The published replay recorded 1,645 trades and −$803.49. A fresh collection on the same roughly 60-day window reproduced 1,645 trades and −$800.55. Data arrived at a slightly different cutoff, so the figures are close and independently recomputed. The refreshed fixed-time references were 265 trades and +$94.47 at 180 seconds, and 131 trades and +$45.23 at 60 seconds.

| Diagnostic on reproduced variable policy | Result |
| --- | ---: |
| Entries with more than 10 minutes remaining | 1,571 of 1,645 |
| Predicted probability on those early entries | 80.9% |
| Eventual settlement wins for those same positions | 56.8% |
| Average acquisition price on those entries, before fees | 58.45¢ |
| Losses contributed by those early entries | −$701.57 |
| Position closures attributed to the loss limit | 1,014 |
| Net P&L from loss-limit closures | −$1,755.30 |
| Net P&L from 541 target exits | +$846.77 |
| Overall fees | $407.79 |
| P&L before fees, retaining the same executions | −$392.76 |

The model was trained at 180 seconds and used its late-window decision function at the first qualifying early quote. The early calibration gap made the policy buy sides with an average quoted acquisition price above their observed settlement-win frequency even before fees. Selecting the first qualifying opportunity multiplied exposure and left more time for price reversals and protective exits. Fees deepened the loss after the simulated fills. Loss-limit closure attribution describes where the losses were realized. It does not establish that a different exit could have prevented them. Holding and break-even alternatives reduced the validation loss but still lost money under the stated costs. Average entry spreads were 1.15¢ in the reconstructed variable strategy. Wide spreads alone do not explain the result.

The prior replay used plausible minute-close bid and ask proxies, reconstructed NO quotes as complements of YES quotes, used a separate $5 budget for each contract and had no queue or size constraint. A favorable quote does not demonstrate an executable fill. The aligner rejects future data, the settlement check found zero label disagreements, and the recreated timing pattern persisted despite pessimistic execution scenarios. These are separate checks from verification of any historical fill.

## Data and methodology

- The primary collection covers October 10 through December 9, 2026, Central Time. It contains 79,735 aligned minute observations for 5,696 resolved contracts. Nine candidate feature windows lacked sufficient Binance candle coverage. The archive sensitivity adds 3,402 observations from 243 additional contracts. The derived JSON files have source cache hashes and contain no raw observations.
- Kalshi reported a greater-or-equal strike on all 5,696 primary contracts. Every label agreed with the reported benchmark expiration value versus the strike, and every label agreed with the exchange settlement payout. The opening threshold and the official expiration value are distinct. The study uses the threshold as a feature and the expiration value only for verification. Settlement and market update timestamps conservatively gate training labels. The collector falls back to venue update time when no explicit settlement time is present.
- Binance XRP/USDT is an external signal. The full point-in-time CF Benchmarks XRPUSD_RTI series and counterparty execution history were unavailable. The threshold model compares Binance to the Kalshi strike as a proxy. The primary dataset had 25,543 observations without a fresh, valid whole-cent quote pair for this replay. The study does not forward-fill quotes across missing intervals. Historical candle volume and spread are liquidity indicators and do not establish depth, imbalance, or executable size.
- Binance candle ends and Kalshi quote ends must be at or before each decision time. Models receive only features from that time or earlier. Momentum uses the three most recent one-minute returns, acceleration is the latest return minus the prior return, consistency is the mean of their signs, and volatility is the population standard deviation of up to four one-minute moves. The distance feature is percentage distance from the strike. The threshold probability is a normal CDF of that distance divided by observed minute volatility scaled by the square root of remaining minutes. Missing inputs remain missing. The analysis separates trade P&L from Brier score, log loss and calibration error.
- The first half of the chronological sample established the initial training window. Three subsequent six-day windows use rolling training windows of approximately 30 days. New model calibration uses the latest fifth of each training window, with earlier samples purged if their outcomes were unavailable when calibration started. Every scoring fold purges training markets unresolved when the scoring fold began. All observations for a contract stay together. The strategy shortlist was frozen by validation before scoring the terminal 20%, ranked by positive fold count, worst fold and total net under costs. One candidate per model avoids three near-duplicates. The terminal 20% overlaps the previously inspected 1,709-market holdout. It is a retrospective check rather than a new independent validation set.
- The validation table contains 92 specifications including the zero-trade benchmark, one-factor sensitivity sweeps and predefined combinations. A Holm-adjusted fold sign test is reported as a conservative screening diagnostic. Three folds are too few to establish significance even before correction, and the rolling fits can be dependent. The 95% intervals are pointwise Monte Carlo estimates from 1,000 circular two-day bootstrap resamples, including observed zero-trade days. The intervals inherit the limitations of this single market and period.
- Public series metadata reported a quadratic fee type with multiplier 1. Nominal runs use the repository's 7% formula, rounded up once per execution in integer cents, and zero settlement fee. This is a fee model for these comparisons, without retrospective account-specific fee or rebate verification. The conservative screen raises the coefficient to 9% and charges a 1¢ adverse move on entry and exit. Orders are modeled in whole contracts. The low-depth case caps entry at one contract. The depleted book case uses seeded misses and stale quotes. A conservative delay case requires the next minute's quote and cancels entry if the quote worsens. Delays of 1, 3, 5 and 10 seconds, actual partial exit capacity and historical orders lost to API outages cannot be verified from one-minute candles. [Kalshi public series metadata](https://external-api.kalshi.com/trade-api/v2/series/KXXRP15M)

## Screening results and candidate rules

The original active paper strategy has a 10¢ minimum estimated net edge per contract and a 79¢ maximum entry price. It does **not** enforce a 2× payout multiple. The study adds that rule explicitly as `100 × quantity / fee-inclusive purchase cost ≥ 2` and compares it with no multiplier and with 1.5× and 2.5×. A payout multiple measures upside, not expected value.

For every rule tested, the simulator evaluates YES and NO and uses one minus the YES estimate for NO. It ranks eligible sides by total conservative expected profit when both pass. For quantity `n`, adjusted probability `p` and executable ask `a`, the settlement EV in cents is `100np − na − entry_fee(n, a)`. The same cost determines the maximum loss and the denominator for ROI. For early-exit rules, the settlement EV is an entry screen. Early-exit value is evaluated by replay; there is no validated continuation-value model.

The three least weak model-distinct configurations selected by the validation ranking were:

1. **Calibrated adaptive, sell vs. hold.** Fit the ridge model on XRP, Kalshi, strike, remaining time and minute-derived features. Calibrate on the separate chronological calibration slice. Subtract 3 percentage points from the side probability. Skip if the ridge, boosted and Kalshi-midpoint estimates span more than 15 points or one is missing. Require conservative side probability of at least 70% above 600 seconds, 60% above 180 through 600 seconds, or 55% at 180 seconds or less. Require two consecutive one-minute qualifying observations on the same side, an entry spread no wider than 3¢, an adjusted ask from 1–79¢ and at least 6¢ per contract of conservative settlement EV. Exit if net executable proceeds exceed conservative expected settlement payout by at least 2¢ per contract; otherwise hold.
2. **Boosted model, combined exits.** Fit histogram gradient boosting on the same feature families. Require at least 14¢ per contract of modeled settlement EV, a spread no wider than 3¢ and an adjusted ask from 1–79¢. One qualifying observation is sufficient. Exit on a 10% cost-relative retreat from a net peak initially at least 15% of cost, a reversal of signed three-minute momentum after one minute, a 25% fee-inclusive loss, or at the first eligible quote with 60 seconds or less remaining. If none occurs, settle.
3. **Legacy signal with break-even protection.** Use the original model trained at 180 seconds, evaluated throughout the open contract. Require at least 10¢ per contract of modeled settlement EV, a spread no wider than 5¢ and an adjusted ask from 1–79¢. Arm protection after net mark-to-market profit reaches 15% of acquisition cost. Exit at the next executable quote at or below fee-inclusive break-even; otherwise settle. This policy permits losses on a gap and it does not include the original absolute bid target, stop or expiry exit.

None cleared the 30-day forward gate. Higher model confidence, a second confirmation, threshold agreement, price caps, tighter spread caps, volume availability, stage-based confidence and regime filters were evaluated in research only. The report metrics include trades skipped, win and loss sizes, gross and net P&L, fees, return on capital, profit factor, drawdown, losing streaks, daily Sharpe, profitable day fraction, timing, exit, side and condition breakdowns for each specification. The complete matrix is in [primary results](results.json).

## Comparative results

### Retrospective evaluation by execution cost

The terminal slice contains 1,140 markets. The conservative case combines 1¢ adverse price movement per execution with a 9% fee coefficient. Intervals are for total net, and nominal figures use minute-close quote proxies.

| Policy | Nominal trades | Nominal net | Conservative trades | Conservative net | 95% interval | Conservative drawdown |
| --- | --- | --- | --- | --- | --- | --- |
| original_variable | 1097 | −$508.20 | 1089 | −$741.48 | −$842.41 to −$635.18 | +$743.71 |
| original_180 | 179 | +$142.32 | 157 | +$67.90 | −$122.49 to +$281.73 | +$74.32 |
| original_60 | 80 | −$17.25 | 78 | −$37.93 | −$154.42 to +$91.30 | +$103.32 |
| no_trade | 0 | $0.00 | 0 | $0.00 | $0.00 to $0.00 | $0.00 |
| adaptive_calibrated_0.03_sell_vs_hold | 277 | −$111.56 | 201 | −$101.76 | −$167.27 to −$34.78 | +$108.83 |
| boosted_combined_14 | 85 | +$13.18 | 61 | −$13.42 | −$70.87 to +$57.81 | +$47.03 |
| exit_break_even | 1097 | −$358.12 | 1089 | −$522.89 | −$666.99 to −$382.31 | +$542.26 |

The fixed-180 reference had the highest conservative point estimate in this slice, with an interval that includes a loss. Its fixed timing is retained for comparison. The boosted challenger was positive at quoted prices and negative under the conservative cost case. All three variable-time challengers failed the promotion criterion. The point estimates here are historical summaries and do not support an expected daily profit forecast.

### Entry and exit sensitivity

| Validation variant | Trades | Conservative net | Positive folds |
| --- | --- | --- | --- |
| original_variable | 1627 | −$891.97 | 0/3 |
| payout_multiple_1.5 | 1372 | −$878.09 | 0/3 |
| payout_multiple_2 | 674 | −$371.27 | 0/3 |
| payout_multiple_2.5 | 436 | −$333.04 | 0/3 |
| confidence_0.75 | 1520 | −$810.63 | 0/3 |
| edge_18 | 1285 | −$656.50 | 0/3 |
| confirmation_2 | 1238 | −$647.34 | 0/3 |
| filter_stage | 1569 | −$834.62 | 0/3 |
| filter_agreement | 1492 | −$781.57 | 0/3 |
| exit_hold | 1627 | −$262.48 | 1/3 |
| exit_no_below_cost | 1627 | −$487.21 | 0/3 |
| exit_break_even | 1627 | −$307.01 | 1/3 |
| exit_profit_10 | 1627 | −$540.29 | 0/3 |
| exit_profit_15 | 1627 | −$487.08 | 0/3 |
| exit_profit_20 | 1627 | −$438.13 | 0/3 |
| exit_profit_25 | 1627 | −$474.71 | 0/3 |
| exit_profit_30 | 1627 | −$455.80 | 0/3 |
| exit_profit_50 | 1627 | −$430.34 | 0/3 |
| exit_profit_75 | 1627 | −$328.45 | 0/3 |
| exit_profit_100 | 1627 | −$309.49 | 1/3 |

The 2× payout floor removed trades and improved on the original in the validation windows, but remained negative in every fold. The 2.5× screen also lost in all three folds. Neither was selected for a holdout test as a standalone candidate, so these results do not establish an out-of-sample benefit. The holding counterfactual and 100% net target reduced the original validation loss. Avoiding all below-cost exits performed worse than holding in these windows. Testing several exit policies does not establish when to hold on genuinely unseen data.

### Probability quality on the terminal slice

| Model | Scored observations | Brier | Log loss | Calibration error | Early Brier | Late Brier |
| --- | --- | --- | --- | --- | --- | --- |
| midpoint | 11028 | 0.2161 | 0.6206 | 0.0348 | 0.2284 | 0.1883 |
| logistic_kalshi | 11028 | 0.2165 | 0.6216 | 0.0369 | 0.2286 | 0.1897 |
| boosted | 11028 | 0.2182 | 0.6265 | 0.0411 | 0.2289 | 0.1929 |
| forest | 11028 | 0.2200 | 0.6302 | 0.0461 | 0.2320 | 0.1936 |
| ensemble | 11028 | 0.2207 | 0.6323 | 0.0613 | 0.2336 | 0.1918 |
| ridge_no_strike | 11028 | 0.2253 | 0.6552 | 0.0663 | 0.2410 | 0.1974 |
| logistic_combined | 11028 | 0.2257 | 0.6584 | 0.0663 | 0.2417 | 0.1965 |
| logistic_xrp | 11028 | 0.2267 | 0.6602 | 0.0587 | 0.2419 | 0.2036 |
| momentum | 11028 | 0.2276 | 0.6468 | 0.0214 | 0.2336 | 0.2291 |
| ridge_no_momentum | 11028 | 0.2285 | 0.6667 | 0.0731 | 0.2429 | 0.2055 |
| ridge | 11028 | 0.2286 | 0.6651 | 0.0717 | 0.2427 | 0.2062 |
| ridge_no_kalshi | 11028 | 0.2288 | 0.6656 | 0.0705 | 0.2427 | 0.2080 |
| calibrated | 11028 | 0.2326 | 0.6678 | 0.0973 | 0.2476 | 0.2056 |
| existing | 11028 | 0.2431 | 0.7370 | 0.1365 | 0.2693 | 0.2010 |
| distance_vol | 8761 | 0.2602 | 1.0034 | 0.1857 | 0.2823 | 0.2808 |
| vol_rule | 11028 | 0.2847 | 0.8064 | 0.1874 | 0.2746 | 0.3104 |

The Kalshi midpoint had the lowest Brier score on the scored observations. The original XRP model was especially weak early. The small momentum rule had relatively low average calibration error, but its discrimination and late-period Brier lagged the market baseline. Calibration of the ridge model on prior windows worsened overall Brier and calibration error in this terminal slice. The ablations did not establish stable incremental value for the strike, short-term momentum or external XRP features. Distance-to-strike scores cover fewer points due to missing or zero estimated volatility, so their aggregate scores are not directly matched to full-coverage models.

### Execution stress, account limits and archive sensitivity

| Policy | 2¢ adverse | Next minute | One contract | Miss + stale | $5 no reset | $5 explicit daily reset | $100 no reset | $100 explicit daily reset | Protective scenario |
| --- | --- | --- | --- | --- | --- | --- | --- | --- | --- |
| original_variable | −$743.10 | −$179.16 | −$68.75 | −$467.51 | −$2.59 | −$18.30 | −$18.09 | −$99.96 | −$3.89 |
| original_180 | +$25.42 | +$47.83 | +$11.45 | +$60.73 | +$1.26 | +$35.60 | −$49.45 | +$67.90 | −$8.39 |
| original_60 | −$37.85 | $0.00 | −$0.89 | −$11.91 | +$2.02 | −$29.21 | −$35.90 | −$37.93 | −$7.34 |
| no_trade | $0.00 | $0.00 | $0.00 | $0.00 | $0.00 | $0.00 | $0.00 | $0.00 | $0.00 |
| adaptive_calibrated_0.03_sell_vs_hold | −$103.26 | +$5.17 | −$13.05 | −$82.23 | +$1.02 | −$14.13 | −$33.41 | −$99.60 | −$5.52 |
| boosted_combined_14 | −$5.27 | −$3.07 | −$0.80 | +$0.67 | +$2.12 | +$12.30 | −$37.16 | −$20.41 | −$7.38 |
| exit_break_even | −$521.77 | +$33.64 | −$50.45 | −$223.22 | −$0.30 | −$4.94 | −$23.19 | −$99.95 | −$4.95 |

The miss/stale case combines a 15% missed-execution probability, 10% quote removal and 1¢ adverse slippage. These are hypothetical stress parameters. A one-minute delayed fixed-60 entry expires before another eligible quote. The study groups results by early/late timing, rise, fall, sideways, reversal, high volatility, wide spread and zero minute volume as measurable proxies. It does not identify hidden depth or distinguish live API downtime from unavailable historical quotes. Downside protection can stop the bot after observed losses. Restart and durable duplicate-prevention behavior were covered by existing tests, rather than inferred from candles.

Account runs start with $100 cash, spend no more than $5 per trade including entry fees, and enforce $5 or $100 cumulative session limits. They keep one position at a time and allow the next entry only after its predecessor closes or settles. Cash and prior ticker decisions survive a modeled reset. Daily resets represent explicit external actions selected in the scenario. They are not a recommendation to reset daily or a change to Trade Again.

| Fixed rule on archive-extended sample | Nominal trades | Nominal net | Conservative net | 95% conservative interval |
| --- | --- | --- | --- | --- |
| original_variable | 1141 | −$529.65 | −$765.78 | −$894.47 to −$609.91 |
| original_180 | 189 | +$132.09 | +$64.36 | −$142.42 to +$299.22 |
| original_60 | 84 | −$44.67 | −$44.67 | −$169.82 to +$98.99 |
| no_trade | 0 | $0.00 | $0.00 | $0.00 to $0.00 |
| adaptive_calibrated_0.03_sell_vs_hold | 236 | −$91.84 | −$85.88 | −$153.47 to −$19.61 |
| boosted_combined_14 | 77 | +$32.08 | +$13.31 | −$65.25 to +$128.78 |
| exit_break_even | 1141 | −$306.26 | −$546.58 | −$696.58 to −$405.08 |

The archive sensitivity adds earlier training data and reuses the frozen shortlist. Its terminal evaluation still overlaps the previously inspected period. Details are in [archive sensitivity](archive-sensitivity.json).


## Deployment and forward validation

1. Review the frozen rules and reject the shortlist for deployment. Keep the production and approved paper dashboard unchanged. The offline challenger and prospective recorder add no exchange-order code or worker configuration.
2. With explicit approval, collect at least 30 days of new timestamped public order books, quote depth, Binance candles and request/receipt times. Obtain the benchmark history if its license permits. Record benchmark availability, market transitions and order book completeness. The recorder passed a three-sample live public-data smoke test. It does not run continuously in production.
3. Before scoring any new period, freeze the model/version, rules, analysis dates, minimum sample and risk gates. Record every eligible signal, rejection, paper order intent, book level, latency, simulated fill or miss, exit reason and settlement. The recorder presently captures market inputs only. It does not generate or log order intents. Build that shadow evaluator only after approval of a challenger and its capture policy. Compare 1/3/5/10-second delays when data supports them and keep the active paper strategy as the reference.
4. Evaluate the prospectively logged change in realized and modeled P&L across spread, time, price, liquidity, volatility, side and model version. Review probability calibration on the newly observed outcomes, missed-fill rates, realized drawdown, losing streak and cost stress. Use the same period for all frozen rules. Poor coverage or a materially negative cost-stressed interval blocks promotion. Run longer than 30 days if sample size is inadequate.
5. Require explicit review of protective thresholds. The research stress defaults stop at $5 realized losses per day, $20 cumulative daily spending, a $10 drawdown, or three consecutive losses. They constrain new acquisition to remaining loss, spend and drawdown capacity. These are hypothetical ablations and do not change the $5/$100 paper session controls. Maintain the existing stale-data, duplicate and restart protections. Reconcile prospective positions and fills against the ledger before evaluating any promotion.
6. If a future challenger passes, add its status to the existing three pages behind an approved experiment. Publish model version, regime, input freshness, calibrated YES/NO estimates with uncertainty, fee-adjusted EV, eligibility and wait/entry/exit reasons. None of the tested estimates qualifies for an operational display here. Real-money trading remains disabled.

### Reproduce

```sh
python3.11 -m venv /tmp/xrp-study
/tmp/xrp-study/bin/python -m pip install -r research/requirements.txt
OPENBLAS_NUM_THREADS=1 OMP_NUM_THREADS=2 /tmp/xrp-study/bin/python -B -m research.study \
  --input /tmp/xrp-history.json.gz --collect-days 60 --output /tmp/xrp-results.json
/tmp/xrp-study/bin/python -B -m research.observe --output /tmp/xrp-observations.jsonl \
  --samples 3 --interval 3
```

Drop `--collect-days` to reuse a local data snapshot. A new collection rolls the date range and the cache hash will differ. Use `--fixed-shortlist adaptive_calibrated_0.03_sell_vs_hold boosted_combined_14 exit_break_even` to replay the same three rules on an expanded window. Keep raw and prospective data outside the repository. The study's UTC day boundaries define simulated explicit reset schedules. They are not production reset rules.

## Verification

Python 3.11.18 passed all 83 discovery tests and all 5 standalone ledger tests. The discovery suite includes existing JavaScript syntax and dashboard contracts, the worker HTTP control tests, and eight new research tests for point-in-time alignment, fee arithmetic, actual quote handling, delayed execution, session accounting, duplicate contracts, protection, and public API failures. Python compilation and the staged whitespace check passed. Both public-data studies and the prospective smoke collector completed. Northflank, an independent 30-day sample, and live queue-level paper fills remain unverified.
