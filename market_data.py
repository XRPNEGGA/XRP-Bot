
import requests
import statistics

BASE_URL = "https://data-api.binance.vision/api/v3"
SYMBOL = "XRPUSDT"


def get_binance_data():
    session = requests.Session()

    def fetch(endpoint, params=None):
        response = session.get(
            f"{BASE_URL}/{endpoint}",
            params=params,
            timeout=10
        )
        response.raise_for_status()
        return response.json()

    price_data = fetch(
        "ticker/price",
        {"symbol": SYMBOL}
    )

    ticker = fetch(
        "ticker/24hr",
        {"symbol": SYMBOL}
    )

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

    if len(closed_1m) < 2 or len(closed_5m) < 2:
        raise ValueError("Not enough closed candle data.")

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
