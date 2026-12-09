"""Paper runner; caller supplies activation and trained model. No order API."""
import time
from historical_collector import get_binance_candles, _aggregate_xrp_window, FEATURE_LAG_SECONDS
from demo_market import timestamp, apply_snapshot, apply_settlement

def run_cycle(engine, model, snapshot, budget, limit, fetch_candles=get_binance_candles, clock=time.time):
    now = clock()
    probabilities = {}
    if engine.active and not engine.position:
        for market in snapshot.get("kalshi_markets", []):
            try:
                start = int(timestamp(market["open_time"]))
                close = int(timestamp(market["close_time"]))
                cutoff = close-FEATURE_LAG_SECONDS
                if not 0 <= now-cutoff <= 10:
                    continue
                candles = fetch_candles(start, cutoff)
                row = _aggregate_xrp_window(candles, sorted(candles), start, cutoff)
                if row is None:
                    continue
                row.update(feature_timestamp=cutoff,market_close_ts=close)
                p = model.predict(row,clock())
                if p is not None:
                    probabilities[market["ticker"]] = p
            except (KeyError, ValueError, TypeError, AttributeError):
                continue
    return apply_snapshot(engine,snapshot,probabilities,clock(),budget,limit)
