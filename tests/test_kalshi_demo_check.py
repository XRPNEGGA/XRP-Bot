import base64
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest import TestCase
from unittest.mock import patch

from cryptography.hazmat.primitives import hashes, serialization
from cryptography.hazmat.primitives.asymmetric import ed25519, padding, rsa

from kalshi_demo.check import check


class KalshiDemoCheckTests(TestCase):
    def setUp(self):
        self.key = rsa.generate_private_key(public_exponent=65537, key_size=2048)
        directory = TemporaryDirectory()
        self.addCleanup(directory.cleanup)
        self.path = Path(directory.name) / "demo.pem"
        self.path.write_bytes(self.key.private_bytes(
            serialization.Encoding.PEM, serialization.PrivateFormat.PKCS8,
            serialization.NoEncryption(),
        ))

    @patch("kalshi_demo.check.requests.get")
    def test_signs_the_demo_balance_request(self, get):
        response = get.return_value.__enter__.return_value
        response.status_code = 200
        response.json.return_value = {"balance": 12345}
        self.assertIsNone(check("fixture", self.path))
        self.assertEqual(get.call_args.args, (
            "https://external-api.demo.kalshi.co/trade-api/v2/portfolio/balance",
        ))
        self.assertFalse(get.call_args.kwargs["allow_redirects"])
        headers = get.call_args.kwargs["headers"]
        self.key.public_key().verify(
            base64.b64decode(headers["KALSHI-ACCESS-SIGNATURE"]),
            (headers["KALSHI-ACCESS-TIMESTAMP"] + "GET/trade-api/v2/portfolio/balance").encode(),
            padding.PSS(mgf=padding.MGF1(hashes.SHA256()), salt_length=padding.PSS.DIGEST_LENGTH),
            hashes.SHA256(),
        )

    @patch("kalshi_demo.check.requests.get")
    def test_missing_key_or_redirect_cannot_verify(self, get):
        self.assertIsNotNone(check("fixture", self.path.with_suffix(".missing")))
        get.assert_not_called()
        response = get.return_value.__enter__.return_value
        response.status_code = 302
        self.assertIn("302", check("fixture", self.path))
        response.json.assert_not_called()

    @patch("kalshi_demo.check.requests.get")
    def test_signs_directly_with_ed25519(self, get):
        key = ed25519.Ed25519PrivateKey.generate()
        self.path.write_bytes(key.private_bytes(
            serialization.Encoding.PEM, serialization.PrivateFormat.PKCS8,
            serialization.NoEncryption(),
        ))
        response = get.return_value.__enter__.return_value
        response.status_code = 200
        response.json.return_value = {"balance": 0}
        self.assertIsNone(check("fixture", self.path))
        self.assertIn(".demo.kalshi.co/", get.call_args.args[0])
        headers = get.call_args.kwargs["headers"]
        key.public_key().verify(
            base64.b64decode(headers["KALSHI-ACCESS-SIGNATURE"]),
            (headers["KALSHI-ACCESS-TIMESTAMP"] + "GET/trade-api/v2/portfolio/balance").encode(),
        )
