
import logging
import requests
from datetime import datetime, timezone

KALSHI_BASE = "https://external-api.kalshi.com/trade-api/v2"
BINANCE_BASE = "https://data-api.binance.vision/api/v3"

SERIES_TICKER = "KXXRP15M"
MAX_MARKETS = 30
TIMEOUT = 20

session = requests.Session()


def to_timestamp(value):
    if not value:
        return None

    try:
        return int(
            datetime.fromisoformat(
                value.replace("Z", "+00:00")
            ).timestamp()
        )
    except (ValueError, TypeError, AttributeError):
        return None


def get_historical_markets():
    url = f"{KALSHI_BASE}/historical/markets"

    params = {
        "series_ticker": SERIES_TICKER,
        "limit": MAX_MARKETS,
        "mve_filter": "exclude"
    }

    logging.info(
        "Requesting Kalshi historical markets: %s",
        params
    )

    try:
        response = session.get(
            url,
            params=params,
            timeout=TIMEOUT
        )

        if not response.ok:
            logging.error(
                "KALSHI HISTORICAL API ERROR: "
                "status=%s body=%s",
                response.status_code,
                response.text
            )

        response.raise_for_status()

        result = response.json()
        markets = result.get("markets", [])

        logging.info(
            "Kalshi historical markets returned: %s",
            len(markets)
        )

        return markets

    except requests.RequestException:
        logging.exception(
            "Kalshi historical market request failed."
        )
        raise


def get_kalshi_candles(ticker, start_ts, end_ts):
    url = (
        f"{KALSHI_BASE}/historical/markets/"
        f"{ticker}/candlesticks"
    )

    response = session.get(
        url,
        params={
            "start_ts": start_ts,
            "end_ts": end_ts,
            "period_interval": 1
        },
        timeout=TIMEOUT
    )

    if not response.ok:
        logging.error(
            "KALSHI CANDLE API ERROR: "
            "ticker=%s status=%s body=%s",
            ticker,
            response.status_code,
            response.text
        )

    response.raise_for_status()

    return response.json().get("candlesticks", [])


def get_binance_candles(start_ts, end_ts):
    response = session.get(
        f"{BINANCE_BASE}/klines",
        params={
            "symbol": "XRPUSDT",
            "interval": "1m",
            "startTime": start_ts * 1000,
            "endTime": end_ts * 1000,
            "limit": 1000
        },
        timeout=TIMEOUT
    )

    if not response.ok:
        logging.error(
            "BINANCE CANDLE API ERROR: "
            "status=%s body=%s",
            response.status_code,
            response.text
        )

    response.raise_for_status()

    rows = {}

    for candle in response.json():
        timestamp = int(candle[0] / 1000) + 60

        rows[timestamp] = {
            "xrp_open": float(candle[1]),
            "xrp_high": float(candle[2]),
            "xrp_low": float(candle[3]),
            "xrp_close": float(candle[4]),
            "xrp_volume": float(candle[5])
        }

    return rows


def collect_historical_data():
    logging.info(
        "Starting historical XRP data collection."
    )

    markets = get_historical_markets()
    dataset = []

    for market in markets:
        ticker = market.get("ticker")

        try:
            if not ticker:
                continue

            close_ts = to_timestamp(
                market.get("close_time")
            )

            open_ts = to_timestamp(
                market.get("open_time")
            )

            if not close_ts:
                continue

            if not open_ts:
                open_ts = close_ts - 15 * 60

            if close_ts <= open_ts:
                continue

            result = market.get("result")

            if result not in ("yes", "no"):
                continue

            kalshi_candles = get_kalshi_candles(
                ticker,
                open_ts,
                close_ts
            )

            binance_candles = get_binance_candles(
                open_ts,
                close_ts
            )

            market_count = 0

            for candle in kalshi_candles:
                timestamp = candle.get("end_period_ts")

                if timestamp not in binance_candles:
                    continue

                price = candle.get("price") or {}
                bid = candle.get("yes_bid") or {}
                ask = candle.get("yes_ask") or {}

                xrp = binance_candles[timestamp]

                dataset.append({
                    "market_ticker": ticker,
                    "timestamp": timestamp,
                    **xrp,
                    "yes_bid": float(
                        bid.get("close") or 0
                    ),
                    "yes_ask": float(
                        ask.get("close") or 0
                    ),
                    "kalshi_price": (
                        float(price["close"])
                        if price.get("close") is not None
                        else None
                    ),
                    "kalshi_volume": float(
                        candle.get("volume") or 0
                    ),
                    "outcome": result
                })

                market_count += 1

            logging.info(
                "Collected market %s: %s matched observations.",
                ticker,
                market_count
            )

        except Exception:
            logging.exception(
                "Failed collecting market %s",
                ticker or "unknown"
            )

    logging.info(
        "Historical collection finished: "
        "%s observations from %s markets.",
        len(dataset),
        len(markets)
    )

    return dataset


if __name__ == "__main__":
    data = collect_historical_data()

    print(
        f"Collected {len(data)} historical observations.",
        flush=True
    )
