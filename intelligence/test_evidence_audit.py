import unittest

from intelligence.evidence_audit import gates
from intelligence.forecast import CHALLENGER
from intelligence.replay import Execution


class EvidenceAuditTests(unittest.TestCase):
    def test_counterfactual_preserves_original_filter(self):
        market=dict(ticker="X",opened=0,close=900,resolved=910,label=1)
        rows=[dict(market,time=t,band=4,remaining=900-t,top={"YES":(33,35,1),"NO":(65,67,1)},
                   buffer=.12,**{CHALLENGER:.44}) for t in (60,120)]
        result=gates(rows,{"X":market},Execution())
        self.assertEqual(result["side_observations"],4)
        self.assertEqual(result["first_gate"]["lost_to_buffer"],2)
        self.assertEqual(result["first_gate"]["counterfactual_raw_edge_and_delayed_proxy"],1)
        self.assertEqual(result["replay"]["filtered"]["buy_intents"],0)
        self.assertEqual(result["replay"]["without_buffer"]["buy_fill"],1)
