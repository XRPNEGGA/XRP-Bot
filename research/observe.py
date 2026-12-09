"""Capture public data for prospective validation. This recorder never makes decisions or posts orders."""
import argparse
from datetime import datetime, timezone
import json
from pathlib import Path
import time

import requests

from historical_collector import BINANCE_BASE, KALSHI_BASE, SERIES_TICKER


def read(session, url, params=None):
    start = time.time_ns()
    error = None
    result = None
    status = None
    venue_date = None
    try:
        response = session.get(url, params=params, timeout=5)
        status = response.status_code
        venue_date = response.headers.get("Date")
        response.raise_for_status()
        result = response.json()
    except (requests.RequestException, ValueError) as exc:
        error = type(exc).__name__
    return dict(request_ns=start, receipt_ns=time.time_ns(), status=status,
                venue_date=venue_date, result=result, error=error)


def capture(session):
    markets = read(session, f"{KALSHI_BASE}/markets",
                   {"series_ticker": SERIES_TICKER, "status": "open", "limit": 100})
    orderbooks = {}
    if isinstance(markets["result"], dict):
        for market in markets["result"].get("markets", []):
            ticker = market.get("ticker")
            if ticker:
                orderbooks[ticker] = read(session, f"{KALSHI_BASE}/markets/{ticker}/orderbook", {"depth": 10})
    return dict(recorded_at=datetime.now(timezone.utc).isoformat(), markets=markets, orderbooks=orderbooks,
                binance=read(session, f"{BINANCE_BASE}/ticker/price", {"symbol": "XRPUSDT"}),
                binance_minutes=read(session, f"{BINANCE_BASE}/klines",
                                     {"symbol": "XRPUSDT", "interval": "1m", "limit": 16}))


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--output", required=True, type=Path)
    parser.add_argument("--samples", type=int, default=1)
    parser.add_argument("--interval", type=float, default=3)
    args = parser.parse_args()
    if args.samples < 1 or args.interval < 1:
        parser.error("Require at least one sample and at least one second between samples")
    with requests.Session() as session, args.output.open("a") as stream:
        for index in range(args.samples):
            started = time.monotonic()
            stream.write(json.dumps(capture(session), allow_nan=False) + "\n")
            stream.flush()
            if index + 1 < args.samples:
                time.sleep(max(0, args.interval - (time.monotonic() - started)))


if __name__ == "__main__":
    main()
