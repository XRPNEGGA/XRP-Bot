import json
import tempfile
import unittest
from dataclasses import replace
from pathlib import Path

from intelligence.attainable import targets, transitions
from intelligence.forecast import CHALLENGER
from intelligence.journal import prediction_log
from intelligence.replay import Execution, Policy, decision, offer, run


class AttainableTests(unittest.TestCase):
    def row(self, time, bid, ask, probability=.8):
        return dict(ticker="FIXTURE",time=time,remaining=900-time,band=4,buffer=.05,
                    label=1,top={"YES":(bid,ask,3),"NO":(100-ask,100-bid,3)},
                    **{CHALLENGER:probability})

    def test_price_cap_applies_to_executable_side(self):
        policy=Policy(entry_below=40,require_buffer=True)
        self.assertIsNone(offer(self.row(60,37,39),500,policy,Execution()))
        self.assertEqual(offer(self.row(60,34,36),500,policy,Execution())[1:3],("YES",37))
        self.assertEqual(offer(self.row(60,64,66,.2),500,policy,Execution())[1:3],("NO",37))
        self.assertIsNone(offer(dict(self.row(60,34,36),buffer=None),500,policy,Execution()))

    def test_target_requires_later_sale_pair_and_never_fills_at_a_peak(self):
        rows=[self.row(60,34,36),self.row(120,34,36),self.row(180,85,87),self.row(240,60,62)]
        labels=targets(rows,Execution())
        self.assertEqual(labels["FIXTURE",120,"YES"],59)
        self.assertIsNone(labels["FIXTURE",180,"YES"])
        stats=transitions(rows,labels,Execution())["YES"]
        self.assertEqual(stats["proxy_entries"],1)
        self.assertEqual(stats["80"],0)

    def test_adaptive_exit_still_uses_delayed_fill(self):
        rows=[self.row(60,34,36),self.row(120,34,36),dict(self.row(180,55,57),attainable_yes=54),
              self.row(240,55,57)]
        contract=dict(ticker="FIXTURE",opened=0,close=900,resolved=910,label=1)
        base=Policy(entry_below=40,exit="price_target")
        fixed=run({"FIXTURE":contract},rows,base,Execution())
        adaptive=run({"FIXTURE":contract},rows,replace(base,exit="adaptive_price"),Execution())
        self.assertEqual(fixed["trades"][0]["exit_time"],910)
        self.assertEqual(adaptive["trades"][0]["exit_time"],240)
        self.assertLess(adaptive["metrics"]["net"],fixed["metrics"]["net"])

    def test_frozen_predictions_store_every_row_and_reject_invalid_prices(self):
        fingerprint = "b" * 64
        rows = [
            dict(ticker="FIRST", observation_ms=1000, latest_input_ms=1000, decision_ms=1000,
                 model_hash=fingerprint, p_yes=.7, attainable_yes=62, buffer=.05),
            dict(ticker="SECOND", observation_ms=2000, latest_input_ms=1999, decision_ms=2000,
                 model_hash=fingerprint, p_yes=.6, attainable_no=33),
        ]
        with tempfile.TemporaryDirectory() as directory:
            path = Path(directory) / "predictions.jsonl"
            path.write_text("".join(json.dumps(row) + "\n" for row in rows))
            results = prediction_log(path, fingerprint, 1)
            self.assertEqual(results["FIRST", 1000]["attainable_yes"], 62)
            self.assertEqual(results["SECOND", 2000]["attainable_no"], 33)
            rows[0]["attainable_yes"] = 100
            path.write_text("".join(json.dumps(row) + "\n" for row in rows))
            with self.assertRaisesRegex(ValueError, "Invalid frozen experimental forecast"):
                prediction_log(path, fingerprint, 1)

    def test_immediate_exit_requires_a_later_executable_price(self):
        rows=[self.row(60,34,36),self.row(120,34,36),self.row(180,36,38)]
        market=dict(ticker="FIXTURE",opened=0,close=900,resolved=910,label=1)
        result=run({"FIXTURE":market},rows,Policy(entry_below=40,exit="immediate"),Execution())
        trade=result["trades"][0]
        self.assertEqual((trade["entry_time"],trade["exit_time"]),(120,180))
        self.assertEqual(trade["exit_reason"],"immediate_delayed_sale")
        self.assertLess(trade["net"],0)
