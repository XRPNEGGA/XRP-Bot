from pathlib import Path
from tempfile import TemporaryDirectory
import unittest
from unittest.mock import patch

import requests

from demo_service import PaperService
from demo_store import save, save_json
from demo_worker import run_paper
from paper_experiment import PaperExperiment
from session_clock import authorize
from test_paper_experiment import market, simulated_fill


class FinalAuditTests(unittest.TestCase):
    def setUp(self):
        folder=TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        self.path=Path(folder.name)/"paper.json"
        self.token="x"*32
        self.service=PaperService(self.path,self.token)

    def test_duration_limits_on_both_authorization_paths(self):
        for invalid in (0,15,30,44,46,2881,2895,"45",45.0,True):
            for action in ("activate_session","start_comparison"):
                with self.subTest(invalid=invalid,action=action), self.assertRaisesRegex(ValueError,"45 minutes"):
                    self.service.control(dict(action=action,minutes=invalid,budget=2,limit=500))
        for minutes in range(45,2881,15):
            self.assertEqual(authorize(minutes,0)["duration"],60*minutes)
            self.assertEqual(self.service.experiment.plan(minutes,2,500),minutes//15)

    def test_delayed_open_and_restart_keep_transaction_authorization(self):
        exp=self.service.experiment
        exp.start(45,500,1500,now=650,defer=True)
        identity=exp.session["authorization_id"]
        exp.advance_window(1700,model_ready=True,snapshot=market("A",900,1700))
        exp.advance_window(1820,model_ready=True,snapshot=market("B",1800,1820))
        self.assertEqual(exp.session["window"]["scheduled"],2700)
        exp=PaperExperiment(self.path)
        exp.advance_window(2700,model_ready=True,snapshot=market("C",2700,2700))
        self.assertEqual(exp.session["start"],2700)
        self.assertEqual(exp.report(2701)["authorization_id"],identity)
        with patch("paper_experiment.live_probabilities",return_value={"C":.85}):
            exp.cycle(None,market("C",2700,2800),settle_market=lambda _:None,
                      clock=lambda:2800,execution=simulated_fill)
        for account in exp.accounts.values():
            self.assertEqual(account.position["session_id"],identity)
            account.settle("C","YES")
        exp.stop(2810)
        exp.start(45,500,1500,now=2811,defer=True)
        self.assertNotEqual(exp.session["authorization_id"],identity)
        for account in exp.accounts.values():
            self.assertEqual(account.history[0]["session_id"],identity)

    def arm_legacy_fixtures(self):
        self.service.control({"active":True,"budget":500,"limit":500})
        self.service.experiment.start(45,500,1500)

    def test_fatal_worker_error_latches_all_accounts_and_keeps_positions(self):
        self.arm_legacy_fixtures()
        for account in self.service.paper_accounts().values():
            account.active=True
            account.step("OPEN",.85,{"YES":(30,31)},500,1500,0,100)
        save(self.service.engine,self.path)
        self.service.experiment.persist()
        with (patch("demo_worker.get_market_snapshot",side_effect=RuntimeError("fixture")),
              patch("demo_worker.time.sleep",side_effect=KeyboardInterrupt)):
            with self.assertRaises(KeyboardInterrupt):
                run_paper(self.service,lambda:[])
        reopened=PaperService(self.path,self.token)
        self.assertFalse(reopened.wants_entries())
        self.assertEqual(reopened.experiment.report()["status"],"failed")
        self.assertTrue(all(a.position and not a.active for a in reopened.paper_accounts().values()))
        self.assertTrue(reopened.state()["real_mode_locked"])

    def test_marker_recovers_interrupted_halt(self):
        self.arm_legacy_fixtures()
        save_json({"halted":True},self.service.failure_marker)
        recovered=PaperService(self.path,self.token)
        self.assertFalse(recovered.failure_marker.exists())
        self.assertFalse(recovered.wants_entries())
        self.assertFalse(PaperService(self.path,self.token).wants_entries())

    def test_interrupted_checkpoint_write_leaves_recoverable_marker(self):
        self.arm_legacy_fixtures()
        with patch.object(self.service.experiment,"persist",side_effect=OSError("fixture")):
            with self.assertRaises(OSError):
                self.service.fail_authorizations()
        self.assertTrue(self.service.failure_marker.exists())
        self.assertFalse(self.service.wants_entries())
        self.assertFalse(PaperService(self.path,self.token).wants_entries())

    def test_recoverable_feed_error_does_not_cancel_approval(self):
        self.arm_legacy_fixtures()
        with (patch("demo_worker.get_market_snapshot",side_effect=requests.ConnectionError),
              patch("demo_worker.time.sleep",side_effect=KeyboardInterrupt)):
            with self.assertRaises(KeyboardInterrupt):
                run_paper(self.service,lambda:[])
        self.assertEqual(self.service.phase,"connection_interrupted")
        self.assertTrue(PaperService(self.path,self.token).wants_entries())

    def test_comparison_rechecks_expiry_after_delayed_execution(self):
        exp=self.service.experiment
        exp.start(45,500,1500,now=1)
        now=3599
        def delayed(*args,**kwargs):
            nonlocal now
            now=3600
            return 1,50
        with patch("paper_experiment.live_probabilities",return_value={"LATE":.86}):
            exp.cycle(None,market("LATE",2700,3599),settle_market=lambda _:None,
                      clock=lambda:now,execution=delayed)
        self.assertEqual(now,3600)
        self.assertTrue(all(account.position is None and account.ledger.spent==0 for account in exp.accounts.values()))

    def test_reserved_fill_does_not_steal_later_trade_attribution(self):
        engine=self.service.engine
        engine.session_id="first"
        engine.ledger.reserve("R",100,1,500,500)
        engine.ledger.debit(50,2,500,500,order_id="R",quantity=1,execution_id="F")
        engine.session_id="second"
        engine.active=True
        engine.step("NEXT",.88,{"YES":(30,31)},500,500,0,100)
        rows=self.service.history_response("/paper-history",{"account":["baseline"],"kind":["all"]})["rows"]
        first=next(row for row in rows if row.get("order_id")=="R" and row["type"]=="purchase")
        second=next(row for row in rows if row.get("ticker")=="NEXT")
        self.assertEqual((first["session_id"],first["ticker"],first["net_cash"]),("first",None,-52))
        self.assertEqual(second["session_id"],"second")

    def test_history_refresh_waits_until_six_hours(self):
        from worker import HISTORICAL_LOOKBACK_DAYS, HISTORICAL_REFRESH_SECONDS, OnDemandHistory
        self.assertEqual(HISTORICAL_LOOKBACK_DAYS,60)
        self.assertEqual(HISTORICAL_REFRESH_SECONDS,21600)
        history=OnDemandHistory()
        history.completed=1000
        history.rows=[{"cached":True}]
        with patch("worker.threading.Thread") as thread, patch("worker.time.monotonic",return_value=22599):
            self.assertEqual(history(),[{"cached":True}])
            thread.assert_not_called()
        with patch("worker.threading.Thread") as thread, patch("worker.time.monotonic",return_value=22600):
            history()
            thread.return_value.start.assert_called_once()

    def test_real_mode_cannot_access_paper_activation(self):
        with self.assertRaisesRegex(ValueError,"Paper controls only"):
            self.service.control(dict(action="activate_session",mode="real",minutes=45,budget=500,limit=500))
        self.assertTrue(self.service.state()["real_mode_locked"])
        self.assertFalse(self.service.wants_entries())
