import unittest

from historical_collector import (
    _aggregate_xrp_window,
    _select_candle_at_or_before,
)


class HistoricalFeatureTests(unittest.TestCase):
    def setUp(self):
        # Minute candles close at 60, 120, ... 900 seconds.
        self.rows = {
            timestamp: {
                "xrp_open": 1.0 + timestamp / 10000,
                "xrp_high": 1.1 + timestamp / 10000,
                "xrp_low": 0.9 + timestamp / 10000,
                "xrp_close": 1.05 + timestamp / 10000,
                "xrp_volume": 10.0,
            }
            for timestamp in range(60, 901, 60)
        }
        self.timestamps = sorted(self.rows)

    def test_xrp_features_stop_at_pre_expiry_cutoff(self):
        # Contract opens at 0, closes at 900; cutoff is 60 seconds early.
        features = _aggregate_xrp_window(
            self.rows,
            self.timestamps,
            open_ts=0,
            cutoff_ts=840,
        )
        self.assertIsNotNone(features)
        self.assertEqual(features["binance_candle_count"], 14)
        self.assertEqual(features["binance_expected_candle_count"], 14)
        self.assertEqual(features["xrp_close"], self.rows[840]["xrp_close"])
        self.assertNotEqual(features["xrp_close"], self.rows[900]["xrp_close"])

    def test_xrp_window_excludes_candle_at_or_before_open(self):
        features = _aggregate_xrp_window(
            self.rows,
            self.timestamps,
            open_ts=60,
            cutoff_ts=840,
        )
        self.assertIsNotNone(features)
        self.assertEqual(features["binance_candle_count"], 13)
        self.assertEqual(features["xrp_open"], self.rows[120]["xrp_open"])

    def test_xrp_window_rejects_insufficient_coverage(self):
        sparse_rows = {
            timestamp: value
            for timestamp, value in self.rows.items()
            if timestamp in (60, 120, 180)
        }
        features = _aggregate_xrp_window(
            sparse_rows,
            sorted(sparse_rows),
            open_ts=0,
            cutoff_ts=840,
        )
        self.assertIsNone(features)

    def test_kalshi_selection_uses_latest_candle_not_after_cutoff(self):
        candles = [
            {"end_period_ts": 780, "price": {"close_dollars": "0.42"}},
            {"end_period_ts": 840, "price": {"close_dollars": "0.47"}},
            {"end_period_ts": 900, "price": {"close_dollars": "0.99"}},
        ]
        candle, timestamp = _select_candle_at_or_before(candles, 840)
        self.assertEqual(timestamp, 840)
        self.assertEqual(candle["price"]["close_dollars"], "0.47")

    def test_kalshi_selection_returns_none_when_no_pre_cutoff_candle(self):
        candle, timestamp = _select_candle_at_or_before(
            [{"end_period_ts": 900}],
            840,
        )
        self.assertIsNone(candle)
        self.assertIsNone(timestamp)


    def test_kalshi_batches_respect_shared_range_response_budget(self):
        from historical_collector import (
            KALSHI_BATCH_CANDLE_BUDGET,
            _batch_candle_budget,
            _build_live_candle_batches,
        )

        markets = []
        first_open = 1_800_000_000
        for index in range(100):
            open_ts = first_open + index * 900
            markets.append({
                "ticker": f"KXXRP15M-TEST-{index}",
                "open_time": open_ts,
                "close_time": open_ts + 900,
            })

        batches = _build_live_candle_batches(markets)
        self.assertGreater(len(batches), 1)
        self.assertEqual(sum(len(batch) for batch in batches), 100)
        for batch in batches:
            self.assertLessEqual(
                _batch_candle_budget(batch),
                KALSHI_BATCH_CANDLE_BUDGET,
            )


if __name__ == "__main__":
    unittest.main()
