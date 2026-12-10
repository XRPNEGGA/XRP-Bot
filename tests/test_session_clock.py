from datetime import datetime, timezone
from pathlib import Path
from tempfile import TemporaryDirectory
import unittest
from unittest.mock import patch

from demo_service import PaperService
from session_clock import advance, authorize, status


def fixture(opened, now):
    def iso(value):
        return datetime.fromtimestamp(value,timezone.utc).isoformat()
    return {"timestamp":iso(now),"kalshi_markets":[{"ticker":"FIXTURE","status":"active",
            "open_time":iso(opened),"close_time":iso(opened+900)}]}


class ClockTests(unittest.TestCase):
    def setUp(self):
        tmp=TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.file=Path(tmp.name)/"paper.json"
        self.token="x"*32
        self.worker=PaperService(self.file,self.token)

    def authorize(self, action="activate_session"):
        with patch("demo_service.time.time",return_value=19):
            return self.worker.control({"action":action,"minutes":45,"budget":500,"limit":1500})

    def reload(self):
        self.worker=PaperService(self.file,self.token)

    def test_restart_at_each_stage_and_preserve_full_duration(self):
        result=self.authorize()
        self.assertFalse(result["active"])
        self.assertEqual(result["countdown"]["phase"],"initializing")
        self.reload()
        self.worker.advance_windows(1020,model_ready=True,snapshot=fixture(900,1020))
        self.assertEqual(self.worker.countdown(1100)["scheduled_start"],1800)
        self.assertEqual(self.worker.countdown(1799)["remaining"],2700)
        self.reload()
        self.worker.advance_windows(1799,model_ready=True,snapshot=fixture(900,1799))
        self.assertFalse(self.worker.engine.active)
        self.worker.advance_windows(1802,model_ready=True,snapshot=fixture(1800,1802))
        self.assertTrue(self.worker.engine.active)
        self.reload()
        self.assertEqual(self.worker.countdown(2701)["market_index"],2)
        self.assertEqual(self.worker.countdown(2701)["remaining"],1799)
        self.worker.advance_windows(4500)
        self.assertFalse(self.worker.engine.active)
        self.assertEqual(self.worker.countdown(4500)["phase"],"finished")

    def test_cancel_initialize_ready_and_active_without_reset(self):
        for stage in ("initializing","ready","active"):
            result=self.authorize()
            self.assertFalse(result["active"])
            if stage in ("ready","active"):
                self.worker.advance_windows(50,model_ready=True,snapshot=fixture(0,50))
            if stage=="active":
                self.worker.advance_windows(900,model_ready=True,snapshot=fixture(900,900))
            self.worker.control({"action":"stop_session"})
            self.reload()
            self.assertFalse(self.worker.engine.active)
            self.assertEqual(self.worker.countdown(910)["phase"],"stopped")
            self.assertEqual(self.worker.engine.ledger.cash,10000)

    def test_ready_requires_the_scheduled_market_and_has_a_deadline(self):
        window=authorize(45,10)
        ready=advance(window,20,model_ready=True,snapshot=fixture(0,20))
        self.assertEqual(advance(ready,902,model_ready=True,snapshot=fixture(900,880))["phase"],"ready")
        self.assertEqual(advance(ready,930,model_ready=True,snapshot=fixture(900,930))["scheduled"],1800)
        self.assertEqual(advance(ready,ready["deadline"])["phase"],"failed")
        self.assertEqual(advance(window,window["deadline"])["phase"],"failed")

    def test_comparison_cannot_evaluate_before_worker_ready(self):
        self.authorize("start_comparison")
        self.reload()
        self.worker.experiment.cycle(None,fixture(900,920),clock=lambda:920,settle_market=lambda _:None)
        self.assertTrue(all(a.position is None and not a.active for a in self.worker.experiment.accounts.values()))
        self.worker.advance_windows(920,model_ready=True,snapshot=fixture(900,920))
        self.assertEqual(self.worker.countdown(921)["phase"],"ready")
        self.worker.control({"action":"stop_comparison"})
        self.assertEqual(self.worker.countdown(922)["phase"],"stopped")

    def test_duplicate_and_open_position_management(self):
        self.authorize()
        with self.assertRaises(ValueError):
            self.authorize()
        self.worker.advance_windows(40,model_ready=True,snapshot=fixture(0,40))
        self.worker.advance_windows(900,model_ready=True,snapshot=fixture(900,900))
        self.worker.engine.step("FIXTURE",.9,{"YES":(30,31)},500,1500,0,100)
        self.worker.advance_windows(3600)
        self.assertEqual(self.worker.countdown(3600)["phase"],"stopping")
        self.assertFalse(self.worker.engine.active)
        self.assertIsNotNone(self.worker.engine.position)

    def test_all_durations(self):
        for minutes in range(45,2881,15):
            ready=advance(authorize(minutes,1), 2, model_ready=True, snapshot=fixture(0,2))
            open_window=advance(ready,900,model_ready=True,snapshot=fixture(900,900))
            view=status(open_window,900)
            self.assertEqual((view["remaining"],view["markets"]),(minutes*60,minutes//15))
