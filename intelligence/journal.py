"""Read-only bridge for authorized prospective recorder journals.

The recorder and fitting process are external. This module performs no network
calls, does not arm paper trading and cannot submit an exchange order.
"""
from datetime import datetime
import hashlib
import json
from pathlib import Path
import sqlite3
from contextlib import closing

from intelligence.data import authoritative_label, decimal, horizon, number, SERIES
from intelligence.replay import Execution, Policy, run


def utc(value):
    converted = datetime.fromisoformat(value.replace("Z","+00:00"))
    if converted.tzinfo is None:
        raise ValueError("Timezone required")
    return converted.timestamp()


def orderbook(payload):
    pairs = {}
    try:
        for side in ("yes","no"):
            values = [(decimal(price),decimal(size)) for price,size in payload["orderbook_fp"][side+"_dollars"]]
            eligible = [(price,size) for price,size in values if price is not None and size is not None
                        and 0<price<1 and size>0]
            if not eligible:
                return None
            price,size = max(eligible)
            if price*100!=(price*100).to_integral_value():
                return None
            pairs[side] = (int(price*100),int(size))
    except (KeyError,TypeError,ValueError):
        return None
    y,ysize = pairs["yes"]
    n,nsize = pairs["no"]
    return {"YES":(y,100-n,nsize),"NO":(n,100-y,ysize)} if y+n<100 else None


def read(journal, start, end, predictions=None):
    predictions = predictions or {}
    markets, points, rejected, invalid = {},[],0,set()
    seen_books = set()
    with closing(sqlite3.connect(Path(journal).resolve().as_uri()+"?mode=ro",uri=True)) as db:
        events = db.execute("""SELECT kind,ticker,source_ms,receipt_ms,payload FROM events
                             WHERE kind IN ('market','book','settlement') AND receipt_ms<? ORDER BY receipt_ms,id""",
                            (int(end*1000),))
        for kind,ticker,source,receipt,raw in events:
            if (not ticker.startswith(SERIES) or
                    source is not None and source>receipt):
                rejected+=1
                continue
            p = json.loads(raw)
            now = receipt/1000
            if ticker in invalid:
                continue
            if kind=="market":
                try:
                    opened,closed = utc(p["open_time"]),utc(p["close_time"])
                    if (start<=opened<closed<=end and closed-opened==900 and
                            p.get("strike_type")=="greater_or_equal" and (decimal(p.get("floor_strike")) or 0)>0):
                        current = markets.setdefault(ticker,dict(opened=opened,close=closed,strike=p["floor_strike"],
                                                                  resolved=None,label=None,ticker=ticker))
                        if (current["opened"],current["close"],decimal(current["strike"])) != (opened,closed,decimal(p["floor_strike"])):
                            raise ValueError("Conflicting terms")
                except (KeyError, ValueError, TypeError):
                    rejected+=1
                    markets.pop(ticker,None)
                    invalid.add(ticker)
                continue
            if ticker not in markets:
                continue
            market = markets[ticker]
            if kind=="settlement":
                try:
                    if (p.get("status") not in ("settled","finalized") or
                            "floor_strike" in p and decimal(p["floor_strike"])!=decimal(market["strike"])):
                        raise ValueError("Missing or conflicting official terms")
                    label,available,_,_ = authoritative_label(dict(market_ticker=ticker,outcome=p.get("result"),
                        strike_type="greater_or_equal", floor_strike=market["strike"],market_close_ts=market["close"],
                        settlement_ts=now,expiration_value=p.get("expiration_value"),settlement_value=p.get("settlement_value")))
                    if market["label"] is not None and label!=market["label"]:
                        raise ValueError("Conflicting official settlements")
                    if market["resolved"] is None:
                        market.update(label=label,resolved=available)
                except ValueError:
                    rejected+=1
                    markets.pop(ticker,None)
                    invalid.add(ticker)
                continue
            request = number(p.get("request_ms"))
            if (not market["opened"]<=now<market["close"] or request is None or
                    not market["opened"]*1000<=request<=receipt or receipt-request>2500 or
                    source is not None and not request<=source<=receipt):
                rejected+=1
                continue
            book = orderbook(p)
            key = (ticker,request)
            if book is None or key in seen_books:
                rejected+=1
                continue
            seen_books.add(key)
            bid,ask,_=book["YES"]
            remaining = market["close"]-now
            mid = (bid+ask)/200
            points.append(dict(ticker=ticker,time=now,request=request/1000,quote_time=now,source_mode="observed_depth",
                               remaining=remaining, band=horizon(remaining),top=book,midpoint=mid,spread=ask-bid,
                               market_midpoint=mid,**predictions.get((ticker,receipt),{})))
    return markets,[row for row in points if row["ticker"] in markets],rejected


def prediction_log(path, version, earliest):
    results = {}
    with open(path,encoding="utf-8") as stream:
        for line in stream:
            row=json.loads(line)
            decision=row.get("decision_ms")
            observed=row.get("observation_ms")
            available=row.get("latest_input_ms")
            p=number(row.get("p_yes"))
            if (row.get("model_hash")!=version or not all(type(v) is int for v in (decision,observed,available)) or
                    not earliest*1000<=available<=observed<=decision<=observed+1000 or p is None or not 0<=p<=1):
                raise ValueError("Prediction log is late, malformed or from a different frozen model")
            key=(row["ticker"],observed)
            if key in results:
                raise ValueError("Duplicate logged forecast")
            values = {"frozen_prediction":p, "prediction_time":decision/1000}
            for field, maximum in (("attainable_yes",99),("attainable_no",99),("buffer",1)):
                if field in row:
                    value=number(row[field])
                    if value is None or not 0<=value<=maximum:
                        raise ValueError("Invalid frozen experimental forecast")
                    values[field]=value
            results[key] = values
    return results


def prospective_report(journal, manifest_path, prediction_path=None, baseline=None, comparison=None):
    raw=Path(manifest_path).read_bytes()
    manifest=json.loads(raw)
    start,end,frozen=(utc(manifest[key]) for key in ("start","end","frozen_at"))
    if frozen>=start or end-start<30*86400:
        raise ValueError("Freeze a minimum 30-day window before evaluation")
    model=manifest.get("model_sha256")
    if prediction_path and (not isinstance(model,str) or len(model)!=64 or any(c not in "0123456789abcdef" for c in model)):
        raise ValueError("Frozen SHA-256 required")
    predictions=prediction_log(prediction_path,model,start) if prediction_path else {}
    contracts,points,rejected=read(journal,start,end,predictions)
    execution=Execution("observed_depth")
    controls={"market":Policy("market_midpoint"),"no_trade":Policy("market_midpoint",entry="no_trade")}
    if prediction_path:
        controls.update({spec["name"]:Policy(probability="frozen_prediction",**spec["policy"])
                         for spec in manifest["challengers"]})
    expected=int((end-start)//900)
    return dict(manifest_sha256=hashlib.sha256(raw).hexdigest(), observed_books=len(points),
                observed_contracts=len(contracts), expected_windows=expected,rejected_events=rejected,
                official_results=sum(r["label"] is not None for r in contracts.values()),
                approved_ledger_controls=compare_approved(baseline,comparison,contracts,start,end),
                comparisons={key:run(contracts,points,policy,execution,cutoff=end,diagnostics=True)
                             for key,policy in controls.items()})


def completed_positions(history):
    """Aggregate partial exits into one position while retaining an unresolved count."""
    grouped = {}
    for row in history:
        key = (row["ticker"], row.get("session_id"), row.get("entry_observed_at"))
        record = grouped.setdefault(key,dict(ticker=row["ticker"],net=0,fees=0,quantity=0,completed=False))
        if record["completed"]:
            raise ValueError("Duplicate or ambiguous position identity")
        record["net"]+=row["net"]
        record["fees"]+=row.get("entry_fee",0)+row.get("exit_fee",0)
        record["quantity"]+=row["quantity"]
        record["completed"]=not row.get("partial_exit",False)
    complete = [row for row in grouped.values() if row["completed"]]
    wins=sum(row["net"]>0 for row in complete)
    return dict(completed=len(complete),wins=wins,losses=sum(row["net"]<0 for row in complete),
                break_even=sum(row["net"]==0 for row in complete),unresolved=len(grouped)-len(complete),
                win_rate=wins/len(complete) if complete else None,net=sum(row["net"] for row in complete),
                fees=sum(row["fees"] for row in complete))


def compare_approved(baseline, comparison, eligible, start, end):
    copies = {}
    if baseline:
        copies["baseline"]=json.loads(Path(baseline).read_text())
    if comparison:
        payload=json.loads(Path(comparison).read_text())
        for name in ("every_market","selective"):
            copies[name]=payload["accounts"][name]
    results={}
    for name,account in copies.items():
        rows = [row for row in account["history"] if row.get("ticker") in eligible and
                isinstance(row.get("exit_observed_at"),(int,float)) and start <= row["exit_observed_at"] < end]
        results[name]=completed_positions(rows)
    return results
