import unittest
from datetime import datetime, timezone
from demo_live import run_cycle
from demo_engine import DemoEngine

class Model:
    def predict(self,row,now):
        assert row["market_close_ts"]-row["feature_timestamp"] == 180
        return .8

class LiveTests(unittest.TestCase):
    def setUp(self):
        self.now=1800000000
        stamp=lambda t: datetime.fromtimestamp(t,timezone.utc).isoformat()
        self.s={"timestamp":stamp(self.now),"kalshi_markets":[dict(ticker="A",open_time=stamp(self.now-720),close_time=stamp(self.now+180),yes_bid=.48,yes_ask=.50,no_bid=.50,no_ask=.52)]}
        self.e=DemoEngine()
        self.e.active=True
    def candles(self,start,end):
        return {t:dict(xrp_open=1,xrp_high=1.1,xrp_low=.9,xrp_close=1.05,xrp_volume=100) for t in range(start+60,end+1,60)}
    def test_entry(self):
        run_cycle(self.e,Model(),self.s,500,500,self.candles,lambda:self.now)
        self.assertEqual(self.e.ledger.cash,9534)
    def test_outside_window(self):
        run_cycle(self.e,Model(),self.s,500,500,self.candles,lambda:self.now-1)
        self.assertIsNone(self.e.position)
    def test_missing_candles(self):
        run_cycle(self.e,Model(),self.s,500,500,lambda a,b:{},lambda:self.now)
        self.assertIsNone(self.e.position)
    def test_inactive(self):
        self.e.active=False
        run_cycle(self.e,Model(),self.s,500,500,self.candles,lambda:self.now)
        self.assertIsNone(self.e.position)
