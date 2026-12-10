import unittest
from fractions import Fraction
from unittest.mock import Mock

import requests

from demo_strategy import choose_entry
from research.observe import read
from research.replay import Execution, Rule, offer, simulate, summarize
from research.study import align


def tick(ts=60, remaining=840, probability=.8, bid=48, ask=50):
    return dict(time=ts, remaining=remaining, quotes={"YES": (bid, ask), "NO": (100-ask, 100-bid)},
                p={"existing": probability}, signals=(.4, .2, .1, .1, .3, .5, 1, 1), condition="rising")


def market(ticker="A", opened=0, day=0, outcome="YES", ticks=None):
    return dict(ticker=ticker, open=opened, day=day, outcome=outcome,
                settled=opened+905, ticks=ticks or [tick(opened+60)])


class ResearchTests(unittest.TestCase):
    def test_quotes_and_fee_inclusive_offers_match_existing_policy(self):
        for p in (.15, .5, .8):
            quotes = tick(probability=p)["quotes"]
            choices = [offer(tick(probability=p), p, side, Rule(), 500, Execution()) for side in quotes]
            actual = max((choice[:5] for choice in choices if choice), default=None)
            self.assertEqual(actual, choose_entry(p, quotes, 500, 0, 840))
        self.assertIsNone(offer(tick(), .8, "YES", Rule(payout_multiple=2), 500, Execution()))
        self.assertEqual(offer(tick(), .8, "YES", Rule(), 500,
                               Execution(max_quantity=1, fee_rate=Fraction(9, 100)))[2:5], (1, 50, 53))

    def test_exit_counts_and_fee_accounting(self):
        row = market(ticks=[tick(), tick(120, 780, bid=80, ask=81)])
        trades, _ = simulate([row], Rule())
        result = summarize([row], trades)
        self.assertEqual(result["by_exit"]["target"]["trades"], 1)
        self.assertEqual(result["fees"], 27)
        self.assertEqual(result["net"], 243)
        held, _ = simulate([row], Rule(exit="hold"))
        self.assertEqual(held[0]["net"], 434)
        self.assertEqual(held[0]["reason"], "settlement")

    def test_delay_requires_a_later_executable_quote(self):
        rows = [market(ticks=[tick(), tick(120, 780, bid=54, ask=55)])]
        self.assertFalse(simulate(rows, Rule(), Execution(delay=True))[0])
        rows[0]["ticks"][1] = tick(120, 780)
        trades, _ = simulate(rows, Rule(), Execution(delay=True))
        self.assertEqual(trades[0]["time"], 120)

    def test_account_caps_cash_and_explicit_resets(self):
        rows = [market("A"), market("B", 900), market("C", 1800, 1, outcome="NO")]
        trades, ledger = simulate(rows, Rule(exit="hold"), session=500)
        self.assertEqual([t["ticker"] for t in trades], ["A"])
        self.assertEqual((ledger["cash"], ledger["spent"]), (10434, 466))
        trades, ledger = simulate(rows, Rule(exit="hold"), session=500, reset_days=[1])
        self.assertEqual([t["ticker"] for t in trades], ["A", "C"])
        self.assertEqual((ledger["cash"], ledger["spent"]), (9968, 466))
        self.assertEqual(summarize(rows, trades)["drawdown"], 466)

    def test_account_waits_for_resolution_then_can_enter_next_contract(self):
        rows = [market("A"), market("B", 900)]
        trades, _ = simulate(rows, Rule(exit="hold"), session=1000)
        self.assertEqual([t["ticker"] for t in trades], ["A", "B"])
        self.assertGreaterEqual(trades[1]["time"], rows[0]["settled"])
        with self.assertRaisesRegex(ValueError, "Duplicate market"):
            simulate([rows[0], rows[0]], Rule(), session=1000)

    def test_protection_bounds_worst_case_new_loss(self):
        trades, ledger = simulate([market(outcome="NO")], Rule(exit="hold"), session=500,
                                  protection=dict(daily_loss=53, daily_spend=500, drawdown=60, loss_streak=1))
        self.assertEqual(trades[0]["quantity"], 1)
        self.assertEqual(ledger["cash"], 9948)

    def test_align_rejects_future_inputs_and_withholds_stale_kalshi_features(self):
        row = dict(market_ticker="A", market_open_ts=0, market_close_ts=900, settlement_ts=905,
                   feature_timestamp=120, binance_last_candle_timestamp=120, kalshi_candle_timestamp=60,
                   xrp_open=1, xrp_close=1.1, xrp_high=1.11, xrp_low=.95, xrp_volume=100,
                   yes_bid=.48, yes_ask=.50, kalshi_volume=10, outcome="yes")
        markets, audit = align([row, dict(row, feature_timestamp=180, kalshi_candle_timestamp=181),
                                dict(row, feature_timestamp=240, binance_last_candle_timestamp=241)])
        self.assertEqual(audit["rejected_price_time"], 1)
        self.assertEqual(audit["rejected_future_quote"], 1)
        self.assertIsNone(markets[0]["ticks"][0]["quotes"])
        self.assertEqual(markets[0]["ticks"][0]["features"][4:7], [None, None, None])

    def test_observer_reports_failed_reads_without_manufactured_data(self):
        session = Mock()
        session.get.side_effect = requests.Timeout()
        actual = read(session, "https://example.invalid")
        self.assertEqual(actual["error"], "Timeout")
        self.assertIsNone(actual["result"])
        self.assertGreaterEqual(actual["receipt_ns"], actual["request_ns"])
