import json
from pathlib import Path
import sqlite3
import tempfile
import unittest
from contextlib import closing
from unittest.mock import patch

import a


class AuditTests(unittest.TestCase):
    def setUp(self):
        folder=tempfile.TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        self.path=Path(folder.name)/"events.sqlite"
        self.start=1765411200000
        self.ticker="KXXRP15M-FIXTURE"
        with closing(sqlite3.connect(self.path)) as db, db:
            db.execute("PRAGMA journal_mode=WAL")
            db.execute("""CREATE TABLE events (id INTEGER PRIMARY KEY,kind,ticker,source_ms,
                          receipt_ms,event_key,payload)""")

    def add(self,kind,delta,payload,source=None,key=None,ticker=None):
        with closing(sqlite3.connect(self.path)) as db, db:
            db.execute("INSERT INTO events(kind,ticker,source_ms,receipt_ms,event_key,payload) VALUES(?,?,?,?,?,?)",
                       (kind,ticker or self.ticker,source,self.start+delta,key,json.dumps(payload)))

    def test_coverage_gap_duplicate_and_stale_data(self):
        self.add("gap",0,{"reason":"recorder_start_or_restart"},ticker="RECORDER")
        self.add("market",0,{"open_time":a.when(self.start)["utc"],
                             "close_time":a.when(self.start+a.WINDOW)["utc"],"floor_strike":"2"})
        for delta in range(1_000,a.WINDOW,3_000):
            book={"request_ms":self.start+delta-5,
                  "orderbook_fp":{"yes_dollars":[[".30","9"]],"no_dollars":[[".65","8"]]}}
            self.add("book",delta,book)
        self.add("book",a.WINDOW-1,book)
        self.add("xrp",2000,{"price":"2.01"},source=self.start+1900,key="x")
        self.add("xrp",10000,{"price":"2.01"},source=self.start+2000,key="x")
        self.add("settlement",a.WINDOW+200,{"status":"finalized","result":"yes"})
        before=self.path.read_bytes()
        with closing(a.open_source(self.path)) as db:
            db.execute("BEGIN")
            report=a.inspect(db,planned_start=self.start)
            with self.assertRaises(sqlite3.OperationalError):
                db.execute("DELETE FROM events")
        self.assertEqual(self.path.read_bytes(),before)
        self.assertEqual(report["integrity"],["ok"])
        self.assertEqual(report["coverage"],{"full":1})
        self.assertEqual(report["stored_duplicate_keys"],1)
        self.assertEqual(report["quality"]["duplicate_book_request"],1)
        self.assertEqual(report["quality"]["delayed_xrp_over_5s"],1)
        self.assertEqual(report["settlements"]["official"],1)
        self.assertEqual(len(report["missing_whole_windows"]),95)
        self.assertFalse(report["reached_nominal_end"])
        self.assertEqual(report["markets"][0]["empty_book_cadence_buckets"],0)

    def test_backup_includes_wal_and_refuses_overwrite(self):
        target=self.path.with_name("backup.sqlite")
        with closing(sqlite3.connect(self.path)) as writer, closing(a.open_source(self.path)) as source:
            writer.execute("PRAGMA wal_autocheckpoint=0")
            writer.execute("INSERT INTO events(kind,ticker,receipt_ms,payload) VALUES (?,?,?,?)",
                           ("book",self.ticker,self.start,"{}"))
            writer.commit()
            self.assertGreater(a.storage(self.path)["wal"],0)
            source.execute("BEGIN")
            source.execute("SELECT * FROM events").fetchall()
            with patch("a.shutil.disk_usage") as usage:
                usage.return_value.free=10*1024**3
                a.backup(source,self.path,target)
                with self.assertRaises(FileExistsError):
                    a.backup(source,self.path,target)
        with closing(sqlite3.connect(target)) as copied:
            self.assertEqual(copied.execute("SELECT COUNT(*) FROM events").fetchone()[0],1)


if __name__=="__main__":
    unittest.main()
