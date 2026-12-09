import unittest
from demo_ledger import DemoLedger

class DemoLedgerTests(unittest.TestCase):
    def test_initial_balance(self):
        self.assertEqual(DemoLedger().cash, 10000)

    def test_round_trip(self):
        d = DemoLedger()
        d.debit(450, 16, 500, 500)
        d.credit(720, 11)
        self.assertEqual(d.cash, 10243)
        self.assertEqual(d.spent, 466)

    def test_fee_budget(self):
        d = DemoLedger()
        with self.assertRaises(ValueError):
            d.debit(500, 1, 500, 1000)
        self.assertEqual(d.cash, 10000)

    def test_cumulative_limit(self):
        d = DemoLedger()
        d.debit(400, 10, 500, 500)
        with self.assertRaises(ValueError):
            d.debit(100, 1, 500, 500)
        self.assertEqual(d.cash, 9590)

    def test_invalid_amounts(self):
        d = DemoLedger()
        with self.assertRaises(ValueError):
            d.debit(-1, 0, 500, 500)
        with self.assertRaises(ValueError):
            d.credit(10, 11)
