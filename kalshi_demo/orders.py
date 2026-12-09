"""One virtual post-only order, cancellation, and read-back in Kalshi Demo."""
from datetime import datetime, timezone
from decimal import Decimal, InvalidOperation
import re
import time
from uuid import uuid4

import requests
from cryptography.exceptions import UnsupportedAlgorithm

from kalshi_demo.check import load_key, signed_headers

DEMO_ORIGIN = "https://external-api.demo.kalshi.co"
PREFIX = "/trade-api/v2"
ORDER_WRITE = "/portfolio/events/orders"
ORDER_READ = "/portfolio/orders"


class DemoTestError(Exception):
    pass


def demo_request(key_id, key, method, path, *, expected=200, params=None, body=None):
    target = PREFIX + path
    headers = signed_headers(key_id, key, method, target) if key is not None else {}
    try:
        response = requests.request(
            method, DEMO_ORIGIN + target, headers=headers, params=params, json=body,
            allow_redirects=False, timeout=5,
        )
        if response.status_code != expected:
            raise DemoTestError(f"{method} returned HTTP {response.status_code}")
        data = response.json()
    except (requests.RequestException, ValueError) as exc:
        raise DemoTestError(f"{method} response unavailable") from exc
    if not isinstance(data, dict):
        raise DemoTestError(f"{method} returned unexpected data")
    return data


def run_order_test(key_id, key_file):
    if not key_id or not key_file:
        print("Kalshi Demo order test failed: missing demo credentials.")
        return 1
    try:
        key = load_key(key_file)
    except (OSError, ValueError, TypeError, UnsupportedAlgorithm):
        print("Kalshi Demo order test failed: invalid or inaccessible demo key.")
        return 1
    try:
        result = test_order_lifecycle(key_id, key)
    except DemoTestError as exc:
        print(f"Kalshi Demo order test failed: {exc}.")
        return 1
    print(
        f"Kalshi Demo order test passed: {result['ticker']}, "
        f"status={result['status']}, confirmed filled={result['filled']}, remaining=0."
    )
    return 0


def test_order_lifecycle(key_id, key):
    markets = demo_request(None, None, "GET", "/markets", params={
        "series_ticker": "KXXRP15M", "status": "open", "limit": 10,
    })
    ticker = None
    for market in markets.get("markets", []):
        candidate = market.get("ticker", "")
        if not re.fullmatch(r"KXXRP15M-[A-Z0-9-]+", candidate):
            continue
        try:
            close = datetime.fromisoformat(market["close_time"].replace("Z", "+00:00"))
            remaining = (close - datetime.now(timezone.utc)).total_seconds()
        except (KeyError, ValueError, TypeError, AttributeError):
            continue
        if market.get("status") == "active" and remaining > 60:
            ticker = candidate
            break
    if ticker is None:
        raise DemoTestError("no active Demo XRP market with at least one minute remaining")

    client_id = f"xrp-demo-check-{uuid4().hex}"
    print(f"Kalshi Demo test intent: {ticker}, client ID {client_id}.", flush=True)
    try:
        result = demo_request(key_id, key, "POST", ORDER_WRITE, expected=201, body={
            "ticker": ticker,
            "side": "bid",
            "count": "1.00",
            "price": "0.0100",
            "time_in_force": "good_till_canceled",
            "expiration_time": int(time.time()) + 30,
            "post_only": True,
            "cancel_order_on_pause": True,
            "self_trade_prevention_type": "taker_at_cross",
            "client_order_id": client_id,
        })
    except DemoTestError as exc:
        raise DemoTestError(f"submission could not be confirmed ({exc}); check Demo order history before retrying") from exc
    order_id = result.get("order_id", "")
    if not isinstance(order_id, str) or not re.fullmatch(r"[A-Za-z0-9-]{1,80}", order_id):
        raise DemoTestError("missing or invalid order ID; check Demo order history before retrying")
    print(f"Kalshi Demo accepted order {order_id}.", flush=True)

    # Always request cancellation of this order. A fill or expiry may beat it.
    cancellation_confirmed = False
    try:
        canceled = demo_request(key_id, key, "DELETE", f"{ORDER_WRITE}/{order_id}", params={"market_ticker": ticker})
        cancellation_confirmed = canceled.get("order_id") == order_id
    except DemoTestError:
        pass
    for _ in range(3):
        time.sleep(1)
        try:
            response = demo_request(key_id, key, "GET", f"{ORDER_READ}/{order_id}")
            order = response["order"]
            filled = Decimal(order["fill_count_fp"])
            remaining = Decimal(order["remaining_count_fp"])
            status = order["status"]
        except (DemoTestError, KeyError, InvalidOperation, TypeError):
            continue
        if (order.get("order_id") == order_id and order.get("ticker") == ticker
                and filled.is_finite() and 0 <= filled <= 1 and remaining == 0):
            if status == "executed" and filled == 1:
                return dict(ticker=ticker, filled=filled, status="executed")
            if status in ("canceled", "cancelled") and cancellation_confirmed:
                return dict(ticker=ticker, filled=filled, status="cancel confirmed")
    raise DemoTestError("order closure and fill could not be verified; check Demo order history before retrying")
