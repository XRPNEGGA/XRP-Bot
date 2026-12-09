import ast
import unittest
from pathlib import Path
from unittest.mock import patch, Mock
import requests
import demo_worker

class ConnectionTests(unittest.TestCase):
    def test_worker_cycle(self):
        service=Mock()
        import threading
        service.lock=threading.RLock()
        service.engine.position=None
        with patch.object(demo_worker,"PaperProbabilityModel") as model, patch.object(demo_worker,"get_market_snapshot",return_value={}), patch.object(demo_worker,"run_cycle") as cycle, patch.object(demo_worker,"save") as save, patch.object(demo_worker.time,"sleep",side_effect=KeyboardInterrupt):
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
