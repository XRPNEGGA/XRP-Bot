import unittest
from unittest.mock import Mock, patch

from intelligence.public_resolution import align, align_spot_trades, spot_trades
from intelligence.resolve_session import resolve


class PublicResolutionTests(unittest.TestCase):
    def test_strictly_preceding_bar_and_no_gap_fill(self):
        candles=[[1000,"","","","1.25","",1999],[2000,"","","","1.30","",2999]]
        trades=[
            {"trade_id":"same","created_time":"1970-01-01T00:00:02.000000Z"},
            {"trade_id":"later","created_time":"1970-01-01T00:00:02.000001Z"},
            {"trade_id":"later","created_time":"1970-01-01T00:00:02.000001Z"},
            {"trade_id":"gap","created_time":"1970-01-01T00:00:06Z"},
            {"trade_id":"bad","created_time":"invalid"},
        ]
        aligned,counts=align(trades,candles,1,8)
        self.assertEqual([row["trade_id"] for row in aligned],["later"])
        self.assertEqual(aligned[0]["spot_close"],"1.25")
        self.assertEqual(counts["unmatched_trade"],2)
        self.assertEqual(counts["duplicate_trade"],1)
        self.assertEqual(counts["invalid_trade"],1)

    def test_reconciliation_uses_official_resolved_results_only(self):
        report={"trades":[dict(ticker=f"KXXRP15M-{key}",settlement_outcome=None) for key in "AB"]}
        def fetch(ticker):
            return dict(ticker=ticker,status="finalized" if ticker.endswith("A") else "open",result="no")
        self.assertEqual([row["settlement_outcome"] for row in resolve(report,fetch)["trades"]],["NO",None])


    def test_native_spot_cursor_does_not_import_following_market(self):
        first=[{"a":i,"T":1000+i} for i in range(1000)]
        second=[{"a":1000,"T":2000},{"a":1001,"T":3000}]
        with patch("intelligence.public_resolution.public_get",side_effect=[first,second]) as get, patch("intelligence.public_resolution.time.sleep"):
            rows,more=spot_trades(Mock(),1,3,3)
        self.assertEqual(len(rows),1001)
        self.assertEqual(rows[-1]["T"],2000)
        self.assertFalse(more)
        self.assertEqual(get.call_args.args[-1],{"symbol":"XRPUSDT","limit":1000,"fromId":1000})


    def test_native_alignment_excludes_same_timestamp_and_stale_prints(self):
        spot=[{"a":1,"T":1000,"p":"1.25"},{"a":2,"T":2000,"p":"1.30"}]
        trades=[{"trade_id":"same","created_time":"1970-01-01T00:00:02Z"},
                {"trade_id":"stale","created_time":"1970-01-01T00:00:04.000001Z"}]
        rows=align_spot_trades(trades,spot,1,5)
        self.assertEqual(len(rows),1)
        self.assertEqual((rows[0]["spot_trade_id"],rows[0]["spot_price"]),(1,"1.25"))
