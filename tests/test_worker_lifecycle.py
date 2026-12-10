import threading
import unittest
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest.mock import Mock, patch

from demo_service import PaperService
from demo_store import engine_data, restore, save
from demo_worker import guarded_execution, run_paper
from worker import OnDemandHistory


class LifecycleTests(unittest.TestCase):
    def setUp(self):
        folder = TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        self.path = Path(folder.name)/"paper.json"
        self.service = PaperService(self.path, "x"*32)

    def activate(self):
        return self.service.control({"active": True, "budget": 500, "limit": 500})

    def test_idle_worker_waits_without_network_or_model_and_restarts_idle(self):
        with (
            patch.object(self.service.wake, "wait", side_effect=KeyboardInterrupt) as wait,
            patch("demo_worker.get_market_snapshot") as market,
            patch("demo_worker.PaperProbabilityModel") as model,
            patch("demo_worker.save") as write,
        ):
            with self.assertRaises(KeyboardInterrupt):
                run_paper(self.service, Mock())
            wait.assert_called_once()
            market.assert_not_called()
            model.assert_not_called()
            write.assert_not_called()
        self.assertEqual(PaperService(self.path, "x"*32).state()["worker"]["phase"], "standby")
        self.assertFalse(self.path.exists())

    def test_activate_duplicate_restart_and_deactivate(self):
        self.assertEqual(self.activate()["worker"]["phase"], "starting")
        with self.assertRaises(ValueError):
            self.activate()
        self.assertTrue(PaperService(self.path, "x"*32).engine.active)
        self.service.control({"active": False})
        self.assertFalse(PaperService(self.path, "x"*32).engine.active)
        self.assertTrue(self.service.stop_baseline.is_set())

    def test_unfitted_model_cannot_open_entries_and_budget_exhaustion_persists(self):
        self.activate()
        self.service.engine.ledger.spent = 500
        with (
            patch("demo_worker.get_market_snapshot", return_value={}),
            patch("demo_worker.time.sleep", side_effect=KeyboardInterrupt),
        ):
            with self.assertRaises(KeyboardInterrupt):
                run_paper(self.service, lambda: [])
        worker = PaperService(self.path, "x"*32)
        self.assertFalse(worker.engine.active)
        self.assertEqual(worker.engine.ledger.spent, 500)
        self.assertEqual(worker.engine.history, [])

    def test_loading_failure_does_not_poll_markets_or_submit_entries(self):
        self.activate()

        class FailedTraining:
            requires_fit = True
            failed = True

            def __call__(self):
                return []

        with (
            patch.object(self.service.wake, "wait", side_effect=KeyboardInterrupt),
            patch("demo_worker.get_market_snapshot") as market,
        ):
            with self.assertRaises(KeyboardInterrupt):
                run_paper(self.service, FailedTraining())
            market.assert_not_called()
        self.assertEqual(self.service.state()["worker"]["phase"], "error")
        self.assertIsNone(self.service.engine.position)

    def test_stopped_worker_manages_held_position_until_official_settlement(self):
        self.activate()
        self.service.engine.step("A", .9, {"YES": (30, 31)}, 500, 500, 0, 100)
        save(self.service.engine, self.path)
        self.service.control({"active": False})
        with (
            patch("demo_worker.get_market_snapshot", return_value={}),
            patch("demo_worker.settlement_market", return_value={"ticker":"A","status":"finalized","result":"yes"}),
            patch("demo_worker.time.sleep", side_effect=KeyboardInterrupt),
        ):
            with self.assertRaises(KeyboardInterrupt):
                run_paper(self.service, lambda: [])
        worker = PaperService(self.path, "x"*32)
        self.assertIsNone(worker.engine.position)
        self.assertEqual(len(worker.engine.history), 1)
        self.assertGreater(worker.engine.history[0]["net"], 0)

    def test_stop_during_fill_prevents_purchase_and_preserves_exit(self):
        stopped = threading.Event()
        def execute(*args, **kwargs):
            stopped.set()
            return 2, 40
        fill = guarded_execution(execute, stopped)
        self.assertIsNone(fill(selling=False))
        self.assertEqual(fill(selling=True), (2, 40))

    def test_deactivation_persists_released_reserved_cash(self):
        self.activate()
        self.service.engine.ledger.reserve("hold", 200, 4, 500, 500)
        self.service.control({"active": False})
        restored = PaperService(self.path, "x"*32)
        self.assertEqual(restored.engine.ledger.available, 10000)
        self.assertEqual(restored.engine.ledger.spent, 0)
        self.assertEqual(restored.engine.ledger.reservation_events[-1]["type"], "reservation_release")

    def test_history_cancel_releases_rows_and_stops_requests(self):
        provider = OnDemandHistory()
        provider.rows = [object()]
        provider.cancel()
        self.assertTrue(provider.stop.is_set())
        self.assertEqual(provider.rows, [])

    def test_reserved_fills_releases_and_partial_exits_are_idempotent_after_restart(self):
        self.activate()
        engine = self.service.engine
        ledger = engine.ledger
        ledger.reserve("R", 500, 10, 500, 500)
        self.assertTrue(ledger.debit(80, 2, 500, 500, order_id="R", quantity=2, execution_id="fill-R"))
        self.assertFalse(ledger.debit(80, 2, 500, 500, order_id="R", quantity=2, execution_id="fill-R"))
        self.assertEqual(ledger.release("R"), 418)
        self.assertEqual(ledger.release("R"), 0)
        ledger.spent = 0
        engine.step("A", .9, {"YES": (30, 31)}, 500, 500, 0, 100)
        engine.close(90, 2, "target", quantity=2, execution_id="exit-A")
        restored = restore(engine_data(engine))
        cash = restored.ledger.cash
        self.assertFalse(restored.close(90, 2, "target", quantity=2, execution_id="exit-A"))
        self.assertEqual(restored.ledger.cash, cash)
        self.assertEqual(len(restored.history), 1)
        events = self.service.history_response("/paper-history", {"account":["baseline"],"kind":["all"]})["rows"]
        events = [event for event in events if event.get("order_id") == "R" and event["type"].startswith("reservation")]
        self.assertEqual({event["type"] for event in events},
                         {"reservation", "reservation_fill", "reservation_release"})
        self.assertTrue(all(event["net_cash"] == 0 for event in events))
