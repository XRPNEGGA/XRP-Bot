import logging
import math
import time
from contextvars import ContextVar
from bisect import bisect_right
from datetime import datetime, timezone

import requests

KALSHI_BASE = "https://external-api.kalshi.com/trade-api/v2"
BINANCE_BASE = "https://data-api.binance.vision/api/v3"

SERIES_TICKER = "KXXRP15M"
LOOKBACK_DAYS = 60
MARKET_PAGE_SIZE = 1000
MAX_LIVE_MARKET_PAGES = 20
MAX_HISTORICAL_MARKET_PAGES = 10
BATCH_TICKER_LIMIT = 100
KALSHI_BATCH_CANDLE_BUDGET = 9000
BINANCE_PAGE_SIZE = 1000
FEATURE_LAG_SECONDS = 180
MIN_BINANCE_COVERAGE = 0.90
TIMEOUT = 20

session = requests.Session()
history_stop = ContextVar("history_stop", default=None)


class CollectionCancelled(Exception):
    pass


def check_history_stop():
    stop = history_stop.get()
    if stop is not None and stop.is_set():
        raise CollectionCancelled
    return stop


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
        stop = check_history_stop()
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
            if stop is None:
                time.sleep(delay)
            elif stop.wait(delay):
                raise CollectionCancelled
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
    """Get resolved XRP 15-minute markets from Kalshi's public data tiers."""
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

    # Markets can be split across both tiers within the same lookback window.
    archived = []
    needs_archive = not live
    if live:
        try:
            cutoffs = _get_json(f"{KALSHI_BASE}/historical/cutoff")
            settled_cutoff = to_timestamp(cutoffs.get("market_settled_ts"))
            needs_archive = settled_cutoff is None or start_ts < settled_cutoff
        except (requests.RequestException, ValueError):
            logging.warning("Kalshi archive cutoff unavailable; checking archived markets.")
            needs_archive = True
    if needs_archive:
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
        "Resolved XRP markets in %s-day window: %s (live=%s, archived=%s).",
        lookback_days,
        len(markets),
        len(live),
        len(archived)
    )
    return markets


def get_binance_candles(start_ts, end_ts):
    """Download XRPUSDT 1-minute candles once, using Binance pagination."""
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


def _batch_candle_budget(markets):
    """Estimate response candles for a shared time range across all tickers."""
    if not markets:
        return 0
    open_times = [to_timestamp(market.get("open_time")) for market in markets]
    close_times = [to_timestamp(market.get("close_time")) for market in markets]
    if any(value is None for value in open_times + close_times):
        return KALSHI_BATCH_CANDLE_BUDGET + 1
    shared_minutes = max(
        1,
        int(math.ceil((max(close_times) - min(open_times)) / 60))
    )
    return shared_minutes * len(markets)


def _build_live_candle_batches(markets):
    """
    Group nearby contracts so the shared start/end range multiplied by the
    number of tickers stays below Kalshi's 10,000-candle response cap.
    """
    batches = []
    current = []

    for market in markets:
        open_ts = to_timestamp(market.get("open_time"))
        close_ts = to_timestamp(market.get("close_time"))
        if open_ts is None or close_ts is None or close_ts <= open_ts:
            logging.warning(
                "Skipping Kalshi candle request for %s: invalid market times.",
                market.get("ticker")
            )
            continue

        candidate = current + [market]
        if (
            current
            and (
                len(candidate) > BATCH_TICKER_LIMIT
                or _batch_candle_budget(candidate) > KALSHI_BATCH_CANDLE_BUDGET
            )
        ):
            batches.append(current)
            current = [market]
        else:
            current = candidate

        if _batch_candle_budget(current) > KALSHI_BATCH_CANDLE_BUDGET:
            logging.error(
                "Single Kalshi market %s exceeds the candle response budget.",
                market.get("ticker")
            )
            current = []

    if current:
        batches.append(current)
    return batches


def _batch_live_kalshi_candles(markets):
    """Fetch live-market one-minute candles in response-size-safe batches."""
    results = {}
    batches = _build_live_candle_batches(markets)
    logging.info(
        "Kalshi candle batching: %s markets split into %s requests "
        "(maximum estimated response size %s candles).",
        len(markets),
        len(batches),
        KALSHI_BATCH_CANDLE_BUDGET
    )

    for batch_number, batch in enumerate(batches, start=1):
        open_times = [to_timestamp(market["open_time"]) for market in batch]
        close_times = [to_timestamp(market["close_time"]) for market in batch]
        params = {
            "market_tickers": ",".join(market["ticker"] for market in batch),
            "start_ts": min(open_times),
            "end_ts": max(close_times),
            "period_interval": 1
        }

        try:
            payload = _get_json(
                f"{KALSHI_BASE}/markets/candlesticks",
                params
            )
        except requests.HTTPError as exc:
            logging.exception(
                "Kalshi candle batch %s/%s failed for %s markets "
                "(estimated %s candles); continuing without this batch.",
                batch_number,
                len(batches),
                len(batch),
                _batch_candle_budget(batch)
            )
            continue

        for item in payload.get("markets", []):
            ticker = item.get("market_ticker") or item.get("ticker")
            if ticker:
                results[ticker] = item.get("candlesticks", [])

        logging.info(
            "Kalshi 1-minute candle batch %s/%s: %s markets requested; "
            "%s market candle series returned; %s candles collected so far.",
            batch_number,
            len(batches),
            len(batch),
            sum(1 for market in batch if results.get(market["ticker"])),
            sum(len(rows) for rows in results.values())
        )

    return results


def _historical_kalshi_candles(markets):
    """Fetch 1-minute candles for archived markets, one short contract at a time."""
    results = {}
    for index, market in enumerate(markets, start=1):
        ticker = market["ticker"]
        open_ts = to_timestamp(market.get("open_time"))
        close_ts = to_timestamp(market.get("close_time"))
        if open_ts is None or close_ts is None or close_ts <= open_ts:
            continue
        try:
            payload = _get_json(
                f"{KALSHI_BASE}/historical/markets/{ticker}/candlesticks",
                {
                    "start_ts": open_ts,
                    "end_ts": close_ts,
                    "period_interval": 1
                }
            )
            results[ticker] = payload.get("candlesticks", [])
        except Exception:
            logging.exception(
                "Historical Kalshi candles failed for %s.", ticker
            )
        if index % 25 == 0:
            logging.info(
                "Archived Kalshi 1-minute candles processed: %s/%s.",
                index,
                len(markets)
            )
    return results


def _close_value(candle, field):
    values = candle.get(field) or {}
    value = values.get("close_dollars")
    if value is None:
        value = values.get("close")
    return value


def _select_candle_at_or_before(candles, cutoff_ts):
    eligible = []
    for candle in candles or []:
        try:
            candle_ts = int(candle.get("end_period_ts"))
        except (TypeError, ValueError):
            continue
        if candle_ts <= cutoff_ts:
            eligible.append((candle_ts, candle))
    if not eligible:
        return None, None
    candle_ts, candle = max(eligible, key=lambda item: item[0])
    return candle, candle_ts


def _aggregate_xrp_window(
    binance_rows,
    sorted_timestamps,
    open_ts,
    cutoff_ts,
    min_coverage=MIN_BINANCE_COVERAGE
):
    """Aggregate only closed Binance candles available by the feature cutoff."""
    left = bisect_right(sorted_timestamps, open_ts)
    right = bisect_right(sorted_timestamps, cutoff_ts)
    window_timestamps = sorted_timestamps[left:right]

    expected_candles = max(1, int((cutoff_ts - open_ts) // 60))
    coverage = len(window_timestamps) / expected_candles
    if not window_timestamps or coverage < min_coverage:
        return None

    values = [binance_rows[timestamp] for timestamp in window_timestamps]
    return {
        "xrp_open": values[0]["xrp_open"],
        "xrp_high": max(row["xrp_high"] for row in values),
        "xrp_low": min(row["xrp_low"] for row in values),
        "xrp_close": values[-1]["xrp_close"],
        "xrp_volume": sum(row["xrp_volume"] for row in values),
        "binance_candle_count": len(window_timestamps),
        "binance_expected_candle_count": expected_candles,
        "binance_first_candle_timestamp": window_timestamps[0],
        "binance_last_candle_timestamp": window_timestamps[-1],
        "binance_coverage": round(min(coverage, 1.0), 4)
    }


def collect_historical_data(lookback_days=LOOKBACK_DAYS):
    """
    Build resolved-market observations at closed minute boundaries before expiry.

    Features use the configured pre-close cutoff and one-minute candles.
    The cutoff excludes the settlement minute and post-expiry data.
    Historical data is rebuilt in memory; nothing is uploaded or persisted.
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

    kalshi_rows = _batch_live_kalshi_candles(live_markets)
    kalshi_rows.update(_historical_kalshi_candles(archived_markets))

    dataset = []
    missing_binance = 0
    missing_kalshi = 0
    stale_kalshi = 0

    for market in markets:
        check_history_stop()
        ticker = market.get("ticker")
        open_ts = to_timestamp(market.get("open_time"))
        close_ts = to_timestamp(market.get("close_time"))
        if not ticker or open_ts is None or close_ts is None:
            continue

        evaluation_times = set(range((open_ts // 60 + 1) * 60, close_ts, 60))
        evaluation_times.update(
            close_ts - lag for lag in (FEATURE_LAG_SECONDS, 60) if close_ts - lag > open_ts
        )
        for feature_cutoff_ts in sorted(evaluation_times):
            xrp = _aggregate_xrp_window(
                binance_rows,
                binance_timestamps,
                open_ts,
                feature_cutoff_ts
            )
            if xrp is None:
                missing_binance += 1
                continue

            candle, candle_ts = _select_candle_at_or_before(
                kalshi_rows.get(ticker, []),
                feature_cutoff_ts
            )
            if candle is None:
                missing_kalshi += 1
                candle = {}
            elif feature_cutoff_ts - candle_ts > 180:
                stale_kalshi += 1

            price = _close_value(candle, "price")
            bid = _close_value(candle, "yes_bid")
            ask = _close_value(candle, "yes_ask")

            try:
                kalshi_price = float(price) if price is not None else None
                yes_bid = float(bid) if bid is not None else None
                yes_ask = float(ask) if ask is not None else None
                volume_value = candle.get("volume_fp", candle.get("volume"))
                kalshi_volume = float(volume_value) if volume_value is not None else None
            except (TypeError, ValueError):
                logging.warning(
                    "Malformed Kalshi 1-minute candle for %s; "
                    "keeping the row with missing Kalshi features.",
                    ticker
                )
                kalshi_price = None
                yes_bid = None
                yes_ask = None
                kalshi_volume = None

            dataset.append({
                "market_ticker": ticker,
                "feature_timestamp": feature_cutoff_ts,
                "market_open_ts": open_ts,
                "market_close_ts": close_ts,
                **xrp,
                "yes_bid": yes_bid,
                "yes_ask": yes_ask,
                "kalshi_price": kalshi_price,
                "kalshi_volume": kalshi_volume,
                "kalshi_candle_timestamp": candle_ts,
                "kalshi_candle_age_seconds": (
                    feature_cutoff_ts - candle_ts
                    if candle_ts is not None
                    else None
                ),
                "kalshi_candle_available": candle_ts is not None,
                "strike_type": market.get("strike_type"),
                "floor_strike": market.get("floor_strike"),
                "cap_strike": market.get("cap_strike"),
                "outcome": market.get("result"),
                "expiration_value": market.get("expiration_value"),
                "settlement_value": market.get("settlement_value_dollars"),
                "settlement_ts": to_timestamp(market.get("settlement_ts")) or to_timestamp(market.get("updated_time"))
            })

    logging.info(
        "Historical collection finished: %s usable pre-expiry observations "
        "from %s resolved markets (%s days).",
        len(dataset),
        len(markets),
        lookback_days
    )
    logging.info(
        "Historical data quality: missing Binance feature windows=%s; "
        "missing Kalshi candles=%s; Kalshi candles older than 3 minutes=%s.",
        missing_binance,
        missing_kalshi,
        stale_kalshi
    )
    logging.info(
        "Historical evaluation interval: 1 minute; fixed references: %s and 60 seconds before close.",
        FEATURE_LAG_SECONDS
    )
    return dataset


if __name__ == "__main__":
    data = collect_historical_data()
    print(
        f"Collected {len(data)} pre-expiry historical observations.",
        flush=True
    )
