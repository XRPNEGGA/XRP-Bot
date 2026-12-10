"""One virtual post-only order, cancellation, and read-back in Kalshi Demo."""
from datetime import datetime, timezone
from decimal import Decimal, InvalidOperation
import re
import time
from uuid import NAMESPACE_URL, uuid4, uuid5

import requests
from cryptography.exceptions import UnsupportedAlgorithm

from kalshi_demo.check import load_key, signed_headers

DEMO_ORIGIN = "https://external-api.demo.kalshi.co"
PREFIX = "/trade-api/v2"
ORDER_WRITE = "/portfolio/events/orders"
ORDER_READ = "/portfolio/orders"
TRANSFER_PATH = "/portfolio/intra_exchange_instance_transfer"
DEMO_XRP_FUNDING_ID = str(uuid5(NAMESPACE_URL, "https://github.com/XRPNEGGA/XRP-Bot/kalshi-demo/xrp-funding/v1"))


class DemoTestError(Exception):
    pass


class DemoHTTPError(DemoTestError):
    def __init__(self, method, response):
        self.status = response.status_code
        self.code = None
        try:
            payload = response.json()
            error = payload.get("error") if isinstance(payload, dict) else None
            code = error.get("code") if isinstance(error, dict) else None
            if isinstance(code, str) and re.fullmatch(r"[A-Za-z0-9_-]{1,80}", code):
                self.code = code
        except ValueError:
            pass
        super().__init__(f"{method} returned HTTP {self.status}" + (f" ({self.code})" if self.code else ""))


def demo_request(key_id, key, method, path, *, expected=200, params=None, body=None):
    target = PREFIX + path
    headers = signed_headers(key_id, key, method, target) if key is not None else {}
    try:
        response = requests.request(
            method, DEMO_ORIGIN + target, headers=headers, params=params, json=body,
            allow_redirects=False, timeout=5,
        )
        if response.status_code != expected:
            raise DemoHTTPError(method, response)
        data = response.json()
    except (requests.RequestException, ValueError) as exc:
        raise DemoTestError(f"{method} response unavailable") from exc
    if not isinstance(data, dict):
        raise DemoTestError(f"{method} returned unexpected data")
    return data


def run_order_test(key_id, key_file, *, diagnose=False, session_cents=None):
    if not key_id or not key_file:
        print("Kalshi Demo order test failed: missing demo credentials.")
        return 1
    try:
        key = load_key(key_file)
    except (OSError, ValueError, TypeError, UnsupportedAlgorithm):
        print("Kalshi Demo order test failed: invalid or inaccessible demo key.")
        return 1
    try:
        if diagnose:
            ticker, exchange_index = select_market()
            balance = shard_balance(key_id, key, exchange_index)
            state = "available" if balance >= 2 else "below 2¢"
            print(f"Kalshi Demo diagnostic: {ticker}, exchange index {exchange_index}, virtual cash {state}. No order sent.")
            return 0
        result = test_order_lifecycle(key_id, key, session_cents=session_cents)
    except DemoTestError as exc:
        print(f"Kalshi Demo order test failed: {exc}.")
        return 1
    print(
        f"Kalshi Demo order test passed: {result['ticker']}, "
        f"status={result['status']}, confirmed filled={result['filled']}, remaining=0."
    )
    return 0


def select_market():
    markets = demo_request(None, None, "GET", "/markets", params={
        "series_ticker": "KXXRP15M", "status": "open", "limit": 10,
    })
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
            exchange_index = market.get("exchange_index")
            if type(exchange_index) is int and exchange_index >= 0:
                return candidate, exchange_index
    raise DemoTestError("no active Demo XRP market with at least one minute remaining and a known exchange index")


def shard_balance(key_id, key, exchange_index, *, allow_missing=False):
    try:
        result = demo_request(key_id, key, "GET", "/portfolio/balance", params={
            "exchange_index": exchange_index, "subaccount": 0,
        })
    except DemoHTTPError as exc:
        if exc.code == "insufficient_shard_balance":
            if allow_missing:
                return 0
            raise DemoTestError(f"virtual balance missing on exchange index {exchange_index}") from exc
        raise
    balance = result.get("balance")
    if type(balance) is not int:
        raise DemoTestError("unexpected demo balance response")
    return balance


def fund_xrp_index(key_id, key, exchange_index, balance, session_cents):
    if exchange_index != 2:
        raise DemoTestError("funding is limited to Demo XRP exchange index 2")
    shortfall = session_cents - max(0, balance)
    if shard_balance(key_id, key, 0) < shortfall:
        raise DemoTestError("default Demo index cannot cover the configured session shortfall; no order sent")
    try:
        result = demo_request(key_id, key, "POST", TRANSFER_PATH, body={
            "client_transfer_id": DEMO_XRP_FUNDING_ID,
            "source": "event_contract",
            "destination": "event_contract",
            "source_exchange_shard": 0,
            "destination_exchange_shard": exchange_index,
            "amount": shortfall * 100,
        })
    except DemoHTTPError as exc:
        # A prior accepted request with this ID is never replaced with a new ID.
        if exc.status != 409:
            raise DemoTestError(f"virtual funding not confirmed: {exc}; no order sent") from exc
        print("Demo funding request already exists; checking XRP virtual balance.", flush=True)
    else:
        if not isinstance(result.get("transfer_id"), str) or not result["transfer_id"]:
            raise DemoTestError("virtual funding receipt missing; no order sent")
        print(f"Kalshi accepted a {shortfall}¢ virtual transfer; waiting for the configured XRP balance.", flush=True)
    for _ in range(8):
        time.sleep(2)
        if shard_balance(key_id, key, exchange_index, allow_missing=True) >= session_cents:
            return
    raise DemoTestError("XRP virtual balance has not updated yet; no order sent")


def test_order_lifecycle(key_id, key, *, session_cents=None):
    if session_cents is not None and (type(session_cents) is not int or not 2 <= session_cents <= 10000):
        raise DemoTestError("invalid Demo session limit")
    ticker, exchange_index = select_market()
    balance = shard_balance(key_id, key, exchange_index, allow_missing=session_cents is not None)
    required = session_cents if session_cents is not None else 2
    if balance < required:
        if session_cents is None:
            raise DemoTestError(f"virtual balance below 2¢ on exchange index {exchange_index}; no order sent")
        fund_xrp_index(key_id, key, exchange_index, balance, session_cents)
        ticker, current_index = select_market()
        if current_index != exchange_index:
            raise DemoTestError("XRP index changed during funding; no order sent")

    client_id = f"xrp-demo-check-{uuid4().hex}"
    print(f"Kalshi Demo test intent: {ticker}, exchange index {exchange_index}, client ID {client_id}.", flush=True)
    try:
        result = demo_request(key_id, key, "POST", ORDER_WRITE, expected=201, body={
            "ticker": ticker,
            "exchange_index": exchange_index,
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
    except DemoHTTPError as exc:
        if exc.status in (400, 401, 403, 404, 409, 410, 429):
            raise DemoTestError(f"submission rejected on exchange index {exchange_index}: {exc}") from exc
        raise DemoTestError(f"submission could not be confirmed ({exc}); check Demo order history before retrying") from exc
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
