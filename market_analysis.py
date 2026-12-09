
import requests
from datetime import datetime, timezone

from market_data import get_binance_data


KALSHI_BASE_URL = "https://external-api.kalshi.com/trade-api/v2"
KALSHI_SERIES = "KXXRP15M"


def as_float(value):
    try:
        if value is None:
            return None
        return float(value)
    except (TypeError, ValueError):
        return None


def get_kalshi_markets():
    response = requests.get(
        f"{KALSHI_BASE_URL}/markets",
        params={
            "series_ticker": KALSHI_SERIES,
            "status": "open",
            "limit": 100,
        },
        timeout=10,
    )

    response.raise_for_status()
    return response.json().get("markets", [])


def format_market(market):
    yes_bid = as_float(market.get("yes_bid_dollars"))
    yes_ask = as_float(market.get("yes_ask_dollars"))
    no_bid = as_float(market.get("no_bid_dollars"))
    no_ask = as_float(market.get("no_ask_dollars"))

    volume = as_float(
        market.get("volume_fp", market.get("volume"))
    )

    open_interest = as_float(
        market.get(
            "open_interest_fp",
            market.get("open_interest")
        )
    )

    yes_spread = (
        round((yes_ask - yes_bid) * 100, 2)
        if yes_bid is not None and yes_ask is not None
        else None
    )

    no_spread = (
        round((no_ask - no_bid) * 100, 2)
        if no_bid is not None and no_ask is not None
        else None
    )

    return {
        "ticker": market.get("ticker"),
        "title": market.get("title"),
        "status": market.get("status"),
        "close_time": market.get("close_time"),

        "yes_bid": yes_bid,
        "yes_ask": yes_ask,
        "no_bid": no_bid,
        "no_ask": no_ask,

        "yes_spread_cents": yes_spread,
        "no_spread_cents": no_spread,

        "volume": volume,
        "open_interest": open_interest,
    }


def get_market_snapshot():
    """
    Read-only market snapshot.
    Does not estimate win probability or place orders.
    """

    snapshot_time = datetime.now(timezone.utc)

    binance = get_binance_data()
    raw_markets = get_kalshi_markets()

    markets = [
        format_market(market)
        for market in raw_markets
    ]

    return {
        "timestamp": snapshot_time.isoformat(),
        "binance": binance,
        "kalshi_markets": markets,
        "market_count": len(markets),

        # Probability model is not validated yet.
        "probability_is_calibrated": False,

        # Execution is deliberately disabled.
        "live_trading_enabled": False,
    }
