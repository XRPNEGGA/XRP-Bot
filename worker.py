
import json
import logging
import threading
import time
from datetime import datetime, timezone

from market_analysis import get_market_snapshot
from historical_collector import (
    collect_historical_data,
    load_historical_data_from_github,
    save_historical_data_to_github
)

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
    global historical_cache, historical_last_collected

    print("HISTORICAL THREAD ENTERED - CHECK 20261209", flush=True)
    logging.info("HISTORICAL THREAD ENTERED.")

    archived = load_historical_data_from_github()
    with historical_lock:
        historical_cache = archived
    logging.info("Historical archive restored: %s observations.", len(archived))

    while True:
        try:
            logging.info("Starting background historical research.")
            data = collect_historical_data()
            archived = save_historical_data_to_github(data)

            with historical_lock:
                if archived is not None:
                    historical_cache = archived
                else:
                    combined = {
                        (str(row.get("market_ticker")), str(row.get("timestamp"))): row
                        for row in historical_cache
                    }
                    for row in data:
                        combined[(str(row.get("market_ticker")), str(row.get("timestamp")))] = row
                    historical_cache = list(combined.values())
                historical_last_collected = datetime.now(
                    timezone.utc
                ).isoformat()

            logging.info(
                "Historical research updated: %s observations.",
                len(data)
            )

        except Exception:
            logging.exception("Historical research failed. Will retry later.")

        logging.info(
            "Next historical collection in %s seconds.",
            HISTORICAL_REFRESH_SECONDS
        )
        time.sleep(HISTORICAL_REFRESH_SECONDS)


def run_worker():
    print("WORKER BUILD MARKER - CHECK 20261209", flush=True)
    logging.info("XRP background research worker starting.")
    logging.info("SIMULATION MODE - NO ORDERS WILL BE PLACED.")

    research_thread = threading.Thread(
        target=historical_research_worker,
        daemon=True,
        name="historical-research"
    )

    print("ABOUT TO START HISTORICAL THREAD - CHECK 20261209", flush=True)
    research_thread.start()

    print(
        "HISTORICAL THREAD ALIVE: "
        + str(research_thread.is_alive()),
        flush=True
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
                "timestamp": datetime.now(timezone.utc).isoformat(),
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

            logging.info("MARKET SNAPSHOT: %s", json.dumps(report))

        except Exception:
            logging.exception("Market research cycle failed. Will retry.")

        time.sleep(POLL_SECONDS)


if __name__ == "__main__":
    run_worker()
