"""Durable, append-only public feed journal."""
import json
import sqlite3
import time
from contextlib import closing
from datetime import datetime, timezone
from pathlib import Path


def epoch_ms(value):
    instant = datetime.fromisoformat(value.replace("Z", "+00:00"))
    if instant.tzinfo is None:
        raise ValueError("Venue time must include a timezone")
    return int(instant.timestamp() * 1000)


def now_ms():
    return time.time_ns() // 1_000_000


def connect(path):
    connection = sqlite3.connect(path, timeout=15, uri=True)
    connection.row_factory = sqlite3.Row
    connection.execute("PRAGMA busy_timeout=15000")
    connection.execute("PRAGMA journal_mode=WAL")
    connection.execute("PRAGMA synchronous=FULL")
    return connection


class Journal:
    def __init__(self, path):
        self.path = Path(path)
        with closing(connect(self.path)) as db:
            db.executescript("""
            CREATE TABLE IF NOT EXISTS events (
              id INTEGER PRIMARY KEY, kind TEXT NOT NULL, ticker TEXT NOT NULL,
              source_ms INTEGER, receipt_ms INTEGER NOT NULL, event_key TEXT UNIQUE,
              payload TEXT NOT NULL
            );
            CREATE INDEX IF NOT EXISTS events_kind_id ON events(kind, id);
            CREATE INDEX IF NOT EXISTS events_receipt_id ON events(receipt_ms, id);
            CREATE TABLE IF NOT EXISTS recorder_state (name TEXT PRIMARY KEY, value TEXT NOT NULL);
            """)

    def append(self, kind, ticker, payload, *, receipt_ms=None, source_ms=None, key=None):
        receipt = now_ms() if receipt_ms is None else receipt_ms
        if type(receipt) is not int or receipt <= 0 or (
            source_ms is not None and (type(source_ms) is not int or not 0 < source_ms <= receipt)
        ):
            raise ValueError("Source timestamp is invalid or in the future")
        with closing(connect(self.path)) as db, db:
            db.execute(
                """INSERT INTO events(kind,ticker,source_ms,receipt_ms,event_key,payload)
                VALUES (?,?,?,?,?,?) ON CONFLICT(event_key) DO NOTHING""",
                (kind, ticker, source_ms, receipt, key, json.dumps(payload, allow_nan=False)),
            )

    def load_state(self, name, default):
        with closing(connect(self.path)) as db:
            row = db.execute("SELECT value FROM recorder_state WHERE name=?", (name,)).fetchone()
        return json.loads(row["value"]) if row else default

    def save_state(self, name, value):
        with closing(connect(self.path)) as db, db:
            db.execute(
                "INSERT INTO recorder_state VALUES (?,?) ON CONFLICT(name) DO UPDATE SET value=excluded.value",
                (name, json.dumps(value, allow_nan=False)),
            )

    def events(self, after=0):
        with closing(connect(self.path)) as db:
            # Hold the read transaction only for each batch so the writer can checkpoint.
            while batch := db.execute("SELECT * FROM events WHERE id>? ORDER BY id LIMIT 512", (after,)).fetchall():
                for row in batch:
                    yield {**dict(row), "payload": json.loads(row["payload"])}
                after = batch[-1]["id"]
