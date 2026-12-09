from datetime import datetime, timedelta, timezone
from unittest import TestCase
from unittest.mock import patch

from kalshi_demo.orders import DemoTestError, test_order_lifecycle as execute_demo_test


class KalshiDemoOrderTests(TestCase):
    def setUp(self):
        self.ticker = "KXXRP15M-EXAMPLE"
        self.market = {"markets": [{
            "ticker": self.ticker, "status": "active",
            "close_time": (datetime.now(timezone.utc) + timedelta(minutes=5)).isoformat(),
        }]}
        self.accepted = {"order_id": "demo-123", "remaining_count": "1.00"}

    def final(self, *, status, filled):
        return {"order": {"ticker": self.ticker, "order_id": "demo-123", "status": status,
                          "fill_count_fp": filled, "remaining_count_fp": "0.00"}}

    @patch("kalshi_demo.orders.time.sleep")
    @patch("kalshi_demo.orders.demo_request")
    def test_places_one_post_only_order_and_checks_confirmed_cancel(self, request, sleep):
        request.side_effect = [self.market, self.accepted, {"order_id": "demo-123"},
                               self.final(status="canceled", filled="0.00")]
        result = execute_demo_test("fixture", object())
        self.assertEqual(result["status"], "cancel confirmed")
        self.assertEqual([call.args[2] for call in request.call_args_list], ["GET", "POST", "DELETE", "GET"])
        body = request.call_args_list[1].kwargs["body"]
        self.assertEqual(body["price"], "0.0100")
        self.assertEqual(body["count"], "1.00")
        self.assertTrue(body["post_only"])
        self.assertGreater(body["expiration_time"], 0)
        self.assertEqual(request.call_args_list[2].kwargs["params"], {"market_ticker": self.ticker})

    @patch("kalshi_demo.orders.time.sleep")
    @patch("kalshi_demo.orders.demo_request")
    def test_reconciles_a_fill_that_beat_cancel(self, request, sleep):
        request.side_effect = [self.market, self.accepted, DemoTestError("not resting"),
                               self.final(status="executed", filled="1.00")]
        result = execute_demo_test("fixture", object())
        self.assertEqual(result["status"], "executed")
        self.assertEqual(result["filled"], 1)

    @patch("kalshi_demo.orders.demo_request")
    def test_unknown_submission_is_not_retried(self, request):
        request.side_effect = [self.market, DemoTestError("timeout")]
        with self.assertRaisesRegex(DemoTestError, "check Demo order history"):
            execute_demo_test("fixture", object())
        self.assertEqual(request.call_count, 2)

    @patch("kalshi_demo.orders.demo_request")
    def test_no_market_no_order(self, request):
        request.return_value = {"markets": [dict(self.market["markets"][0], ticker="OTHER")]}
        with self.assertRaisesRegex(DemoTestError, "no active Demo XRP"):
            execute_demo_test("fixture", object())
        self.assertEqual(request.call_count, 1)
