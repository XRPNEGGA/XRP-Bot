"""Paper runner; caller supplies activation and trained model. No order API."""
import time
from historical_collector import get_binance_candles, _aggregate_xrp_window
from demo_market import timestamp, apply_snapshot

def live_probabilities(model, snapshot, excluded, fetch_candles=get_binance_candles, clock=time.time):
    now = clock()
    cutoff = int(now)
    probabilities = {}
    for market in snapshot.get("kalshi_markets", []):
        try:
            start = int(timestamp(market["open_time"]))
            close = int(timestamp(market["close_time"]))
            ticker = market["ticker"]
            if not start < cutoff < close or ticker in excluded:
                continue
            if market.get("status") not in (None, "open", "active"):
                continue
            candles = fetch_candles(start, cutoff)
            row = _aggregate_xrp_window(candles, sorted(candles), start, cutoff)
            if row is None:
                continue
            row.update(feature_timestamp=cutoff, market_open_ts=start, market_close_ts=close)
            p = model.predict(row,clock())
            if p is not None:
                probabilities[ticker] = p
        except (KeyError, ValueError, TypeError, AttributeError):
            continue
    return probabilities


def run_cycle(engine, model, snapshot, budget, limit, fetch_candles=get_binance_candles, clock=time.time, *, execution=None):
    probabilities = {}
    if engine.active and not engine.position:
        probabilities = live_probabilities(model, snapshot, engine.traded, fetch_candles, clock)
        engine.analysis = probabilities
    elif not engine.active:
        engine.analysis = {}
    return apply_snapshot(engine,snapshot,probabilities,clock(),budget,limit,execution=execution)
