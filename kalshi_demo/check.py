"""One-shot credential check for Kalshi Demo."""
import argparse
import base64
import os
from pathlib import Path
import time

import requests
from cryptography.exceptions import UnsupportedAlgorithm
from cryptography.hazmat.primitives import hashes, serialization
from cryptography.hazmat.primitives.asymmetric import ed25519, padding, rsa

DEMO_BALANCE_URL = "https://external-api.demo.kalshi.co/trade-api/v2/portfolio/balance"
BALANCE_PATH = "/trade-api/v2/portfolio/balance"


def load_key(key_file):
    key = serialization.load_pem_private_key(Path(key_file).read_bytes(), password=None)
    if not isinstance(key, (ed25519.Ed25519PrivateKey, rsa.RSAPrivateKey)):
        raise ValueError("unsupported demo private key type")
    return key


def signed_headers(key_id, key, method, path):
    stamp = str(time.time_ns() // 1_000_000)
    message = (stamp + method + path).encode()
    if isinstance(key, ed25519.Ed25519PrivateKey):
        signature = key.sign(message)
    else:
        signature = key.sign(
            message,
            padding.PSS(mgf=padding.MGF1(hashes.SHA256()), salt_length=padding.PSS.DIGEST_LENGTH),
            hashes.SHA256(),
        )
    return {
        "KALSHI-ACCESS-KEY": key_id,
        "KALSHI-ACCESS-TIMESTAMP": stamp,
        "KALSHI-ACCESS-SIGNATURE": base64.b64encode(signature).decode("ascii"),
    }


def check(key_id, key_file):
    if not key_id or not key_file:
        return "missing demo key ID or private key file"
    try:
        key = load_key(key_file)
    except (OSError, ValueError, TypeError, UnsupportedAlgorithm):
        return "invalid or inaccessible demo private key"
    try:
        with requests.get(
            DEMO_BALANCE_URL,
            headers=signed_headers(key_id, key, "GET", BALANCE_PATH),
            allow_redirects=False,
            timeout=8,
        ) as response:
            if response.status_code in (401, 403):
                return "demo authentication denied"
            if response.status_code != 200:
                return f"demo balance endpoint returned HTTP {response.status_code}"
            payload = response.json()
            if not isinstance(payload, dict) or type(payload.get("balance")) is not int:
                return "unexpected demo balance response"
    except (requests.RequestException, ValueError):
        return "demo balance endpoint unavailable"
    return None


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("command", nargs="?", choices=("check", "order-test", "order-diagnose", "fund-order-test"), default="check")
    parser.add_argument("--session-limit", metavar="DOLLARS", help="Bot Control session limit for this one-off Demo test")
    options = parser.parse_args()
    session_cents = None
    if options.command == "fund-order-test":
        import re
        amount = options.session_limit
        if amount is None or not re.fullmatch(r"[0-9]{1,3}(\.[0-9]{1,2})?", amount):
            parser.error("fund-order-test requires --session-limit in dollars, for example 5.00")
        dollars, _, cents = amount.partition(".")
        session_cents = int(dollars) * 100 + int(cents.ljust(2, "0"))
        if not 2 <= session_cents <= 10000:
            parser.error("Choose a Demo session limit from $0.02 to $100.00")
    key_id, key_file = os.getenv("KALSHI_DEMO_KEY_ID"), os.getenv("KALSHI_DEMO_KEY_FILE")
    if options.command in ("order-test", "order-diagnose", "fund-order-test"):
        from kalshi_demo.orders import run_order_test
        return run_order_test(
            key_id, key_file, diagnose=options.command == "order-diagnose", session_cents=session_cents,
        )
    failure = check(key_id, key_file)
    if failure:
        print(f"Kalshi Demo connection failed: {failure}.")
        return 1
    print("Kalshi Demo connection verified.")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
