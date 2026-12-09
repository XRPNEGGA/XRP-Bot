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

The Binance XRPUSDT feed is a **proxy**, not the CF Benchmarks XRPUSD RTI settlement source used by Kalshi. Before training or evaluating a probability model, compare the proxy observations with the actual settlement reference and verify the market rules and timestamps.

## Safety status

The worker reports:

- `probability_model_validated: false`
- `live_trading_enabled: false`

These flags must remain false until a separate, leakage-free backtest, out-of-sample validation, fee/slippage analysis, and execution/risk-control verification are complete. Dashboard trade-size inputs are not connected to order execution.

## Run tests

The historical feature-boundary tests use Python's standard library:

```bash
python -m unittest discover -s tests -v
```

## Deploying

The Northflank worker service uses `python worker.py`. This repository does not currently trigger automatic Northflank deployments; rebuild/redeploy the worker after updating the `main` branch.
