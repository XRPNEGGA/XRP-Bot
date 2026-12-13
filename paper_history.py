"""Indexed, rebuildable paper history plus a retained archive of observed quotes."""
from contextlib import closing
from pathlib import Path
from decimal import Decimal, InvalidOperation
import json
import math
import sqlite3
import time

from portfolio import compact_trade, ledger_events
from real_trade_history import reconstruct_trade, reconstruct_cycles

RETENTION = 30 * 86400
LABELS = {"baseline": "Baseline", "every_market": "Every Market", "selective": "Selective"}
FILTERS = {"open", "pending", "closed", "all", "valuations"}
ACTIVITIES = {"", "purchase", "sale", "settlement", "wins", "losses", "fees", "current", "previous", "deposit", "withdrawal"}
SALES = ("target", "loss_limit", "expiry_protection")


def json_string(value):
    return json.dumps(value, separators=(",", ":"), allow_nan=False)


def event_time(row):
    value = row.get("timestamp") or row.get("exit_observed_at") or row.get("entry_observed_at")
    return value if isinstance(value, (int, float)) and math.isfinite(value) else 0


class PaperHistory:
    def __init__(self, path):
        self.path = str(path) + ".history.sqlite3"
        self.synced = {}
        self.ready = False
        self.pruned_at = 0

    def connect(self):
        Path(self.path).parent.mkdir(parents=True, exist_ok=True)
        db = sqlite3.connect(self.path)
        if not self.ready:
            with db:
                db.executescript("""
                    CREATE TABLE IF NOT EXISTS records (
                        account TEXT, kind TEXT, seq INTEGER, ts REAL, session TEXT,
                        activity TEXT, net INTEGER, fee INTEGER, data TEXT,
                        PRIMARY KEY(account, kind, seq)
                    );
                    CREATE INDEX IF NOT EXISTS history_time ON records(account, kind, ts, seq);
                    CREATE INDEX IF NOT EXISTS history_activity ON records(account, kind, activity, ts, seq);
                    CREATE TABLE IF NOT EXISTS charts (
                        account TEXT, seq INTEGER, ticker TEXT, entry REAL, exit REAL,
                        recorded REAL, data TEXT,
                        PRIMARY KEY(account, seq)
                    );
                    CREATE INDEX IF NOT EXISTS chart_expiry ON charts(recorded);
                """)
            self.ready = True
        return db

    def sync(self, account, engine, now=None):
        """Call after the durable checkpoint write and under the coordinator lock."""
        now = time.time() if now is None else now
        signature = (engine, len(engine.history), len(engine.ledger.entries), len(engine.ledger.reservation_events))
        old = self.synced.get(account)
        if old == signature:
            if now-self.pruned_at >= 3600:
                with closing(self.connect()) as db, db:
                    db.execute("DELETE FROM charts WHERE recorded < ?", (now-RETENTION,))
                self.pruned_at = now
            return
        with closing(self.connect()) as db, db:
            start = old[1] if old and old[0] is engine and old[1] <= len(engine.history) else 0
            if not start:
                db.execute("DELETE FROM records WHERE account=?", (account,))
                db.execute("DELETE FROM charts WHERE account=? AND seq>?", (account, len(engine.history)))
            exits = enumerate(engine.history[start:], start + 1)
            for seq, row in exits:
                identity = (row["ticker"], row.get("entry_observed_at"), row.get("exit_observed_at"))
                points = row.get("chart")
                if points and points[-1]["time"]/1000 >= now-RETENTION:
                    db.execute("INSERT OR REPLACE INTO charts VALUES(?,?,?,?,?,?,?)",
                               (account, seq, *identity, points[-1]["time"]/1000, json_string(points)))
                else:
                    db.execute("""DELETE FROM charts WHERE account=? AND seq=? AND
                                  NOT(ticker IS ? AND entry IS ? AND exit IS ?)""", (account, seq, *identity))
                self.insert(db, account, "closed", seq, dict(compact_trade(row), strategy=LABELS[account]))
            first = old[2]+1 if old and old[0] is engine and old[2] <= len(engine.ledger.entries) and start else 0
            if engine.ledger.reservation_events:
                first = 0
            events = ledger_events(engine, LABELS[account])
            for seq, row in enumerate(reversed(events)):
                if seq >= first:
                    self.insert(db, account, "all", seq, row)
            db.execute("DELETE FROM charts WHERE recorded < ?", (now-RETENTION,))
        self.pruned_at = now
        self.synced[account] = signature

    @staticmethod
    def insert(db, account, kind, seq, row):
        fee = sum(row.get(key, 0) or 0 for key in ("fee", "entry_fee", "exit_fee"))
        db.execute("INSERT OR REPLACE INTO records VALUES(?,?,?,?,?,?,?,?,?)",
                   (account, kind, seq, event_time(row), row.get("session_id"), row.get("type", row.get("reason")),
                    row.get("net"), fee, json_string(row)))

    def page(self, account, kind, activity, oldest, cursor, engine, *, export=False):
        self.sync(account, engine)
        with closing(self.connect()) as db:
            clauses = ["r.account=?", "r.kind=?"]
            params = [account, kind]
            if activity in ("purchase", "settlement"):
                clauses.append("r.activity=?")
                params.append(activity)
            elif activity == "sale":
                clauses.append("r.activity IN (?,?,?)")
                params.extend(SALES)
            elif activity in ("wins", "losses", "fees"):
                clauses.append({"wins": "r.net>0", "losses": "r.net<0", "fees": "r.fee>0"}[activity])
            elif activity in ("current", "previous"):
                clauses.append("r.session" + ("=" if activity == "current" else "!=") + "?")
                params.append(engine.session_id)
            elif activity:
                clauses.append("0")
            if cursor:
                stamp, seq = cursor
                clauses.append("(r.ts,r.seq)" + (">" if oldest else "<") + "(?,?)")
                params.extend((stamp, seq))
            order = "ASC" if oldest else "DESC"
            where = " AND ".join(clauses)
            rows = db.execute(f"""SELECT r.seq,r.ts,r.data,c.recorded FROM records r
                                  LEFT JOIN charts c ON r.kind='closed' AND c.account=r.account AND c.seq=r.seq
                                  WHERE {where} ORDER BY r.ts {order}, r.seq {order} {"" if export else "LIMIT 51"}""", params).fetchall()
        output = []
        for seq, ts, data, recorded in (rows if export else rows[:50]):
            row = json.loads(data)
            if kind == "closed":
                row["record_id"] = seq
                row["has_chart"] = recorded is not None and recorded >= time.time()-RETENTION
            output.append(row)
        return {"rows": output, "next": list(rows[49][1::-1]) if not export and len(rows) > 50 else None}

    def chart(self, account, record_id, engine):
        self.sync(account, engine)
        with closing(self.connect()) as db:
            result = db.execute("""SELECT r.data,c.data FROM records r JOIN charts c
                                   ON r.account=c.account AND r.seq=c.seq
                                   WHERE r.account=? AND r.kind='closed' AND r.seq=? AND recorded>=?""",
                                (account, record_id, time.time()-RETENTION)).fetchone()
        return dict(json.loads(result[0]), chart=json.loads(result[1])) if result else None


def nonzero(value):
    try:
        number = Decimal(str(value))
        return number.is_finite() and number != 0
    except InvalidOperation:
        return False


def real_page(portfolio, kind, activity, oldest, offset, *, export=False):
    from datetime import datetime
    sources = portfolio.get("sources") or {}
    paths = {
        "open": ("/portfolio/positions",),
        "pending": ("/portfolio/orders",),
        "closed": ("/portfolio/settlements", "/historical/positions"),
        "all": ("/portfolio/settlements", "/historical/positions", "/portfolio/orders",
                "/historical/orders", "/portfolio/fills", "/historical/fills",
                "/portfolio/deposits", "/portfolio/withdrawals"),
    }
    rows = []
    seen = set()
    positions = {}
    conflicts = set()
    fills = {}
    incomplete = set(portfolio.get("incomplete") or [])

    required = (
        "/portfolio/positions",
        "/historical/positions",
        "/portfolio/fills",
        "/historical/fills",
    )

    complete = all(
        path in sources and path not in incomplete
        for path in required
    )

    for path in required[:2]:
        for item in sources.get(path, []):
            ticker = item.get("ticker")
            if ticker:
                previous = positions.get(ticker)
                fields = (
                    "position_fp",
                    "realized_pnl_dollars",
                    "fees_paid_dollars",
                )
                if previous and any(
                    previous.get(k) != item.get(k)
                    for k in fields
                ):
                    conflicts.add(ticker)
                positions[ticker] = item

    for path in required[2:]:
        for item in sources.get(path, []):
            ticker = item.get("ticker") or item.get("market_ticker")
            if ticker:
                fills.setdefault(ticker, []).append(item)

    reconstructed = {}

    if complete:
        for item in sources.get("/portfolio/settlements", []):
            ticker = item.get("ticker")
            if ticker in conflicts:
                continue
            trade = reconstruct_trade(
                item,
                fills.get(ticker, []),
                positions.get(ticker),
            )
            cycles = reconstruct_cycles(
                item,
                fills.get(ticker, []),
                positions.get(ticker),
            )

            if cycles:
                reconstructed[ticker] = cycles
            elif trade is not None:
                reconstructed[ticker] = [trade]

    ordered_trades = sorted(
        [row for group in reconstructed.values() for row in group],
        key=lambda row: (
            row.get("settled_time") or "",
            row.get("ticker") or "",
        ),
    )

    for record_id, trade in enumerate(ordered_trades, 1):
        trade["record_id"] = record_id

    for path in paths.get(kind, ()):
        for item in sources.get(path, ()):
            if kind == "open" and not nonzero(item.get("position_fp")):
                continue
            if kind == "pending" and item.get("status") != "resting":
                continue
            ticker = item.get("ticker")

            if kind == "closed":
                if path == "/historical/positions" and ticker in reconstructed:
                    continue

                if path == "/portfolio/settlements" and ticker in reconstructed:
                    for trade in reconstructed[ticker]:
                        matches = (
                            not activity
                            or activity == "wins" and trade["net"] > 0
                            or activity == "losses" and trade["net"] < 0
                            or activity == "settlement" and trade["reason"] == "settlement"
                            or activity == "fees" and (
                                trade["entry_fee"] + trade["exit_fee"] > 0
                            )
                        )
                        if matches:
                            rows.append(dict(trade, source=path))
                    continue

            match = {
                "wins": item.get("verified") is True and item.get("net", 0) > 0,
                "losses": item.get("verified") is True and item.get("net", 0) < 0,
                "": True, "purchase": item.get("action") == "buy", "sale": item.get("action") == "sell",
                "settlement": path == "/portfolio/settlements", "deposit": path == "/portfolio/deposits",
                "withdrawal": path == "/portfolio/withdrawals",
                "fees": any(nonzero(item.get(key)) for key in
                            ("fee_cost", "fees_paid_dollars", "fee_cents", "maker_fees_dollars", "taker_fees_dollars")),
            }
            identifier = item.get("fill_id") or item.get("order_id")
            identity = path.rsplit("/", 1)[1], identifier
            if match.get(activity) and (not identifier or identity not in seen):
                rows.append(dict(item, source=path))
                if identifier:
                    seen.add(identity)

    def order(row):
        value = next((row[key] for key in ("settled_time", "created_time", "last_updated_ts",
                                          "finalized_ts", "created_ts") if row.get(key)), 0)
        try:
            return datetime.fromisoformat(value.replace("Z", "+00:00")).timestamp() if isinstance(value, str) else value
        except ValueError:
            return 0

    rows.sort(key=order, reverse=not oldest)
    return {"rows": rows if export else rows[offset:offset+50], "next": offset+50 if not export and len(rows) > offset+50 else None,
            "generation": portfolio.get("as_of"), "incomplete": bool(portfolio.get("incomplete"))}
