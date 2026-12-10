"""Local, synthetic history sizing benchmark. From repository root, run
python -m validation.history_performance OUTPUT_DIRECTORY.
"""
import json
from pathlib import Path
import statistics
import sys
from tempfile import TemporaryDirectory
import time

from demo_service import PaperService
from demo_store import save, save_json


def dumps(value):
    return json.dumps(value, allow_nan=False)


def measure(callback, rounds=7):
    times = []
    for _ in range(rounds):
        start = time.perf_counter()
        payload = dumps(callback())
        times.append((time.perf_counter()-start)*1000)
    return payload, round(statistics.median(times), 3)


def fixture(service, count):
    now = int(time.time())
    for ordinal in range(count):
        engine = list(service.paper_accounts().values())[ordinal % 3]
        stamp = now-60-(count-ordinal)*60
        ticker = f"FIXTURE-{ordinal:06}"
        engine.ledger.entries.extend((("debit", 205, 7), ("credit", 212, 0)))
        engine.history.append(dict(ticker=ticker, side="YES", quantity=5, cost=212, entry=41,
                                   entry_fee=7, exit_fee=0, proceeds=212, exit_price=42,
                                   entry_observed_at=stamp-600, exit_observed_at=stamp,
                                   net=0, reason="target", session_id="fixture"))
        if ordinal >= count-72:
            engine.history[-1]["chart"] = [dict(time=(stamp-600+10*i)*1000,bid=38+i%4,ask=42+i%4)
                                           for i in range(55)]


def run(directory):
    directory.mkdir(parents=True, exist_ok=True)
    rows = []
    for count in (100, 1000, 9000, 30000):
        with TemporaryDirectory() as temp:
            path = Path(temp)/"paper.json"
            service = PaperService(path, "x"*32)
            fixture(service, count)
            save(service.engine, path)
            service.experiment.persist()
            start = time.perf_counter()
            service.sync_history()
            index_ms = round((time.perf_counter()-start)*1000, 2)
            state, state_ms = measure(service.state)
            history, history_ms = measure(lambda: service.history_response(
                "/paper-history", {"account":["baseline"], "kind":["closed"]}))
            filtered, filter_ms = measure(lambda: service.history_response(
                "/paper-history", {"account":["baseline"], "kind":["all"], "activity":["purchase"]}))
            record = json.loads(history)["rows"][0]["record_id"]
            chart, chart_ms = measure(lambda: service.history_response(
                "/paper-chart", {"account":["baseline"], "record":[str(record)]}))
            storage = path.stat().st_size + service.experiment.path.stat().st_size
            index = Path(service.history_index.path).stat().st_size
            result = dict(total_trades=count, poll_bytes=len(state.encode()), poll_ms=state_ms,
                          page_bytes=len(history.encode()), page_ms=history_ms,
                          filter_bytes=len(filtered.encode()), filter_ms=filter_ms,
                          chart_bytes=len(chart.encode()), chart_ms=chart_ms,
                          index_build_ms=index_ms, index_bytes=index, checkpoints_bytes=storage,
                          poll_mb_per_hour=round(len(state.encode())*1800/1e6, 3))
            rows.append(result)
            save_json(dict(state=json.loads(state), history=json.loads(history),
                           filtered=json.loads(filtered), chart=json.loads(chart)), directory/f"{count}.json")
    print(json.dumps(rows, indent=2))


if __name__ == "__main__":
    run(Path(sys.argv[1]))
