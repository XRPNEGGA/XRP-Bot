"""Inspect a bounded UTC interval of raw recorder observations read-only."""
import argparse
from collections import Counter, defaultdict
from contextlib import closing
import json
from pathlib import Path
import sqlite3

from prospective.journal import epoch_ms
from prospective.model import book_top

WINDOW = 900_000
DAY = 86_400_000


def audit(path, start, end):
    if not 0 < start < end or start % WINDOW or end % WINDOW:
        raise ValueError("Use positive UTC quarter-hour boundaries")
    daily = defaultdict(Counter)
    windows = defaultdict(set)
    discovered = defaultdict(set)
    book_tickers = defaultdict(set)
    seen = set()
    last_receipt = 0
    with closing(sqlite3.connect(path.resolve().as_uri()+"?mode=ro",uri=True)) as db:
        records = db.execute(
            """SELECT kind,ticker,source_ms,receipt_ms,payload FROM events
               WHERE receipt_ms>=? AND receipt_ms<? ORDER BY id""", (start,end))
        for kind,ticker,source,receipt,raw in records:
            counts = daily[receipt//DAY]
            counts[kind+"_rows"] += 1
            if receipt < last_receipt:
                counts["receipt_out_of_order"] += 1
                counts[kind+"_receipt_out_of_order"] += 1
            last_receipt = max(last_receipt,receipt)
            if source is not None and (type(source) is not int or not 0 < source <= receipt):
                counts["invalid_source_time"] += 1
                continue
            payload = json.loads(raw)
            slot = receipt//WINDOW
            if kind == "discovery":
                for market in payload.get("markets",[]):
                    try:
                        opened, close = epoch_ms(market["open_time"]), epoch_ms(market["close_time"])
                        if close-opened == WINDOW and opened <= receipt < close:
                            discovered[slot].add(market["ticker"])
                    except (KeyError, ValueError, TypeError, AttributeError):
                        counts["invalid_market_window"] += 1
            if kind == "xrp":
                if source is None or receipt-source > 5000:
                    counts["stale_or_missing_spot_time"] += 1
                else:
                    windows["xrp"].add(receipt//1000)
            if kind != "book":
                continue
            request = payload.get("request_ms")
            if (type(request) is not int or request//WINDOW != slot or
                    not 0 <= receipt-request <= 2500 or source is not None and source < request):
                counts["stale_or_misaligned_book"] += 1
                continue
            if book_top(payload) is None:
                counts["unusable_book"] += 1
                continue
            if (ticker,request) in seen:
                counts["duplicate_book_request"] += 1
                continue
            seen.add((ticker,request))
            windows["book"].add(receipt//1000)
            book_tickers[slot].add(ticker)
    missing = []
    for opened in range(start,end,WINDOW):
        slot = opened//WINDOW
        day = daily[opened//DAY]
        day["expected_windows"] += 1
        if book_tickers[slot]:
            day["windows_with_book"] += 1
        else:
            missing.append(opened)
        if discovered[slot]:
            day["windows_discovered"] += 1
        elif book_tickers[slot]:
            day["windows_with_book_without_discovery"] += 1
    for feed,seconds in windows.items():
        for second in seconds:
            daily[second//86400][feed+"_observed_seconds"] += 1
    return dict(start_ms=start,end_ms=end,missing_book_window_starts_ms=missing,
                daily={day:dict(counts) for day,counts in daily.items()})


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("journal", type=Path)
    parser.add_argument("start")
    parser.add_argument("end")
    args = parser.parse_args()
    print(json.dumps(audit(args.journal,epoch_ms(args.start),epoch_ms(args.end)),indent=2,sort_keys=True))


if __name__ == "__main__":
    main()
