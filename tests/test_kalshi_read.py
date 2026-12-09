import base64
from pathlib import Path
from tempfile import TemporaryDirectory
import unittest
from unittest.mock import patch

from cryptography.hazmat.primitives import hashes, serialization
from cryptography.hazmat.primitives.asymmetric import padding, rsa

from kalshi_read import check_account


class KalshiReadTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.key = rsa.generate_private_key(public_exponent=65537, key_size=2048)
        directory = TemporaryDirectory()
        cls.addClassCleanup(directory.cleanup)
        cls.path = Path(directory.name) / "key.pem"
        cls.path.write_bytes(cls.key.private_bytes(
            serialization.Encoding.PEM, serialization.PrivateFormat.PKCS8, serialization.NoEncryption(),
        ))

    @patch("kalshi_read.requests.get")
    def test_checks_only_fixed_get_and_returns_cash_in_cents(self, get):
        response = get.return_value.__enter__.return_value
        response.status_code = 200
        response.json.return_value = {"balance": 12345}
        self.assertEqual(check_account("fixture", self.path), ("connected", 12345))
        self.assertEqual(get.call_args.args, ("https://external-api.kalshi.com/trade-api/v2/portfolio/balance",))
        self.assertFalse(get.call_args.kwargs["allow_redirects"])
        headers = get.call_args.kwargs["headers"]
        self.key.public_key().verify(
            base64.b64decode(headers["KALSHI-ACCESS-SIGNATURE"]),
            (headers["KALSHI-ACCESS-TIMESTAMP"] + "GET/trade-api/v2/portfolio/balance").encode(),
            padding.PSS(mgf=padding.MGF1(hashes.SHA256()), salt_length=padding.PSS.DIGEST_LENGTH),
            hashes.SHA256(),
        )

    @patch("kalshi_read.requests.get")
    def test_missing_or_invalid_credentials_have_no_network_request(self, get):
        self.assertEqual(check_account(None, None), ("not_configured", None))
        self.assertEqual(check_account("fixture", None), ("incomplete_configuration", None))
        self.assertEqual(check_account("fixture", self.path.with_suffix(".missing")), ("invalid_key", None))
        get.assert_not_called()

    @patch("kalshi_read.requests.get")
    def test_reports_denial_and_rejects_redirect(self, get):
        response = get.return_value.__enter__.return_value
        response.status_code = 403
        self.assertEqual(check_account("fixture", self.path), ("access_denied", None))
        response.status_code = 302
        self.assertEqual(check_account("fixture", self.path), ("unavailable", None))
        response.json.assert_not_called()
