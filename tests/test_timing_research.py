import unittest
from unittest.mock import patch

from timing_research import compare_entry_timing


class TimingResearchTests(unittest.TestCase):
    def test_compares_three_policies_on_common_later_markets(self):
        rows = []
        for i in range(10):
            opened = 900 * i
            close = opened + 900
            for lag in (840, 480, 180, 60):
                feature = close - lag
                rows.append({
                    "market_ticker": str(i),
                    "market_open_ts": opened,
                    "market_close_ts": close,
                    "settlement_ts": 10000 if i == 6 else close + 5,
                    "feature_timestamp": feature,
                    "binance_last_candle_timestamp": feature,
                    "kalshi_candle_timestamp": feature + (1 if i == 7 and lag == 840 else 0),
                    "yes_bid": .48,
                    "yes_ask": .50,
                    "outcome": "yes",
                })
        with patch("timing_research.PaperProbabilityModel") as factory:
            model = factory.return_value
            model.fit.return_value = True
            model.predict.return_value = .8
            report = compare_entry_timing(rows)

        self.assertEqual(report["status"], "completed")
        model.fit.assert_called_once()
        training, first_test_open = model.fit.call_args.args
        self.assertEqual(first_test_open, 6300)
        self.assertEqual({row["market_ticker"] for row in training}, set("012345"))
        self.assertEqual(report["variable"]["entry_counts_by_seconds_remaining"], {480: 1, 840: 2})
        self.assertEqual(report["fixed_180_seconds"]["entry_counts_by_seconds_remaining"], {180: 3})
        self.assertEqual(report["fixed_60_seconds"]["entry_counts_by_seconds_remaining"], {60: 3})
        for strategy in ("variable", "fixed_180_seconds", "fixed_60_seconds"):
            self.assertEqual(report[strategy]["markets"], 3)
            self.assertEqual(report[strategy]["trades"], 3)
        self.assertEqual(report["variable"]["estimated_fees_cents"], 96)
        self.assertEqual(report["fixed_180_seconds"]["estimated_fees_cents"], 96)
        self.assertEqual(report["fixed_60_seconds"]["estimated_fees_cents"], 48)
