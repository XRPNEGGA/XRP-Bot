import unittest
from datetime import datetime, timezone
from demo_live import run_cycle
from demo_engine import DemoEngine

class Model:
    def predict(self,row,now):
        assert row["market_open_ts"] < row["binance_last_candle_timestamp"] <= row["feature_timestamp"] <= now < row["market_close_ts"]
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
        for elapsed in (-1, 900):
            self.cycle_at(elapsed)
            self.assertIsNone(self.e.position)
    def test_missing_candles(self):
        run_cycle(self.e,Model(),self.s,500,500,lambda a,b:{},lambda:self.now)
        self.assertIsNone(self.e.position)
    def test_inactive(self):
        self.e.active=False
        run_cycle(self.e,Model(),self.s,500,500,self.candles,lambda:self.now)
        self.assertIsNone(self.e.position)

    def cycle_at(self, elapsed, model=None, snapshot_age=0, budget=500, limit=500, candles=None):
        now = self.now - 720 + elapsed
        self.s["timestamp"] = datetime.fromtimestamp(now - snapshot_age, timezone.utc).isoformat()
        return run_cycle(self.e, model or Model(), self.s, budget, limit,
                         candles or self.candles, lambda: now)

    def test_entries_at_early_middle_and_late_points(self):
        for elapsed in (61, 420, 811, 841, 899.75):
            with self.subTest(elapsed=elapsed):
                self.e = DemoEngine()
                self.e.active = True
                self.cycle_at(elapsed)
                self.assertEqual(self.e.position["entry_fee"], 16)
                self.assertEqual(self.e.position["cost"], 466)
                self.assertEqual(self.e.ledger.spent, 466)
                self.assertEqual(self.e.ledger.cash, 9534)

    def test_no_entry_without_closed_candles_or_sufficient_edge_or_budget(self):
        class WeakModel:
            def predict(self, row, now):
                return .5

        self.cycle_at(59)
        self.cycle_at(450, model=WeakModel())
        self.cycle_at(850, budget=50)
        self.cycle_at(850, limit=50)
        self.assertIsNone(self.e.position)
        self.assertEqual(self.e.ledger.spent, 0)

    def test_stale_snapshot_and_duplicate_ticker_cannot_create_entries(self):
        self.cycle_at(180, snapshot_age=11)
        self.assertIsNone(self.e.position)
        self.cycle_at(181)
        self.e.settle("A", "YES")
        self.cycle_at(600)
        self.assertIsNone(self.e.position)
        self.assertEqual(len(self.e.history), 1)

    def test_weak_market_does_not_mask_another_qualifying_market(self):
        weak = dict(self.s["kalshi_markets"][0], ticker="weak", yes_bid=.77, yes_ask=.79)
        self.s["kalshi_markets"].insert(0, weak)
        self.cycle_at(450)
        self.assertEqual(self.e.position["ticker"], "A")
