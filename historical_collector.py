
import csv
import io
import requests

from datetime import datetime, timezone


KALSHI_URL = "https://external-api.kalshi.com/trade-api/v2"
BINANCE_URL = "https://data-api.binance.vision/api/v3"
SERIES = "KXXRP15M"


def to_timestamp(value):
    if not value:
        return None

    try:
        parsed = datetime.fromisoformat(
            value.replace("Z", "+00:00")
        )
        return int(parsed.timestamp())
    except (ValueError, TypeError):
        return None


def fetch_json(url, params=None):
    response = requests.get(
        url,
        params=params,
        timeout=20
    )
    response.raise_for_status()
    return response.json()


def get_settled_markets(max_markets=30):
    url = f"{KALSHI_URL}/historical/markets"

    data = fetch_json(
        url,
        {
            "series_ticker": SERIES,
            "limit": 1000
        }
    )

    markets = data.get("markets", [])

    settled = [
        market for market in markets
        if market.get("result") in ("yes", "no")
        and market.get("open_time")
        and market.get("close_time")
    ]

    settled.sort(
        key=lambda market: market.get(
            "settlement_ts",
            market.get("close_time", "")
        ),
        reverse=True
    )

    return settled[:max_markets]


def get_kalshi_candles(ticker, start_ts, end_ts):
    data = fetch_json(
        f"{KALSHI_URL}/historical/markets/{ticker}/candlesticks",
        {
            "start_ts": start_ts,
            "end_ts": end_ts,
            "period_interval": 1
        }
    )

    return data.get("candlesticks", [])


def get_binance_candles(start_ts, end_ts):
    data = fetch_json(
        f"{BINANCE_URL}/klines",
        {
            "symbol": "XRPUSDT",
            "interval": "1m",
            "startTime": start_ts * 1000,
            "endTime": end_ts * 1000,
            "limit": 1000
        }
    )

    candles = {}

    for candle in data:
        close_timestamp = int(candle[6] / 1000)

        candles[close_timestamp] = {
            "xrp_open": candle[1],
            "xrp_high": candle[2],
            "xrp_low": candle[3],
            "xrp_close": candle[4],
            "xrp_volume": candle[5],
            "xrp_quote_volume": candle[7]
        }

    return candles


def collect_historical_dataset(max_markets=30):
    markets = get_settled_markets(max_markets)

    rows = []
    errors = []

    for market in markets:
        ticker = market["ticker"]

        start_ts = to_timestamp(
            market.get("open_time")
        )

        end_ts = to_timestamp(
            market.get("close_time")
        )

        if not start_ts or not end_ts:
            errors.append(f"{ticker}: missing market timestamps")
            continue

        try:
            kalshi = get_kalshi_candles(
                ticker,
                start_ts,
                end_ts
            )

            binance = get_binance_candles(
                start_ts,
                end_ts
            )

            for candle in kalshi:
                timestamp = candle.get("end_period_ts")

                if timestamp is None:
                    continue

                yes_bid = candle.get("yes_bid") or {}
                yes_ask = candle.get("yes_ask") or {}
                price = candle.get("price") or {}

                xrp = binance.get(timestamp, {})

                rows.append({
                    "ticker": ticker,
                    "timestamp": timestamp,

                    "market_open": market.get("open_time"),
                    "market_close": market.get("close_time"),

                    "result": market.get("result"),
                    "strike_type": market.get("strike_type"),
                    "floor_strike": market.get("floor_strike"),
                    "cap_strike": market.get("cap_strike"),

                    "expiration_value": market.get(
                        "expiration_value"
                    ),

                    "settlement_value": market.get(
                        "settlement_value_dollars"
                    ),

                    "yes_bid_open": yes_bid.get("open"),
                    "yes_bid_close": yes_bid.get("close"),

                    "yes_ask_open": yes_ask.get("open"),
                    "yes_ask_close": yes_ask.get("close"),

                    "yes_price_open": price.get("open"),
                    "yes_price_close": price.get("close"),
                    "yes_price_mean": price.get("mean"),

                    "kalshi_volume": candle.get("volume"),
                    "kalshi_open_interest": candle.get(
                        "open_interest"
                    ),

                    "xrp_open": xrp.get("xrp_open"),
                    "xrp_high": xrp.get("xrp_high"),
                    "xrp_low": xrp.get("xrp_low"),
                    "xrp_close": xrp.get("xrp_close"),
                    "xrp_volume": xrp.get("xrp_volume"),
                    "xrp_quote_volume": xrp.get(
                        "xrp_quote_volume"
                    )
                })

        except requests.RequestException as error:
            errors.append(f"{ticker}: {error}")

    return {
        "collected_at": datetime.now(
            timezone.utc
        ).isoformat(),

        "markets_found": len(markets),
        "rows_collected": len(rows),
        "errors": errors,
        "rows": rows
    }


def dataset_to_csv(rows):
    if not rows:
        return ""

    output = io.StringIO()

    writer = csv.DictWriter(
        output,
        fieldnames=list(rows[0].keys())
    )

    writer.writeheader()
    writer.writerows(rows)

    return output.getvalue()
