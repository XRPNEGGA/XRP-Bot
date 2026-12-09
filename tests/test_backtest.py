import unittest

from backtest import run_chronological_backtest, _prepare_rows


def make_rows(count=200):
    rows = []
    for index in range(count):
        # A synthetic, deterministic signal for testing the pipeline only.
        move = 0.08 if index % 2 else -0.08
        outcome = "yes" if move > 0 else "no"
        rows.append({
            "market_ticker": f"TEST-{index}",
            "feature_timestamp": 1_800_000_000 + index * 900,
            "market_open_ts": 1_800_000_000 + index * 900 - 840,
            "market_close_ts": 1_800_000_000 + index * 900 + 60,
            "kalshi_candle_timestamp": 1_800_000_000 + index * 900,
            "binance_last_candle_timestamp": 1_800_000_000 + index * 900,
            "outcome": outcome,
            "xrp_open": 1.0,
            "xrp_high": 1.0 + abs(move) + 0.01,
            "xrp_low": 1.0 - abs(move) - 0.01,
            "xrp_close": 1.0 * (1.0 + move),
            "xrp_volume": 1000 + index,
            "yes_bid": 0.45 if outcome == "yes" else 0.35,
            "yes_ask": 0.49 if outcome == "yes" else 0.39,
            "kalshi_price": 0.47,
            "kalshi_volume": 20 + index,
        })
    return rows


class ChronologicalBacktestTests(unittest.TestCase):
    def test_preparation_filters_bad_rows_and_deduplicates_tickers(self):
        rows = make_rows(60)
        rows.append(dict(rows[0]))
        rows.append({
            "market_ticker": "BAD",
            "feature_timestamp": 123,
            "outcome": "unknown",
        })
        prepared = _prepare_rows(rows)
        self.assertEqual(len(prepared), 60)
        self.assertEqual(prepared[0]["ticker"], "TEST-0")
        self.assertLessEqual(
            prepared[0]["timestamp"],
            prepared[-1]["timestamp"],
        )

    def test_backtest_uses_chronological_train_validation_test_splits(self):
        report = run_chronological_backtest(make_rows(200))
        self.assertEqual(report["status"], "completed")
        self.assertTrue(report["results_research_usable"])
        self.assertEqual(report["temporal_integrity"]["status"], "passed")
        split = report["split"]
        self.assertEqual(split["training_rows"], 140)
        self.assertEqual(split["validation_rows"], 30)
        self.assertEqual(split["test_rows"], 30)
        results = report["results"]
        self.assertLess(
            results["train"]["period"]["end_timestamp"],
            results["validation"]["period"]["start_timestamp"],
        )
        self.assertLess(
            results["validation"]["period"]["end_timestamp"],
            results["test"]["period"]["start_timestamp"],
        )

    def test_backtest_reports_model_and_market_baseline_without_enabling_trading(self):
        report = run_chronological_backtest(make_rows(200))
        test = report["results"]["test"]
        self.assertIn("brier_score", test["logistic_model"])
        self.assertIn("brier_score", test["kalshi_midpoint_baseline"])
        self.assertFalse(report["probability_model_validated"])
        self.assertFalse(report["live_trading_enabled"])
        self.assertFalse(report["trade_simulation_enabled"])


    def test_future_feature_candles_are_rejected_and_audited(self):
        rows = make_rows(60)
        rows[0]["kalshi_candle_timestamp"] = rows[0]["feature_timestamp"] + 1
        rows[1]["binance_last_candle_timestamp"] = rows[1]["feature_timestamp"] + 1
        report = run_chronological_backtest(rows)
        self.assertEqual(report["temporal_integrity"]["future_kalshi_candles"], 1)
        self.assertEqual(report["temporal_integrity"]["future_binance_candles"], 1)
        self.assertEqual(report["temporal_integrity"]["status"], "failed")
        self.assertFalse(report["results_research_usable"])
        self.assertFalse(report["test_logistic_brier_beats_kalshi_midpoint"])
        self.assertEqual(report["usable_rows"], 58)

    def test_report_includes_prediction_distribution_and_confusion_matrix(self):
        report = run_chronological_backtest(make_rows(200))
        metrics = report["results"]["test"]["logistic_model"]
        self.assertIn("predicted_yes_rate_at_50pct", metrics)
        self.assertIn("confusion_matrix_at_50pct", metrics)
        self.assertIn("probability_min", metrics)
        self.assertIn("probability_max", metrics)

    def test_feature_group_comparison_uses_matched_rows(self):
        rows = make_rows(200)
        rows[-1].update(yes_bid=None, yes_ask=None, kalshi_price=None)
        report = run_chronological_backtest(rows)
        comparison = report["results"]["test"]["matched_model_comparison"]
        self.assertEqual(set(comparison), {"xrp_only", "kalshi_only", "combined", "market_baseline"})
        for metrics in comparison.values():
            self.assertEqual(metrics["count"], 29)
        self.assertTrue(report["comparison_is_exploratory"])
        self.assertFalse(report["live_trading_enabled"])

    def test_small_dataset_is_not_fitted(self):
        report = run_chronological_backtest(make_rows(20))
        self.assertEqual(report["status"], "insufficient_data")
        self.assertFalse(report["probability_model_validated"])


if __name__ == "__main__":
    unittest.main()
