import tempfile
import threading
import unittest
from pathlib import Path
from unittest.mock import patch

import requests

from demo_service import PaperService
from demo_store import save
from paper_session_report import observe


class PaperSessionReportTests(unittest.TestCase):
    def test_financial_report_survives_restart_and_next_session(self):
        with tempfile.TemporaryDirectory() as root:
            path=Path(root)/"paper.json"
            worker=PaperService(path,"x"*32)
            worker.control({"action":"activate_session","minutes":45,"budget":500,"limit":500})
            config=worker.engine.service_config
            now=config["window"]["authorized_at"]
            config["window"].update(phase="active",start=now,end=now+2700)
            worker.engine.active=True
            engine=worker.engine
            engine.step("A",.9,{"YES":(20,25)},500,500,0,800,observed_at=now+5)
            engine.settle("A","YES",now+905)
            observe(config["audit"],engine,config["window"],None,now+906)
            config["window"].update(phase="finished",stopped_at=now+2700)
            config["active"]=False
            save(engine,path)
            restarted=PaperService(path,"x"*32)
            with patch("demo_service.time.time",return_value=now+2701):
                first=restarted.report_response({})["report"]
            trade=first["trades"][0]
            self.assertEqual(trade["settlement_outcome"],"YES")
            self.assertEqual(trade["signal_quote_cents"],25)
            self.assertEqual(first["fees_cents"],trade["entry_fee"])
            self.assertEqual(first["total_spent_cents"],trade["cost"])
            self.assertEqual(first["completed_trades"],1)
            self.assertEqual(first["realized_net_cents"],first["ending_cash_cents"]-first["starting_cash_cents"])
            self.assertEqual(first["win_rate_percent"],100)
            self.assertEqual(first["observed_max_drawdown_cents"],0)
            self.assertEqual(len(first["skipped"]),2)
            with patch("demo_service.time.time",return_value=now+2701):
                restarted.control({"action":"activate_session","minutes":2880,"budget":500,"limit":500,
                                   "reset_spending":True,"spent":engine.ledger.spent})
            archived=restarted.report_response({"session_id":[first["session_id"]]})["report"]
            self.assertEqual(archived["trades"],first["trades"])
            self.assertEqual(restarted.report_response({})["report"]["trades"],[])

    def test_download_is_authenticated_read_only_and_rejects_paths(self):
        with tempfile.TemporaryDirectory() as root:
            worker=PaperService(Path(root)/"paper.json","x"*32)
            server=worker.server(0)
            thread=threading.Thread(target=server.serve_forever,daemon=True)
            thread.start()
            try:
                url=f"http://127.0.0.1:{server.server_port}/paper-session-report"
                self.assertEqual(requests.get(url,timeout=3).status_code,401)
                auth=dict(headers={"Authorization":"Bearer "+"x"*32},timeout=3)
                self.assertEqual(requests.get(url,**auth).json(),{"report":None})
                self.assertEqual(requests.get(url+"?session_id=../../paper.json",**auth).status_code,400)
                self.assertEqual(requests.get(url+"?account=real",**auth).status_code,400)
                self.assertEqual(requests.post(url,**auth).status_code,404)
                self.assertTrue(worker.state()["real_mode_locked"])
            finally:
                server.shutdown()
                server.server_close()
                thread.join()
