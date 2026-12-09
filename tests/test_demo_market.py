import unittest
from demo_market import apply_snapshot, apply_settlement, cents
from demo_engine import DemoEngine

class MarketTests(unittest.TestCase):
    def setUp(self):
        self.e=DemoEngine()
        self.e.active=True
        self.now=1800000000
        from datetime import datetime, timezone
        stamp=lambda t: datetime.fromtimestamp(t,timezone.utc).isoformat()
        self.s={"timestamp":stamp(self.now),"kalshi_markets":[{"ticker":"A","open_time":stamp(self.now-60),"close_time":stamp(self.now+300),"yes_bid":.48,"yes_ask":.50,"no_bid":.50,"no_ask":.52}]}
    def test_entry(self):
        apply_snapshot(self.e,self.s,{"A":.8},self.now,500,500)
        self.assertEqual(self.e.ledger.cash,9534)
    def test_missing_probability(self):
        apply_snapshot(self.e,self.s,{},self.now,500,500)
        self.assertIsNone(self.e.position)
    def test_stale(self):
        self.assertEqual(apply_snapshot(self.e,self.s,{"A":.8},self.now+11,500,500),"stale_snapshot")
        self.assertIsNone(self.e.position)
    def test_exit_without_probability(self):
        apply_snapshot(self.e,self.s,{"A":.8},self.now,500,500)
        self.s["kalshi_markets"][0]["yes_bid"]=.8
        apply_snapshot(self.e,self.s,{},self.now,500,500)
        self.assertIsNone(self.e.position)
    def test_settlement(self):
        apply_snapshot(self.e,self.s,{"A":.8},self.now,500,500)
        apply_settlement(self.e,{"ticker":"A","status":"open","result":"yes"})
        self.assertIsNotNone(self.e.position)
        apply_settlement(self.e,{"ticker":"A","status":"settled","result":"yes"})
        self.assertEqual(self.e.ledger.cash,10434)
    def test_price_precision(self):
        self.assertEqual(cents(".50"),50)
        self.assertIsNone(cents(".505"))
        self.assertIsNone(cents("NaN"))
