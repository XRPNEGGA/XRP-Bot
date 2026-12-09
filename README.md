# XRP 15-Minute Kalshi Research Bot

This repository currently runs a **read-only research worker** and Streamlit dashboard. It does not submit orders.

## Current worker behavior

- Polls the live XRP/Kalshi market snapshot every 30 seconds.
- Rebuilds up to 60 days of resolved `KXXRP15M` market observations in memory at startup.
- Refreshes the most recent day every six hours and keeps the rolling 60-day cache in memory.
- Rebuilds the historical cache after a process restart; it does not require a GitHub token or CSV archive.
- Retries temporary HTTP 429 and 5xx responses with bounded backoff.

## Historical feature timing

Each resolved contract produces a row with an outcome label and pre-expiry features:

- Binance XRPUSDT 1-minute candles are aggregated only through 60 seconds before the Kalshi market close.
- Kalshi 1-minute candles are selected only when their end timestamp is at or before that same feature cutoff.
- Kalshi batch requests are sized using the shared time range multiplied by ticker count, staying below the documented 10,000-candle response cap; a failed batch is logged without discarding Binance-only observations.
- Kalshi's supported candle intervals are 1, 60, and 1440 minutes; daily bars are not used as a proxy for a 15-minute contract.
- Rows with insufficient Binance minute-candle coverage are excluded.
- Rows record feature timestamps, candle coverage, candle age, contract strike metadata, and the resolved outcome.

## Chronological research backtest

After each successful historical refresh, `worker.py` runs `backtest.py` against the in-memory observations and logs `HISTORICAL BACKTEST REPORT`.

- Rows are sorted by feature timestamp and split chronologically: oldest 70% for fitting, next 15% for validation reporting, newest 15% as the untouched test period.
- A small, standard-library logistic regression uses pre-expiry XRP movement/range/volume and the available Kalshi YES quote features.
- The report compares model probabilities with a Kalshi YES midpoint baseline using Brier score, log loss, accuracy, ROC AUC, and a 10-bin calibration error.
- Missing feature values are imputed and scaled using training-period statistics only.
- The test period is not used for feature selection, tuning, or threshold selection.
- This is a probability-scoring experiment only: no trade simulation, order submission, or profit claim is made.

A lower Brier score or log loss is better. Accuracy alone is not enough to establish a useful probability model. Compare the model with the market midpoint on the same test rows and inspect calibration before drawing conclusions.

The Binance XRPUSDT feed is a **proxy**, not the CF Benchmarks XRPUSD RTI settlement source used by Kalshi. Kalshi's XRP 15-minute rules compare the CF Benchmarks index averages at the start and end of the contract; Binance spot candles do not reproduce that exact reference. Therefore the backtest is provisional research, not proof of a tradable edge. A separate aligned CF Benchmarks reference dataset and fee/slippage analysis are still required.

## Safety status

The worker and backtest report continue to set:

- `probability_model_validated: false`
- `live_trading_enabled: false`
- `trade_simulation_enabled: false`

These flags must remain false until the settlement-reference mismatch is addressed, out-of-sample results are independently reviewed, fee/slippage analysis is complete, and execution/risk controls are separately verified. Dashboard trade-size inputs are not connected to order execution.

## Run tests

The historical feature-boundary and backtest tests use Python's standard library:

```bash
python -m unittest discover -s tests -v
```

## Deploying

The Northflank worker service uses `python worker.py`. This repository does not currently trigger automatic Northflank deployments; rebuild/redeploy the worker after updating the `main` branch.


### Backtest diagnostics and temporal-integrity checks

The historical worker emits separate `HISTORICAL BACKTEST SUMMARY`,
`HISTORICAL BACKTEST VALIDATION`, and `HISTORICAL BACKTEST TEST` log
entries so the later-period metrics can be found without copying one long JSON
line. Metrics include predicted YES rate, probability range, and the
50%-threshold confusion matrix to help investigate unexpectedly high accuracy.

The collector records the timestamp of the final Binance candle included in
each feature window. Before fitting, the backtest audits both Binance and
Kalshi candle timestamps against the feature timestamp and checks that the
feature timestamp falls inside the contract window. Rows with future-dated
feature candles are excluded. If any temporal-integrity violation is detected,
the report marks `results_research_usable` false and will not mark the model
as beating the Kalshi midpoint baseline. These checks do not validate the
Binance proxy against CF Benchmarks XRPUSD_RTI, and they do not enable trading.
