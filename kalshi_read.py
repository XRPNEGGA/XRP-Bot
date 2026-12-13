"""Optional Kalshi authentication check. Only the fixed portfolio GET is signed."""
import base64
from decimal import Decimal, DecimalException, ROUND_HALF_UP
from pathlib import Path
import re
import time

import requests
from cryptography.exceptions import UnsupportedAlgorithm
from cryptography.hazmat.primitives import hashes, serialization
from cryptography.hazmat.primitives.asymmetric import ed25519, padding, rsa

from market_analysis import KALSHI_BASE_URL

BALANCE_PATH = "/portfolio/balance"


ROUTES = {
    "/portfolio/positions": ("market_positions", "ticker position_fp market_exposure_dollars realized_pnl_dollars fees_paid_dollars total_traded_dollars last_updated_ts"),
    "/portfolio/orders": ("orders", "order_id ticker status side action created_time last_update_time initial_count_fp fill_count_fp remaining_count_fp yes_price_dollars no_price_dollars maker_fees_dollars taker_fees_dollars"),
    "/portfolio/fills": ("fills", "fill_id trade_id ticker market_ticker side action outcome_side count_fp yes_price_dollars no_price_dollars created_time fee_cost"),
    "/portfolio/settlements": ("settlements", "ticker market_result settled_time yes_count_fp no_count_fp yes_total_cost_dollars no_total_cost_dollars revenue revenue_dollars fee_cost"),
    "/historical/positions": ("market_positions", "ticker position_fp realized_pnl_dollars fees_paid_dollars total_traded_dollars last_updated_ts"),
}
ROUTES.update({
    "/portfolio/"+name: (name, "id status type amount_cents fee_cents created_ts finalized_ts")
    for name in ("deposits", "withdrawals")
})
ROUTES.update({"/historical/"+name: ROUTES["/portfolio/"+name] for name in ("orders", "fills")})


class ReadFailure(Exception):
    pass


def load_key(key_id, key_file):
    if not key_id or not key_file:
        raise ReadFailure("not_configured" if not key_id and not key_file else "incomplete_configuration")
    try:
        key = serialization.load_pem_private_key(Path(key_file).read_bytes(), password=None)
        if isinstance(key, (rsa.RSAPrivateKey, ed25519.Ed25519PrivateKey)):
            return key
    except (OSError, TypeError, ValueError, UnsupportedAlgorithm):
        pass
    raise ReadFailure("invalid_key")


def signed_get(key_id, key, path, params=None):
    if path != BALANCE_PATH and path not in ROUTES:
        raise ValueError("Unsupported read route")
    timestamp = str(time.time_ns() // 1_000_000)
    message = (timestamp + "GET/trade-api/v2" + path).encode()
    if isinstance(key, ed25519.Ed25519PrivateKey):
        signature = key.sign(message)
    else:
        signature = key.sign(
            message,
            padding.PSS(mgf=padding.MGF1(hashes.SHA256()), salt_length=padding.PSS.DIGEST_LENGTH),
            hashes.SHA256(),
        )
    try:
        with requests.get(
            KALSHI_BASE_URL + path, params=params,
            headers={
                "KALSHI-ACCESS-KEY": key_id,
                "KALSHI-ACCESS-TIMESTAMP": timestamp,
                "KALSHI-ACCESS-SIGNATURE": base64.b64encode(signature).decode(),
            },
            timeout=5, allow_redirects=False,
        ) as response:
            if response.status_code in (401, 403):
                raise ReadFailure("access_denied")
            if response.status_code != 200:
                raise ReadFailure("unavailable")
            data = response.json()
            if isinstance(data, dict):
                return data
    except (requests.RequestException, ValueError):
        pass
    raise ReadFailure("unavailable")


def check_account(key_id, key_file):
    try:
        data = signed_get(key_id, load_key(key_id, key_file), BALANCE_PATH)
        if type(data.get("balance")) is int:
            return "connected", data["balance"]
    except ReadFailure as exc:
        return str(exc), None
    return "unavailable", None


def account_rows(key_id, key, path, deadline=None):
    name, fields = ROUTES[path]
    fields = fields.split()
    params = {"limit": 100}
    if path == "/portfolio/positions":
        params["settlement_status"] = "all"
    seen = set()
    rows = []
    for _ in range(40):
        if deadline is not None and time.monotonic() >= deadline:
            return rows, False
        result = signed_get(key_id, key, path, params)
        page, cursor = result.get(name), result.get("cursor")
        if not isinstance(page, list) or any(not isinstance(row, dict) for row in page):
            raise ReadFailure("unavailable")
        rows.extend({field: row[field] for field in fields if field in row} for row in page)
        if not cursor:
            return rows, True
        if not isinstance(cursor, str) or cursor in seen:
            raise ReadFailure("unavailable")
        seen.add(cursor)
        params = {**params, "cursor": cursor}
    return rows, False


def realized_performance(sources, incomplete):
    """Exchange-reported realized P&L net of fees, relative to trading spend."""
    paths = ("/portfolio/positions", "/historical/positions")
    if any(path not in sources or path in incomplete for path in paths):
        return None
    markets = {}
    try:
        for path in paths:
            for row in sources[path]:
                ticker = row.get("ticker")
                if not isinstance(ticker, str) or not ticker:
                    return None
                values = [row[name] for name in (
                    "realized_pnl_dollars", "fees_paid_dollars", "total_traded_dollars")]
                if any(not isinstance(value, str) or not re.fullmatch(r"-?[0-9]{1,13}(?:\.[0-9]{1,6})?", value)
                       for value in values):
                    return None
                amounts = tuple(map(Decimal, values))
                if any(not value.is_finite() or abs(value) > 10**12 for value in amounts):
                    return None
                pnl, fees, spent = amounts
                if fees < 0 or spent < 0 or ticker in markets and markets[ticker] != amounts:
                    return None
                markets[ticker] = amounts
        net = sum((pnl-fees for pnl, fees, _ in markets.values()), Decimal(0))
        basis = sum((spent for _, _, spent in markets.values()), Decimal(0))
        if not basis and net:
            return None
        return {
            "net_cents": int((net*100).quantize(Decimal(1), rounding=ROUND_HALF_UP)),
            "return_percent": float((100*net/basis).quantize(Decimal(".01"), rounding=ROUND_HALF_UP)) if basis else None,
        }
    except (DecimalException, KeyError, TypeError, ValueError):
        return None


def refresh_portfolio(key_id, key_file, publish_balance=None):
    try:
        key = load_key(key_id, key_file)
        data = signed_get(key_id, key, BALANCE_PATH)
    except ReadFailure as exc:
        return {"status": str(exc)}
    cash, value = data.get("balance"), data.get("portfolio_value")
    result = dict(status="connected", as_of=time.time(), cash=cash if type(cash) is int else None,
                  reported_value=value if type(value) is int else None,
                  balance_dollars=data.get("balance_dollars"), portfolio_value_dollars=data.get("portfolio_value_dollars"),
                  sources={}, incomplete=[])
    if publish_balance:
        publish_balance(result)
    deadline = time.monotonic() + 35
    for path in ROUTES:
        try:
            rows, complete = account_rows(key_id, key, path, deadline)
            result["sources"][path] = rows
            if not complete:
                result["incomplete"].append(path)
        except ReadFailure:
            result["incomplete"].append(path)
    position_path = "/portfolio/positions"
    result["positions_cents"] = None

    if (
        position_path in result["sources"]
        and position_path not in result["incomplete"]
    ):
        from decimal import Decimal, InvalidOperation

        try:
            quantities = [
                Decimal(str(row["position_fp"]))
                for row in result["sources"][position_path]
            ]

            if all(q.is_finite() for q in quantities):
                if all(q == 0 for q in quantities):
                    result["positions_cents"] = 0
                elif type(result.get("reported_value")) is int:
                    result["positions_cents"] = result["reported_value"]

        except (InvalidOperation, KeyError, ValueError, TypeError):
            pass

    result["realized_performance"] = realized_performance(result["sources"], result["incomplete"])
    return result


def monitor_account(service, key_id, key_file):
    def publish_balance(data):
        with service.lock:
            service.kalshi_account_status = data["status"]
            service.kalshi_balance_cents = data.get("cash")
            service.kalshi_balance_at = time.monotonic()

    while True:
        account = refresh_portfolio(key_id, key_file, publish_balance)
        publish_balance(account)
        with service.lock:
            service.kalshi_portfolio = account
        time.sleep(60)
