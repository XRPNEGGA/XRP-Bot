"""Optional Kalshi authentication check. Only the fixed portfolio GET is signed."""
import base64
from pathlib import Path
import time

import requests
from cryptography.exceptions import UnsupportedAlgorithm
from cryptography.hazmat.primitives import hashes, serialization
from cryptography.hazmat.primitives.asymmetric import padding, rsa

from market_analysis import KALSHI_BASE_URL

BALANCE_PATH = "/portfolio/balance"


def check_account(key_id, key_file):
    if not key_id or not key_file:
        return ("not_configured" if not key_id and not key_file else "incomplete_configuration"), None
    try:
        key = serialization.load_pem_private_key(Path(key_file).read_bytes(), password=None)
        if not isinstance(key, rsa.RSAPrivateKey):
            return "invalid_key", None
        timestamp = str(time.time_ns() // 1_000_000)
        signature = key.sign(
            (timestamp + "GET/trade-api/v2" + BALANCE_PATH).encode(),
            padding.PSS(mgf=padding.MGF1(hashes.SHA256()), salt_length=padding.PSS.DIGEST_LENGTH),
            hashes.SHA256(),
        )
    except (OSError, TypeError, ValueError, UnsupportedAlgorithm):
        return "invalid_key", None
    try:
        with requests.get(
            KALSHI_BASE_URL + BALANCE_PATH,
            headers={
                "KALSHI-ACCESS-KEY": key_id,
                "KALSHI-ACCESS-TIMESTAMP": timestamp,
                "KALSHI-ACCESS-SIGNATURE": base64.b64encode(signature).decode(),
            },
            timeout=5,
            allow_redirects=False,
        ) as response:
            if response.status_code in (401, 403):
                return "access_denied", None
            if response.status_code != 200:
                return "unavailable", None
            payload = response.json()
            if not isinstance(payload, dict) or type(payload.get("balance")) is not int:
                return "unavailable", None
            return "connected", payload["balance"]
    except (requests.RequestException, ValueError):
        return "unavailable", None


def monitor_account(service, key_id, key_file):
    while True:
        status, balance = check_account(key_id, key_file)
        with service.lock:
            service.kalshi_account_status = status
            service.kalshi_balance_cents = balance
            service.kalshi_balance_at = time.monotonic()
        time.sleep(60)
