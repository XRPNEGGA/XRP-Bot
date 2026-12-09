import unittest
from demo_engine import DemoEngine

class EngineTests(unittest.TestCase):
    def setUp(self):
        self.e = DemoEngine()
        self.q = {"YES":(48,50),"NO":(50,52)}
    def step(self, ticker="A", quotes=None, age=1):
        self.e.step(ticker,.8,quotes or self.q,500,500,age,300)
    def test_inactive(self):
        self.step()
        self.assertIsNone(self.e.position)
    def test_lifecycle(self):
        self.e.active = True
        self.step()
        self.assertEqual(self.e.ledger.cash,9534)
        self.e.active = False
        self.step(quotes={"YES":(80,81)})
        self.assertIsNone(self.e.position)
        self.assertEqual(self.e.history[0]["net"],243)
        self.assertEqual(self.e.ledger.cash,10243)
    def test_settlement(self):
        self.e.active = True
        self.step()
        self.e.settle("B","YES")
        self.assertIsNotNone(self.e.position)
        self.e.settle("A","NO")
        self.assertEqual(self.e.ledger.cash,9534)
        self.assertEqual(self.e.history[0]["net"],-466)
    def test_stale_and_limit(self):
        self.e.active = True
        self.step(age=11)
        self.assertIsNone(self.e.position)
        self.step()
        self.e.settle("A","YES")
        self.step("B")
        self.assertIsNone(self.e.position)
