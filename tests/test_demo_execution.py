import unittest
from unittest.mock import Mock, patch

from demo_engine import DemoEngine
from demo_execution import book_fill, simulate_fill


def book(yes, no):
    return {"orderbook_fp": {"yes_dollars": yes, "no_dollars": no}}


class DemoExecutionTests(unittest.TestCase):
    def test_entry_uses_opposing_depth_and_respects_limit(self):
        depth = book([[".48", "8"]], [[".50", "7"], [".48", "100"]])
        self.assertEqual(book_fill(depth, "YES", 9, 50, selling=False), (3, 50))
        self.assertIsNone(book_fill(depth, "YES", 9, 49, selling=False))
        self.assertEqual(book_fill(depth, "NO", 9, 52, selling=False), (4, 52))

    def test_exit_needs_enough_depth_for_position(self):
        depth = book([[".80", "5"]], [[".17", "100"]])
        self.assertIsNone(book_fill(depth, "YES", 3, 80, selling=True))
        self.assertEqual(book_fill(depth, "YES", 2, 80, selling=True), (2, 80))

    def test_missing_or_fractional_book_does_not_fill(self):
        self.assertIsNone(book_fill({}, "YES", 5, 60, selling=False))
        self.assertIsNone(book_fill(book([], [[".455", "10"]]), "YES", 5, 60, selling=False))

    def test_partial_entry_debits_only_the_fill_and_settles_once(self):
        engine = DemoEngine()
        engine.active = True
        quotes = {"YES": (48, 50), "NO": (50, 52)}
        check = Mock(side_effect=[None, (3, 50), None])
        engine.step("A", .8, quotes, 500, 500, 0, 180, execution=check)
        self.assertEqual(engine.ledger.cash, 10000)
        engine.step("A", .8, quotes, 500, 500, 0, 180, execution=check)
        self.assertEqual(engine.position["quantity"], 3)
        self.assertEqual(engine.ledger.spent, 156)
        engine.step("A", None, {"YES": (80, 81)}, 500, 500, 0, 120, execution=check)
        self.assertIsNotNone(engine.position)
        engine.settle("A", "NO")
        engine.settle("A", "NO")
        engine.step("A", .8, quotes, 500, 500, 0, 60, execution=check)
        self.assertEqual(engine.history[0]["net"], -156)
        self.assertEqual(len(engine.history), 1)
        self.assertEqual(check.call_count, 3)

    @patch("demo_execution.requests.get")
    @patch("demo_execution.time.sleep")
    def test_delay_and_expiry_block_late_fills(self, sleep, get):
        get.return_value.status_code = 200
        get.return_value.json.return_value = book([], [[".50", "10"]])
        with patch("demo_execution.time.time", side_effect=[100, 102]):
            self.assertIsNone(simulate_fill("A", "YES", 5, 50, selling=False, closes_at=101))
        sleep.assert_called_once_with(1)
        get.assert_called_once()
        self.assertNotIn("headers", get.call_args.kwargs)
