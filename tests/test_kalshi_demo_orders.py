from datetime import datetime, timedelta, timezone
from unittest import TestCase
from unittest.mock import patch

from kalshi_demo.orders import DemoTestError, test_order_lifecycle as execute_demo_test


class KalshiDemoOrderTests(TestCase):
    def setUp(self):
        self.ticker = "KXXRP15M-EXAMPLE"
        self.market = {"markets": [{
            "ticker": self.ticker, "status": "active", "exchange_index": 2,
            "close_time": (datetime.now(timezone.utc) + timedelta(minutes=5)).isoformat(),
        }]}
        self.accepted = {"order_id": "demo-123", "remaining_count": "1.00"}

    def final(self, *, status, filled):
        return {"order": {"ticker": self.ticker, "order_id": "demo-123", "status": status,
                          "fill_count_fp": filled, "remaining_count_fp": "0.00"}}

    @patch("kalshi_demo.orders.time.sleep")
    @patch("kalshi_demo.orders.demo_request")
    def test_places_one_post_only_order_and_checks_confirmed_cancel(self, request, sleep):
        request.side_effect = [self.market, {"balance": 10}, self.accepted, {"order_id": "demo-123"},
                               self.final(status="canceled", filled="0.00")]
        result = execute_demo_test("fixture", object())
        self.assertEqual(result["status"], "cancel confirmed")
        self.assertEqual([call.args[2] for call in request.call_args_list], ["GET", "GET", "POST", "DELETE", "GET"])
        body = request.call_args_list[2].kwargs["body"]
        self.assertEqual(body["price"], "0.0100")
        self.assertEqual(body["count"], "1.00")
        self.assertTrue(body["post_only"])
        self.assertGreater(body["expiration_time"], 0)
        self.assertEqual(request.call_args_list[3].kwargs["params"], {"market_ticker": self.ticker})

    @patch("kalshi_demo.orders.time.sleep")
    @patch("kalshi_demo.orders.demo_request")
    def test_reconciles_a_fill_that_beat_cancel(self, request, sleep):
        request.side_effect = [self.market, {"balance": 10}, self.accepted, DemoTestError("not resting"),
                               self.final(status="executed", filled="1.00")]
        result = execute_demo_test("fixture", object())
        self.assertEqual(result["status"], "executed")
        self.assertEqual(result["filled"], 1)

    @patch("kalshi_demo.orders.demo_request")
    def test_unknown_submission_is_not_retried(self, request):
        request.side_effect = [self.market, {"balance": 10}, DemoTestError("timeout")]
        with self.assertRaisesRegex(DemoTestError, "check Demo order history"):
            execute_demo_test("fixture", object())
        self.assertEqual(request.call_count, 3)

    @patch("kalshi_demo.orders.demo_request")
    def test_no_market_no_order(self, request):
        request.return_value = {"markets": [dict(self.market["markets"][0], ticker="OTHER")]}
        with self.assertRaisesRegex(DemoTestError, "no active Demo XRP"):
            execute_demo_test("fixture", object())
        self.assertEqual(request.call_count, 1)

    @patch("kalshi_demo.orders.demo_request")
    def test_unfunded_shard_stops_before_posting(self, request):
        request.side_effect = [self.market, {"balance": 0}]
        with self.assertRaisesRegex(DemoTestError, "exchange index 2"):
            execute_demo_test("fixture", object())
        self.assertEqual([call.args[2] for call in request.call_args_list], ["GET", "GET"])
        self.assertEqual(request.call_args.kwargs["params"], {"exchange_index": 2, "subaccount": 0})

    @patch("kalshi_demo.orders.time.sleep")
    @patch("kalshi_demo.orders.demo_request")
    def test_opt_in_moves_only_session_shortfall_and_checks_balance_before_order(self, request, sleep):
        request.side_effect = [
            self.market, {"balance": 25}, {"balance": 10000}, {"transfer_id": "fund-1"},
            {"balance": 100}, {"balance": 125}, self.market,
            self.accepted, {"order_id": "demo-123"}, self.final(status="canceled", filled="0.00"),
        ]
        self.assertEqual(execute_demo_test("fixture", object(), session_cents=125)["status"], "cancel confirmed")
        writes = [call for call in request.call_args_list if call.args[2] == "POST"]
        self.assertEqual(len(writes), 2)
        transfer = writes[0].kwargs["body"]
        self.assertEqual(transfer["amount"], 10000)
        self.assertEqual(transfer["source_exchange_shard"], 0)
        self.assertEqual(transfer["destination_exchange_shard"], 2)
        self.assertEqual(transfer["source"], "event_contract")
        self.assertEqual(writes[1].kwargs["body"]["exchange_index"], 2)

    @patch("kalshi_demo.orders.time.sleep")
    @patch("kalshi_demo.orders.demo_request")
    def test_unobserved_transfer_does_not_submit_order(self, request, sleep):
        request.side_effect = [self.market, {"balance": 0}, {"balance": 10000},
                               {"transfer_id": "fund-1"}] + [{"balance": 0}] * 8
        with self.assertRaisesRegex(DemoTestError, "no order sent"):
            execute_demo_test("fixture", object(), session_cents=125)
        self.assertEqual([call.args[3] for call in request.call_args_list if call.args[2] == "POST"],
                         ["/portfolio/intra_exchange_instance_transfer"])
