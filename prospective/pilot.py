"""Run a bounded recorder integration test and keep only aggregate evidence."""
from datetime import datetime, timezone
import os
from pathlib import Path
import sqlite3
import subprocess
import sys
from tempfile import TemporaryDirectory


def collect(database, duration):
    subprocess.run(
        [sys.executable, "-B", "-m", "prospective.record", str(database),
         "--smoke-seconds", str(duration)],
        check=True, timeout=duration + 60,
    )


def snapshot(database):
    with sqlite3.connect(database) as conn:
        counts = dict(conn.execute("SELECT kind, count(*) FROM events GROUP BY kind"))
        first, last, markets = conn.execute(
            "SELECT min(receipt_ms), max(receipt_ms), count(DISTINCT ticker) FROM events WHERE kind='book'"
        ).fetchone()
        starts = conn.execute("SELECT count(*) FROM events WHERE kind='gap' AND ticker='RECORDER'").fetchone()[0]
        future = conn.execute("SELECT count(*) FROM events WHERE source_ms > receipt_ms").fetchone()[0]
        duplicates = conn.execute("""
            SELECT count(*) FROM (SELECT event_key FROM events WHERE event_key IS NOT NULL
            GROUP BY event_key HAVING count(*) > 1)
        """).fetchone()[0]
        gaps = conn.execute("""
            SELECT ticker, json_extract(payload, '$.reason'), count(*)
            FROM events WHERE kind='gap' GROUP BY 1,2
        """).fetchall()
    return counts, first, last, markets, starts, future, duplicates, gaps


def main():
    duration = int(os.environ["PILOT_SECONDS"])
    with TemporaryDirectory() as folder:
        db = Path(folder) / "pilot.sqlite"
        collect(db, 45)
        before = snapshot(db)[0]
        # Gate the expensive segment on exchange connectivity.
        collect(db, 45)
        counts, *_ = snapshot(db)
        live = all(counts.get(feed, 0) > 0 for feed in ("xrp", "book", "trade"))
        if duration > 90 and live:
            collect(db, duration - 90)
        counts, first, last, markets, starts, future, duplicates, gaps = snapshot(db)
        resumed = all(counts.get(feed, 0) > before.get(feed, 0) for feed in ("xrp", "book"))
        healthy = live and resumed and starts >= 2 and future == duplicates == 0
        if duration > 90:
            healthy = healthy and counts.get("settlement", 0) > 0

        def timestamp(value):
            return datetime.fromtimestamp(value / 1000, timezone.utc).isoformat() if value else "unavailable"

        report = [
            "## XRP public-feed recorder pilot",
            f"- Result: {'passed' if healthy else 'failed'}",
            f"- First book: {timestamp(first)}",
            f"- Last book: {timestamp(last)}",
            f"- Distinct markets with a book: {markets}",
            f"- Event counts: {counts}",
            f"- Recorder starts: {starts}; books and XRP samples increased after restart: {resumed}",
            f"- Future source timestamps: {future}; duplicate venue keys: {duplicates}",
            f"- Feed gap counts: {gaps}",
            f"- SQLite bytes before cleanup: {db.stat().st_size}",
            "- Raw journal is discarded. Jobs use separate journals.",
        ]
        result = "\n".join(report) + "\n"
        print(result)
        if "GITHUB_STEP_SUMMARY" in os.environ:
            with open(os.environ["GITHUB_STEP_SUMMARY"], "a") as summary:
                summary.write(result)
        if not healthy:
            sys.exit(1)


if __name__ == "__main__":
    main()
