"""Local lifecycle resource sample with simulated market I/O and real loopback polls."""
from datetime import datetime, timezone
import json
from pathlib import Path
import tempfile
import threading
import time
from unittest.mock import patch

import requests
import os

import demo_worker
from demo_service import PaperService
from demo_store import save


def resident_bytes():
    return int(Path("/proc/self/statm").read_text().split()[1])*os.sysconf("SC_PAGE_SIZE")


def run(path):
    service = PaperService(path, "x"*32)
    events = dict(market=0, settlement=0, writes=0, model=0)
    emit_settlement = threading.Event()

    def capture():
        events["market"] += 1
        return {"timestamp":datetime.now(timezone.utc).isoformat(),"kalshi_markets":[]}

    def settle(ticker):
        events["settlement"] += 1
        return {"ticker":ticker,"status":"finalized","result":"yes"} if emit_settlement.is_set() else {}

    def persist(*args):
        events["writes"] += 1
        return save(*args)

    class FixtureModel:
        def __init__(self):
            events["model"] += 1

        def fit(self, rows, now):
            return True

    def wait_phase(phase, timeout=5):
        start = time.monotonic()
        deadline = start + timeout
        while service.phase != phase:
            if time.monotonic() >= deadline:
                raise RuntimeError(f"Expected {phase}, got {service.phase}")
            time.sleep(.01)
        return round((time.monotonic()-start)*1000, 1)

    server = service.server(0)
    threading.Thread(target=server.serve_forever, daemon=True).start()
    base = f"http://127.0.0.1:{server.server_port}"
    token = {"Authorization":"Bearer "+"x"*32}
    measurements = []

    def measure(name, route=None, polls=0, market_view=False):
        start = time.monotonic()
        cpu = time.process_time()
        count = events.copy()
        transferred = 0
        before = sum(file.stat().st_size for file in path.parent.iterdir())
        if route:
            for _ in range(polls):
                req = requests.get(base+route,headers=token,timeout=4)
                req.raise_for_status()
                transferred += len(req.content)
                time.sleep(.3)
        time.sleep(max(0,2.15-(time.monotonic()-start)))
        elapsed = time.monotonic()-start
        measurements.append(dict(state=name, seconds=round(elapsed,2),
            cpu_percent=round((time.process_time()-cpu)*100/elapsed,2), rss_mb=round(resident_bytes()/1e6,2),
            loopback_requests=polls, loopback_body_bytes=transferred, fixture_market_views=int(market_view),
            worker_calls={key:events[key]-count[key] for key in events},
            storage_growth_bytes=sum(file.stat().st_size for file in path.parent.iterdir())-before))

    with (patch("demo_worker.get_market_snapshot",side_effect=capture),
          patch("demo_worker.PaperProbabilityModel",FixtureModel),
          patch("demo_worker.settlement_market",side_effect=settle),
          patch("demo_worker.save",side_effect=persist)):
        threading.Thread(target=demo_worker.run_paper,args=(service,lambda:[{}]),daemon=True).start()
        measure("standby closed")
        measure("standby dashboard", "/state", 2)
        measure("standby history","/paper-history?account=baseline&kind=all",1)
        measure("standby Markets","/state",2,market_view=True)
        service.control({"active":True,"budget":500,"limit":500})
        activation_ms=wait_phase("active")
        measure("active paper","/state",2)
        with service.lock:
            service.engine.step("FIXTURE",.9,{"YES":(30,31)},500,500,0,100)
            save(service.engine,path)
        service.control({"active":False})
        wait_phase("stopping")
        measure("stopping, position unresolved","/state",2)
        emit_settlement.set()
        shutdown_ms=wait_phase("standby",6)
        measure("standby after settlement","/state",2)
        cycles=[]
        for _ in range(2):
            service.control({"active":True,"budget":500,"limit":500})
            a=wait_phase("active")
            service.control({"active":False})
            cycles.append([a,wait_phase("standby")])
        server.shutdown()
    return dict(samples=measurements, fixture_activation_ms=activation_ms,
                settlement_to_standby_ms=shutdown_ms, repeat_activate_stop_ms=cycles)


if __name__ == "__main__":
    with tempfile.TemporaryDirectory() as folder:
        print(json.dumps(run(Path(folder)/"paper.json"), indent=2))
