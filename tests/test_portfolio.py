import json
from datetime import datetime, timezone
from pathlib import Path
from tempfile import TemporaryDirectory
import unittest
from unittest.mock import patch

from demo_engine import DemoEngine
from demo_service import PaperService
from demo_store import engine_data, restore
from kalshi_read import account_rows, ReadFailure
from portfolio import paper_portfolio, remember_chart, remember_equity


class PortfolioTests(unittest.TestCase):
    def setUp(self):
        self.now = 1800000120
        self.quotes = {"YES": (33, 35), "NO": (65, 67)}
        self.engine = DemoEngine()
        self.engine.active = True

    def feed(self, depth=100, age=0):
        def at(seconds):
            return datetime.fromtimestamp(seconds, timezone.utc).isoformat()
        return {
            "timestamp": at(self.now-age),
            "kalshi_markets": [dict(ticker="A", open_time=at(self.now-120), close_time=at(self.now+780),
                                    yes_bid=.50, yes_ask=.52, no_bid=.48, no_ask=.50)],
            "paper_depth": {"A": (self.now-age, {"orderbook_fp": {"yes_dollars": [[".50", str(depth)]]}})},
        }

    def open_position(self):
        self.engine.step("A", .91, self.quotes, 500, 500, 1, 780, observed_at=self.now)

    def test_trade_reconciles_cash_and_fees_through_restart(self):
        self.open_position()
        trade = self.engine.position
        self.assertEqual(self.engine.ledger.cash, 10000-trade["cost"])
        view = paper_portfolio(self.engine, self.feed(), self.now)
        self.assertEqual(view["equity"], view["cash"]+view["positions"])
        self.assertGreater(view["positions"], trade["cost"])
        self.assertIsNone(paper_portfolio(self.engine, self.feed(depth=1), self.now)["equity"])
        self.assertIsNone(paper_portfolio(self.engine, self.feed(age=11), self.now)["positions"])
        self.engine.settle("A", "YES", self.now+780)
        restored = restore(engine_data(self.engine))
        view = paper_portfolio(restored, None, self.now+780)
        buy, settle = view["all"][-2::-1]
        self.assertEqual(buy["balance_before"], 10000)
        self.assertEqual(buy["balance_after"], settle["balance_before"])
        self.assertEqual(settle["balance_after"], view["cash"])
        self.assertEqual(view["closed"][0]["net"], view["cash"]-10000)

    def test_24_hour_performance_uses_sample_not_all_time_profit(self):
        remember_equity(self.engine, None, self.now-86400)
        self.open_position()
        self.engine.settle("A", "NO", self.now)
        view = paper_portfolio(self.engine, None, self.now)
        self.assertEqual(view["change"], view["closed"][0]["net"])
        self.assertIsNone(paper_portfolio(self.engine, None, self.now-400)["change"])

    def test_comparison_position_appears_while_baseline_empty(self):
        with TemporaryDirectory() as folder:
            service = PaperService(Path(folder)/"paper.json", "x"*32)
            account = service.experiment.accounts["every_market"]
            account.active = True
            account.step("A", .91, self.quotes, 500, 500, 1, 780, observed_at=self.now)
            service.snapshot = self.feed()
            with patch("demo_service.time.time", return_value=self.now):
                view = service.state()
            self.assertIsNone(view["position"])
            self.assertEqual(view["live_trade"]["positions"][0]["strategy"], "Every Market")
            self.assertLess(view["strategy_portfolios"]["every_market"]["cash"], view["portfolio"]["cash"])
            self.assertEqual(view["strategy_portfolios"]["selective"]["cash"], 10000)
            self.assertNotIn("sources", view)

    def test_explicit_baseline_activation_recovers_its_configured_budget(self):
        with TemporaryDirectory() as folder:
            path = Path(folder)/"paper.json"
            token = "x"*32
            service = PaperService(path, token)
            service.control({"active": True, "budget": 500, "limit": 1000})
            service.engine.step("A", .91, self.quotes, 500, 1000, 1, 780, observed_at=self.now)
            from demo_store import save
            save(service.engine, path)
            restarted = PaperService(path, token)
            self.assertTrue(restarted.engine.active)
            self.assertEqual((restarted.budget, restarted.limit), (500, 1000))
            self.assertEqual(json.loads(path.read_text()), engine_data(restarted.engine))
            restarted.control({"active": False})
            self.assertFalse(PaperService(path, token).engine.active)

    def test_reservation_partial_fill_cancel_and_restart(self):
        ledger = self.engine.ledger
        ledger.reserve("pending", 500, 10, 500, 900)
        self.assertEqual((ledger.cash, ledger.available, ledger.reserved, ledger.spent), (10000, 9500, 500, 0))
        ledger.debit(180, 5, 500, 900, order_id="pending", quantity=4, execution_id="partial-buy")
        restarted = restore(json.loads(json.dumps(engine_data(self.engine))))
        view = paper_portfolio(restarted, None, self.now)
        self.assertEqual((view["cash"], view["reserved"], view["equity"]), (9500, 315, 9815))
        self.assertEqual(view["pending"], [{"id": "pending", "amount": 315, "quantity": 6, "session_id": "initial"}])
        self.assertEqual(restarted.ledger.release("pending"), 315)
        self.assertEqual(restarted.ledger.release("pending"), 0)
        self.assertEqual(restarted.ledger.available, 9815)
        self.assertEqual(restarted.ledger.spent, 185)
        with self.assertRaises(ValueError):
            restarted.ledger.debit(100, 5, 500, 900, order_id="pending", quantity=1, execution_id="late-buy")

    def test_partial_exits_conserve_cost_fees_and_cash(self):
        self.open_position()
        original = dict(self.engine.position)
        self.engine.close(180, 4, "target", self.now+10, quantity=3)
        partial, remaining = self.engine.history[0], self.engine.position
        self.assertEqual(partial["cost"]+remaining["cost"], original["cost"])
        self.assertEqual(partial["entry_fee"]+remaining["entry_fee"], original["entry_fee"])
        restored = restore(json.loads(json.dumps(engine_data(self.engine))))
        restored.settle("A", "NO", self.now+780)
        view = paper_portfolio(restored, None, self.now+780)
        self.assertEqual(view["cash"], 10000-original["cost"]+176)
        self.assertEqual(sum(row["net"] for row in view["closed"]), view["cash"]-10000)
        self.assertEqual(view["all"][-2]["quantity"], original["quantity"])
        self.assertEqual(view["closed"][0]["net"], -remaining["cost"])
        self.assertIsNone(restored.position)

    def test_chart_replays_observed_quotes_after_restart_and_close(self):
        self.open_position()
        remember_chart(self.engine, self.feed(age=11), self.now)
        remember_chart(self.engine, self.feed(), self.now)
        remember_chart(self.engine, self.feed(), self.now)
        restored = restore(json.loads(json.dumps(engine_data(self.engine))))
        self.assertEqual(restored.position["chart"], [{"time": self.now*1000, "bid": 50, "ask": 52}])
        restored.settle("A", "YES", self.now+780)
        view = paper_portfolio(restored, None, self.now+780)
        self.assertEqual(view["closed"][0]["chart"], self.engine.position["chart"])
        self.assertEqual(view["closed"][0]["exit_price"], 100)

    @patch("kalshi_read.signed_get")
    def test_kalshi_pagination_projects_fields_and_detects_cursor_loop(self, get):
        get.side_effect = [
            {"fills": [{"fill_id": "A", "fee_cost": ".01", "unrelated": "private"}], "cursor": "more"},
            {"fills": [{"fill_id": "B"}], "cursor": ""},
        ]
        rows, complete = account_rows("fixture", object(), "/portfolio/fills")
        self.assertTrue(complete)
        self.assertEqual(rows, [{"fill_id": "A", "fee_cost": ".01"}, {"fill_id": "B"}])
        self.assertEqual(get.call_args.args[-1]["cursor"], "more")
        get.side_effect = [{"fills": [], "cursor": "repeat"}] * 2
        with self.assertRaises(ReadFailure):
            account_rows("fixture", object(), "/portfolio/fills")
