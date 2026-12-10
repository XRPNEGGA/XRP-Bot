from datetime import datetime, timezone
from pathlib import Path
from tempfile import TemporaryDirectory
import unittest
from unittest.mock import patch

from demo_service import PaperService
from paper_experiment import PaperExperiment


def iso(seconds):
    return datetime.fromtimestamp(seconds, timezone.utc).isoformat()


def market(ticker, start, now):
    return {"timestamp": iso(now), "kalshi_markets": [{
        "ticker": ticker, "open_time": iso(start), "close_time": iso(start + 900),
        "yes_bid": .48, "yes_ask": .50, "no_bid": .50, "no_ask": .52,
    }]}


def simulated_fill(ticker, side, quantity, limit, *, selling, closes_at, spending_cap=None):
    return quantity, limit


class PaperExperimentTests(unittest.TestCase):
    def setUp(self):
        temp = TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.path = Path(temp.name) / "paper.json"
        self.experiment = PaperExperiment(self.path)

    def test_checks_funding_and_ceiling_before_start(self):
        with self.assertRaisesRegex(ValueError, "20.00 per account"):
            self.experiment.start(60, 500, 500, now=700)
        with self.assertRaisesRegex(ValueError, "paper ceiling"):
            self.experiment.plan(1440, 500, 10000)
        self.experiment.accounts["selective"].ledger.cash = 1900
        with self.assertRaisesRegex(ValueError, "19.00"):
            self.experiment.plan(60, 500, 2000)
        self.experiment.start(45, 500, 1500, now=700)
        self.assertEqual(self.experiment.report(now=701)["status"], "scheduled")

    @patch("paper_experiment.live_probabilities")
    def test_advances_consecutive_windows_with_separate_balances(self, predictions):
        self.experiment.start(45, 500, 1500, now=700)
        predictions.return_value = {"A": .52}

        def settle(ticker):
            return {"ticker": ticker, "status": "finalized", "result": "no"}

        def cycle(ticker, start, now):
            self.experiment.cycle(None, market(ticker, start, now), settle_market=settle,
                                  clock=lambda: now, execution=simulated_fill)

        cycle("A", 900, 1000)
        self.assertTrue(all(a.position is None for a in self.experiment.accounts.values()))
        cycle("A", 900, 1760)
        self.assertTrue(self.experiment.accounts["every_market"].position["lower_confidence"])
        self.assertIsNone(self.experiment.accounts["selective"].position)
        self.experiment = PaperExperiment(self.path)
        predictions.return_value = {"B": .80}
        cycle("B", 1800, 1900)
        self.assertTrue(all(a.position["ticker"] == "B" for a in self.experiment.accounts.values()))
        self.assertNotEqual(self.experiment.accounts["every_market"].ledger.cash,
                            self.experiment.accounts["selective"].ledger.cash)
        cycle("C", 3600, 3601)
        report = self.experiment.report(now=3601)
        self.assertEqual(report["status"], "complete")
        self.assertEqual(report["observed"], 2)
        every, selective = (report["accounts"][name] for name in ("every_market", "selective"))
        self.assertEqual((every["completed"], every["lower_confidence"], every["participation"]), (2, 1, 66.7))
        self.assertLess(every["lower_confidence_net"], 0)
        self.assertEqual((selective["completed"], selective["skipped"], selective["participation"]), (1, 2, 33.3))

    @patch("paper_experiment.live_probabilities", return_value={"A": .52})
    def test_fallback_does_not_bypass_freshness_or_fill_depth(self, predictions):
        self.experiment.start(45, 500, 1500, now=700)
        snapshot = market("A", 900, 1700)
        self.experiment.cycle(None, snapshot, settle_market=lambda _: None, clock=lambda: 1760,
                              execution=simulated_fill)
        predictions.assert_not_called()
        self.experiment.cycle(None, market("A", 900, 1760), settle_market=lambda _: None,
                              clock=lambda: 1760, execution=lambda *args, **kwargs: None)
        self.assertEqual(self.experiment.accounts["every_market"].ledger.spent, 0)
        self.experiment.cycle(None, market("A", 900, 1786), settle_market=lambda _: None,
                              clock=lambda: 1786, execution=simulated_fill)
        self.assertIsNone(self.experiment.accounts["every_market"].position)

    @patch("paper_experiment.live_probabilities", return_value={"A": .80, "B": .80})
    def test_never_reenters_same_slot_even_after_restart(self, predictions):
        self.experiment.start(45, 500, 1500, now=700)
        kw = {"settle_market": lambda _: None, "execution": simulated_fill}
        self.experiment.cycle(None, market("A", 900, 1000), clock=lambda: 1000, **kw)
        for account in self.experiment.accounts.values():
            account.settle("A", "YES")
        self.experiment.persist()
        reopened = PaperExperiment(self.path)
        reopened.cycle(None, market("B", 900, 1100), clock=lambda: 1100, **kw)
        self.assertTrue(all(a.position is None and len(a.history) == 1 for a in reopened.accounts.values()))

    def test_comparison_control_keeps_default_ledger_and_real_mode_untouched(self):
        service = PaperService(self.path, "x" * 32)
        state = service.control({"action": "start_comparison", "minutes": 45, "budget": 500, "limit": 1500})
        self.assertFalse(service.engine.active)
        self.assertEqual(state["cash"], 10000)
        self.assertTrue(state["real_mode_locked"])
        self.assertEqual(state["comparison"]["markets"], 3)
        self.assertEqual(service.control({"action": "stop_comparison"})["comparison"]["status"], "stopped")

    def test_headless_worker_processes_paper_comparison_without_dashboard(self):
        import time
        import demo_worker

        service = PaperService(self.path, "x" * 32)
        current = int(time.time() // 900) * 900
        now = current + 120
        service.experiment.start(45, 500, 1500, now=current-1)
        snapshot = market("A", current, now)
        from functools import partial
        with (
            patch.object(service.experiment, "cycle", partial(service.experiment.cycle, clock=lambda: now)),
            patch("demo_worker.get_market_snapshot", return_value=snapshot),
            patch("demo_worker.time.sleep", side_effect=KeyboardInterrupt),
            patch("paper_experiment.live_probabilities", return_value={"A": .85}),
            patch("paper_experiment.paired_execution", return_value=simulated_fill),
        ):
            with self.assertRaises(KeyboardInterrupt):
                demo_worker.run_paper(service, lambda: [])
        fresh_worker = PaperService(self.path, "x" * 32)
        self.assertIsNone(fresh_worker.engine.position)
        for account in fresh_worker.experiment.accounts.values():
            self.assertEqual(account.position["ticker"], "A")
            self.assertGreater(account.ledger.spent, 0)
