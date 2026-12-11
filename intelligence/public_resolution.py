"""Collect a bounded, reproducible sample of free higher-resolution public data."""
import argparse
from bisect import bisect_left
from collections import Counter
from datetime import datetime, timezone
import gzip
import json
from pathlib import Path
import time

import requests

from intelligence.data import load_cache
from intelligence.study import canonical

KALSHI = "https://external-api.kalshi.com/trade-api/v2"
BINANCE = "https://data-api.binance.vision/api/v3"


def public_get(session, url, params=None):
    for attempt in range(3):
        response = session.get(url, params=params, timeout=12, allow_redirects=False)
        if response.status_code != 429:
            response.raise_for_status()
            return response.json()
        time.sleep(min(10, 2**attempt))
    response.raise_for_status()


def microseconds(value):
    stamp = datetime.fromisoformat(value.replace("Z", "+00:00"))
    if stamp.tzinfo is None:
        raise ValueError("Timezone required")
    delta=stamp-datetime(1970,1,1,tzinfo=timezone.utc)
    return (delta.days*86400+delta.seconds)*1_000_000+delta.microseconds


def align(trades, candles, opened, closed):
    """Attach the latest strictly earlier, fully closed second within two seconds."""
    spot = {}
    for candle in candles:
        if (type(candle[0]) is int and type(candle[6]) is int and candle[6]-candle[0]==999
                and opened*1000<=candle[0]<candle[6]<closed*1000):
            spot[(candle[6]+1)*1000] = candle[4]
    available = sorted(spot)
    seen = set()
    output = []
    counts = Counter()
    for trade in trades:
        try:
            trade_id = trade["trade_id"]
            when = microseconds(trade["created_time"])
            if not isinstance(trade_id,str) or not trade_id or not opened*1_000_000<=when<closed*1_000_000:
                raise ValueError("Invalid trade")
        except (KeyError, TypeError, ValueError, AttributeError):
            counts["invalid_trade"] += 1
            continue
        if trade_id in seen:
            counts["duplicate_trade"] += 1
            continue
        seen.add(trade_id)
        counts["fractional_second_trades"] += when%1_000_000 != 0
        prior = bisect_left(available,when)-1
        if prior<0 or when-available[prior]>2_000_000:
            counts["unmatched_trade"] += 1
            continue
        output.append(dict(trade_id=trade_id,trade_us=when,spot_available_us=available[prior],
                           spot_close=spot[available[prior]],yes_price_dollars=trade.get("yes_price_dollars"),
                           no_price_dollars=trade.get("no_price_dollars")))
    counts.update(spot_seconds=len(spot), aligned_trades=len(output))
    return output, dict(counts)


def align_spot_trades(trades, spot, opened, closed):
    """Join event-time prints with a strict inequality at native timestamps."""
    observations=sorted((row["T"]*1000,row["a"],row["p"]) for row in spot)
    times=[row[0] for row in observations]
    seen=set()
    output=[]
    for row in trades:
        try:
            trade_id=row["trade_id"]
            when=microseconds(row["created_time"])
            if trade_id in seen or not opened*1_000_000<=when<closed*1_000_000:
                continue
        except (KeyError, TypeError, ValueError, AttributeError):
            continue
        seen.add(trade_id)
        index=bisect_left(times,when)-1
        if index>=0 and when-times[index]<=2_000_000:
            source,spot_id,price=observations[index]
            output.append(dict(trade_id=trade_id,trade_us=when,spot_trade_id=spot_id,spot_trade_us=source,
                               spot_price=price,yes_price_dollars=row.get("yes_price_dollars"),
                               no_price_dollars=row.get("no_price_dollars")))
    return output


def spot_trades(session, opened, closed, pages):
    """Record native millisecond Binance prints in the requested window."""
    start,end=int(opened*1000),int(closed*1000)
    cursor=None
    rows=[]
    for _ in range(pages):
        time.sleep(.5)
        params={"symbol":"XRPUSDT","limit":1000}
        params.update({"fromId":cursor} if cursor is not None else {"startTime":start,"endTime":end-1})
        payload=public_get(session,BINANCE+"/aggTrades",params)
        if not isinstance(payload,list):
            raise ValueError("Malformed spot trade response")
        if not payload:
            return rows,False
        rows.extend(row for row in payload if start<=row["T"]<end)
        if payload[-1]["T"]>=end or len(payload)<1000:
            return rows,False
        next_cursor=payload[-1]["a"]+1
        if cursor is not None and next_cursor<=cursor:
            raise ValueError("Non-advancing spot trade ID")
        cursor=next_cursor
    return rows,True


def capture(session, market, trade_cutoff, pages):
    ticker, opened, closed = (market[k] for k in ("ticker","opened","close"))
    archive = closed < trade_cutoff
    url = KALSHI+("/historical/trades" if archive else "/markets/trades")
    trades, cursor, seen = [], None, set()
    errors = {}
    try:
        for _ in range(pages):
            time.sleep(.5)
            payload = public_get(session,url,dict(ticker=ticker,min_ts=int(opened),max_ts=int(closed),limit=1000,
                                                  **({"cursor":cursor} if cursor else {})))
            trades.extend(t for t in payload["trades"] if t.get("ticker")==ticker)
            cursor = payload.get("cursor")
            if not cursor:
                break
            if cursor in seen:
                raise ValueError("Repeated trade cursor")
            seen.add(cursor)
    except (requests.RequestException, KeyError, ValueError) as exc:
        errors["trades"] = type(exc).__name__
    try:
        candles = public_get(session,BINANCE+"/klines",{"symbol":"XRPUSDT","interval":"1s",
                    "startTime":int(opened*1000),"endTime":int(closed*1000)-1,"limit":1000})
    except (requests.RequestException, KeyError, ValueError) as exc:
        candles = []
        errors["spot"] = type(exc).__name__
    native_spot=[]
    more_spot=None
    try:
        native_spot,more_spot=spot_trades(session,opened,closed,pages)
    except (requests.RequestException, KeyError, ValueError, TypeError) as exc:
        errors["spot_trades"]=type(exc).__name__
    paired, counts = align(trades,candles,opened,closed)
    aligned_spot=align_spot_trades(trades,native_spot,opened,closed)
    return dict(ticker=ticker,opened=opened,close=closed,settlement_yes=market["label"],
                official_result_available=market["resolved"],trade_route=url,more_trades=bool(cursor),
                returned_trades=len(trades),errors=errors,counts=counts,raw_trades=trades,
                spot_trade_count=len(native_spot), more_spot_trades=more_spot,
                native_matches=len(aligned_spot),raw_spot_trades=native_spot,raw_spot_candles=candles,
                aligned=paired,aligned_spot_trades=aligned_spot)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("cache",type=Path)
    parser.add_argument("raw_output",type=Path)
    parser.add_argument("summary",type=Path)
    parser.add_argument("--markets",type=int,default=4)
    parser.add_argument("--pages",type=int,default=4)
    args=parser.parse_args()
    if not 1<=args.markets<=60 or not 1<=args.pages<=20:
        parser.error("Select 1–60 sampled markets and 1–20 trade pages")
    _, markets, _ = load_cache(args.cache)
    ordered=sorted(markets.values(),key=lambda m:m["opened"])
    with requests.Session() as session:
        trade_cutoff=microseconds(public_get(session,KALSHI+"/historical/cutoff")["trades_created_ts"])/1e6
        captures=[capture(session,ordered[(2*i+1)*len(ordered)//(2*args.markets)],trade_cutoff,args.pages)
                  for i in range(args.markets)]
    with gzip.open(args.raw_output,"xb") as output:
        output.write(canonical(captures)+b"\n")
    args.summary.write_bytes(canonical([{k:v for k,v in row.items() if k not in
                    ("raw_trades","raw_spot_candles","raw_spot_trades","aligned","aligned_spot_trades")} for row in captures])+b"\n")


if __name__=="__main__":
    main()
