import tempfile
import threading
import unittest
from pathlib import Path
import requests
from demo_service import PaperService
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
    def test_state(self):
        r=requests.get(self.url+"/state",headers=self.headers,timeout=3)
        self.assertEqual(r.status_code,200)
        self.assertEqual(r.json()["cash"],10000)
        self.assertTrue(r.json()["real_mode_locked"])
    def test_controls(self):
        def post(body):
            return requests.post(self.url+"/control",headers=self.headers,json=body,timeout=3)
        self.assertEqual(post({"active":True,"budget":600,"limit":500}).status_code,400)
        self.assertFalse(self.service.engine.active)
        self.assertEqual(post({"active":True,"budget":500,"limit":1000}).status_code,200)
        self.assertTrue(self.service.engine.active)
        self.assertEqual(post({"active":False}).status_code,200)
        self.assertFalse(self.service.engine.active)
    def test_short_token(self):
        with self.assertRaises(ValueError):
            PaperService("unused","short")
