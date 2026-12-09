"""One-shot credential check for Kalshi Demo."""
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


def check(key_id, key_file):
    if not key_id or not key_file:
        return "missing demo key ID or private key file"
    try:
        key = serialization.load_pem_private_key(Path(key_file).read_bytes(), password=None)
        stamp = str(time.time_ns() // 1_000_000)
        message = (stamp + "GET" + BALANCE_PATH).encode()
        if isinstance(key, ed25519.Ed25519PrivateKey):
            signature = key.sign(message)
        elif isinstance(key, rsa.RSAPrivateKey):
            signature = key.sign(
                message,
                padding.PSS(mgf=padding.MGF1(hashes.SHA256()), salt_length=padding.PSS.DIGEST_LENGTH),
                hashes.SHA256(),
            )
        else:
            return "unsupported demo private key type"
    except (OSError, ValueError, TypeError, UnsupportedAlgorithm):
        return "invalid or inaccessible demo private key"
    try:
        with requests.get(
            DEMO_BALANCE_URL,
            headers={
                "KALSHI-ACCESS-KEY": key_id,
                "KALSHI-ACCESS-TIMESTAMP": stamp,
                "KALSHI-ACCESS-SIGNATURE": base64.b64encode(signature).decode("ascii"),
            },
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
    failure = check(os.getenv("KALSHI_DEMO_KEY_ID"), os.getenv("KALSHI_DEMO_KEY_FILE"))
    if failure:
        print(f"Kalshi Demo connection failed: {failure}.")
        return 1
    print("Kalshi Demo connection verified.")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
