from datetime import datetime, timezone
import importlib.util
from io import StringIO
import json
from pathlib import Path
from tempfile import TemporaryDirectory
import unittest
from unittest.mock import Mock, patch

from prospective.journal import Journal, epoch_ms
from prospective.model import book_top, fit, observe, predict, score, training_data
from prospective.paper import Trial, account, freeze, on_book
from prospective.record import Kalshi, import_benchmark, kalshi_headers, store_xrp

START = 1800000000000


def iso(ms):
    return datetime.fromtimestamp(ms / 1000, timezone.utc).isoformat()


def market():
    return dict(open_time=iso(START), close_time=iso(START + 900_000), floor_strike=1.50)


def book(request, quantity="20.00"):
    return dict(request_ms=request, orderbook_fp=dict(
        yes_dollars=[["0.4800", "18.00"]], no_dollars=[["0.5000", quantity]],
    ))


def manifest():
    artifact = dict(cutoff=START - 1, models={
        name: dict(mean=[0] * size, scale=[1] * size, coef=[0] * size, intercept=2.3,
                   calibration_slope=1, calibration_offset=0)
        for name, size in (("kalshi_time", 4), ("combined_time", 9))
    })
    return freeze(artifact, START, 30)


class ProspectiveTests(unittest.TestCase):
    def setUp(self):
        self.temp = TemporaryDirectory()
        self.addCleanup(self.temp.cleanup)
        self.root = Path(self.temp.name)
        self.journal = Journal(self.root / "events.sqlite")
        self.trial = self.root / "trial.sqlite"

    def test_timezone_future_receipt_and_durable_trade_dedup(self):
        with self.assertRaises(ValueError):
            epoch_ms("2026-01-01T00:00:00")
        with self.assertRaises(ValueError):
            store_xrp(self.journal, dict(p="1.5", q="2", T=START + 1, a=12), START)
        store_xrp(self.journal, dict(p="1.5", q="2", T=START, a=12), START)
        reopened = Journal(self.journal.path)
        store_xrp(reopened, dict(p="1.5", q="2", T=START, a=12), START + 1)
        self.assertEqual(len(list(reopened.events())), 1)

    def test_kalshi_trade_watermark_and_settlement_recovery(self):
        self.journal.save_state("markets", {"A": START - 1})
        kalshi = Kalshi(Journal(self.journal.path), Mock())
        trade = dict(created_time=iso(START - 1000), trade_id="T1")
        with patch("prospective.record.now_ms", return_value=START), patch.object(kalshi, "get", side_effect=[
            ({"markets": []}, START, START),
            ({"market": {"status": "finalized", "result": "yes", "expiration_value": "1.53"}}, START, START),
            ({"trades": [trade]}, START, START),
        ]):
            kalshi.cycle()
        events = list(self.journal.events())
        self.assertEqual([e["kind"] for e in events], ["discovery", "settlement", "trade"])
        self.assertEqual(events[1]["payload"]["expiration_value"], "1.53")
        self.assertEqual(self.journal.load_state("markets", None), {})
        self.assertEqual(self.journal.load_state("trades:A", None), START - 1000)

    def test_paginated_trade_recovery_resumes_saved_cursor(self):
        def trade(identifier):
            return dict(trade_id=str(identifier), created_time=iso(START + identifier))

        kalshi = Kalshi(self.journal, Mock())
        with patch.object(kalshi, "get", side_effect=[
            ({"trades": [trade(3)], "cursor": "page2"}, START + 10, START),
            ({"trades": [trade(2)], "cursor": "page3"}, START + 10, START),
        ]):
            self.assertFalse(kalshi.save_trades("A"))
        self.assertIsNone(self.journal.load_state("trades:A", None))
        restarted = Kalshi(Journal(self.journal.path), Mock())
        with patch.object(restarted, "get", return_value=({"trades": [trade(1)]}, START + 11, START)) as get:
            self.assertTrue(restarted.save_trades("A"))
            self.assertEqual(get.call_args.args[1]["cursor"], "page3")
        self.assertEqual(self.journal.load_state("trades:A", None), START + 3)
        self.assertEqual(len(list(self.journal.events())), 3)

    def test_snapshot_does_not_use_prices_received_during_or_after_request(self):
        req = START + 50_000
        event = dict(ticker="A", receipt_ms=req + 200, payload=book(req))
        prices = [(req - 40_000, req - 40_000, 1.45), (req + 100, req - 10, 3.00)]
        self.assertIsNone(observe(event, market(), prices)["combined_time"])
        prices.insert(1, (req - 100, req - 100, 1.50))
        result = observe(event, market(), prices)
        self.assertAlmostEqual(result["combined_time"][4], 100 * (1.50 / 1.45 - 1))
        self.assertEqual(result["time_bucket"], "600-900s")
        self.assertIsNone(observe(dict(event, receipt_ms=req + 2501), market(), prices))

    def test_fractional_touch_is_not_replaced_with_worse_whole_cent_quote(self):
        data = book(START)
        data["orderbook_fp"]["yes_dollars"].append(["0.4810", "2.00"])
        self.assertIsNone(book_top(data))
        self.assertEqual(book_top(book(START))["YES"], (48, 50, 20))

    def test_delayed_partial_fill_and_restart_are_account_isolated(self):
        frozen = manifest()
        self.journal.append("market", "A", market(), receipt_ms=START)
        self.journal.append("book", "A", book(START + 31_000), receipt_ms=START + 31_100)
        run = Trial(self.trial, self.journal, frozen, create=True)
        self.assertEqual(run.advance(), 2)
        restarted = Trial(self.trial, self.journal, frozen)
        self.journal.append("book", "A", book(START + 32_000), receipt_ms=START + 32_250)
        restarted.advance()
        self.assertEqual(restarted.report()["accounts"]["kalshi_time"]["filled"], 0)
        self.journal.append("book", "A", book(START + 32_200, "4"), receipt_ms=START + 32_300)
        restarted.advance()
        ledgers = restarted.report()["accounts"]
        self.assertEqual(ledgers["kalshi_time"]["position"]["quantity"], 2)
        self.assertEqual(ledgers["kalshi_time"]["partial"], 1)
        self.assertEqual(ledgers["kalshi_time"]["cash"], 9894)
        self.assertEqual(ledgers["combined_time"]["cash"], 10000)
        self.assertEqual(ledgers["no_trade"]["submitted"], 0)
        self.journal.append("settlement", "A", {"result": "yes"}, receipt_ms=START + 901_000)
        restarted.advance()
        reopened = Trial(self.trial, self.journal, frozen)
        self.assertEqual(reopened.advance(), 0)
        report = reopened.report()
        self.assertEqual(report["accounts"]["kalshi_time"]["cash"], 10094)
        self.assertEqual(report["accounts"]["kalshi_time"]["net"], 94)
        self.assertEqual(report["markets_labeled"], 1)
        self.assertEqual(report["probability_metrics"]["all"]["paired_count"], 0)

    def test_rejects_changed_manifest_and_under_duration_trial(self):
        frozen = manifest()
        Trial(self.trial, self.journal, frozen, create=True)
        with self.assertRaisesRegex(ValueError, "Manifest changed"):
            Trial(self.trial, self.journal, dict(frozen, edge=2))
        with self.assertRaises(ValueError):
            freeze(frozen["artifact"], START, 29)
        with self.assertRaises(ValueError):
            Trial(self.journal.path, self.journal, frozen, create=True)

    def test_delayed_fill_rejects_worse_quote_and_late_signals(self):
        params = manifest()
        state = account()
        first = observe(dict(ticker="A", receipt_ms=START + 100, payload=book(START)), market(), [])
        self.assertEqual(on_book(state, first, .9, params)["type"], "intent")
        worse = book(START + 1200)
        worse["orderbook_fp"]["no_dollars"] = [["0.4800", "20"]]
        later = observe(dict(ticker="A", receipt_ms=START + 1300, payload=worse), market(), [])
        self.assertEqual(on_book(state, later, .9, params)["type"], "miss")
        self.assertEqual(state["cash"], 10000)
        self.assertIsNone(on_book(state, dict(later, close=START + 1800), .9, params))

    def test_holdout_labels_are_not_usable_before_observation(self):
        self.journal.append("market", "A", market(), receipt_ms=START)
        self.journal.append("book", "A", book(START + 1), receipt_ms=START + 2)
        self.journal.append("settlement", "A", {"result": "no"}, receipt_ms=START + 901_000)
        self.assertFalse(training_data(self.journal.events(), START + 901_000))
        rows = training_data(self.journal.events(), START + 902_000)
        self.assertEqual(len(rows), 1)
        self.assertEqual(rows[0]["label"], 0)

    def test_scores_matched_models_by_time_regime_and_price(self):
        row = dict(label=1, p=dict(midpoint=.6, kalshi_time=.7, combined_time=.8),
                   time_bucket="0-60s", regime="rising", price_bucket="60-80c")
        missing = dict(row, label=0, p=dict(midpoint=.4, kalshi_time=.5, combined_time=None))
        metrics = score([row, missing])
        for key in ("all", "time_bucket:0-60s", "price_bucket:60-80c", "regime:rising"):
            self.assertEqual(metrics[key]["paired_count"], 1)
            self.assertAlmostEqual(metrics[key]["paired"]["combined_minus_kalshi_brier"], -.05)
            self.assertEqual(metrics[key]["models"]["kalshi_time"]["count"], 2)

    @unittest.skipUnless(importlib.util.find_spec("sklearn"), "Install prospective requirements for fit test")
    def test_full_duration_training_uses_chronological_calibration(self):
        rows = []
        for index in range(110):
            opened = START + index * 900_000
            for remaining, segment in ((30, "0-60s"), (120, "60-180s"), (270, "180-360s"),
                                       (480, "360-600s"), (780, "600-900s")):
                features = [.4 if index % 2 == 0 else .6, .02, remaining / 900, .5 * remaining / 900]
                rows.append(dict(ticker=str(index), opened=opened, time=opened + (900-remaining)*1000,
                                 close=opened + 900000, resolved=opened + 900001, time_bucket=segment,
                                 label=index % 2, kalshi_time=features, combined_time=features + [0]*5))
        model = fit(rows, START + 111*900000)
        self.assertLess(model["calibration_start"], model["cutoff"])
        self.assertGreater(predict(model, rows[-1], "combined_time"), .5)
        with self.assertRaisesRegex(ValueError, "remaining-time"):
            fit([row for row in rows if row["time_bucket"] == "0-60s"], START + 111*900000)

    def test_benchmark_relay_keeps_official_provenance_and_rejects_other_symbols(self):
        source = dict(symbol="XRPUSD_RTI", source_id="authorized-fixture", source_time=iso(START), value="1.53")
        with patch("prospective.journal.now_ms", return_value=START + 30):
            import_benchmark(self.journal, StringIO(json.dumps(source)))
            with self.assertRaises(ValueError):
                import_benchmark(self.journal, StringIO(json.dumps(dict(source, symbol="XRPUSDT"))))
        event, = self.journal.events()
        self.assertEqual(event["kind"], "benchmark")
        self.assertEqual(event["source_ms"], START)
        self.assertEqual(event["payload"]["source_id"], "authorized-fixture")

    def test_trial_report_matches_baseline_read_only(self):
        frozen = manifest()
        run = Trial(self.trial, self.journal, frozen, create=True)
        self.journal.append("market", "A", market(), receipt_ms=START)
        exported = self.root / "baseline-copy.json"
        data = {"history": [
            dict(ticker="A", net=50, entry_fee=10, exit_fee=12),
            dict(ticker="B", net=-100, entry_fee=11, exit_fee=0),
        ]}
        exported.write_text(json.dumps(data))
        self.assertEqual(run.baseline_summary(exported)["net"], 50)
        self.assertEqual(json.loads(exported.read_text()), data)
        self.assertEqual(run.report()["accounts"]["no_trade"]["net"], 0)

    @unittest.skipUnless(importlib.util.find_spec("cryptography"), "Install prospective requirements for signing test")
    def test_kalshi_auth_signs_only_the_market_data_handshake(self):
        from base64 import b64decode
        from cryptography.hazmat.primitives import hashes
        from cryptography.hazmat.primitives.asymmetric import padding, rsa

        key = rsa.generate_private_key(public_exponent=65537, key_size=2048)
        headers = kalshi_headers("fixture-id", key, START)
        key.public_key().verify(
            b64decode(headers["KALSHI-ACCESS-SIGNATURE"]),
            f"{START}GET/trade-api/ws/v2".encode(),
            padding.PSS(mgf=padding.MGF1(hashes.SHA256()), salt_length=padding.PSS.DIGEST_LENGTH),
            hashes.SHA256(),
        )

    def test_paired_calibration_interval_uses_time_blocks(self):
        row = dict(label=1, p=dict(midpoint=.6, kalshi_time=.7, combined_time=.8),
                   time_bucket="0-60s", regime="rising", price_bucket="60-80c")
        rows = [dict(row, day=day) for day in range(10)]
        low, high = score(rows)["all"]["paired"]["brier_delta_ci95"]
        self.assertAlmostEqual(low, -.05)
        self.assertAlmostEqual(high, -.05)
