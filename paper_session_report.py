"""Paper-only audit snapshots. Monetary fields are integer cents."""
import json
from pathlib import Path
import re

from demo_store import save_json
from portfolio import mark
from session_clock import MARKET_SECONDS, fresh_snapshot, status
from demo_market import timestamp

STRATEGY_VERSION = "54b254a"
EXECUTION = {
    "venue": "public Kalshi REST order book depth",
    "entry_delay_seconds": 1,
    "displayed_top_depth_fraction": 0.5,
    "partial_entries": True,
    "partial_exits": False,
    "slippage": "later executable price subject to original limit; no fixed price penalty",
    "fees": "existing estimated quadratic taker fee, rounded up to cents",
    "queue_priority_modeled": False,
}


def new_audit(engine):
    return dict(starting_cash_cents=engine.ledger.cash, peak_equity_cents=engine.ledger.cash,
                drawdown_cents=0, equity_marks=0, observed={}, strategy_version=STRATEGY_VERSION)


def observe(audit, engine, window, snapshot, now, reason=None):
    if audit is None:
        return
    value = mark(engine,snapshot,now)
    if value is not None:
        equity = engine.ledger.cash+value
        audit["equity_marks"] += 1
        audit["peak_equity_cents"] = max(equity,audit["peak_equity_cents"])
        audit["drawdown_cents"] = max(audit["drawdown_cents"],audit["peak_equity_cents"]-equity)
    if not reason or not window or window["phase"]!="active" or not fresh_snapshot(snapshot,now):
        return
    for market in snapshot.get("kalshi_markets", ()):
        try:
            opened,closed=(timestamp(market[key]) for key in ("open_time","close_time"))
            ticker=market["ticker"]
            if (not window["start"]<=opened<=now<closed<=window["end"] or
                    closed-opened!=MARKET_SECONDS or (opened-window["start"])%MARKET_SECONDS):
                continue
        except (KeyError, ValueError, TypeError, AttributeError):
            continue
        slot=str(int((opened-window["start"])//MARKET_SECONDS))
        row=audit["observed"].setdefault(slot,dict(ticker=ticker,reasons={}))
        row["last_reason"]=reason
        row["reasons"][reason]=row["reasons"].get(reason,0)+1


def session_report(strategy, engine, window, audit, now, *, decisions=None, stopped_at=None):
    if not window:
        return None
    audit = audit or {}
    trades = [dict(row, prediction_confidence="lower" if row.get("lower_confidence") else
                   "uncalibrated" if row.get("predicted_probability") is not None else None)
              for row in engine.history if row.get("session_id")==window["authorization_id"]]
    for row in trades:
        row.pop("chart", None)
        row.setdefault("settlement_outcome",None)
    net=sum(row["net"] for row in trades)
    start=audit.get("starting_cash_cents")
    held=engine.position if engine.position and engine.position.get("session_id")==window["authorization_id"] else None
    phase=status(window,now,bool(held))["phase"]
    terminal=phase in ("finished","stopped","failed") and not held
    entered={row["ticker"] for row in trades}
    if held:
        entered.add(held["ticker"])
    start_time=window["start"]
    stop=min(now,window["end"] or now,stopped_at or now)
    elapsed=max(0,int((stop-start_time)//MARKET_SECONDS)) if start_time is not None else 0
    observed=decisions if decisions is not None else audit.get("observed",{})
    entered_slots={str(row["slot"]) for row in (*trades,*([held] if held else [])) if type(row.get("slot")) is int}
    if start_time is not None:
        entered_slots.update(str(int((row["entry_observed_at"]-start_time)//MARKET_SECONDS))
                             for row in (*trades,*([held] if held else []))
                             if row.get("entry_observed_at") is not None and row["entry_observed_at"]>=start_time)
    skips=[]
    for slot in range(elapsed):
        info=observed.get(str(slot),{})
        if str(slot) not in entered_slots and info.get("ticker") not in entered:
            skips.append(dict(slot=slot, ticker=info.get("ticker"), reasons=info.get("reasons",{}),
                              last_reason=info.get("last_reason") or "no_market_observed"))
    by_position={}
    for row in trades:
        key=(row["ticker"],row.get("entry_observed_at"))
        total=by_position.get(key,0)+row["net"]
        by_position[key]=total
    if held:
        by_position.pop((held["ticker"],held.get("entry_observed_at")),None)
    results=list(by_position.values())
    return dict(session_id=window["authorization_id"],strategy=strategy,strategy_version=audit.get("strategy_version"),
                phase=phase,authorized_at=window.get("authorized_at"),start=start_time,scheduled_end=window["end"],
                starting_cash_cents=start,current_cash_cents=engine.ledger.cash,
                ending_cash_cents=engine.ledger.cash if terminal else None,
                starting_spent_cents=audit.get("starting_spent_cents",0) if audit else None,
                total_spent_cents=sum(row["cost"] for row in trades)+(held["cost"] if held else 0),
                realized_net_cents=net,return_percent=100*net/start if terminal and start else None,
                completed_trades=len(results),
                win_rate_percent=100*sum(result>0 for result in results)/len(results) if results else None,
                largest_win_cents=max((r for r in results if r>0),default=None),
                largest_loss_cents=min((r for r in results if r<0),default=None),
                observed_max_drawdown_cents=audit.get("drawdown_cents") if audit.get("equity_marks") else None,
                equity_marks=audit.get("equity_marks",0),
                market_participation_percent=100*len(entered)/(window["duration"]//MARKET_SECONDS),
                planned_markets=window["duration"]//MARKET_SECONDS,elapsed_market_windows=elapsed,
                fees_cents=sum(row["entry_fee"]+row["exit_fee"] for row in trades)+(held["entry_fee"] if held else 0),
                execution=EXECUTION,open_position={k:v for k,v in held.items() if k!="chart"} if held else None,
                trades=trades,skipped=skips)


class SessionReports:
    def __init__(self,path):
        self.path=Path(str(path)+".session-reports")

    def file(self, strategy, session_id):
        if strategy not in ("baseline","every_market","selective") or not re.fullmatch(r"[0-9a-f]{32}",session_id):
            raise ValueError("Invalid paper session identity")
        return self.path/f"{strategy}-{session_id}.json"

    def archive(self, report):
        if report:
            save_json(report,self.file(report["strategy"],report["session_id"]))

    def read(self, strategy, session_id):
        path=self.file(strategy,session_id)
        return json.loads(path.read_text()) if path.is_file() else None

    def inventory(self):
        if not self.path.is_dir():
            return []
        return [dict(strategy=path.stem.rsplit("-",1)[0],session_id=path.stem.rsplit("-",1)[1])
                for path in sorted(self.path.glob("*.json"))]
