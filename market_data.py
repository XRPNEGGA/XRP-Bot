
import requests
import statistics
from datetime import datetime, timezone, timedelta

BASE_URL = "https://data-api.binance.vision/api/v3"
SYMBOL = "XRPUSDT"


def fetch(endpoint, params=None):
    response = requests.get(
        f"{BASE_URL}/{endpoint}",
        params=params,
        timeout=10
    )
    response.raise_for_status()
    return response.json()


def get_binance_data():
    price_data = fetch("ticker/price", {"symbol": SYMBOL})
    ticker = fetch("ticker/24hr", {"symbol": SYMBOL})

    candles_1m = fetch(
        "klines",
        {"symbol": SYMBOL, "interval": "1m", "limit": 22}
    )

    candles_5m = fetch(
        "klines",
        {"symbol": SYMBOL, "interval": "5m", "limit": 3}
    )

    closed_1m = candles_1m[:-1]
    closed_5m = candles_5m[:-1]

    closes_1m = [float(c[4]) for c in closed_1m]
    closes_5m = [float(c[4]) for c in closed_5m]

    returns = [
        (closes_1m[i] / closes_1m[i - 1] - 1) * 100
        for i in range(1, len(closes_1m))
    ]

    return {
        "price": float(price_data["price"]),
        "change_24h": float(ticker["priceChangePercent"]),
        "volume_24h_xrp": float(ticker["volume"]),
        "volume_1m_xrp": float(closed_1m[-1][5]),
        "change_1m": (
            (closes_1m[-1] / closes_1m[-2] - 1) * 100
        ),
        "change_5m": (
            (closes_5m[-1] / closes_5m[-2] - 1) * 100
        ),
        "volatility_1m": statistics.pstdev(returns),
        "source": "Binance XRPUSDT"
    }


TIMEFRAMES = {
    "1 Month": ("1h", 720),
    "1 Week": ("15m", 672),
    "1 Day": ("5m", 288),
    "4 Hours": ("1m", 240),
    "1 Hour": ("1m", 60),
    "15 Minutes": ("1m", 15),
    "5 Minutes": ("1m", 5),
    "Live": ("1m", 60)
}


def get_chart_data(timeframe):
    if timeframe == "1 Minute":
        now = datetime.now(timezone.utc)
        start = now - timedelta(minutes=1)

        trades = fetch(
            "aggTrades",
            {
                "symbol": SYMBOL,
                "startTime": int(start.timestamp() * 1000),
                "endTime": int(now.timestamp() * 1000),
                "limit": 1000
            }
        )

        return [
            {
                "time": datetime.fromtimestamp(
                    trade["T"] / 1000,
                    tz=timezone.utc
                ),
                "price": float(trade["p"])
            }
            for trade in trades
        ]

    if timeframe not in TIMEFRAMES:
        raise ValueError("Unknown chart timeframe.")

    interval, limit = TIMEFRAMES[timeframe]

    candles = fetch(
        "klines",
        {
            "symbol": SYMBOL,
            "interval": interval,
            "limit": limit
        }
    )

    history = [
        {
            "time": datetime.fromtimestamp(
                candle[0] / 1000,
                tz=timezone.utc
            ),
            "price": float(candle[4])
        }
        for candle in candles
    ]

    if timeframe == "Live":
        current = fetch("ticker/price", {"symbol": SYMBOL})
        history.append({
            "time": datetime.now(timezone.utc),
            "price": float(current["price"])
        })

    return history
