"""Authenticated paper-only service; no exchange order endpoints."""
import hmac
import json
import threading
import sqlite3
import time
import math
from pathlib import Path
from urllib.parse import parse_qs, urlsplit
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from demo_fees import estimated_fee_cents
from demo_market import cents, timestamp
from demo_store import load, save, save_json
from paper_experiment import PaperExperiment
from session_clock import advance, authorize, status
from portfolio import compact_trade, paper_portfolio, live_trade
from paper_session_report import SessionReports, new_audit, session_report
from paper_history import ACTIVITIES, FILTERS, LABELS, PaperHistory, real_page

class PaperService:
    def __init__(self,path,token):
        if not token or len(token)<32:
            raise ValueError("Require a private token of at least 32 characters")
        self.path=path
        self.history_index=PaperHistory(path)
        self.session_reports=SessionReports(path)
        self._summary_cache=None
        self.token=token
        self.engine=load(path)
        self.experiment = PaperExperiment(path)
        self.lock=threading.RLock()
        self.wake=threading.Event()
        self.stop_baseline=threading.Event()
        self.stop_comparison=threading.Event()
        self.phase="standby"
        self.phase_at=time.time()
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
        self.failure_marker = Path(str(path)+".paper-halt.json")
        self.failure_pending = False
        if self.failure_marker.exists():
            self.fail_authorizations()

    def fail_authorizations(self):
        """Latch both accounts off and journal the two-checkpoint transition."""
        now = time.time()
        reason = "Paper worker stopped after an unexpected error"
        self.failure_pending = True
        self.stop_baseline.set()
        self.stop_comparison.set()
        self.engine.active = False
        if self.engine.service_config:
            self.engine.service_config["active"] = False
            window = self.engine.service_config.get("window")
            if window and window["phase"] in ("initializing","ready","active"):
                window.update(phase="failed",failure=reason,stopped_at=now)
        paired = self.experiment.session
        if paired and paired["stopped_at"] is None and self.experiment.pending_or_running(now):
            paired.update(stopped_at=now,failure=reason)
            if paired.get("window"):
                paired["window"].update(phase="failed",failure=reason)
        for account in self.paper_accounts().values():
            account.active = False
            account.ledger.release_outstanding()
        self.snapshot = None
        self.set_phase("error")
        self.persist_failure()

    def persist_failure(self):
        if self.failure_pending:
            save_json({"halted":True}, self.failure_marker)
            save(self.engine, self.path)
            self.experiment.persist()
            self.failure_marker.unlink()
            self.failure_pending = False

    def set_phase(self, phase):
        if self.phase != phase:
            self.phase, self.phase_at = phase, time.time()

    def has_positions(self):
        return any(account.position for account in self.paper_accounts().values())

    def wants_entries(self):
        window=(self.engine.service_config or {}).get("window")
        return (self.engine.active or bool(window and window["phase"] in ("initializing","ready"))
                or self.experiment.pending_or_running(time.time()))

    def advance_windows(self, now, **inputs):
        self.experiment.advance_window(now,**inputs)
        config=self.engine.service_config or {}
        window=config.get("window")
        if not window:
            return
        updated=advance(window,now,**inputs)
        if updated is not window:
            previous=self.engine.active
            self.engine.active=updated["phase"]=="active"
            self.engine.service_config=dict(config,active=self.engine.active,window=updated)
            try:
                save(self.engine,self.path)
            except OSError:
                self.engine.active=previous
                self.engine.service_config=config
                raise

    def countdown(self, now):
        window=(self.engine.service_config or {}).get("window")
        baseline=status(window,now,bool(self.engine.position))
        comparison=self.experiment.report(now,compact=True)
        paired=comparison.get("clock") if comparison else None
        if baseline and baseline["phase"] in ("initializing","ready","active","stopping"):
            return baseline
        if paired and paired["phase"] in ("initializing","ready","active","stopping"):
            return paired
        return baseline or paired

    def wake_engine(self):
        self.set_phase("starting")
        self.wake.set()

    def state(self):
        with self.lock:
            e=self.engine
            position = e.position
            if not self._summary_cache or self._summary_cache[:2] != (e, len(e.history)):
                self._summary_cache = (e, len(e.history), sum(trade["net"] for trade in e.history),
                                       sum(trade["net"] > 0 for trade in e.history))
            _, count, realized, wins = self._summary_cache
            bid = None
            unrealized = None
            if position and self.snapshot:
                now = time.time()
                try:
                    age = now - timestamp(self.snapshot["timestamp"])
                except (KeyError, ValueError, TypeError, AttributeError):
                    age = float("inf")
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
                        position=compact_trade(position) if position else None,history=[compact_trade(row) for row in e.history[-3:]], trade_count=count, wins=wins,budget=self.budget,
                        limit=self.limit,baseline_clock=status((e.service_config or {}).get("window"),time.time(),bool(e.position)),countdown=self.countdown(time.time()),worker={"phase": self.phase, "since": self.phase_at,
                            "monitoring": self.phase in ("analyzing","active","managing","stopping","settlement"),
                            "predictions": self.phase in ("analyzing","active") and self.wants_entries(),
                            "execution": self.phase in ("active","managing","stopping"),
                            "recording": self.has_positions() and self.phase in ("active","managing","stopping","settlement")},
                        real_mode_locked=True,explicit_spending_reset=True,kalshi_account_status=self.kalshi_account_status,
                        portfolio=paper_portfolio(e, self.snapshot, time.time(), summary=True),
                        strategy_portfolios={
                            name: paper_portfolio(account, self.snapshot, time.time(), label, summary=True)
                            for name, label in (("every_market", "Every Market"), ("selective", "Selective"))
                            for account in (self.experiment.accounts[name],)
                        },
                        live_trade=live_trade(e, self.experiment, self.snapshot, time.time()),
                        comparison=self.experiment.report(compact=True), comparison_available=min(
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

    def paper_accounts(self):
        return {"baseline": self.engine, **self.experiment.accounts}

    def sync_history(self):
        for name, engine in self.paper_accounts().items():
            self.history_index.sync(name, engine)

    def history_response(self, path, query):
        get = lambda key, default="": query.get(key, [default])[0]
        account, kind, activity = get("account"), get("kind", "closed"), get("activity")
        oldest = get("sort") == "oldest"
        export = get("export") == "1"
        if kind not in FILTERS | {"skips"} or activity not in ACTIVITIES or get("sort") not in ("", "oldest", "newest"):
            raise ValueError("Invalid history filter")
        if path == "/kalshi-history":
            offset = int(get("offset", "0"))
            if not 0 <= offset <= 50000:
                raise ValueError("Invalid offset")
            portfolio = self.account_portfolio()
            if portfolio.get("status") != "connected":
                return {"rows": [], "next": None, "unavailable": True}
            if offset and get("generation") != str(portfolio.get("as_of")):
                return {"rows": [], "next": None, "reset": True}
            return real_page(portfolio, kind, activity, oldest, offset, export=export)
        if account not in LABELS:
            raise ValueError("Invalid paper account")
        with self.lock:
            engine = self.paper_accounts()[account]
            if path == "/paper-chart":
                record = int(get("record"))
                return {"chart": self.history_index.chart(account, record, engine)}
            if kind == "skips":
                report = self.experiment.report()
                row = report["accounts"].get(account) if report else None
                return {"rows": row["skip_audit"] if row else [], "next": None}
            if kind == "open":
                return {"rows": [compact_trade(engine.position)] if engine.position and not activity else [], "next": None}
            if kind == "pending":
                rows = engine.ledger.pending_rows() if not activity else []
                offset = int(get("offset", "0"))
                if offset < 0:
                    raise ValueError("Invalid offset")
                return {"rows": rows if export else rows[offset:offset+50], "next": offset+50 if not export and len(rows)>offset+50 else None}
            if kind == "valuations":
                return {"rows": [dict(timestamp=t, equity=e) for t, e in engine.equity_samples], "next": None}
            cursor = None
            if get("stamp") or get("seq"):
                cursor = float(get("stamp")), int(get("seq"))
                if not math.isfinite(cursor[0]) or not 0 <= cursor[1] <= 2**63-1:
                    raise ValueError("Invalid cursor")
            return self.history_index.page(account, kind, activity, oldest, cursor, engine, export=export)

    def control(self,body):
        action = body.get("action")
        if body.get("mode") not in (None,"paper","demo") or action not in (
            None,"", "start_comparison","stop_comparison","activate_session","stop_session","new_session"
        ):
            raise ValueError("Paper controls only")
        if action == "stop_comparison":
            self.stop_comparison.set()
        elif action == "stop_session" or not action and body.get("active") is False:
            self.stop_baseline.set()
        with self.lock:
            if self.failure_pending:
                raise OSError("Paper halt is awaiting durable storage")
            if action == "start_comparison":
                if not self.experiment.pending_or_running(time.time()) and not any(
                    account.position for account in self.experiment.accounts.values()
                ):
                    for name in self.experiment.accounts:
                        self.session_reports.archive(self.experiment.audit_report(name,time.time()))
                self.experiment.start(body.get("minutes"), body.get("budget"), body.get("limit"), defer=True)
                self.stop_comparison.clear()
                self.wake_engine()
                return self.state()
            if body.get("action") == "stop_comparison":
                self.experiment.stop()
                self.set_phase("stopping")
                self.wake.set()
                return self.state()
            if action in ("activate_session", "stop_session"):
                return self.control_session(body, action)
            window=(self.engine.service_config or {}).get("window")
            if body.get("action") == "new_session":
                if (self.engine.active or self.engine.position is not None or
                        window and window["phase"] in ("initializing","ready","active")):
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
            if window and window["phase"] in ("initializing","ready","active"):
                if active is False:
                    return self.control_session(body,"stop_session")
                if active is True:
                    raise ValueError("Baseline session already exists")
            if type(active) is not bool:
                raise ValueError("Invalid activation")
            if not active and not self.engine.active and not self.engine.ledger.reservations:
                return self.state()
            old = self.engine.active, self.budget, self.limit, self.engine.service_config
            if active:
                budget,limit=body.get("budget"),body.get("limit")
                if any(type(x) is not int for x in (budget,limit)) or not 0<budget<=limit<=10000:
                    raise ValueError("Invalid budget")
                if self.engine.active:
                    raise ValueError("Already active")
                if min(budget, limit-self.engine.ledger.spent-self.engine.ledger.reserved,
                       self.engine.ledger.available) < 2:
                    raise ValueError("Insufficient virtual cash or remaining session budget")
                if window:
                    self.session_reports.archive(self.current_session_report("baseline",time.time()))
                self.budget,self.limit=budget,limit
            restored_orders = self.engine.ledger.release_outstanding() if not active else None
            self.engine.active=active
            self.engine.service_config = dict(active=active, budget=self.budget, limit=self.limit)
            try:
                save(self.engine, self.path)
            except OSError:
                self.engine.active, self.budget, self.limit, self.engine.service_config = old
                if restored_orders is not None:
                    self.engine.ledger.restore_reservations(restored_orders)
                raise
            if active:
                self.stop_baseline.clear()
                self.wake_engine()
            else:
                self.set_phase("stopping")
                self.wake.set()
            return self.state()

    def control_session(self, body, action):
        old=self.engine.service_config
        old_session_id=self.engine.session_id
        phase=(old or {}).get("window", {}).get("phase")
        previous_active=self.engine.active
        previous_spent=self.engine.ledger.spent
        if action=="activate_session":
            if previous_active or phase in ("initializing","ready","active") or self.engine.position:
                raise ValueError("Baseline session or position already exists")
            window=authorize(body.get("minutes"),time.time())
            budget,limit=body.get("budget"),body.get("limit")
            ledger=self.engine.ledger
            reset=body.get("reset_spending",False)
            if type(reset) is not bool:
                raise ValueError("Invalid paper spending reset")
            if reset and (type(body.get("spent")) is not int or body["spent"]!=ledger.spent):
                raise ValueError("Session spending changed; reload before resetting")
            used=0 if reset else ledger.spent
            if (type(budget) is not int or type(limit) is not int or not 0<budget<=limit<=10000 or
                    ledger.reserved or min(budget,limit-used,ledger.available)<2):
                raise ValueError("Check paper trade amount, spending limit and available cash")
            self.session_reports.archive(self.current_session_report("baseline",time.time()))
            new=dict(active=False,budget=budget,limit=limit,window=window,audit=dict(new_audit(self.engine),starting_spent_cents=used))
            self.engine.session_id=window["authorization_id"]
            ledger.spent=used
            reserved=None
        else:
            if not old or phase not in ("initializing","ready","active"):
                return self.state()
            new=dict(old,active=False,window=dict(old["window"],phase="stopped",stopped_at=time.time()))
            reserved=self.engine.ledger.release_outstanding()
        self.engine.active=False
        self.engine.service_config=new
        try:
            save(self.engine,self.path)
        except OSError:
            self.engine.active=previous_active
            self.engine.service_config=old
            self.engine.session_id=old_session_id
            self.engine.ledger.spent=previous_spent
            if reserved is not None:
                self.engine.ledger.restore_reservations(reserved)
            raise
        self.budget,self.limit=new["budget"],new["limit"]
        if action=="activate_session":
            self.stop_baseline.clear()
            self.wake_engine()
        else:
            self.set_phase("stopping")
            self.wake.set()
        return self.state()

    def current_session_report(self, strategy, now):
        if strategy == "baseline":
            config=self.engine.service_config or {}
            window=config.get("window")
            return session_report(strategy,self.engine,window,config.get("audit"),now,
                                  stopped_at=window.get("stopped_at") if window else None)
        return self.experiment.audit_report(strategy,now)

    def report_response(self, query):
        strategy=query.get("account",["baseline"])[0]
        if strategy not in self.paper_accounts():
            raise ValueError("Invalid paper account")
        session_id=query.get("session_id",[""])[0]
        with self.lock:
            current=self.current_session_report(strategy,time.time())
            if query.get("list")==["1"]:
                return {"current":current["session_id"] if current else None,
                        "archived":[row["session_id"] for row in self.session_reports.inventory()
                                    if row["strategy"]==strategy]}
            if not session_id or current and session_id==current["session_id"]:
                return {"report":current}
            return {"report":self.session_reports.read(strategy,session_id)}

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
                url = urlsplit(self.path)
                if url.path == "/paper-session-report":
                    try:
                        return self.respond(200,service.report_response(parse_qs(url.query)))
                    except ValueError:
                        return self.respond(400,{"error":"Invalid paper session request"})
                    except OSError:
                        return self.respond(503,{"error":"Session report unavailable"})
                if url.path in ("/paper-history", "/paper-chart", "/kalshi-history"):
                    try:
                        return self.respond(200,service.history_response(url.path, parse_qs(url.query)))
                    except (ValueError, OverflowError):
                        return self.respond(400,{"error":"Invalid history request"})
                    except (OSError, sqlite3.Error):
                        return self.respond(503,{"error":"History unavailable"})
                if self.path=="/kalshi-summary":
                    account = service.account_portfolio()
                    summary = {
                        key: value for key, value in account.items()
                        if key not in ("sources", "incomplete")
                    }

                    if account.get("status") == "connected":
                        closed = real_page(
                            account, "closed", "", False, 0,
                            export=True
                        )
                        verified = [
                            row for row in closed["rows"]
                            if row.get("verified") is True
                        ]
                        count = len(verified)
                        wins = sum(row["net"] > 0 for row in verified)

                        summary["trade_performance"] = {
                            "count": count,
                            "wins": wins,
                            "win_rate": 100 * wins / count if count else None,
                            "unverified": len(closed["rows"]) - count,
                            "incomplete": closed.get("incomplete", True),
                            "recent": [
                                {
                                    key: row.get(key)
                                    for key in (
                                        "ticker", "side", "net",
                                        "reason", "settled_time",
                                        "record_id"
                                    )
                                }
                                for row in verified[:24]
                            ]
                        }

                        sources = account.get("sources", {})
                        position_path = "/portfolio/positions"

                        if (
                            position_path in sources
                            and position_path not in account.get("incomplete", [])
                        ):
                            summary["open_positions"] = [
                                {
                                    "ticker": row.get("ticker"),
                                    "position_fp": row.get("position_fp")
                                }
                                for row in sources[position_path]
                                if float(row.get("position_fp") or 0) != 0
                            ]

                    return self.respond(200, summary)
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
                    if not body.get("action") and body.get("active") is True:
                        body = dict(body, action="activate_session", minutes=body.get("minutes",60))
                    if body.get("action") in ("start_comparison", "stop_comparison", "activate_session", "stop_session"):
                        try:
                            return self.respond(200, service.control(body))
                        except ValueError as exc:
                            return self.respond(400, {"error": str(exc)})
                    return self.respond(200,service.control(body))
                except OSError:
                    return self.respond(503,{"error":"Paper state could not be saved"})
                except (ValueError,TypeError):
                    return self.respond(400,{"error":"Invalid control request"})
        return ThreadingHTTPServer(("127.0.0.1",port),Handler)
