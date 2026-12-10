"""Chronological paper-policy replay at historical minute-close quotes."""
from collections import Counter, defaultdict

from demo_engine import DemoEngine
from demo_market import cents
from demo_model import PaperProbabilityModel
from historical_collector import FEATURE_LAG_SECONDS


def _replay(markets, model, fixed_lag):
    entries = Counter()
    evaluated = 0
    trades = []
    for rows in markets:
        engine = DemoEngine()
        engine.active = True
        for row in rows:
            now = row["feature_timestamp"]
            remaining = row["market_close_ts"] - now
            quote_time = row.get("kalshi_candle_timestamp")
            if quote_time is None or not 0 <= now - quote_time <= 10:
                continue
            bid, ask = cents(row.get("yes_bid")), cents(row.get("yes_ask"))
            if bid is None or ask is None or bid > ask:
                continue
            quotes = {"YES": (bid, ask), "NO": (100 - ask, 100 - bid)}
            ticker = row["market_ticker"]
            if engine.position:
                engine.step(ticker, None, quotes, 500, 500, now - quote_time, remaining)
            elif not engine.traded and (fixed_lag is None or remaining == fixed_lag):
                probability = model.predict(row, now)
                if probability is None:
                    continue
                evaluated += 1
                engine.step(ticker, probability, quotes, 500, 500, now - quote_time, remaining)
                if engine.position:
                    entries[remaining] += 1
        engine.settle(rows[-1]["market_ticker"], rows[-1]["outcome"].upper())
        trades.extend(engine.history)
    return {
        "markets": len(markets),
        "eligible_evaluations": evaluated,
        "trades": len(trades),
        "no_trade_markets": len(markets) - len(trades),
        "entry_counts_by_seconds_remaining": dict(sorted(entries.items())),
        "net_paper_cents": sum(trade["net"] for trade in trades),
        "estimated_fees_cents": sum(trade["entry_fee"] + trade["exit_fee"] for trade in trades),
    }


def compare_entry_timing(rows):
    """Fit on past contracts and compare timing policies on identical later markets."""
    groups = defaultdict(list)
    for row in rows:
        if row.get("outcome") in ("yes", "no") and row.get("market_ticker"):
            groups[row["market_ticker"]].append(row)
    markets = sorted(
        (sorted(group, key=lambda row: row["feature_timestamp"]) for group in groups.values()),
        key=lambda group: (group[0]["market_open_ts"], group[0]["market_ticker"]),
    )
    split = int(len(markets) * .70)
    if not split or split == len(markets):
        return {"status": "insufficient_data"}
    first_test_open = markets[split][0]["market_open_ts"]
    training = [
        row for group in markets[:split] for row in group
        if row.get("settlement_ts") is not None and row["settlement_ts"] < first_test_open
    ]
    model = PaperProbabilityModel()
    if not model.fit(training, first_test_open):
        return {"status": "insufficient_data"}
    holdout = markets[split:]
    return {
        "status": "completed",
        "evaluation_interval_seconds": 60,
        "budget_cents_per_market": 500,
        "assumptions": (
            "Same XRP model fitted at the original 180-second cutoff for all three policies. "
            "Independent simulated contracts at minute-close bid/ask quotes with estimated fees. "
            "NO quotes are the binary complements of YES quotes. Fill size, intraminute moves, "
            "and session-wide capital constraints are outside this replay."
        ),
        "variable": _replay(holdout, model, None),
        "fixed_180_seconds": _replay(holdout, model, FEATURE_LAG_SECONDS),
        "fixed_60_seconds": _replay(holdout, model, 60),
    }
