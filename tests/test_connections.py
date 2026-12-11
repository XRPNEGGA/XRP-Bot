import ast
from tempfile import TemporaryDirectory
from demo_service import PaperService
import unittest
from pathlib import Path
from unittest.mock import patch, Mock
import requests
import demo_worker

class ConnectionTests(unittest.TestCase):
    def test_worker_cycle(self):
        folder = TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        service = PaperService(Path(folder.name)/"paper.json", "x"*32)
        service.control({"active": True, "budget": 500, "limit": 500})
        with patch.object(demo_worker,"PaperProbabilityModel") as model, patch.object(demo_worker,"get_market_snapshot",return_value={}), patch.object(demo_worker,"run_cycle") as cycle, patch.object(demo_worker,"save") as save, patch.object(demo_worker,"remember_equity"), patch.object(demo_worker.time,"sleep",side_effect=KeyboardInterrupt):
            with self.assertRaises(KeyboardInterrupt):
                demo_worker.run_paper(service,lambda:[{}])
            model.return_value.fit.assert_called_once()
            cycle.assert_called_once()
            save.assert_called_once()
    def bridge(self,url):
        tree=ast.parse(Path("app.py").read_text())
        fn=next(n for n in tree.body if isinstance(n,ast.FunctionDef) and n.name=="paper_request")
        env={"requests":requests,"st":Mock(secrets={"PAPER_SERVICE_URL":url,"PAPER_SERVICE_TOKEN":"x"*32})}
        exec(compile(ast.Module(body=[fn],type_ignores=[]),"app.py","exec"),env)
        return env["paper_request"]
    def test_https(self):
        with patch("requests.request") as req:
            req.return_value.status_code=200
            req.return_value.json.return_value={"cash":10000}
            self.assertEqual(self.bridge("https://example.com")("GET","/state"),{"cash":10000})
            self.assertEqual(req.call_args.kwargs["headers"]["Authorization"],"Bearer "+"x"*32)
    def test_http_rejected(self):
        with patch("requests.request") as req:
            self.assertIsNone(self.bridge("http://example.com")("GET","/state"))
            req.assert_not_called()
    def test_network_failure(self):
        with patch("requests.request",side_effect=requests.Timeout):
            self.assertIsNone(self.bridge("https://example.com")("GET","/state"))

    def test_private_balance_requires_current_owner_session(self):
        from types import SimpleNamespace
        from unittest.mock import MagicMock

        tree = ast.parse(Path("app.py").read_text())
        names = {"owner_account", "lock_owner_account", "private_kalshi_balance"}
        nodes = [node for node in tree.body if isinstance(node, ast.FunctionDef) and node.name in names]
        streamlit = MagicMock()
        streamlit.secrets = {"KALSHI_OWNER_PASSWORD": "fixture-password"}
        streamlit.session_state = {}
        streamlit.form_submit_button.return_value = False
        clock = Mock(return_value=200)
        request = Mock(return_value={"balance_cents": 12345})
        env = {"st": streamlit, "paper_request": request, "time": SimpleNamespace(monotonic=clock)}
        exec(compile(ast.Module(body=nodes, type_ignores=[]), "app.py", "exec"), env)
        owner, balance = env["owner_account"], env["private_kalshi_balance"]
        self.assertIsNone(balance(owner()))
        request.assert_not_called()
        streamlit.session_state.update(owner_authenticated=True, owner_authenticated_at=199)
        self.assertEqual(balance(owner()), 12345)
        request.assert_called_once_with("GET", "/kalshi-balance")
        streamlit.session_state["kalshi_portfolio"] = {"fixture": True}
        clock.return_value = 4000
        self.assertIsNone(balance(owner()))
        self.assertNotIn("kalshi_portfolio", streamlit.session_state)


    def test_private_portfolio_bypasses_cache_for_unverified_session(self):
        from types import SimpleNamespace

        tree = ast.parse(Path("app.py").read_text())
        node = next(n for n in tree.body if isinstance(n, ast.FunctionDef) and n.name == "private_kalshi_portfolio")
        streamlit = SimpleNamespace(session_state={})
        request = Mock(return_value={"cash": 12345, "status":"connected", "as_of": 120})
        env = {"st": streamlit, "time": SimpleNamespace(monotonic=lambda: 123,time=lambda: 123), "paper_request": request}
        exec(compile(ast.Module(body=[node], type_ignores=[]), "app.py", "exec"), env)
        private = env["private_kalshi_portfolio"]
        self.assertIsNone(private(False))
        request.assert_not_called()
        self.assertEqual(private(True)["cash"], 12345)
        self.assertEqual(private(True)["cash"], 12345)
        request.assert_called_once_with("GET", "/kalshi-summary")
        env["time"].time=lambda:301
        self.assertIsNone(private(True))
        streamlit.session_state.clear()
        request.return_value={"status":"access_denied"}
        self.assertIsNone(private(True))
        self.assertIsNone(private(False))
        self.assertFalse(streamlit.session_state)

    def test_session_export_bridge_requires_owner_and_whitelists_query(self):
        from urllib.parse import urlencode

        tree=ast.parse(Path("app.py").read_text())
        node=next(n for n in tree.body if isinstance(n,ast.FunctionDef) and n.name=="request_history")
        request=Mock(return_value={"report":None})
        env={"paper_request":request,"urlencode":urlencode}
        exec(compile(ast.Module(body=[node],type_ignores=[]),"app.py","exec"),env)
        event={"source":"session","account":"baseline","token":"ignored"}
        self.assertIsNone(env["request_history"](event,False))
        request.assert_not_called()
        self.assertEqual(env["request_history"](event,True),{"report":None})
        request.assert_called_once_with("GET","/paper-session-report?account=baseline")
