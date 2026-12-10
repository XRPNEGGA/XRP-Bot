"""Optional paper-only worker loop."""
import logging
import sqlite3
import time
import requests
from demo_live import run_cycle
from demo_execution import fetch_fill_book, simulate_fill
from demo_market import apply_settlement, timestamp
from demo_store import save
from portfolio import remember_chart, remember_equity
from demo_model import PaperProbabilityModel
from market_analysis import get_market_snapshot, KALSHI_BASE_URL

def settlement_market(ticker):
    response = requests.get(KALSHI_BASE_URL+"/markets/"+ticker, timeout=5)
    response.raise_for_status()
    return response.json()["market"]


def run_paper(service, history_provider):
    model=PaperProbabilityModel()
    last_fit=0
    depth = {}
    while True:
        try:
            now=time.time()
            if now-last_fit>3600:
                rows=history_provider()
                if rows:
                    model.fit(rows,now)
                    last_fit=now
            snapshot=get_market_snapshot()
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
                e=service.engine
                remember_chart(e, snapshot, time.time())
                if e.position:
                    ticker=e.position["ticker"]
                    apply_settlement(e,settlement_market(ticker),now)
                run_cycle(e,model,snapshot,service.budget,service.limit,execution=simulate_fill)
                remember_equity(e, snapshot, time.time())
                save(e,service.path)
                service.snapshot = snapshot
                experiment = service.experiment
                try:
                    experiment.cycle(model, snapshot, settle_market=settlement_market)
                except (OSError, ValueError, KeyError, requests.RequestException):
                    logging.exception("Paper comparison could not process this market update")
                    # Recover the atomic experiment checkpoint before any further entries.
                    service.experiment = type(experiment)(service.path)
                try:
                    service.sync_history()
                except (OSError, sqlite3.Error):
                    logging.exception("Paper history index could not be updated")
        except Exception:
            logging.exception("Paper cycle failed; disabling new entries")
            with service.lock:
                service.engine.active=False
                if service.engine.service_config:
                    service.engine.service_config["active"] = False
                    try:
                        save(service.engine, service.path)
                    except OSError:
                        logging.error("Paper worker could not persist inactive state")
                service.snapshot = None
        time.sleep(2)
