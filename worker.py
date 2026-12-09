
import json
import logging
import time

from datetime import datetime, timezone
from market_analysis import get_market_snapshot


logging.basicConfig(
    level=logging.INFO,
    format="%(asctime)s %(levelname)s %(message)s"
)

POLL_SECONDS = 30


def run_worker():
    logging.info("XRP background research worker starting.")
    logging.info("SIMULATION MODE - NO ORDERS WILL BE PLACED.")

    while True:
        try:
            snapshot = get_market_snapshot()

            binance = snapshot.get("binance", {})
            markets = snapshot.get("kalshi_markets", [])

            report = {
                "timestamp": datetime.now(
                    timezone.utc
                ).isoformat(),
                "xrp_price": binance.get("price"),
                "xrp_change_1m": binance.get("change_1m"),
                "xrp_change_5m": binance.get("change_5m"),
                "xrp_volatility": binance.get("volatility_1m"),
                "kalshi_markets_found": len(markets),
                "probability_model_validated": False,
                "live_trading_enabled": False,
            }

            logging.info(
                "MARKET SNAPSHOT: %s",
                json.dumps(report)
            )

        except Exception:
            logging.exception(
                "Research cycle failed. Will retry."
            )

        time.sleep(POLL_SECONDS)


if __name__ == "__main__":
    run_worker()
