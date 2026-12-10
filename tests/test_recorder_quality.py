from pathlib import Path
import tempfile
import unittest

from intelligence.journal import read
from prospective.journal import Journal
from prospective.quality import audit
from prospective.paper import Trial
from tests.test_prospective import START, book, manifest


class RecorderQualityTests(unittest.TestCase):
    def setUp(self):
        self.directory = tempfile.TemporaryDirectory()
        self.addCleanup(self.directory.cleanup)
        self.journal = Journal(Path(self.directory.name)/"journal.sqlite")

    def test_counts_gaps_stale_depth_duplicate_and_late_spot(self):
        start = START//900000*900000
        self.journal.append("book","A",book(start+1000),receipt_ms=start+1200)
        self.journal.append("book","A",book(start+1000),receipt_ms=start+1300)
        self.journal.append("book","A",book(start+2000),receipt_ms=start+4600)
        self.journal.append("book","A",book(start+4500),source_ms=start+4400,receipt_ms=start+4600)
        self.journal.append("xrp","XRPUSDT",{"price":"1.5"},source_ms=start+1000,receipt_ms=start+7000,key="x:1")
        self.journal.append("xrp","XRPUSDT",{"price":"1.5"},source_ms=start+1000,receipt_ms=start+7100,key="x:1")
        report = audit(self.journal.path,start,start+1800000)
        counts = report["daily"][start//86400000]
        self.assertEqual(counts["duplicate_book_request"],1)
        self.assertEqual(counts["stale_or_misaligned_book"],2)
        self.assertEqual(counts["stale_or_missing_spot_time"],1)
        self.assertEqual(counts["xrp_rows"],1)
        self.assertEqual(counts["windows_with_book"],1)
        self.assertEqual(report["missing_book_window_starts_ms"],[start+900000])

    def test_frozen_revision_is_verified_before_account_initialization(self):
        frozen = dict(manifest(), strategy_sha256="0"*64)
        path = self.journal.path.with_name("trial.sqlite")
        with self.assertRaisesRegex(ValueError,"Frozen paper strategy"):
            Trial(path,self.journal,frozen,create=True)
        self.assertFalse(path.exists())

    def test_replay_rejects_duplicate_misaligned_and_conflicting_terms(self):
        start = 1767225600
        ticker = "KXXRP15M-FIXTURE"
        terms = dict(open_time="2026-01-01T00:00:00Z",close_time="2026-01-01T00:15:00Z",
                     strike_type="greater_or_equal",floor_strike="1.50")
        self.journal.append("market",ticker,terms,receipt_ms=start*1000)
        request = start*1000+2000
        self.journal.append("book",ticker,book(request),receipt_ms=request+200)
        self.journal.append("book",ticker,book(request),receipt_ms=request+100)
        self.journal.append("book",ticker,book(request+200),source_ms=request+199,receipt_ms=request+400)
        markets, rows, rejected = read(self.journal.path,start,start+900)
        self.assertIn(ticker,markets)
        self.assertEqual((len(rows),rejected),(1,2))
        self.assertEqual(rows[0]["time"],start+2.1)
        self.journal.append("market",ticker,dict(terms,floor_strike="1.51"),receipt_ms=request+800)
        self.journal.append("market",ticker,terms,receipt_ms=request+900)
        markets, rows, _ = read(self.journal.path,start,start+900)
        self.assertEqual((markets,rows),({},[]))
