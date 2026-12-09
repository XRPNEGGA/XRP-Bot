import unittest
from datetime import datetime, timezone
from unittest.mock import patch

import historical_collector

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

    def test_resolved_market_window_can_span_both_kalshi_tiers(self):
        now = datetime(2026, 12, 9, tzinfo=timezone.utc)
        live = {"ticker": "B", "close_time": "2026-12-08T23:45:00Z", "_data_tier": "live"}
        archive = {"ticker": "A", "close_time": "2026-10-20T23:45:00Z", "_data_tier": "historical"}
        with (
            patch("historical_collector.datetime") as clock,
            patch("historical_collector._get_markets", side_effect=[[live], [archive]]) as fetch,
            patch("historical_collector._get_json", return_value={"market_settled_ts": "2026-11-01T00:00:00Z"}),
        ):
            clock.now.return_value = now
            clock.fromisoformat.side_effect = datetime.fromisoformat
            self.assertEqual(historical_collector.get_historical_markets(), [archive, live])
        self.assertEqual([call.args[3] for call in fetch.call_args_list], ["live", "historical"])

    def test_collector_keeps_every_pre_close_minute_and_never_reads_future_quotes(self):
        opened = 1800000000
        closed = opened + 900
        markets = [{
            "ticker": "A", "_data_tier": "live", "open_time": opened,
            "close_time": closed, "result": "yes", "settlement_ts": closed + 5,
        }]
        candles = {
            opened + elapsed: {
                "xrp_open": 1.0,
                "xrp_high": 3.0 if elapsed == 900 else 1.1,
                "xrp_low": .9,
                "xrp_close": 1.05,
                "xrp_volume": 100,
            }
            for elapsed in range(60, 901, 60)
        }
        quotes = {"A": [
            {"end_period_ts": opened + 120, "yes_bid": {"close_dollars": ".48"}},
            {"end_period_ts": closed, "yes_bid": {"close_dollars": ".99"}},
        ]}
        with (
            patch("historical_collector.get_historical_markets", return_value=markets),
            patch("historical_collector.get_binance_candles", return_value=candles),
            patch("historical_collector._batch_live_kalshi_candles", return_value=quotes),
        ):
            rows = historical_collector.collect_historical_data()
        self.assertEqual([r["feature_timestamp"] - opened for r in rows], list(range(60, 900, 60)))
        self.assertIsNone(rows[0]["yes_bid"])
        self.assertEqual(rows[1]["yes_bid"], .48)
        self.assertEqual(rows[-1]["yes_bid"], .48)
        self.assertEqual(rows[-1]["xrp_high"], 1.1)
        self.assertTrue(all(r["binance_last_candle_timestamp"] == r["feature_timestamp"] for r in rows))


if __name__ == "__main__":
    unittest.main()
