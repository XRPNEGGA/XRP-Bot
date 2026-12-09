"""Optional paper-only worker loop."""
import logging
import time
import requests
from demo_live import run_cycle
from demo_execution import simulate_fill
from demo_market import apply_settlement
from demo_store import save
from demo_model import PaperProbabilityModel
from market_analysis import get_market_snapshot, KALSHI_BASE_URL

def run_paper(service, history_provider):
    model=PaperProbabilityModel()
    last_fit=0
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
                e=service.engine
                if e.position:
                    ticker=e.position["ticker"]
                    r=requests.get(KALSHI_BASE_URL+"/markets/"+ticker,timeout=5)
                    r.raise_for_status()
                    apply_settlement(e,r.json()["market"])
                run_cycle(e,model,snapshot,service.budget,service.limit,execution=simulate_fill)
                save(e,service.path)
                service.snapshot = snapshot
        except Exception:
            logging.exception("Paper cycle failed; disabling new entries")
            with service.lock:
                service.engine.active=False
                service.snapshot = None
        time.sleep(2)
