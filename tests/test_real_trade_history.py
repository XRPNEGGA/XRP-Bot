import unittest
from real_trade_history import reconstruct_trade


class RealTradeHistoryTests(unittest.TestCase):

    def fill(self, identity, action, side, count, price, fee, minute):
        return {
            "ticker": "TEST",
            "fill_id": identity,
            "action": action,
            "side": side,
            "count_fp": count,
            "yes_price_dollars": str(price),
            "no_price_dollars": str(1-price),
            "fee_cost": fee,
            "created_time": f"2026-12-07T23:{minute:02}:00Z",
        }

    def trade(self, fills, revenue, pnl, fees):
        return reconstruct_trade(
            {
                "ticker": "TEST",
                "revenue_dollars": revenue,
                "settled_time": "2026-12-07T23:30:00Z",
            },
            fills,
            {
                "ticker": "TEST",
                "position_fp": "0.00",
                "realized_pnl_dollars": pnl,
                "fees_paid_dollars": fees,
            },
        )

    def test_winning_trade(self):
        fills = [
            self.fill("1", "buy", "yes", "10", .30, ".10", 16),
            self.fill("2", "sell", "yes", "10", .80, ".10", 26),
        ]
        row = self.trade(fills, "0", "5", ".20")
        self.assertIsNotNone(row)
        self.assertAlmostEqual(row["net"], 480)
        self.assertAlmostEqual(row["cost"], 310)

    def test_settlement_loss(self):
        fills = [
            self.fill("1", "buy", "yes", "10", .30, ".10", 16)
        ]
        row = self.trade(fills, "0", "-3", ".10")
        self.assertIsNotNone(row)
        self.assertAlmostEqual(row["net"], -310)

    def test_settlement_win(self):
        fills = [
            self.fill("1", "buy", "yes", "10", .30, ".10", 16)
        ]
        row = self.trade(fills, "10", "7", ".10")
        self.assertIsNotNone(row)
        self.assertAlmostEqual(row["net"], 690)

    def test_partial_exit(self):
        fills = [
            self.fill("1", "buy", "yes", "10", .30, ".10", 16),
            self.fill("2", "sell", "yes", "5", .80, ".05", 26),
        ]
        row = self.trade(fills, "5", "6", ".15")
        self.assertIsNotNone(row)
        self.assertAlmostEqual(row["net"], 585)

    def test_incorrect_profit_rejected(self):
        fills = [
            self.fill("1", "buy", "yes", "10", .30, ".10", 16)
        ]
        self.assertIsNone(
            self.trade(fills, "0", "999", ".10")
        )

    def test_missing_fills_rejected(self):
        self.assertIsNone(
            self.trade([], "0", "0", "0")
        )


if __name__ == "__main__":
    unittest.main()
