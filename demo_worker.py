"""Optional paper-only worker loop."""
import logging
import sqlite3
import time
import requests
from demo_live import run_cycle
from demo_execution import fetch_fill_book, guarded_execution, simulate_fill
from demo_market import apply_settlement, timestamp
from session_clock import fresh_snapshot
from demo_store import save
from portfolio import remember_chart, remember_equity
from paper_session_report import observe
from demo_model import PaperProbabilityModel
from market_analysis import get_market_snapshot, KALSHI_BASE_URL

def settlement_market(ticker):
    response = requests.get(KALSHI_BASE_URL+"/markets/"+ticker, timeout=5)
    response.raise_for_status()
    return response.json()["market"]


def run_paper(service, history_provider):
    model=None
    last_fit=0
    depth = {}
    next_fit = 0
    while True:
        try:
            now=time.time()
            with service.lock:
                service.persist_failure()
                service.advance_windows(now)
                entries = service.wants_entries()
                positions = service.has_positions()
                service.wake.clear()
                if not entries and not positions:
                    service.set_phase("standby")
                    service.snapshot = None
            if not entries and not positions:
                model = None
                depth.clear()
                last_fit = next_fit = 0
                cancel = getattr(history_provider, "cancel", None)
                if cancel:
                    cancel()
                service.wake.wait()
                continue
            if entries and model is None:
                model = PaperProbabilityModel()
            elif not entries and model is not None:
                model = None
                last_fit = next_fit = 0
                cancel = getattr(history_provider, "cancel", None)
                if cancel:
                    cancel()
            if entries and now >= next_fit and (not last_fit or now-last_fit > 3600):
                service.set_phase("loading_history")
                rows = history_provider()
                if rows and model.fit(rows, now):
                    last_fit = now
                next_fit = now + (60 if rows else 2)
            if entries and not positions and not last_fit and getattr(history_provider, "requires_fit", False):
                service.set_phase("error" if getattr(history_provider, "failed", False) else "loading_history")
                service.wake.wait(timeout=2)
                continue
            service.set_phase("connecting")
            snapshot=get_market_snapshot()
            now = time.time()
            with service.lock:
                open_tickers = {a.position["ticker"] for a in (service.engine, *service.experiment.accounts.values()) if a.position}
            for market in snapshot.get("kalshi_markets", []):
                ticker = market.get("ticker")
                if ticker in open_tickers and now - depth.get(ticker, (0, None))[0] >= 4:
                    closes = timestamp(market["close_time"])
                    if now < closes:
                        book = fetch_fill_book(ticker, closes, delay=0)
                        depth[ticker] = (time.time(), book)
            depth = {ticker: entry for ticker, entry in depth.items() if ticker in open_tickers}
            snapshot["paper_depth"] = depth
            with service.lock:
                service.advance_windows(now,model_ready=bool(last_fit),snapshot=snapshot)
                e=service.engine
                interested = service.wants_entries()
                service.set_phase("analyzing" if interested else "stopping")
                remember_chart(e, snapshot, time.time())
                if e.position and now >= e.position.get("market_closes_at", 0):
                    ticker=e.position["ticker"]
                    apply_settlement(e,settlement_market(ticker),now)
                baseline = (e.service_config or {}).get("window")
                usable = snapshot
                if baseline and e.active and not e.position:
                    usable = dict(snapshot,kalshi_markets=[m for m in snapshot.get("kalshi_markets",[])
                                 if baseline["start"] <= timestamp(m["open_time"]) < baseline["end"]])
                def baseline_permitted():
                    clock = time.time()
                    return (e.active and (not baseline or baseline["phase"]=="active" and clock<baseline["end"])
                            and fresh_snapshot(snapshot, clock))
                held_before=bool(e.position)
                result=run_cycle(e,model,usable,service.budget,service.limit,
                                 execution=guarded_execution(simulate_fill, service.stop_baseline, baseline_permitted))
                if e.active:
                    reason=("position_already_open" if held_before else
                            "no_qualifying_signal_or_executable_fill" if result=="processed" else
                            "no_eligible_prediction")
                else:
                    reason=None
                observe((e.service_config or {}).get("audit"),e,baseline,snapshot,time.time(),reason)
                remember_equity(e, snapshot, time.time())
                save(e,service.path)
                service.snapshot = snapshot
                experiment = service.experiment
                try:
                    experiment.cycle(model, snapshot, settle_market=settlement_market, stop_entries=service.stop_comparison)
                except requests.RequestException:
                    logging.warning("Paper comparison market connection interrupted")
                    # Recover the atomic experiment checkpoint before any further entries.
                    service.experiment = type(experiment)(service.path)
                    raise
                if e.active and min(service.limit-e.ledger.spent, e.ledger.available) < 2:
                    e.active = False
                    e.ledger.release_outstanding()
                    if e.service_config:
                        e.service_config["active"] = False
                        if baseline:
                            baseline.update(phase="finished",finished_at=now,stopped_at=now)
                    save(e, service.path)
                trial = service.experiment
                if trial.pending_or_running(now) and all(
                    min(trial.session["limit"]-a.ledger.spent, a.ledger.available) < 2
                    for a in trial.accounts.values()
                ):
                    trial.stop(now)
                open_positions = [a.position for a in service.paper_accounts().values() if a.position]
                if open_positions and not service.wants_entries():
                    due = all(now >= p.get("market_closes_at", float("inf")) for p in open_positions)
                    service.set_phase("settlement" if due else "stopping")
                elif open_positions:
                    service.set_phase("managing")
                elif service.wants_entries():
                    service.set_phase("active" if last_fit else "error" if getattr(history_provider, "failed", False) else "loading_history")
                else:
                    service.set_phase("stopping")
                try:
                    service.sync_history()
                except (OSError, sqlite3.Error):
                    logging.exception("Paper history index could not be updated")
        except requests.RequestException:
            logging.warning("Paper market connection interrupted")
            with service.lock:
                service.snapshot = None
                service.set_phase("connection_interrupted")
        except Exception:
            logging.exception("Paper cycle failed; disabling new entries")
            with service.lock:
                try:
                    service.fail_authorizations()
                except OSError:
                    logging.exception("Could not persist the paper halt; entries remain blocked in memory")
        time.sleep(2)
