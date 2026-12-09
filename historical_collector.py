import logging
import time
from bisect import bisect_right
import requests
from datetime import datetime, timezone

KALSHI_BASE = "https://external-api.kalshi.com/trade-api/v2"
BINANCE_BASE = "https://data-api.binance.vision/api/v3"

SERIES_TICKER = "KXXRP15M"
LOOKBACK_DAYS = 60
MARKET_PAGE_SIZE = 1000
MAX_LIVE_MARKET_PAGES = 20
MAX_HISTORICAL_MARKET_PAGES = 10
BATCH_TICKER_LIMIT = 100
BINANCE_PAGE_SIZE = 1000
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
        try:
            return int(value)
        except (ValueError, TypeError):
            return None


def _get_json(url, params=None):
    """GET with bounded retries for rate limits and temporary server errors."""
    for attempt in range(4):
        response = session.get(url, params=params, timeout=TIMEOUT)
        if response.status_code == 429 or response.status_code >= 500:
            if attempt == 3:
                response.raise_for_status()
            retry_after = response.headers.get("Retry-After")
            try:
                delay = min(float(retry_after), 30) if retry_after else 2 ** attempt
            except (TypeError, ValueError):
                delay = 2 ** attempt
            logging.warning(
                "Temporary API response %s; retrying in %.1f seconds.",
                response.status_code,
                delay
            )
            time.sleep(delay)
            continue
        response.raise_for_status()
        return response.json()
    raise RuntimeError("API request exhausted its retry limit.")


def _get_markets(url, params, max_pages, tier, cutoff_ts):
    markets = []
    cursor = None

    for page in range(max_pages):
        page_params = dict(params)
        page_params["limit"] = MARKET_PAGE_SIZE
        if cursor:
            page_params["cursor"] = cursor

        result = _get_json(url, page_params)
        page_markets = result.get("markets", [])
        for market in page_markets:
            close_ts = to_timestamp(market.get("close_time"))
            outcome = market.get("result")
            if (
                close_ts is not None
                and close_ts >= cutoff_ts
                and outcome in ("yes", "no")
            ):
                item = dict(market)
                item["_data_tier"] = tier
                markets.append(item)

        cursor = result.get("cursor")
        logging.info(
            "%s market page %s: %s returned, %s in lookback window.",
            tier.upper(),
            page + 1,
            len(page_markets),
            len(markets)
        )
        if not cursor or not page_markets:
            break

    if cursor:
        logging.warning(
            "%s market pagination reached its safety page limit (%s).",
            tier.upper(),
            max_pages
        )
    return markets


def get_historical_markets(lookback_days=LOOKBACK_DAYS):
    """Get resolved XRP 15-minute markets from both Kalshi data tiers."""
    end_ts = int(datetime.now(timezone.utc).timestamp())
    start_ts = end_ts - int(lookback_days * 86400)

    live = _get_markets(
        f"{KALSHI_BASE}/markets",
        {
            "series_ticker": SERIES_TICKER,
            "min_close_ts": start_ts
        },
        MAX_LIVE_MARKET_PAGES,
        "live",
        start_ts
    )

    # The live endpoint is queried with min_close_ts and cursor pagination.
    # Only query the historical endpoint when the live endpoint did not cover
    # the requested window. This avoids needless archived-page scans and
    # reduces API load when all requested markets are already available.
    archived = []
    if not live:
        logging.warning(
            "Live market endpoint returned no resolved markets; "
            "checking archived market history."
        )
        archived = _get_markets(
            f"{KALSHI_BASE}/historical/markets",
            {"series_ticker": SERIES_TICKER},
            MAX_HISTORICAL_MARKET_PAGES,
            "historical",
            start_ts
        )

    unique = {}
    for market in live + archived:
        unique[market["ticker"]] = market

    markets = sorted(
        unique.values(),
        key=lambda market: to_timestamp(market.get("close_time")) or 0
    )
    logging.info(
        "Resolved XRP markets in %s-day window: %s "
        "(live=%s, archived=%s).",
        lookback_days,
        len(markets),
        len(live),
        len(archived)
    )
    return markets


def get_binance_candles(start_ts, end_ts):
    """Download the XRP 1-minute candles once, using Binance pagination."""
    rows = {}
    cursor_ms = start_ts * 1000
    end_ms = end_ts * 1000

    while cursor_ms < end_ms:
        candles = _get_json(
            f"{BINANCE_BASE}/klines",
            {
                "symbol": "XRPUSDT",
                "interval": "1m",
                "startTime": cursor_ms,
                "endTime": end_ms,
                "limit": BINANCE_PAGE_SIZE
            }
        )
        if not candles:
            break

        for candle in candles:
            timestamp = int(candle[0] / 1000) + 60
            rows[timestamp] = {
                "xrp_open": float(candle[1]),
                "xrp_high": float(candle[2]),
                "xrp_low": float(candle[3]),
                "xrp_close": float(candle[4]),
                "xrp_volume": float(candle[5])
            }

        next_cursor = int(candles[-1][0]) + 60_000
        if next_cursor <= cursor_ms or len(candles) < BINANCE_PAGE_SIZE:
            break
        cursor_ms = next_cursor

    logging.info("Binance XRP 1-minute candles loaded: %s.", len(rows))
    return rows


def _batch_live_kalshi_candles(markets, start_ts, end_ts):
    """Fetch daily candles in batches; 100 tickers x 60 days stays under 10k bars."""
    results = {}
    tickers = [market["ticker"] for market in markets]

    for offset in range(0, len(tickers), BATCH_TICKER_LIMIT):
        batch = tickers[offset:offset + BATCH_TICKER_LIMIT]
        payload = _get_json(
            f"{KALSHI_BASE}/markets/candlesticks",
            {
                "market_tickers": ",".join(batch),
                "start_ts": start_ts,
                "end_ts": end_ts,
                "period_interval": 1440
            }
        )

        for item in payload.get("markets", []):
            ticker = item.get("market_ticker") or item.get("ticker")
            if ticker:
                results[ticker] = item.get("candlesticks", [])

        logging.info(
            "Kalshi batch candles: %s/%s markets processed.",
            min(offset + len(batch), len(tickers)),
            len(tickers)
        )

    return results


def _historical_kalshi_candles(markets, start_ts, end_ts):
    """Archived markets use the single-market historical candle endpoint."""
    results = {}
    for index, market in enumerate(markets, start=1):
        ticker = market["ticker"]
        try:
            payload = _get_json(
                f"{KALSHI_BASE}/historical/markets/{ticker}/candlesticks",
                {
                    "start_ts": start_ts,
                    "end_ts": end_ts,
                    "period_interval": 1440
                }
            )
            results[ticker] = payload.get("candlesticks", [])
        except Exception:
            logging.exception(
                "Historical Kalshi candles failed for %s.", ticker
            )
        if index % 25 == 0:
            logging.info(
                "Archived Kalshi candles processed: %s/%s.",
                index,
                len(markets)
            )
    return results


def _close_value(candle, field):
    values = candle.get(field) or {}
    return values.get("close_dollars", values.get("close"))


def _aggregate_xrp_window(binance_rows, sorted_timestamps, open_ts, close_ts):
    left = bisect_right(sorted_timestamps, open_ts)
    right = bisect_right(sorted_timestamps, close_ts)
    window_timestamps = sorted_timestamps[left:right]
    if not window_timestamps:
        return None

    values = [binance_rows[timestamp] for timestamp in window_timestamps]
    return {
        "xrp_open": values[0]["xrp_open"],
        "xrp_high": max(row["xrp_high"] for row in values),
        "xrp_low": min(row["xrp_low"] for row in values),
        "xrp_close": values[-1]["xrp_close"],
        "xrp_volume": sum(row["xrp_volume"] for row in values)
    }


def collect_historical_data(lookback_days=LOOKBACK_DAYS):
    """
    Build one resolved-market observation per 15-minute XRP market.
    Historical market data is rebuilt in memory; nothing is uploaded or persisted.
    """
    logging.info(
        "Starting %s-day XRP historical research collection.",
        lookback_days
    )

    end_ts = int(datetime.now(timezone.utc).timestamp())
    start_ts = end_ts - int(lookback_days * 86400)

    markets = get_historical_markets(lookback_days)
    if not markets:
        logging.warning("No resolved XRP markets found in the requested window.")
        return []

    binance_rows = get_binance_candles(start_ts, end_ts)
    binance_timestamps = sorted(binance_rows)

    live_markets = [
        market for market in markets
        if market.get("_data_tier") == "live"
    ]
    archived_markets = [
        market for market in markets
        if market.get("_data_tier") == "historical"
    ]

    kalshi_rows = _batch_live_kalshi_candles(
        live_markets, start_ts, end_ts
    )
    kalshi_rows.update(
        _historical_kalshi_candles(
            archived_markets, start_ts, end_ts
        )
    )

    dataset = []
    for market in markets:
        ticker = market.get("ticker")
        open_ts = to_timestamp(market.get("open_time"))
        close_ts = to_timestamp(market.get("close_time"))
        if not ticker or open_ts is None or close_ts is None:
            continue

        xrp = _aggregate_xrp_window(
            binance_rows, binance_timestamps, open_ts, close_ts
        )
        if xrp is None:
            continue

        candles = kalshi_rows.get(ticker, [])
        # Daily bars are requested in batches. Select the bar nearest this
        # 15-minute market's close, rather than blindly taking the final bar
        # in a 60-day response.
        candle = min(
            candles,
            key=lambda item: abs(
                int(item.get("end_period_ts") or close_ts) - close_ts
            )
        ) if candles else {}
        price = _close_value(candle, "price")
        bid = _close_value(candle, "yes_bid")
        ask = _close_value(candle, "yes_ask")

        try:
            kalshi_price = float(price) if price is not None else None
            yes_bid = float(bid) if bid is not None else None
            yes_ask = float(ask) if ask is not None else None
            volume_value = candle.get("volume_fp", candle.get("volume"))
            kalshi_volume = float(volume_value or 0)
        except (TypeError, ValueError):
            logging.warning("Skipping malformed Kalshi candle for %s.", ticker)
            continue

        dataset.append({
            "market_ticker": ticker,
            "timestamp": close_ts,
            **xrp,
            "yes_bid": yes_bid,
            "yes_ask": yes_ask,
            "kalshi_price": kalshi_price,
            "kalshi_volume": kalshi_volume,
            "outcome": market.get("result")
        })

    logging.info(
        "Historical collection finished: %s market observations "
        "from %s resolved markets (%s days).",
        len(dataset),
        len(markets),
        lookback_days
    )
    return dataset


if __name__ == "__main__":
    data = collect_historical_data()
    print(
        f"Collected {len(data)} historical market observations.",
        flush=True
    )
