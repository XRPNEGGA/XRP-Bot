import unittest
from demo_model import PaperProbabilityModel

class PaperModelTests(unittest.TestCase):
    def row(self,i):
        close=1000+i*900
        return dict(market_ticker=str(i),market_close_ts=close,market_open_ts=close-900,feature_timestamp=close-180,binance_last_candle_timestamp=close-180,xrp_open=1,xrp_high=1.1,xrp_low=.9,xrp_close=1.05 if i%2 else .95,xrp_volume=100,outcome="yes" if i%2 else "no")
    def test_fit_and_predict(self):
        m=PaperProbabilityModel()
        self.assertTrue(m.fit([self.row(i) for i in range(60)],100000))
        r=self.row(120)
        self.assertGreater(m.predict(r,r["feature_timestamp"]),0)
        self.assertIsNone(m.predict(r,r["feature_timestamp"]+11))
    def test_wrong_training_cutoff(self):
        m=PaperProbabilityModel()
        rows=[self.row(i) for i in range(60)]
        for r in rows:r["feature_timestamp"]=r["market_close_ts"]-60
        self.assertFalse(m.fit(rows,100000))
    def test_unfitted(self):
        self.assertIsNone(PaperProbabilityModel().predict({},0))
    def test_future_training(self):
        self.assertFalse(PaperProbabilityModel().fit([self.row(i) for i in range(60)],0))
