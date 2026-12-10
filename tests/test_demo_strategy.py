import unittest
from demo_strategy import choose_entry, exit_reason

class StrategyTests(unittest.TestCase):
    def setUp(self):
        self.quotes = {"YES": (48,50), "NO": (50,52)}
    def test_yes(self):
        self.assertEqual(choose_entry(.8,self.quotes,500,1,300)[1],"YES")
    def test_no(self):
        self.assertEqual(choose_entry(.2,self.quotes,500,1,300)[1],"NO")
    def test_no_edge(self):
        self.assertIsNone(choose_entry(.5,self.quotes,500,1,300))
    def test_stale(self):
        self.assertIsNone(choose_entry(.8,self.quotes,500,11,300))
    def test_expiry(self):
        self.assertEqual(choose_entry(.8,self.quotes,500,1,89)[1], "YES")
        self.assertEqual(choose_entry(.8,self.quotes,500,1,.25)[1], "YES")
        self.assertIsNone(choose_entry(.8,self.quotes,500,1,0))
        self.assertIsNone(choose_entry(.8,self.quotes,500,1,-1))
    def test_budget(self):
        self.assertIsNone(choose_entry(.8,self.quotes,1,1,300))
    def test_exit(self):
        self.assertEqual(exit_reason(80,50,1,300),"target")
        self.assertEqual(exit_reason(40,50,1,300),"loss_limit")
        self.assertEqual(exit_reason(50,50,1,60),"expiry_protection")
        self.assertIsNone(exit_reason(80,50,11,300))
        self.assertIsNone(exit_reason(80,50,1,0))
