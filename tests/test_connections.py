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

    def test_private_balance_requires_verified_matching_owner(self):
        from types import SimpleNamespace

        tree = ast.parse(Path("app.py").read_text())
        names = {"owner_account", "private_kalshi_balance"}
        nodes = [node for node in tree.body if isinstance(node, ast.FunctionDef) and node.name in names]
        streamlit = SimpleNamespace(
            secrets={"KALSHI_OWNER_EMAIL": "owner@example.com", "auth": {"redirect_uri": "https://example.com"}},
            user=SimpleNamespace(is_logged_in=True, email="visitor@example.com", email_verified=True),
        )
        request = Mock(return_value={"balance_cents": 12345})
        env = {"st": streamlit, "paper_request": request}
        exec(compile(ast.Module(body=nodes, type_ignores=[]), "app.py", "exec"), env)
        owner = env["owner_account"]
        balance = env["private_kalshi_balance"]
        self.assertEqual(owner(), (True, False))
        self.assertIsNone(balance(owner()[1]))
        streamlit.user.email = "OWNER@example.com"
        streamlit.user.email_verified = "true"
        self.assertIsNone(balance(owner()[1]))
        request.assert_not_called()
        streamlit.user.email_verified = True
        self.assertEqual(balance(owner()[1]), 12345)
        request.assert_called_once_with("GET", "/kalshi-balance")
        streamlit.user.is_logged_in = False
        self.assertIsNone(balance(owner()[1]))


    def test_private_portfolio_bypasses_cache_for_unverified_session(self):
        from types import SimpleNamespace

        tree = ast.parse(Path("app.py").read_text())
        node = next(n for n in tree.body if isinstance(n, ast.FunctionDef) and n.name == "private_kalshi_portfolio")
        streamlit = SimpleNamespace(session_state={})
        request = Mock(return_value={"cash": 12345, "status":"connected", "as_of": 120})
        env = {"st": streamlit, "time": SimpleNamespace(monotonic=lambda: 123, time=lambda: 123), "paper_request": request}
        exec(compile(ast.Module(body=[node], type_ignores=[]), "app.py", "exec"), env)
        private = env["private_kalshi_portfolio"]
        self.assertIsNone(private(False))
        request.assert_not_called()
        self.assertEqual(private(True)["cash"], 12345)
        self.assertEqual(private(True)["cash"], 12345)
        request.assert_called_once_with("GET", "/kalshi-summary")
        env["time"].time = lambda: 301
        self.assertIsNone(private(True))
        streamlit.session_state.clear()
        request.return_value = {"status":"access_denied"}
        self.assertIsNone(private(True))
        self.assertIsNone(private(False))
        self.assertFalse(streamlit.session_state)

    def test_fragment_keeps_confirmed_history_reply_and_clears_private_reply_on_logout(self):
        from types import SimpleNamespace

        tree = ast.parse(Path("app.py").read_text())
        node = next(n for n in tree.body if isinstance(n, ast.FunctionDef) and n.name == "dashboard")
        node.decorator_list = []
        streamlit = SimpleNamespace(session_state={})
        owner = Mock(return_value=(False, True))
        component = Mock()
        env = {"st":streamlit, "owner_account":owner, "time":SimpleNamespace(monotonic=lambda:10),
               "mobile":component, "paper_request":Mock(return_value={}),
               "private_kalshi_balance":Mock(return_value=None), "private_kalshi_portfolio":Mock(return_value=None)}
        exec(compile(ast.Module(body=[node], type_ignores=[]), "app.py", "exec"), env)
        render = env["dashboard"]
        reply = {"id":"fixture", "source":"real", "result":{"rows":[]}}
        streamlit.session_state["history_reply"] = reply
        render()
        render()
        self.assertEqual([call.kwargs["history_reply"] for call in component.call_args_list], [reply, reply])
        owner.return_value = (False, False)
        render()
        self.assertIsNone(component.call_args.kwargs["history_reply"])
        self.assertNotIn("history_reply", streamlit.session_state)
