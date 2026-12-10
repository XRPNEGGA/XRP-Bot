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


class RealizedPerformanceTests(unittest.TestCase):
    def setUp(self):
        self.live = "/portfolio/positions"
        self.archived = "/historical/positions"
        self.row = dict(ticker="XRP", realized_pnl_dollars="5.20",
                        fees_paid_dollars="1.20", total_traded_dollars="20.00")

    def test_verified_net_ignores_cash_movements_and_deduplicates_positions(self):
        from kalshi_read import realized_performance
        sources = {self.live: [self.row], self.archived: [dict(self.row)],
                   "/portfolio/deposits": [{"amount_cents": 20000, "fee_cents": 99}],
                   "/portfolio/withdrawals": [{"amount_cents": 10000, "fee_cents": 44}]}
        self.assertEqual(realized_performance(sources, []), dict(net_cents=400, return_percent=20.0))
        for gross, net, percent in (("0.20", -100, -5.0), ("1.20", 0, 0.0)):
            sources[self.live] = [dict(self.row, realized_pnl_dollars=gross)]
            sources[self.archived] = []
            self.assertEqual(realized_performance(sources, []), dict(net_cents=net, return_percent=percent))

    def test_missing_malformed_and_conflicting_data_remain_unavailable(self):
        from kalshi_read import realized_performance
        sources = {self.live: [self.row], self.archived: []}
        self.assertIsNone(realized_performance(sources, [self.archived]))
        self.assertIsNone(realized_performance({self.live: [self.row]}, []))
        sources[self.archived] = [dict(self.row, fees_paid_dollars="2.00")]
        self.assertIsNone(realized_performance(sources, []))
        for value in (None, 1.2, "NaN", "-1.20"):
            self.assertIsNone(realized_performance({
                self.live: [dict(self.row, fees_paid_dollars=value)], self.archived: []}, []))

    def test_live_positions_request_includes_recently_settled(self):
        from kalshi_read import account_rows
        with patch("kalshi_read.signed_get", return_value={"market_positions": [self.row]}) as read:
            rows, complete = account_rows("fixture", None, self.live)
        self.assertTrue(complete)
        self.assertEqual(rows, [self.row])
        self.assertEqual(read.call_args.args[-1]["settlement_status"], "all")
