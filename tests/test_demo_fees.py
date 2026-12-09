import unittest
from demo_fees import estimated_fee_cents, affordable_contracts

class DemoFeeTests(unittest.TestCase):
    def test_rounding(self):
        self.assertEqual(estimated_fee_cents(9,50),16)
        self.assertEqual(estimated_fee_cents(9,70),14)
    def test_budget(self):
        self.assertEqual(affordable_contracts(500,50),9)
        self.assertEqual(affordable_contracts(0,50),0)
    def test_boundary(self):
        self.assertEqual(affordable_contracts(52,50),1)
        self.assertEqual(affordable_contracts(51,50),0)
    def test_invalid(self):
        with self.assertRaises(ValueError):
            estimated_fee_cents(1,101)
        with self.assertRaises(ValueError):
            affordable_contracts(500,0)
