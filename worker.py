import json
import logging
import threading
import time
from datetime import datetime, timezone

from market_analysis import get_market_snapshot
from historical_collector import collect_historical_data

logging.basicConfig(
    level=logging.INFO,
    format="%(asctime)s %(levelname)s %(message)s",
    force=True
)

POLL_SECONDS = 30
HISTORICAL_LOOKBACK_DAYS = 60
HISTORICAL_INCREMENTAL_DAYS = 1
HISTORICAL_REFRESH_SECONDS = 6 * 60 * 60
HISTORICAL_RETRY_SECONDS = 15 * 60

historical_lock = threading.Lock()
historical_cache = []
historical_last_collected = None
historical_loading = False


def _merge_and_trim_history(existing, new_rows):
    cutoff_ts = int(datetime.now(timezone.utc).timestamp()) - (
        HISTORICAL_LOOKBACK_DAYS * 86400
    )
    combined = {}
    for row in list(existing or []) + list(new_rows or []):
        ticker = str(row.get("market_ticker") or "")
        timestamp = int(row.get("timestamp") or 0)
        if ticker and timestamp >= cutoff_ts:
            combined[ticker] = row
    return sorted(
        combined.values(),
        key=lambda row: int(row.get("timestamp") or 0)
    )


def historical_research_worker():
    global historical_cache, historical_last_collected, historical_loading

    logging.info(
        "Historical research starting: rebuilding %s days in memory.",
        HISTORICAL_LOOKBACK_DAYS
    )

    while True:
        try:
            with historical_lock:
                is_initial_load = not historical_cache
                historical_loading = is_initial_load

            lookback = (
                HISTORICAL_LOOKBACK_DAYS
                if is_initial_load
                else HISTORICAL_INCREMENTAL_DAYS
            )
            data = collect_historical_data(lookback_days=lookback)

            with historical_lock:
                historical_cache = _merge_and_trim_history(
                    historical_cache, data
                )
                historical_last_collected = datetime.now(
                    timezone.utc
                ).isoformat()
                historical_loading = False
                count = len(historical_cache)

            logging.info(
                "IN-MEMORY HISTORICAL RESEARCH READY: %s observations "
                "retained from the last %s days; latest refresh returned %s.",
                count,
                HISTORICAL_LOOKBACK_DAYS,
                len(data)
            )
            time.sleep(HISTORICAL_REFRESH_SECONDS)

        except Exception:
            with historical_lock:
                historical_loading = False
            logging.exception(
                "Historical research refresh failed; keeping existing "
                "in-memory observations and retrying in %s seconds.",
                HISTORICAL_RETRY_SECONDS
            )
            time.sleep(HISTORICAL_RETRY_SECONDS)


def run_worker():
    logging.info("XRP background research worker starting.")
    logging.info(
        "SIMULATION MODE - NO ORDERS WILL BE PLACED. "
        "Live trading remains disabled."
    )

    research_thread = threading.Thread(
        target=historical_research_worker,
        daemon=True,
        name="historical-research"
    )
    research_thread.start()

    while True:
        try:
            snapshot = get_market_snapshot()
            binance = snapshot.get("binance", {})
            markets = snapshot.get("kalshi_markets", [])

            with historical_lock:
                historical_count = len(historical_cache)
                historical_date = historical_last_collected
                loading = historical_loading

            report = {
                "timestamp": datetime.now(timezone.utc).isoformat(),
                "xrp_price": binance.get("price"),
                "xrp_change_1m": binance.get("change_1m"),
                "xrp_change_5m": binance.get("change_5m"),
                "xrp_volatility": binance.get("volatility_1m"),
                "kalshi_markets_found": len(markets),
                "historical_observations_cached": historical_count,
                "historical_window_days": HISTORICAL_LOOKBACK_DAYS,
                "historical_loading": loading,
                "historical_last_collected": historical_date,
                "historical_storage": "in_memory_rebuilt_on_restart",
                "probability_model_validated": False,
                "live_trading_enabled": False
            }

            logging.info("MARKET SNAPSHOT: %s", json.dumps(report))

        except Exception:
            logging.exception("Market research cycle failed. Will retry.")

        time.sleep(POLL_SECONDS)


if __name__ == "__main__":
    run_worker()
