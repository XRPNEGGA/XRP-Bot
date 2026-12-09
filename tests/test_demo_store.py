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
    def test_completed_ticker_cannot_reenter_after_restart(self):
        with tempfile.TemporaryDirectory() as directory:
            path = Path(directory) / "state.json"
            engine = load(path)
            quotes = {"YES": (48, 50), "NO": (50, 52)}
            engine.active = True
            engine.step("A", .8, quotes, 100, 500, 1, 180)
            engine.settle("A", "YES")
            save(engine, path)

            restored = load(path)
            restored.active = True
            restored.step("A", .8, quotes, 100, 500, 1, 180)
            self.assertIsNone(restored.position)
            self.assertEqual(len(restored.history), 1)
            self.assertEqual(restored.ledger.spent, engine.ledger.spent)
            restored.step("B", .8, quotes, 100, 500, 1, 180)
            self.assertEqual(restored.position["ticker"], "B")

    def test_corrupt(self):
        with tempfile.TemporaryDirectory() as d:
            path=Path(d)/"state.json"
            path.write_text("bad")
            with self.assertRaises(ValueError):
                load(path)
