import ast
from pathlib import Path
from tempfile import TemporaryDirectory
import time
import unittest
from unittest.mock import Mock, patch

from demo_service import PaperService
from demo_store import save
from paper_history import RETENTION


class HistoryTests(unittest.TestCase):
    def setUp(self):
        folder = TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        self.path = Path(folder.name) / "paper.json"
        self.service = PaperService(self.path, "x"*32)
        self.now = int(time.time())

    def add_trade(self, engine, ticker, stamp, win=True, chart=True):
        engine.active = True
        engine.ledger.spent = 0
        engine.step(ticker, .89, {"YES": (30, 31)}, 100, 100, 0, 300, observed_at=stamp-100)
        if chart:
            engine.position["chart"] = [dict(time=(stamp-20)*1000, bid=40, ask=42)]
        engine.settle(ticker, "YES" if win else "NO", stamp)

    def page(self, kind="closed", **query):
        return self.service.history_response("/paper-history", {
            key: [str(value)] for key, value in dict(account="baseline", kind=kind, **query).items()
        })

    def test_pages_export_and_isolation_survive_restart(self):
        for i in range(113):
            self.add_trade(self.service.engine, f"BASE-{i}", self.now-5, i%2==0)
        self.add_trade(self.service.experiment.accounts["selective"], "SELECTIVE", self.now-5)
        save(self.service.engine, self.path)
        self.service = PaperService(self.path, "x"*32)
        page = self.page(activity="wins")
        self.assertEqual(len(page["rows"]), 50)
        stamp, seq = page["next"]
        next_page = self.page(activity="wins", stamp=stamp, seq=seq)
        combined = page["rows"]+next_page["rows"]
        self.assertEqual(len(combined), 57)
        self.assertEqual(len({row["record_id"] for row in combined}), 57)
        self.assertEqual(self.page(activity="wins", export=1)["rows"], combined)
        self.assertEqual(len(self.page("all", activity="purchase", export=1)["rows"]), 113)
        self.assertEqual(self.page(sort="oldest")["rows"][0]["ticker"], "BASE-0")
        self.assertEqual(self.service.history_response("/paper-chart", {"account":["selective"],"record":["50"]}),
                         {"chart": None})
        status = self.service.state()
        self.assertEqual(status["trade_count"], 113)
        self.assertLessEqual(len(status["history"]), 3)
        self.assertNotIn("all", status["portfolio"])
        self.assertNotIn("chart", status["history"][0])

    def test_chart_retention_preserves_financial_rows(self):
        self.add_trade(self.service.engine, "OLD", self.now-RETENTION-60)
        self.add_trade(self.service.engine, "RECENT", self.now-RETENTION+60)
        self.service.sync_history()
        chart = {"account":["baseline"], "record":["2"]}
        save(self.service.engine, self.path)
        # Simulate removal from the short checkpoint cache after archiving.
        self.service.engine.history[-1].pop("chart")
        save(self.service.engine, self.path)
        self.service = PaperService(self.path, "x"*32)
        self.assertEqual(self.service.history_response("/paper-chart", chart)["chart"]["chart"][0]["bid"], 40)
        self.assertIsNone(self.service.history_response("/paper-chart", {**chart,"record":["1"]})["chart"])
        with patch("paper_history.time.time",return_value=self.now+120):
            self.assertIsNone(self.service.history_response("/paper-chart", chart)["chart"])
            self.assertEqual(len(self.page()["rows"]), 2)

    def test_owner_gate_never_requests_real_history_for_other_viewers(self):
        from urllib.parse import urlencode
        tree = ast.parse(Path("app.py").read_text())
        node = next(item for item in tree.body if isinstance(item, ast.FunctionDef) and item.name == "request_history")
        request = Mock()
        env = {"urlencode": urlencode, "paper_request": request}
        exec(compile(ast.Module(body=[node], type_ignores=[]),"app.py","exec"),env)
        history = env["request_history"]
        self.assertIsNone(history({"source": "real", "kind": "all"}, False))
        request.assert_not_called()
        history({"source": "real", "kind": "pending", "path": "/control"}, True)
        request.assert_called_once_with("GET", "/kalshi-history?kind=pending")
