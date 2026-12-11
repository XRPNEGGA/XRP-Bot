"""Isolated paper accounts for an opt-in Every Market comparison."""
import json
import math
from pathlib import Path
import time

from demo_engine import DemoEngine
from demo_execution import guarded_execution, paired_execution
from demo_live import live_probabilities
from demo_market import apply_settlement, apply_snapshot, timestamp
from demo_store import engine_data, restore, save_json
from session_clock import advance, authorize, fresh_snapshot, validate_duration, status as clock_status
from portfolio import compact_trade, remember_chart, remember_equity
from paper_session_report import new_audit, observe, session_report

MARKET_SECONDS = 900
PAPER_CEILING = 10000
STRATEGIES = ("every_market", "selective")


def finite_value(value):
    return value if type(value) in (int, float) and math.isfinite(value) else None


class PaperExperiment:
    def __init__(self, path):
        self.path = Path(str(path) + ".comparison.json")
        self.session = None
        self.signal = None
        self.accounts = {name: DemoEngine() for name in STRATEGIES}
        if self.path.exists():
            saved = json.loads(self.path.read_text())
            self.session = saved["session"]
            self.accounts = {name: restore(saved["accounts"][name]) for name in STRATEGIES}

    def persist(self):
        save_json(dict(session=self.session, accounts={
            name: engine_data(account) for name, account in self.accounts.items()
        }), self.path)

    def plan(self, minutes, budget, limit):
        validate_duration(minutes)
        if type(budget) is not int or type(limit) is not int or not 0 < budget <= limit <= PAPER_CEILING:
            raise ValueError("Trade amount must fit the session limit and the $100 paper ceiling.")
        markets = minutes // 15
        required = budget * markets
        available = min(limit, *(account.ledger.available for account in self.accounts.values()))
        if required > available:
            detail = " This exceeds the $100 paper ceiling." if required > PAPER_CEILING else ""
            raise ValueError(
                "{} markets at ${:.2f} per trade need ${:.2f} per account. Available per account: ${:.2f}."
                .format(markets, budget / 100, required / 100, available / 100) + detail
            )
        return markets

    def start(self, minutes, budget, limit, now=None, *, defer=False):
        now = time.time() if now is None else now
        if self.pending_or_running(now) or any(a.position for a in self.accounts.values()):
            raise ValueError("Stop the comparison and wait for both positions to close first.")
        markets = self.plan(minutes, budget, limit)
        start = (int(now) // MARKET_SECONDS + 1) * MARKET_SECONDS
        previous = self.session
        spending = [(account.ledger.spent, account.session_id) for account in self.accounts.values()]
        self.session = dict(start=start, end=start + minutes * 60, markets=markets,
                            budget=budget, limit=limit, stopped_at=None,
                            history_start={n: len(a.history) for n, a in self.accounts.items()},
                            audits={n: new_audit(a) for n, a in self.accounts.items()},
                            slots={n: [] for n in STRATEGIES}, observed_slots=[],
                            decisions={n: {} for n in STRATEGIES})
        authorization = authorize(minutes, now)
        self.session["authorization_id"] = authorization["authorization_id"]
        if defer:
            self.session["window"] = authorization
        for account in self.accounts.values():
            account.ledger.spent = 0
            account.session_id = authorization["authorization_id"]
        try:
            self.persist()
        except OSError:
            self.session = previous
            for account, prior in zip(self.accounts.values(), spending):
                account.ledger.spent, account.session_id = prior
            raise

    def pending_or_running(self, now):
        if not self.session or self.session["stopped_at"] is not None:
            return False
        window=self.session.get("window")
        if window and window["phase"] != "active":
            return window["phase"] in ("initializing","ready")
        return now < self.session["end"]

    def advance_window(self, now, **inputs):
        if not self.session or self.session["stopped_at"] is not None or "window" not in self.session:
            return
        current=self.session["window"]
        updated=advance(current,now,**inputs)
        if updated is current:
            return
        previous=self.session
        self.session=dict(previous,window=updated)
        if updated["phase"]=="active":
            self.session.update(start=updated["start"],end=updated["end"])
        try:
            self.persist()
        except OSError:
            self.session=previous
            raise

    def stop(self, now=None):
        if not self.session:
            raise ValueError("No comparison session.")
        old = self.session["stopped_at"]
        if old is not None:
            return
        self.session["stopped_at"] = time.time() if now is None else now
        saved = {name: account.ledger.release_outstanding() for name, account in self.accounts.items()}
        try:
            self.persist()
        except OSError:
            self.session["stopped_at"] = old
            for name, account in self.accounts.items():
                account.ledger.restore_reservations(saved[name])
            raise

    def cycle(self, model, snapshot, *, settle_market, clock=time.time, execution=None, stop_entries=None):
        now = clock()
        if not self.session or not (self.pending_or_running(now) or any(a.position for a in self.accounts.values())):
            return
        session = self.session
        window=session.get("window")
        eligible_now = (not window or window["phase"]=="active") and self.pending_or_running(now) and session["start"] <= now
        settled = {}
        for account in self.accounts.values():
            remember_chart(account, snapshot, now)
            if account.position and now >= account.position["market_closes_at"]:
                ticker = account.position["ticker"]
                if ticker not in settled:
                    settled[ticker] = settle_market(ticker)
                if settled[ticker]:
                    apply_settlement(account, settled[ticker], now)
        slots = {}
        for market in snapshot.get("kalshi_markets", []):
            try:
                opened = timestamp(market["open_time"])
                closed = timestamp(market["close_time"])
                if session["start"] <= opened <= now < closed <= session["end"]:
                    slots[market["ticker"]] = (int((opened - session["start"]) // MARKET_SECONDS), closed)
            except (KeyError, ValueError, TypeError, AttributeError):
                continue
        available_accounts = [account for account in self.accounts.values()
                              if not account.position and account.ledger.cash > 0
                              and account.ledger.spent < session["limit"]]
        try:
            age = now - timestamp(snapshot["timestamp"])
            fresh = math.isfinite(age) and 0 <= age <= 10
        except (KeyError, ValueError, TypeError, AttributeError):
            fresh = False
        if eligible_now and fresh:
            session["observed_slots"] = sorted(set(session["observed_slots"]) | {value[0] for value in slots.values()})
        probabilities = {}
        if fresh and eligible_now and available_accounts and slots:
            candidates = dict(snapshot, kalshi_markets=[
                market for market in snapshot.get("kalshi_markets", []) if market.get("ticker") in slots
            ])
            excluded = set.intersection(*(account.traded for account in available_accounts))
            probabilities = live_probabilities(model, candidates, excluded, clock=clock)
        self.signal = None
        for market in snapshot.get("kalshi_markets", []):
            ticker = market.get("ticker")
            if fresh and eligible_now and ticker in slots:
                bid = finite_value(market.get("yes_bid"))
                ask = finite_value(market.get("yes_ask"))
                midpoint = (bid + ask) / 2 if bid is not None and ask is not None and 0 <= bid <= ask <= 1 else None
                p = finite_value(probabilities.get(ticker))
                binance = snapshot.get("binance", {})
                short = finite_value(binance.get("change_1m"))
                medium = finite_value(binance.get("change_5m"))
                self.signal = dict(ticker=ticker, probability=p, midpoint=midpoint,
                                   disagreement=abs(p - midpoint) if p is not None and midpoint is not None else None,
                                   momentum_1m=short, momentum_5m=medium,
                                   mixed_momentum=short * medium < 0 if short is not None and medium is not None else None,
                                   volatility_1m=finite_value(binance.get("volatility_1m")),
                                   yes_spread=finite_value(market.get("yes_spread_cents")),
                                   volume=finite_value(market.get("volume")),
                                   open_interest=finite_value(market.get("open_interest")))
                break
        execution = execution or paired_execution()
        execution = guarded_execution(execution, stop_entries,
                                      lambda: eligible_now and self.pending_or_running(clock())
                                      and fresh_snapshot(snapshot, clock()))
        decision_time = clock()
        decisions = session.setdefault("decisions", {n: {} for n in STRATEGIES})
        for name, account in self.accounts.items():
            eligible = {ticker: p for ticker, p in probabilities.items()
                        if ticker in slots and slots[ticker][0] not in session["slots"][name]}
            account.active = eligible_now and self.pending_or_running(decision_time)
            had_position = account.position is not None
            evaluation = {}
            result = apply_snapshot(account, snapshot, eligible, decision_time, session["budget"], session["limit"],
                                    execution=execution, allow_fallback=name == "every_market", audit=evaluation)
            if not had_position and account.position:
                slot, closes_at = slots[account.position["ticker"]]
                account.position.update(market_closes_at=closes_at, slot=slot, entry_observed_at=decision_time)
                session["slots"][name].append(slot)
            if account.active:
                for ticker, (slot, _) in slots.items():
                    if slot in session["slots"][name]:
                        continue
                    reason = evaluation.get(ticker, {}).get("reason")
                    if not reason:
                        if result in ("stale_snapshot", "invalid_snapshot"):
                            reason = result
                        elif had_position:
                            reason = "previous_position_still_open"
                        elif account.ledger.cash <= 0 or account.ledger.spent >= session["limit"]:
                            reason = "budget_or_cash_exhausted"
                        else:
                            reason = "model_prediction_unavailable"
                    slot_audit = decisions[name].setdefault(str(slot), {"ticker": ticker, "reasons": {}})
                    slot_audit["last_reason"] = reason
                    reasons = slot_audit["reasons"]
                    reasons[reason] = reasons.get(reason, 0) + 1
        for name, account in self.accounts.items():
            remember_equity(account, snapshot, decision_time)
            observe(session.get("audits",{}).get(name),account,window,snapshot,decision_time)
        self.persist()

    def audit_report(self, strategy, now):
        session=self.session
        if not session or not session.get("window"):
            return None
        stopped=session["stopped_at"]
        window=session["window"]
        if stopped is not None:
            window=dict(window,phase="failed" if session.get("failure") else "stopped")
        return session_report(strategy,self.accounts[strategy],window,session.get("audits",{}).get(strategy),
                              now,decisions=session.get("decisions",{}).get(strategy,{}),stopped_at=stopped)

    def report(self, now=None, *, compact=False):
        now = time.time() if now is None else now
        if not self.session:
            return None
        s = self.session
        cutoff = min(now, s["end"], s["stopped_at"] if s["stopped_at"] is not None else s["end"])
        window=s.get("window")
        elapsed = 0 if window and window["start"] is None else max(0, int((cutoff - s["start"]) // MARKET_SECONDS))
        status = ("stopped" if s["stopped_at"] is not None else "complete" if now >= s["end"]
                  else "scheduled" if now < s["start"] else "running")
        report = dict(status="failed" if s.get("failure") else status, authorization_id=s.get("authorization_id"), start=s["start"], end=s["end"], markets=s["markets"],
                      remaining_seconds=max(0, int(s["end"] - max(now, s["start"]))) if self.pending_or_running(now) else 0,
                      accounts={}, observed=len(s["observed_slots"]), signal=self.signal if status == "running" else None)
        if window:
            view=clock_status(dict(window,phase="failed" if s.get("failure") else "stopped") if s["stopped_at"] is not None else window,now,
                        any(a.position for a in self.accounts.values()))
            report["clock"]=view
            report.update(start=window["start"],end=window["end"])
            report["remaining_seconds"]=view["remaining"]
            report["status"]={"initializing":"initializing","ready":"scheduled","active":"running",
                              "finished":"complete","stopping":"stopped","failed":"failed","stopped":"stopped"}[view["phase"]]
        for name, engine in self.accounts.items():
            trades = engine.history[s["history_start"][name]:]
            net = sum(trade["net"] for trade in trades)
            slots_traded = s["slots"][name]
            lower = sum(bool(trade.get("lower_confidence")) for trade in trades)
            wins = sum(trade["net"] > 0 for trade in trades)
            losses = sum(trade["net"] < 0 for trade in trades)
            report["accounts"][name] = dict(
                traded=len(slots_traded), completed=len(trades), skipped=elapsed - sum(slot < elapsed for slot in slots_traded),
                participation=round(100 * len(slots_traded) / s["markets"], 1),
                standard=len(trades) - lower, lower_confidence=lower, wins=wins, losses=losses, net=net,
                lower_confidence_net=sum(trade["net"] for trade in trades if trade.get("lower_confidence")),
                standard_net=sum(trade["net"] for trade in trades if not trade.get("lower_confidence")),
                average_per_market=round(net / elapsed) if elapsed else None,
                remaining_budget=max(0, min(engine.ledger.cash, s["limit"] - engine.ledger.spent)),
                position=compact_trade(engine.position) if compact and engine.position else engine.position, cash=engine.ledger.cash, spent=engine.ledger.spent,
                skip_audit=[
                    dict(slot=slot, **s.get("decisions", {}).get(name, {}).get(str(slot), {
                        "ticker": None, "last_reason": "no_market_observed", "reasons": {},
                    })) for slot in range(max(0, elapsed - 8) if compact else 0, elapsed) if slot not in slots_traded
                ],
            )
        return report
