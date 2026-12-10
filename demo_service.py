"""Authenticated paper-only service; no exchange order endpoints."""
import hmac
import json
import threading
import time
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from demo_fees import estimated_fee_cents
from demo_market import cents, timestamp
from demo_store import load, save
from paper_experiment import PaperExperiment
from portfolio import paper_portfolio, live_trade

class PaperService:
    def __init__(self,path,token):
        if not token or len(token)<32:
            raise ValueError("Require a private token of at least 32 characters")
        self.path=path
        self.token=token
        self.engine=load(path)
        self.experiment = PaperExperiment(path)
        self.lock=threading.RLock()
        self.budget=500
        self.limit=500
        config = self.engine.service_config
        if isinstance(config, dict):
            budget, limit = config.get("budget"), config.get("limit")
            if type(budget) is int and type(limit) is int and 0 < budget <= limit <= 10000:
                self.budget, self.limit = budget, limit
                self.engine.active = config.get("active") is True
        self.snapshot = None
        self.kalshi_account_status = "not_configured"
        self.kalshi_balance_cents = None
        self.kalshi_balance_at = None
        self.kalshi_portfolio = None

    def state(self):
        with self.lock:
            e=self.engine
            position = e.position
            realized = sum(trade["net"] for trade in e.history)
            bid = None
            unrealized = None
            if position and self.snapshot:
                now = time.time()
                age = now - timestamp(self.snapshot["timestamp"])
                if 0 <= age <= 10:
                    for market in self.snapshot["kalshi_markets"]:
                        if market.get("ticker") != position["ticker"]:
                            continue
                        try:
                            if timestamp(market["open_time"]) <= now < timestamp(market["close_time"]):
                                bid = cents(market.get(position["side"].lower() + "_bid"))
                        except (KeyError, ValueError, AttributeError, TypeError):
                            pass
                        break
                if bid is not None:
                    quantity = position["quantity"]
                    unrealized = quantity * bid - estimated_fee_cents(quantity, bid) - position["cost"]
            return dict(realized_pnl=realized, unrealized_pnl=unrealized, position_bid=bid,
                        cash=e.ledger.available,spent=e.ledger.spent,active=e.active,
                        position=e.position,history=list(e.history),budget=self.budget,
                        limit=self.limit,real_mode_locked=True,kalshi_account_status=self.kalshi_account_status,
                        portfolio=paper_portfolio(e, self.snapshot, time.time()),
                        strategy_portfolios={
                            name: paper_portfolio(account, self.snapshot, time.time(), label)
                            for name, label in (("every_market", "Every Market"), ("selective", "Selective"))
                            for account in (self.experiment.accounts[name],)
                        },
                        live_trade=live_trade(e, self.experiment, self.snapshot, time.time()),
                        comparison=self.experiment.report(), comparison_available=min(
                            account.ledger.available for account in self.experiment.accounts.values()
                        ))

    def account_balance(self):
        with self.lock:
            fresh = self.kalshi_balance_at is not None and 0 <= time.monotonic() - self.kalshi_balance_at <= 75
            balance = self.kalshi_balance_cents if fresh and self.kalshi_account_status == "connected" else None
            return {"balance_cents": balance}

    def account_portfolio(self):
        with self.lock:
            account = self.kalshi_portfolio
            if not account:
                return {"status": "unavailable"}
            if account["status"] != "connected":
                return {"status": account["status"]}
            fresh = 0 <= time.time() - account["as_of"] <= 180
            return account if fresh and self.kalshi_account_status == "connected" else {"status": "unavailable"}

    def control(self,body):
        with self.lock:
            if body.get("action") == "start_comparison":
                self.experiment.start(body.get("minutes"), body.get("budget"), body.get("limit"))
                return self.state()
            if body.get("action") == "stop_comparison":
                self.experiment.stop()
                return self.state()
            if body.get("action") == "new_session":
                if self.engine.active or self.engine.position is not None:
                    raise ValueError("Stop the bot and wait for any open position to close")
                ledger = self.engine.ledger
                if type(body.get("spent")) is not int or body["spent"] != ledger.spent:
                    raise ValueError("Session spending changed; reload before starting a new session")
                previous_spent = ledger.spent
                previous_session = self.engine.session_id
                self.engine.session_id = str(time.time_ns())
                ledger.spent = 0
                try:
                    save(self.engine, self.path)
                except OSError:
                    ledger.spent = previous_spent
                    self.engine.session_id = previous_session
                    raise
                return self.state()
            active=body.get("active")
            if type(active) is not bool:
                raise ValueError("Invalid activation")
            old = self.engine.active, self.budget, self.limit, self.engine.service_config
            if active:
                budget,limit=body.get("budget"),body.get("limit")
                if any(type(x) is not int for x in (budget,limit)) or not 0<budget<=limit<=10000:
                    raise ValueError("Invalid budget")
                if self.engine.active:
                    raise ValueError("Already active")
                self.budget,self.limit=budget,limit
            self.engine.active=active
            self.engine.service_config = dict(active=active, budget=self.budget, limit=self.limit)
            try:
                save(self.engine, self.path)
            except OSError:
                self.engine.active, self.budget, self.limit, self.engine.service_config = old
                raise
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
                if self.path=="/kalshi-balance":
                    return self.respond(200,service.account_balance())
                if self.path=="/kalshi-portfolio":
                    return self.respond(200,service.account_portfolio())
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
                    if body.get("action") in ("start_comparison", "stop_comparison"):
                        try:
                            return self.respond(200, service.control(body))
                        except ValueError as exc:
                            return self.respond(400, {"error": str(exc)})
                    return self.respond(200,service.control(body))
                except OSError:
                    return self.respond(503,{"error":"Paper state could not be saved"})
                except (ValueError,TypeError):
                    return self.respond(400,{"error":"Invalid control request"})
        return ThreadingHTTPServer(("0.0.0.0",port),Handler)
