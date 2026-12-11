"""Read-only audit of the public XRP recorder, with optional SQLite backup."""
import argparse
from bisect import bisect_left
from collections import Counter, defaultdict
from contextlib import closing
from datetime import datetime, timezone
from decimal import Decimal, InvalidOperation
import json
import os
from pathlib import Path
import shutil
import sqlite3
import tempfile
from zoneinfo import ZoneInfo, ZoneInfoNotFoundError

DATABASE = Path("/data/xrp-public-recorder/events.sqlite")
BACKUP = Path("/data/xrp-recorder-backup.sqlite")
WINDOW = 900_000
DAY = 86_400_000
MIB = 1024**2
SERIES = "KXXRP15M-"


def stamp(value):
    dt = datetime.fromisoformat(value.replace("Z", "+00:00"))
    if dt.tzinfo is None:
        raise ValueError("Timestamp requires a timezone")
    return int(dt.timestamp()*1000)


def when(value):
    if value is None:
        return None
    dt = datetime.fromtimestamp(value/1000, timezone.utc)
    try:
        local = dt.astimezone(ZoneInfo("America/Chicago")).isoformat(timespec="milliseconds")
    except ZoneInfoNotFoundError:
        local = None
    return {"utc":dt.isoformat(timespec="milliseconds"),"central":local}


def amount(value):
    try:
        n = Decimal(str(value))
        return n if n.is_finite() else None
    except InvalidOperation:
        return None


def depth(payload):
    book = payload.get("orderbook_fp")
    if not isinstance(book,dict):
        return None
    bids = []
    for name in ("yes_dollars","no_dollars"):
        levels = book.get(name)
        if not isinstance(levels,list) or not levels:
            return None
        parsed = []
        for level in levels:
            if not isinstance(level,list) or len(level)!=2:
                return None
            price,size = map(amount,level)
            if price is None or size is None or not 0<price<1 or size<=0:
                return None
            parsed.append((price,size))
        bids.append(max(parsed))
    return bids if bids[0][0]+bids[1][0]<1 else None


def storage(path):
    return {name: f.stat().st_size if f.exists() else 0 for name, f in (
        ("database",path),("wal",path.with_name(path.name+"-wal")),("shm",path.with_name(path.name+"-shm")))}


def open_source(path):
    db = sqlite3.connect(path.resolve().as_uri()+"?mode=ro",uri=True,timeout=5)
    db.execute("PRAGMA query_only=ON")
    return db


class GapStats:
    def __init__(self, threshold):
        self.threshold = threshold
        self.last = None
        self.count = self.largest = 0
        self.end = None

    def see(self, t):
        if self.last is not None:
            length = t-self.last
            if length>self.threshold:
                self.count+=1
            if length>self.largest:
                self.largest,self.end=length,t
        self.last=t

    def report(self):
        return dict(count_over_threshold=self.count,threshold_seconds=self.threshold/1000,
                    largest_seconds=self.largest/1000,
                    largest_ending=when(self.end))


def inspect(db, planned_start=None, cadence=3):
    check = [row[0] for row in db.execute("PRAGMA integrity_check(10)")]
    if check!=["ok"]:
        return {"integrity":check,"readiness":"Integrity check failed. Preserve source and stop audit."}
    counts, faults, reasons = Counter(), Counter(), Counter()
    markets, publications, markets_seen = {}, defaultdict(set), set()
    books = defaultdict(list)
    market_trades=Counter()
    spot_seconds=set()
    spot_receipts=[]
    spot_sources=[]
    starts = []
    threshold=max(10,cadence*3)*1000
    gaps={kind:GapStats(threshold) for kind in ("book","xrp","trade")}
    first=last=last_record=last_gap=previous_id_time=None
    book_requests=set()
    for kind,ticker,source,receipt,key,raw in db.execute(
        "SELECT kind,ticker,source_ms,receipt_ms,event_key,payload FROM events ORDER BY receipt_ms,id"
    ):
        counts[kind]+=1
        if type(receipt) is not int or receipt<=0 or (source is not None and (
                type(source) is not int or not 0<source<=receipt)):
            faults["invalid_event_timestamp"]+=1
            continue
        last_record=receipt
        try:
            payload=json.loads(raw)
            if not isinstance(payload,dict):
                raise ValueError("Expected object")
        except (ValueError,TypeError):
            faults["invalid_json"]+=1
            continue
        if kind=="gap":
            reason=payload.get("reason")
            # Recorder emits fixed codes. Do not print arbitrary log strings.
            if not isinstance(reason,str) or not reason.isascii() or not reason.replace("_","").isalnum() or len(reason)>64:
                reason="unclassified"
            reasons[reason]+=1
            last_gap=(receipt,reason)
            if ticker=="RECORDER" and reason=="recorder_start_or_restart":
                starts.append(receipt)
            continue
        if kind in ("book","xrp","trade","benchmark","ticker","market","settlement","discovery"):
            first=receipt if first is None else first
            last=receipt
        if isinstance(ticker,str) and ticker.startswith(SERIES):
            markets_seen.add(ticker)
        if kind=="market" and ticker in markets_seen:
            try:
                opened,closed=stamp(payload["open_time"]),stamp(payload["close_time"])
                if closed-opened!=WINDOW or opened%WINDOW:
                    raise ValueError("Unexpected window")
            except (KeyError,TypeError,AttributeError,ValueError,OverflowError):
                faults["invalid_market_metadata"]+=1
                continue
            terms=(opened,closed)
            if ticker in markets and markets[ticker]!=terms:
                faults["conflicting_market_metadata"]+=1
            else:
                markets[ticker]=terms
            if amount(payload.get("floor_strike")) is not None:
                faults["market_rows_with_threshold"]+=1
        if kind=="book":
            request=payload.get("request_ms")
            if type(request) is not int or not 0<=receipt-request<=2500 or (
                    source is not None and source<request):
                faults["slow_invalid_or_unaligned_book"]+=1
                continue
            identity=(ticker,request)
            if identity in book_requests:
                faults["duplicate_book_request"]+=1
                continue
            book_requests.add(identity)
            bids=depth(payload)
            if bids is None:
                faults["no_usable_two_sided_depth"]+=1
                continue
            faults["valid_two_sided_books"]+=1
            if all(p*100==(p*100).to_integral_value() for p,_ in bids):
                faults["whole_cent_books"]+=1
            books[ticker].append((request,receipt))
            gaps[kind].see(receipt)
        if kind=="xrp":
            price=amount(payload.get("price"))
            if price is None or price<=0 or source is None:
                faults["invalid_xrp"]+=1
            elif receipt-source>5000:
                faults["delayed_xrp_over_5s"]+=1
            else:
                faults["valid_fresh_xrp"]+=1
                gaps[kind].see(receipt)
                spot_seconds.add(source//1000)
                spot_receipts.append(receipt)
                spot_sources.append(max(spot_sources[-1],source) if spot_sources else source)
        if kind=="trade":
            price=amount(payload.get("yes_price_dollars"))
            if price is None or not 0<=price<=1 or source is None or not key:
                faults["invalid_or_legacy_trade"]+=1
            else:
                faults["priced_trades"]+=1
                market_trades[ticker]+=1
                if receipt-source>5000:
                    faults["trade_receipt_delay_over_5s_including_backfill"]+=1
                gaps[kind].see(receipt)
        if kind=="settlement":
            result=payload.get("result")
            if ticker in markets_seen and payload.get("status") in ("settled","finalized") and result in ("yes","no"):
                publications[ticker].add(result)
            else:
                faults["invalid_or_legacy_settlement"]+=1
    for (receipt,) in db.execute("SELECT receipt_ms FROM events ORDER BY id"):
        if type(receipt) is int:
            if previous_id_time is not None and receipt<previous_id_time:
                faults["receipt_out_of_append_order"]+=1
            previous_id_time=max(previous_id_time or receipt,receipt)
    duplicates=db.execute("""SELECT COALESCE(SUM(n-1),0) FROM
        (SELECT COUNT(*) AS n FROM events WHERE event_key IS NOT NULL GROUP BY event_key HAVING n>1)""").fetchone()[0]
    reference=planned_start if planned_start is not None else starts[0] if starts else first
    expected_end=reference+DAY if reference is not None else None
    expected_full=set() if reference is None else set(range(-(-reference//WINDOW)*WINDOW,
                                                        (expected_end//WINDOW)*WINDOW,WINDOW))
    covered=set()
    coverage=[]
    settlement=Counter()
    spot=sorted(spot_seconds)
    for ticker in sorted(markets_seen):
        terms=markets.get(ticker)
        times=[]
        spot_count=missing_buckets=None
        linked=0
        max_gap=None
        classification="unknown_window"
        outcome=publications[ticker]
        if len(outcome)==1:
            settlement["official"]+=1
        elif len(outcome)>1:
            settlement["conflicting_results"]+=1
        if terms:
            opened,closed=terms
            lo,hi=opened,closed
            for request,receipt in books[ticker]:
                if not lo<=request<=receipt<hi:
                    continue
                times.append(receipt)
                i=bisect_left(spot_receipts,request)-1
                if i>=0 and request-spot_sources[i]<=5000:
                    linked+=1
            faults["books_with_prior_fresh_spot"]+=linked
            faults["book_outside_market_window"]+=len(books[ticker])-len(times)
            spot_count=bisect_left(spot,hi//1000)-bisect_left(spot,lo//1000)
            occupied={((t-lo)//1000)//cadence for t in times}
            missing_buckets=(900+cadence-1)//cadence-len(occupied)
            if times:
                covered.add(opened)
                edges=[lo,*times,hi]
                max_gap=max(b-a for a,b in zip(edges,edges[1:]))
                classification="full" if max_gap<=threshold else "partial"
            else:
                classification="no_usable_book"
            if not outcome:
                settlement["missing_closed" if last_record is not None and closed<=last_record else "pending_at_last_record"]+=1
        elif not outcome:
            settlement["unknown_close_without_result"]+=1
        coverage.append(dict(ticker=ticker,window_start=when(terms[0]) if terms else None,
                        coverage=classification,books=len(times),empty_book_cadence_buckets=missing_buckets,
                        fresh_spot_source_seconds=spot_count,priced_trade_receipts=market_trades[ticker],
                        books_with_prior_fresh_spot=linked,
                        max_gap_seconds=max_gap/1000 if max_gap is not None else None,
                        first_book=when(times[0]) if times else None,last_book=when(times[-1]) if times else None,
                        official_outcome=next(iter(outcome)) if len(outcome)==1 else None))
    classifications=Counter(row["coverage"] for row in coverage)
    shortfall=None if expected_end is None or last is None else max(0,expected_end-last)/1000
    return dict(integrity=check,total_rows=sum(counts.values()),
        observations=sum(counts[kind] for kind in ("book","xrp","trade","benchmark","ticker","market","settlement")),
        counts=dict(counts),first_observation=when(first),last_observation=when(last),last_journal_row=when(last_record),
        recording_span_seconds=(last-first)/1000 if first is not None else None,
        reference_start=when(reference),reference_start_source="operator" if planned_start is not None else
            "journal start marker" if starts else "first observation",
        nominal_end=when(expected_end),shortfall_seconds=shortfall,
        reached_nominal_end=bool(last is not None and expected_end is not None and last>=expected_end),
        unique_markets=len(markets_seen),coverage=dict(classifications),expected_whole_windows=len(expected_full),
        missing_whole_windows=[when(start) for start in sorted(expected_full-covered)],
        markets=coverage,settlements=dict(settlement),quality=dict(faults),stored_duplicate_keys=duplicates,requested_book_cadence_seconds=cadence,
        feed_receipt_gaps={kind:gap.report() for kind,gap in gaps.items()},
        recorder_starts=[when(t) for t in starts],gap_events=dict(reasons),
        last_reported_gap=dict(time=when(last_gap[0]),reason=last_gap[1]) if last_gap else None,
        stop_reason="Unknown. Check worker logs near the last receipt for a storage guard, exit, restart or feed interruption.",
        readiness=("Contains complete sampled book windows and point-in-time spot joins for conditional depth replay. "
                   "Review settlement and per-market match coverage. Snapshots cannot verify queue priority or all fills."
                   if classifications["full"] and faults["books_with_prior_fresh_spot"] else
                   "Insufficient complete sampled book windows or fresh spot joins for a broad matched replay."))


def backup(db, source, target):
    if shutil.disk_usage(target.parent).free < sum(storage(source).values())*2+1024*MIB:
        raise OSError("Insufficient headroom for a separate backup and recorder reserve")
    if target.exists() or target.is_symlink():
        raise FileExistsError(target)
    with tempfile.TemporaryDirectory(dir=target.parent,prefix=".xrp-backup-") as folder:
        staged=Path(folder)/"copy.sqlite"
        with closing(sqlite3.connect(staged)) as destination:
            db.backup(destination,pages=256,sleep=.05)
            if destination.execute("PRAGMA quick_check").fetchone()!=("ok",):
                raise OSError("Backup did not pass quick_check")
        os.link(staged,target)


def summary(r):
    def date(value):
        return (value["utc"]+" UTC | "+(value["central"] or "Central unavailable")) if value else "none"
    yield "XRP recorder audit"
    yield f"Integrity: {'OK' if r['integrity']==['ok'] else 'FAILED'}"
    yield f"Database / WAL: {r['storage']['database']/MIB:.1f} / {r['storage']['wal']/MIB:.1f} MiB"
    if "total_rows" not in r:
        yield r["readiness"]
        return
    yield f"Rows {r['total_rows']:,} | observations {r['observations']:,}"
    yield f"First: {date(r['first_observation'])}"
    yield f"Last:  {date(r['last_observation'])}"
    span=r["recording_span_seconds"]
    yield f"Observed span: {span/3600:.3f} h" if span is not None else "Observed span: unavailable"
    coverage=r["coverage"]
    yield f"Markets {r['unique_markets']} | full {coverage.get('full',0)} | partial {coverage.get('partial',0)} | other {coverage.get('no_usable_book',0)+coverage.get('unknown_window',0)}"
    yield f"Whole windows missing: {len(r['missing_whole_windows'])}/{r['expected_whole_windows']}"
    q=r["quality"]
    yield f"Books {r['counts'].get('book',0):,} | valid two-sided depth {q.get('valid_two_sided_books',0):,} | trade rows {r['counts'].get('trade',0):,}"
    yield f"XRP spot {r['counts'].get('xrp',0):,} | official benchmark {r['counts'].get('benchmark',0):,}"
    settlements=r["settlements"]
    yield f"Official outcomes {settlements.get('official',0)} | closed missing {settlements.get('missing_closed',0)}"
    yield f"Duplicates {r['stored_duplicate_keys']} keys / {q.get('duplicate_book_request',0)} books | invalid/stale detail in JSON"
    for feed in ("book","xrp"):
        g=r["feed_receipt_gaps"][feed]
        yield f"{feed}: {g['count_over_threshold']} gaps >{g['threshold_seconds']:g}s | longest {g['largest_seconds']:g}s"
    short=r["shortfall_seconds"]
    yield (f"Nominal 24h end short by {short:.0f}s ({r['reference_start_source']})." if short
           else "Time reaches nominal end; see coverage." if r["reached_nominal_end"] else "24-hour timing unverified.")
    yield f"Starts {len(r['recorder_starts'])} | gap events {sum(r['gap_events'].values())}"
    yield r["stop_reason"]
    yield r["readiness"]


def main():
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument("database",nargs="?",type=Path,default=DATABASE)
    parser.add_argument("--start",type=stamp,help="Actual scheduled start as ISO 8601 with offset")
    parser.add_argument("--cadence",type=int,choices=(1,3),default=3)
    parser.add_argument("-b","--backup",action="store_true",help=f"Create new verified {BACKUP}")
    args=parser.parse_args()
    if hasattr(os,"nice"):
        os.nice(10)
    with closing(open_source(args.database)) as db:
        db.execute("BEGIN")
        report=inspect(db,args.start,args.cadence)
        report["storage"]=storage(args.database)
        if args.backup and report["integrity"]==["ok"]:
            backup(db,args.database,BACKUP)
            report["backup"]=str(BACKUP)
    with tempfile.NamedTemporaryFile(mode="w",prefix="xrp-audit-",suffix=".json",delete=False) as file:
        json.dump(report,file,indent=2,allow_nan=False)
        name=file.name
    for line in summary(report):
        print(line)
    print("JSON:",name)
    if "backup" in report:
        print("Backup:",report["backup"])
    return 0 if report["integrity"]==["ok"] else 1


if __name__=="__main__":
    raise SystemExit(main())
