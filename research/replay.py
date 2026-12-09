"""Offline strategy and execution scenarios. No worker or exchange integration."""
from collections import Counter
from dataclasses import dataclass
from fractions import Fraction
from functools import lru_cache
from math import sqrt
from random import Random
from statistics import mean, stdev

from demo_fees import affordable_contracts, estimated_fee_cents
from demo_strategy import exit_reason

fee = lru_cache(maxsize=8192)(estimated_fee_cents)
affordable = lru_cache(maxsize=8192)(affordable_contracts)


@dataclass(frozen=True)
class Rule:
    model: str = "existing"
    lag: int | None = None
    edge: float = 10
    confidence: float = 0
    payout_multiple: float = 0
    max_ask: int = 79
    spread: int = 5
    confirmation: int = 1
    filter: str = ""
    exit: str = "existing"
    haircut: float = 0
    disagreement: float | None = None


@dataclass(frozen=True)
class Execution:
    slip: int = 0
    fee_rate: Fraction = Fraction(7, 100)
    delay: bool = False
    max_quantity: int | None = None
    miss: float = 0
    stale: float = 0


def offer(tick, probability, side, rule, budget, execution):
    quote = tick["quotes"]
    if quote is None or probability is None:
        return None
    bid, ask = quote[side]
    p = probability if side == "YES" else 1 - probability
    p = max(0, p - rule.haircut)
    if rule.disagreement is not None:
        estimates = [tick["p"].get(model) for model in ("ridge", "boosted", "midpoint")]
        if any(estimate is None for estimate in estimates) or max(estimates) - min(estimates) > rule.disagreement:
            return None
    price = ask + execution.slip
    if not 1 <= price <= rule.max_ask or ask - bid > rule.spread or p < rule.confidence:
        return None
    if rule.filter:
        direction = 1 if side == "YES" else -1
        move, momentum, accel, volatility, distance, midpoint, volume, consistency = tick["signals"]
        checks = {
            "agreement": midpoint is not None and (midpoint - .5) * direction > 0 and move * direction > 0,
            "momentum": momentum * direction > 0 and consistency * direction >= .5,
            "trend": move * direction > volatility and momentum * direction > 0,
            "reversal_guard": momentum * direction >= 0 and accel * direction >= -volatility,
            "strike": distance is not None and distance * direction > volatility,
            "volume": volume is not None and volume > 0,
            "volatility_adjusted": momentum * direction > volatility / 2,
            "disagreement": midpoint is not None and abs(probability - midpoint) <= .20,
            "stage": p >= (.70 if tick["remaining"] > 600 else .60 if tick["remaining"] > 180 else .55),
        }
        if not checks[rule.filter]:
            return None
    quantity = affordable(budget, price, execution.fee_rate)
    if execution.max_quantity is not None:
        quantity = min(quantity, execution.max_quantity)
    if not quantity:
        return None
    cost = quantity * price + fee(quantity, price, execution.fee_rate)
    edge = quantity * p * 100 - cost
    if edge >= rule.edge * quantity and 100 * quantity >= rule.payout_multiple * cost:
        return edge, side, quantity, price, cost, p
    return None


def close_reason(rule, position, tick, probability, bid, net):
    policy = rule.exit
    age = tick["time"] - position["time"]
    market_exit = exit_reason(bid, position["price"], 0, tick["remaining"])
    if policy == "existing":
        return market_exit
    if policy == "hold":
        return None
    if policy == "sell_vs_hold":
        if probability is None:
            return None
        p = probability if position["side"] == "YES" else 1 - probability
        hold_value = 100 * max(0, p - rule.haircut) * position["quantity"]
        return "sell_vs_hold" if net + position["cost"] >= hold_value + 2 * position["quantity"] else None
    if policy == "no_below_cost":
        return market_exit if net >= 0 else None
    if policy == "time":
        return "time" if tick["remaining"] <= 120 else None
    if policy.startswith("profit_"):
        return "profit_target" if 100 * net >= int(policy[7:]) * position["cost"] else None
    move, momentum, _, volatility, *_ = tick["signals"]
    direction = 1 if position["side"] == "YES" else -1
    p = probability if direction == 1 or probability is None else 1 - probability
    if policy == "dynamic":
        target = .20 + min(.30, .10 * volatility) + .15 * tick["remaining"] / 900
        return "dynamic_target" if net >= target * position["cost"] else None
    if policy == "volatility":
        return "volatility_stop" if net <= -position["cost"] * min(.45, .12 + .15 * volatility) else None
    if policy in ("trailing", "combined") and position["peak"] >= .15 * position["cost"]:
        if net <= position["peak"] - .10 * position["cost"]:
            return "trailing"
    if policy == "break_even" and position["peak"] >= .15 * position["cost"] and net <= 0:
        return "break_even"
    if policy in ("momentum", "combined") and age >= 60 and momentum * direction < 0:
        return "reversal"
    if policy == "probability" and p is not None and p <= position["probability"] - .10:
        return "probability_deterioration"
    if policy in ("emergency", "combined") and net <= -.25 * position["cost"]:
        return "emergency"
    if policy == "combined" and tick["remaining"] <= 60:
        return "expiry"
    return None


def simulate(markets, rule, execution=Execution(), *, session=None, reset_days=(), protection=None):
    """One simulated position per contract. Account mode also restricts global positions."""
    cash = 10000
    spent = 0
    session_day = None
    reset_set = set(reset_days)
    available_at = -1
    trades = []
    seen = set()
    signals = Counter()
    daily_loss = Counter()
    daily_spent = Counter()
    loss_streak = 0
    peak_cash = cash
    for market in markets:
        ticker = market["ticker"]
        if ticker in seen:
            raise ValueError(f"Duplicate market in replay: {ticker}")
        seen.add(ticker)
        rng = Random(f"41:{ticker}")
        opened, day, ticks = market["open"], market["day"], market["ticks"]
        if session is not None:
            ticks = [tick for tick in ticks if tick["time"] >= available_at]
            if not ticks:
                continue
        if protection and (
            daily_loss[day] >= protection["daily_loss"]
            or daily_spent[day] >= protection["daily_spend"]
            or peak_cash - cash >= protection["drawdown"]
            or loss_streak >= protection["loss_streak"]
        ):
            continue
        if session is not None and day != session_day and day in reset_set:
            spent = 0
            session_day = day
        budget = 500 if session is None else min(500, cash, session - spent)
        if protection:
            budget = min(budget, protection["daily_spend"] - daily_spent[day],
                         protection["daily_loss"] - daily_loss[day],
                         protection["drawdown"] - (peak_cash - cash))
        if budget <= 0:
            continue
        position = None
        pending = None
        last_signal = None
        consecutive = 0
        pending_exit = None
        for tick in ticks:
            probability = tick["p"].get(rule.model)
            quotes = tick["quotes"]
            if execution.stale and rng.random() < execution.stale:
                quotes = None
            if position:
                if quotes is None:
                    continue
                bid = quotes[position["side"]][0] - execution.slip
                if bid < 1:
                    continue
                n = position["quantity"]
                closing_fee = fee(n, bid, execution.fee_rate)
                proceeds = n * bid
                net = proceeds - closing_fee - position["cost"]
                position["peak"] = max(position["peak"], net)
                reason = pending_exit or close_reason(rule, position, tick, probability, bid, net)
                if reason and execution.delay and pending_exit is None:
                    pending_exit = reason
                    continue
                if reason and (not execution.miss or rng.random() >= execution.miss):
                    break
                continue
            if quotes is None:
                last_signal, consecutive, pending = None, 0, None
                continue
            if pending is not None:
                side, maximum = pending
                pending = None
                ask = quotes[side][1]
                choice = offer(tick, probability, side, rule, budget, execution) if ask <= maximum else None
                if choice is None:
                    continue
            else:
                if rule.lag is not None and tick["remaining"] != rule.lag:
                    continue
                choices = [offer(tick, probability, side, rule, budget, execution) for side in ("YES", "NO")]
                choice = max((value for value in choices if value is not None), default=None)
                if choice is None:
                    last_signal, consecutive = None, 0
                    continue
                side = choice[1]
                consecutive = consecutive + 1 if last_signal == (side, tick["time"] - 60) else 1
                last_signal = (side, tick["time"])
                if consecutive < rule.confirmation:
                    continue
                signals[side] += 1
                if execution.delay:
                    pending = side, quotes[side][1]
                    continue
            if execution.miss and rng.random() < execution.miss:
                continue
            edge, side, quantity, price, cost, p = choice
            position = dict(side=side, quantity=quantity, price=price, cost=cost, probability=p,
                            peak=0, time=tick["time"], remaining=tick["remaining"],
                            expected_edge=edge, condition=tick["condition"], open=opened,
                            spread=quotes[side][1] - quotes[side][0])
        else:
            if position is None:
                continue
            reason = "settlement"
            proceeds = position["quantity"] * 100 if position["side"] == market["outcome"] else 0
            closing_fee = 0
            net = proceeds - position["cost"]
        total_fee = position["cost"] - position["quantity"] * position["price"] + closing_fee
        trades.append(dict(position, net=net, fees=total_fee, reason=reason, day=day,
                           outcome=market["outcome"], ticker=market["ticker"]))
        if session is not None:
            cash += net
            spent += position["cost"]
            daily_spent[day] += position["cost"]
            daily_loss[day] += max(0, -net)
            peak_cash = max(peak_cash, cash)
            loss_streak = loss_streak + 1 if net < 0 else 0
            available_at = market["settled"] if reason == "settlement" else tick["time"]
    return trades, dict(signals=signals, cash=cash if session is not None else None,
                        spent=spent if session is not None else None)


def summarize(markets, trades, *, bootstrap=False):
    pnls = [trade["net"] for trade in trades]
    wins = [pnl for pnl in pnls if pnl > 0]
    losses = [pnl for pnl in pnls if pnl < 0]
    cost = sum(trade["cost"] for trade in trades)
    fees = sum(trade["fees"] for trade in trades)
    net = sum(pnls)
    running = peak = drawdown = streak = longest = 0
    for pnl in pnls:
        running += pnl
        peak = max(peak, running)
        drawdown = max(drawdown, peak - running)
        streak = streak + 1 if pnl < 0 else 0
        longest = max(longest, streak)
    per_day = dict.fromkeys(sorted({market["day"] for market in markets}), 0)
    timing, reasons, condition, sides = ({} for _ in range(4))
    for trade in trades:
        per_day[trade["day"]] += trade["net"]
        for table, key in ((timing, trade["remaining"]), (reasons, trade["reason"]),
                           (condition, trade["condition"]), (sides, trade["side"])):
            item = table.setdefault(key, {"trades": 0, "net": 0, "fees": 0})
            item["trades"] += 1
            item["net"] += trade["net"]
            item["fees"] += trade["fees"]
    days = list(per_day.values())
    results = dict(markets=len(markets), skipped=len(markets) - len(trades), trades=len(trades),
                   wins=len(wins), losses=len(losses), flat=len(trades) - len(wins) - len(losses),
                   win_rate=len(wins) / len(trades) if trades else None,
                   avg_win=mean(wins) if wins else None, avg_loss=mean(losses) if losses else None,
                   gross_winnings=sum(wins), gross_losses=sum(losses), gross_before_fees=net + fees,
                   fees=fees, net=net, invested=cost, roi=net / cost if cost else None,
                   net_per_trade=mean(pnls) if pnls else None,
                   profit_factor=-sum(wins) / sum(losses) if losses else None,
                   drawdown=drawdown, losing_streak=longest,
                   daily_sharpe=mean(days) / stdev(days) if len(days) > 1 and stdev(days) else None,
                   net_per_day=mean(days) if days else None,
                   profitable_days=sum(value > 0 for value in days) / len(days) if days else None,
                   by_timing=timing, by_exit=reasons, by_condition=condition, by_side=sides)
    if bootstrap and len(days) >= 2:
        rng = Random(11)
        # Two-day circular blocks preserve local dependence; zeros include no-trade days.
        estimates = sorted(sum((days[(i + j) % len(days)] for i in
                                (rng.randrange(len(days)) for _ in range((len(days) + 1) // 2))
                                for j in range(2)), 0) for _ in range(1000))
        scale = len(days) / (2 * ((len(days) + 1) // 2))
        results["net_ci95"] = [round(estimates[i] * scale) for i in (25, 974)]
        results["bootstrap_positive_fraction"] = sum(v > 0 for v in estimates) / len(estimates)
    return results
