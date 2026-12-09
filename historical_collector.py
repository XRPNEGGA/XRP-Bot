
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
        "limit": MAX_MARKETS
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



GITHUB_REPO = "XRPNEGGA/XRP-Bot"
GITHUB_BRANCH = "main"
GITHUB_ARCHIVE_PATH = "data/xrp_historical.csv"
GITHUB_API = "https://api.github.com"
ARCHIVE_COLUMNS = [
    "market_ticker", "timestamp", "xrp_open", "xrp_high", "xrp_low",
    "xrp_close", "xrp_volume", "yes_bid", "yes_ask", "kalshi_price",
    "kalshi_volume", "outcome"
]


def _github_headers(token):
    return {
        "Authorization": f"Bearer {token}",
        "Accept": "application/vnd.github+json",
        "X-GitHub-Api-Version": "2022-11-28"
    }


def load_historical_data_from_github():
    """Load the durable CSV archive. Returns [] when no archive exists."""
    import base64
    import csv
    import io
    import os

    token = os.environ.get("GITHUB_TOKEN")
    if not token:
        logging.warning("GITHUB ARCHIVE NOT LOADED: GITHUB_TOKEN is not configured.")
        return []

    url = f"{GITHUB_API}/repos/{GITHUB_REPO}/contents/{GITHUB_ARCHIVE_PATH}"
    try:
        response = session.get(
            url,
            params={"ref": GITHUB_BRANCH},
            headers=_github_headers(token),
            timeout=TIMEOUT
        )
        if response.status_code == 404:
            logging.info("GitHub historical archive does not exist yet.")
            return []
        response.raise_for_status()
        encoded = response.json().get("content", "")
        raw = base64.b64decode(encoded).decode("utf-8")
        rows = list(csv.DictReader(io.StringIO(raw)))
        logging.info("GITHUB ARCHIVE LOADED: %s observations.", len(rows))
        return rows
    except Exception:
        logging.exception("GITHUB ARCHIVE LOAD FAILED.")
        return []


def save_historical_data_to_github(new_rows):
    """Merge observations into a CSV in GitHub; deduplicate by market and timestamp."""
    import base64
    import csv
    import io
    import os

    token = os.environ.get("GITHUB_TOKEN")
    if not token:
        logging.warning("GITHUB ARCHIVE NOT SAVED: GITHUB_TOKEN is not configured.")
        return None

    url = f"{GITHUB_API}/repos/{GITHUB_REPO}/contents/{GITHUB_ARCHIVE_PATH}"
    headers = _github_headers(token)

    for attempt in range(3):
        try:
            response = session.get(
                url,
                params={"ref": GITHUB_BRANCH},
                headers=headers,
                timeout=TIMEOUT
            )

            existing_rows = []
            content_sha = None
            if response.status_code == 200:
                file_data = response.json()
                content_sha = file_data.get("sha")
                decoded = base64.b64decode(file_data.get("content", "")).decode("utf-8")
                existing_rows = list(csv.DictReader(io.StringIO(decoded)))
            elif response.status_code != 404:
                response.raise_for_status()

            merged = {}
            for row in existing_rows + list(new_rows or []):
                if not row:
                    continue
                ticker = str(row.get("market_ticker") or "")
                timestamp = str(row.get("timestamp") or "")
                if not ticker or not timestamp:
                    continue
                normalized = {column: row.get(column) for column in ARCHIVE_COLUMNS}
                merged[(ticker, timestamp)] = normalized

            rows = sorted(
                merged.values(),
                key=lambda row: (row["market_ticker"], int(row["timestamp"]))
            )
            output = io.StringIO()
            writer = csv.DictWriter(output, fieldnames=ARCHIVE_COLUMNS, lineterminator="\n")
            writer.writeheader()
            writer.writerows(rows)
            csv_text = output.getvalue()
            if len(csv_text.encode("utf-8")) > 850_000:
                logging.error(
                    "GITHUB ARCHIVE NOT SAVED: CSV reached the safe 850 KB limit; "
                    "archive needs to be split before it grows further."
                )
                return None

            if content_sha and existing_rows:
                old_output = io.StringIO()
                old_writer = csv.DictWriter(old_output, fieldnames=ARCHIVE_COLUMNS, lineterminator="\n")
                old_writer.writeheader()
                old_writer.writerows(sorted(
                    (
                        {column: row.get(column) for column in ARCHIVE_COLUMNS}
                        for row in existing_rows
                    ),
                    key=lambda row: (row["market_ticker"], int(row["timestamp"]))
                ))
                if old_output.getvalue() == csv_text:
                    logging.info("GITHUB ARCHIVE UNCHANGED: %s observations.", len(rows))
                    return rows

            import json
            payload = {
                "message": f"Update XRP historical research archive ({len(rows)} observations)",
                "content": base64.b64encode(csv_text.encode("utf-8")).decode("ascii"),
                "branch": GITHUB_BRANCH
            }
            if content_sha:
                payload["sha"] = content_sha

            saved = session.put(
                url,
                headers=headers,
                data=json.dumps(payload),
                timeout=TIMEOUT
            )
            if saved.status_code == 409 and attempt < 2:
                logging.warning("GitHub archive changed concurrently; retrying save.")
                continue
            if not saved.ok:
                # GitHub's response message identifies permission, branch, or token problems.
                # Never log request headers or the token itself.
                logging.error(
                    "GitHub archive API rejected the save: HTTP %s; response: %s",
                    saved.status_code,
                    saved.text[:500]
                )
            saved.raise_for_status()
            logging.info(
                "GITHUB ARCHIVE SAVED: %s total observations at %s.",
                len(rows),
                GITHUB_ARCHIVE_PATH
            )
            return rows

        except Exception:
            logging.exception("GITHUB ARCHIVE SAVE FAILED (attempt %s/3).", attempt + 1)
            if attempt == 2:
                return None

    return None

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
