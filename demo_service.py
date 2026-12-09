"""Authenticated paper-only service; no exchange order endpoints."""
import hmac
import json
import threading
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from demo_store import load, save

class PaperService:
    def __init__(self,path,token):
        if not token or len(token)<32:
            raise ValueError("Require a private token of at least 32 characters")
        self.path=path
        self.token=token
        self.engine=load(path)
        self.lock=threading.RLock()
        self.budget=500
        self.limit=500

    def state(self):
        with self.lock:
            e=self.engine
            return dict(cash=e.ledger.cash,spent=e.ledger.spent,active=e.active,
                        position=e.position,history=list(e.history),budget=self.budget,
                        limit=self.limit,real_mode_locked=True)

    def control(self,body):
        with self.lock:
            active=body.get("active")
            if type(active) is not bool:
                raise ValueError("Invalid activation")
            if active:
                budget,limit=body.get("budget"),body.get("limit")
                if any(type(x) is not int for x in (budget,limit)) or not 0<budget<=limit<=10000:
                    raise ValueError("Invalid budget")
                if self.engine.active:
                    raise ValueError("Already active")
                self.budget,self.limit=budget,limit
            self.engine.active=active
            return self.state()

    def server(self,port):
        service=self
        class Handler(BaseHTTPRequestHandler):
            def respond(self,status,data):
                payload=json.dumps(data,allow_nan=False).encode()
                self.send_response(status)
                self.send_header("Content-Type","application/json")
                self.send_header("Cache-Control","no-store")
                self.send_header("Content-Length",str(len(payload)))
                self.end_headers()
                self.wfile.write(payload)
            def authorized(self):
                return hmac.compare_digest(self.headers.get("Authorization",""),"Bearer "+service.token)
            def do_GET(self):
                if not self.authorized():
                    return self.respond(401,{"error":"Unauthorized"})
                if self.path!="/state":
                    return self.respond(404,{"error":"Not found"})
                return self.respond(200,service.state())
            def do_POST(self):
                if not self.authorized():
                    return self.respond(401,{"error":"Unauthorized"})
                if self.path!="/control":
                    return self.respond(404,{"error":"Not found"})
                try:
                    n=int(self.headers.get("Content-Length","0"))
                    if not 0<n<=4096:
                        raise ValueError("Invalid length")
                    body=json.loads(self.rfile.read(n))
                    if not isinstance(body,dict):
                        raise ValueError("Invalid body")
                    return self.respond(200,service.control(body))
                except (ValueError,TypeError):
                    return self.respond(400,{"error":"Invalid control request"})
        return ThreadingHTTPServer(("0.0.0.0",port),Handler)
