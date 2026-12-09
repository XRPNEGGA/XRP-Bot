import tempfile
import unittest
from pathlib import Path
from demo_store import load, save

class StoreTests(unittest.TestCase):
    def test_roundtrip(self):
        with tempfile.TemporaryDirectory() as d:
            path=Path(d)/"state.json"
            e=load(path)
            e.active=True
            e.step("A",.8,{"YES":(48,50)},500,500,1,300)
            save(e,path)
            restored=load(path)
            self.assertEqual(restored.ledger.cash,9534)
            self.assertEqual(restored.position,e.position)
            self.assertFalse(restored.active)
            restored.settle("A","yes".upper())
            save(restored,path)
            self.assertEqual(load(path).ledger.cash,10434)
            self.assertEqual(len(load(path).history),1)
    def test_corrupt(self):
        with tempfile.TemporaryDirectory() as d:
            path=Path(d)/"state.json"
            path.write_text("bad")
            with self.assertRaises(ValueError):
                load(path)
