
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
HISTORICAL_REFRESH_SECONDS = 6 * 60 * 60

historical_lock = threading.Lock()
historical_cache = []
historical_last_collected = None


def historical_research_worker():
    global historical_cache
    global historical_last_collected

    logging.info("HISTORICAL THREAD ENTERED.")

    while True:
        try:
            logging.info("Starting background historical research.")

            data = collect_historical_data()

            with historical_lock:
                historical_cache = data
                historical_last_collected = (
                    datetime.now(timezone.utc).isoformat()
                )

            logging.info(
                "Historical research updated: %s observations.",
                len(data)
            )

        except Exception:
            logging.exception(
                "Historical research failed. Will retry later."
            )

        logging.info(
            "Next historical collection in %s seconds.",
            HISTORICAL_REFRESH_SECONDS
        )

        time.sleep(HISTORICAL_REFRESH_SECONDS)


def run_worker():
    logging.info("XRP background research worker starting.")
    logging.info("SIMULATION MODE - NO ORDERS WILL BE PLACED.")

    research_thread = threading.Thread(
        target=historical_research_worker,
        daemon=True,
        name="historical-research"
    )

    logging.info("Starting historical research thread.")
    research_thread.start()

    logging.info(
        "Historical research thread started: %s",
        research_thread.is_alive()
    )

    while True:
        try:
            snapshot = get_market_snapshot()

            binance = snapshot.get("binance", {})
            markets = snapshot.get("kalshi_markets", [])

            with historical_lock:
                historical_count = len(historical_cache)
                historical_date = historical_last_collected

            report = {
                "timestamp": datetime.now(
                    timezone.utc
                ).isoformat(),
                "xrp_price": binance.get("price"),
                "xrp_change_1m": binance.get("change_1m"),
                "xrp_change_5m": binance.get("change_5m"),
                "xrp_volatility": binance.get("volatility_1m"),
                "kalshi_markets_found": len(markets),
                "historical_observations_cached": historical_count,
                "historical_last_collected": historical_date,
                "probability_model_validated": False,
                "live_trading_enabled": False
            }

            logging.info(
                "MARKET SNAPSHOT: %s",
                json.dumps(report)
            )

        except Exception:
            logging.exception(
                "Market research cycle failed. Will retry."
            )

        time.sleep(POLL_SECONDS)


if __name__ == "__main__":
    run_worker()
