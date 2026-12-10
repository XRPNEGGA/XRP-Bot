import tempfile
import threading
import unittest
from datetime import datetime, timezone
from pathlib import Path
from unittest.mock import patch
import requests
from demo_service import PaperService
from demo_store import load
from demo_worker import run_paper

class ServiceTests(unittest.TestCase):
    def setUp(self):
        self.temp=tempfile.TemporaryDirectory()
        self.service=PaperService(Path(self.temp.name)/"state.json","x"*32)
        self.server=self.service.server(0)
        self.thread=threading.Thread(target=self.server.serve_forever,daemon=True)
        self.thread.start()
        self.url="http://127.0.0.1:"+str(self.server.server_port)
        self.headers={"Authorization":"Bearer "+"x"*32}
    def tearDown(self):
        self.server.shutdown()
        self.server.server_close()
        self.thread.join()
        self.temp.cleanup()
    def test_unauthorized(self):
        self.assertEqual(requests.get(self.url+"/state",timeout=3).status_code,401)
        self.assertEqual(requests.post(self.url+"/control",json={"active":True},timeout=3).status_code,401)
    def test_private_portfolio_is_bearer_only_fresh_and_get_only(self):
        path = self.url + "/kalshi-portfolio"
        fixture = {"status": "connected", "as_of": 1800000000, "cash": 8321, "sources": {}}
        self.service.kalshi_portfolio = fixture
        self.service.kalshi_account_status = "connected"
        self.assertEqual(requests.get(path, timeout=3).status_code, 401)
        with patch("demo_service.time.time", return_value=1800000000):
            result = requests.get(path, headers=self.headers, timeout=3)
            self.assertEqual(result.json(), fixture)
            self.assertEqual(result.headers["Cache-Control"], "no-store")
            self.assertNotIn("sources", self.service.state())
            self.assertEqual(requests.post(path, headers=self.headers, timeout=3).status_code, 404)
        with patch("demo_service.time.time", return_value=1800000181):
            self.assertEqual(requests.get(path, headers=self.headers, timeout=3).json(), {"status": "unavailable"})

    def test_history_routes_require_bearer_and_paper_cannot_select_real(self):
        for route in ("/paper-history", "/paper-chart", "/kalshi-history", "/kalshi-summary"):
            self.assertEqual(requests.get(self.url+route, timeout=3).status_code, 401)
        args = {"headers": self.headers, "timeout": 3}
        result = requests.get(self.url+"/paper-history?account=real", **args)
        self.assertEqual(result.status_code, 400)
        result = requests.get(self.url+"/paper-history?account=baseline&kind=all", **args)
        self.assertEqual(result.status_code, 200)
        self.assertEqual(result.headers["Cache-Control"], "no-store")
        self.assertEqual(result.json()["rows"][0]["type"], "initialization")

    def test_state(self):
        r=requests.get(self.url+"/state",headers=self.headers,timeout=3)
        self.assertEqual(r.status_code,200)
        self.assertEqual(r.json()["cash"],10000)
        self.assertTrue(r.json()["real_mode_locked"])
    def test_paper_pnl_uses_fresh_matching_bid_and_estimated_fees(self):
        now = 1800000000

        def stamp(seconds):
            return datetime.fromtimestamp(seconds, timezone.utc).isoformat()

        engine = self.service.engine
        engine.active = True
        quotes = {"YES": (48, 50), "NO": (50, 52)}
        engine.step("A", .8, quotes, 500, 500, 0, 180)
        snapshot = {
            "timestamp": stamp(now),
            "kalshi_markets": [
                dict(ticker="B", yes_bid=.95),
                dict(ticker="A", open_time=stamp(now - 720),
                     close_time=stamp(now + 180), yes_bid=.70),
            ],
        }
        self.service.snapshot = snapshot
        with patch("demo_service.time.time", return_value=now):
            state = self.service.state()
            self.assertEqual(state["realized_pnl"], 0)
            self.assertEqual(state["cash"], 9534)
            self.assertEqual(state["position_bid"], 70)
            self.assertEqual(state["unrealized_pnl"], 150)
            snapshot["kalshi_markets"][1]["yes_bid"] = .40
            self.assertEqual(self.service.state()["unrealized_pnl"], -122)

        with patch("demo_service.time.time", return_value=now + 11):
            self.assertIsNone(self.service.state()["unrealized_pnl"])
            self.assertIsNone(self.service.state()["position_bid"])

        engine.close(360, 16, "loss_limit")
        state = self.service.state()
        self.assertEqual(state["realized_pnl"], -122)
        self.assertEqual(state["cash"], 9878)
        self.assertIsNone(state["unrealized_pnl"])

    def confirm_window(self):
        from session_clock import next_market
        def market(ticker, start, now):
            iso = lambda value: datetime.fromtimestamp(value, timezone.utc).isoformat()
            return {"timestamp":iso(now), "kalshi_markets":[{"ticker":ticker, "open_time":iso(start),
                                                            "close_time":iso(start+900)}]}
        from time import time
        now = int(time()) + 1
        start = next_market(now)
        self.service.advance_windows(now, model_ready=True, snapshot=market("PREVIOUS", start-900, now))
        self.service.advance_windows(start, model_ready=True, snapshot=market("CURRENT", start, start))

    def test_short_durations_rejected_on_http_controls(self):
        for minutes in (15, 30):
            for request in ({"active":True},{"action":"activate_session"},{"action":"start_comparison"}):
                response=requests.post(self.url+"/control",headers=self.headers,timeout=3,
                                       json=dict(request,minutes=minutes,budget=100,limit=500))
                self.assertEqual(response.status_code,400)
        self.assertFalse(self.service.wants_entries())

    def test_controls(self):
        def post(body):
            return requests.post(self.url+"/control",headers=self.headers,json=body,timeout=3)
        self.assertEqual(post({"active":True,"budget":600,"limit":500}).status_code,400)
        self.assertFalse(self.service.engine.active)
        self.assertEqual(post({"active":True,"budget":500,"limit":1000}).status_code,200)
        self.assertFalse(self.service.engine.active)
        self.confirm_window()
        self.assertTrue(self.service.engine.active)
        self.assertEqual(post({"active":False}).status_code,200)
        self.assertFalse(self.service.engine.active)
    def test_short_token(self):
        with self.assertRaises(ValueError):
            PaperService("unused","short")

    def test_trade_again_and_explicit_new_session(self):
        def post(**body):
            return requests.post(self.url + "/control", headers=self.headers, json=body, timeout=3)

        quotes = {"YES": (48, 50), "NO": (50, 52)}
        engine = self.service.engine
        self.assertEqual(post(active=True, budget=500, limit=500).status_code, 200)
        self.confirm_window()
        engine.step("A", .8, quotes, 500, 500, 0, 180)
        self.assertEqual(post(action="new_session", spent=466).status_code, 400)
        self.assertEqual(post(active=False).status_code, 200)
        self.assertEqual(post(action="new_session", spent=466).status_code, 400)
        engine.settle("A", "YES")
        previous = self.service.state()
        reactivated = post(active=True, budget=500, limit=500).json()
        self.assertEqual(reactivated["spent"], 0)
        self.assertEqual(reactivated["cash"], previous["cash"])
        self.assertEqual(reactivated["history"], previous["history"])
        self.assertEqual(len(reactivated["history"]), 1)
        restored = load(self.service.path)
        self.assertEqual(restored.ledger.spent, 0)
        self.assertEqual(restored.traded, {"A"})
        self.assertEqual(len(restored.history), 1)
        self.confirm_window()
        engine.step("B", .8, quotes, 500, 500, 0, 120)
        self.assertIsNotNone(engine.position)
        self.assertLessEqual(engine.ledger.spent, 500)
        self.assertEqual(post(active=False).status_code, 200)
        engine.settle("B", "YES")
        self.assertEqual(post(active=True, budget=10000, limit=10000).status_code, 200)
        self.assertEqual(post(active=False).status_code, 200)
        self.assertEqual(post(active=True, budget=10000, limit=10001).status_code, 400)

    def test_activation_reset_rolls_back_if_save_fails(self):
        engine = self.service.engine
        engine.ledger.spent = 125
        old_id, old_config = engine.session_id, engine.service_config
        with patch("demo_service.save", side_effect=OSError("disk unavailable")):
            response = requests.post(self.url + "/control", headers=self.headers,
                json={"action":"activate_session","minutes":45,"budget":500,"limit":500}, timeout=3)
        self.assertEqual(response.status_code, 503)
        self.assertEqual(engine.ledger.spent, 125)
        self.assertEqual(engine.session_id, old_id)
        self.assertEqual(engine.service_config, old_config)
        self.assertFalse(engine.active)

    def test_new_session_preserves_spending_if_save_fails(self):
        self.service.engine.ledger.spent = 125
        with patch("demo_service.save", side_effect=OSError("disk unavailable")):
            response = requests.post(self.url + "/control", headers=self.headers,
                                     json={"action": "new_session", "spent": 125}, timeout=3)
        self.assertEqual(response.status_code, 503)
        self.assertEqual(self.service.state()["spent"], 125)

    def test_live_balance_requires_token_and_is_absent_from_paper_state(self):
        self.service.kalshi_account_status = "connected"
        self.service.kalshi_balance_cents = 12345
        with patch("demo_service.time.monotonic", return_value=100):
            self.service.kalshi_balance_at = 99
            balance_path = self.url + "/kalshi-balance"
            self.assertEqual(requests.get(balance_path, timeout=3).status_code, 401)
            state = requests.get(self.url + "/state", headers=self.headers, timeout=3).json()
            self.assertEqual(state["cash"], 10000)
            self.assertNotIn("balance_cents", state)
            self.assertEqual(requests.get(balance_path, headers=self.headers, timeout=3).json(),
                             {"balance_cents": 12345})
            self.assertEqual(requests.post(balance_path, headers=self.headers, json={}, timeout=3).status_code, 404)
            self.service.kalshi_balance_at = 24
            self.assertEqual(requests.get(balance_path, headers=self.headers, timeout=3).json(),
                             {"balance_cents": None})
