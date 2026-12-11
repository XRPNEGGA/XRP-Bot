"""Matched, isolated paper replay for minute proxies or observed-depth streams."""
from collections import Counter, defaultdict
from dataclasses import asdict, dataclass
from fractions import Fraction
from functools import lru_cache
from statistics import median

import numpy as np
from sklearn.linear_model import Ridge

from demo_fees import affordable_contracts as _affordable, estimated_fee_cents as _fee
from demo_strategy import exit_reason
from intelligence.data import horizon
from intelligence.forecast import CHALLENGER, calendar_blocks, interval

affordable_contracts = lru_cache(maxsize=8192)(_affordable)
estimated_fee_cents = lru_cache(maxsize=4096)(_fee)


def official_taker_fee_centicents(quantity, price, multiplier=Fraction(1)):
    """July 2026 schedule, whole-cent contract prices, hundredths of a cent.

    Model charges ceil the documented taker formula at the centicent;
    this does not reproduce historical exchange-account balance adjustments.
    """
    value = Fraction(7*quantity*price*(100-price), 100)*multiplier
    return -(-value.numerator//value.denominator)


TARGETS = (.25, .50, .75, .90, 1.)
EDGE_GRID = (20, 14, 10, 6, 3, 0, -3, -8, -100)
SESSION_MINUTES = (45, 60, 300, 720, 1440, 2880)
EXIT_NAMES = ("immediate","legacy_exit_proxy", "fixed_net_target", "settle", "settlement_value", "buffered_value", "fitted_stopping", "price_target", "adaptive_price")
MIN_DURATION = 15


@dataclass(frozen=True)
class Policy:
    probability: str = CHALLENGER
    edge: float = 6
    entry: str = "first_signal"
    exit: str = "settle"
    duration: int = 60
    limit: int = 10000
    cash: int = 10000
    trade: int = 500
    entry_below: int = 80
    price_target: int = 80
    require_buffer: bool = False

    def __post_init__(self):
        if (self.entry not in ("first_signal","confirmation","no_trade") or self.exit not in EXIT_NAMES or
                self.duration not in SESSION_MINUTES or not 1 < self.entry_below <= 80 or
                not 1 <= self.price_target <= 99 or not 0 < self.trade <= 500 or
                not 0 < self.limit <= 10000 or not 0 < self.cash <= 10000):
            raise ValueError("Research amount or duration outside paper controls")


@dataclass(frozen=True)
class Execution:
    mode: str = "minute_proxy"
    adverse: int = 1
    rate: Fraction = Fraction(7,100)

    def __post_init__(self):
        if self.mode not in ("minute_proxy", "observed_depth") or not 0<=self.adverse<=5:
            raise ValueError("Invalid replay execution")

    @property
    def minimum_delay(self):
        return 60 if self.mode=="minute_proxy" else 1

    @property
    def maximum_delay(self):
        return 65 if self.mode=="minute_proxy" else 5

    def depth(self, raw):
        # Minute volume never establishes available depth. One hypothetical
        # whole contract per quote is a stated sensitivity, not a real fill.
        return 1 if self.mode=="minute_proxy" else raw//2


def side_probability(row, side, field):
    probability = row.get(field)
    return (probability if side=="YES" else 1-probability) if probability is not None else None


def assess_offer(row, side, level, cap, policy, execution):
    """Return the production research gate and diagnostics for this side."""
    bid, ask, size = level
    if not 0 <= bid <= ask < 80 or ask < 1 or ask-bid > 5:
        return "quote_or_spread", None
    depth = execution.depth(size)
    if depth < 1:
        return "depth", None
    probability = side_probability(row, side, policy.probability)
    if probability is None:
        return "missing_prediction", None
    price = ask + execution.adverse
    if price >= policy.entry_below:
        return "entry_cap", None
    count = min(depth, affordable_contracts(cap, price, execution.rate))
    if not count:
        return "budget", None
    buffer = row.get("buffer") if policy.require_buffer else 0
    fee = estimated_fee_cents(count, price, execution.rate)/count
    raw_edge = 100*probability-price-fee
    edge = None if buffer is None else 100*max(0, probability-buffer)-price-fee
    metrics = (edge, side, price, count, probability, raw_edge, buffer)
    if buffer is None:
        return "missing_buffer", metrics
    return ("accepted" if edge >= policy.edge else "insufficient_edge"), metrics


def offer(row, cap, policy, execution):
    candidates = []
    for side, level in (row.get("top") or {}).items():
        reason, details = assess_offer(row, side, level, cap, policy, execution)
        if reason == "accepted":
            candidates.append(details[:5])
    return max(candidates, default=None)


def valuation(row, side, execution):
    level = (row.get("top") or {}).get(side)
    if not level:
        return None
    bid, ask, _ = level
    price = bid-execution.adverse
    if 1<=price<=99 and bid<=ask:
        return price


def decision(row, position, policy, execution, continuation):
    side, count = position["side"],position["quantity"]
    price = valuation(row,side,execution)
    if price is None:
        return None
    if policy.exit=="settle":
        return None
    if policy.exit=="immediate":
        return "immediate_delayed_sale"
    if policy.exit=="legacy_exit_proxy":
        return exit_reason(price,position["price"],0,row["remaining"])
    if policy.exit in ("price_target","adaptive_price"):
        if price>=policy.price_target:
            return "contract_price_target"
        if policy.exit=="adaptive_price":
            prediction=row.get("attainable_"+side.lower())
            probability=side_probability(row,side,policy.probability)
            net=count*price-estimated_fee_cents(count,price,execution.rate)
            if net<=position["cost"]:
                return None
            if (prediction is not None and prediction<policy.price_target and price>=prediction-2 or
                    probability is not None and probability<=position["probability"]-.10):
                return "attainable_or_signal_weakened"
        return None
    net = count*price-estimated_fee_cents(count,price,execution.rate)
    if policy.exit=="fixed_net_target":
        return "net_target" if net>=position["cost"]*1.25 else None
    probability = side_probability(row,side,policy.probability)
    if probability is None:
        return None
    if policy.exit=="fitted_stopping":
        value = continuation.value(row,side) if continuation else None
        return "sell_vs_continuation" if value is not None and net>=count*value else None
    buffer = row.get("buffer") if policy.exit=="buffered_value" else 0
    return "sell_vs_settlement" if buffer is not None and net>=count*100*min(1,probability+buffer) else None


def executable(row, intent, execution):
    """The decision quote cannot fill its own order. Recheck later price and depth."""
    observed = row["time"] if execution.mode=="minute_proxy" else row.get("request", row["time"])
    if observed-intent["time"]<execution.minimum_delay or row["time"]-intent["time"]>execution.maximum_delay:
        return None
    side = intent["side"]
    level = (row.get("top") or {}).get(side)
    if not level:
        return None
    bid,ask,buy_depth = level
    if intent["action"]=="buy":
        price = ask+execution.adverse
        if not 1<=price<80 or price>intent["limit"] or ask-bid>5:
            return None
        available = affordable_contracts(intent["cap"],price,execution.rate)
        qty = min(intent["quantity"],execution.depth(buy_depth),available)
    else:
        price = bid-execution.adverse
        opposite = "NO" if side=="YES" else "YES"
        # The opposing quote's ask depth is this side's bid depth.
        sell_depth = (row.get("top") or {}).get(opposite,(0,0,0))[2]
        qty = intent["quantity"]
        if not 1<=price<=99 or price<intent["limit"] or execution.depth(sell_depth)<qty:
            return None
    return (qty,price) if qty else None


class Continuation:
    """Backward grouped regression of the next decision's policy cash flow.

    Exercise opportunities follow observable minute quotes. Fitting targets
    use later realized outcomes in development only. Held-out decisions use
    current features and a frozen ridge per horizon.
    """
    def __init__(self, development, execution):
        paths = defaultdict(list)
        for row in development:
            if row["top"]:
                paths[row["ticker"]].append(row)
        self.models = {}
        events = defaultdict(list)
        for ticker, path in paths.items():
            for side in ("YES","NO"):
                for i,row in enumerate(path):
                    events[row["band"]].append((ticker,side,i,row,path))
        future = {}
        for band in range(5):
            subset = events[band]
            # Within a time bucket, first learn a continuation proxy from
            # the strictly later bucket or settlement. Then roll back using
            # the frozen bucket estimator without hindsight-selected peaks.
            if len({event[0] for event in subset})<50:
                continue
            x,y = [],[]
            for ticker,side,i,row,path in subset:
                candidates = [later for later in path[i+1:] if later["band"]<band]
                payoff = 100*int(row["label"]==(side=="YES"))
                score = future.get((ticker,side,candidates[0]["time"]),payoff) if candidates else payoff
                x.append(self.features(row,side))
                y.append(score)
            model = Ridge(alpha=25).fit(x,y)
            self.models[band] = model
            predicted = model.predict(x)
            for forecast,(ticker,side,i,row,path) in reversed(list(zip(predicted,subset))):
                payoff = 100*int(row["label"]==(side=="YES"))
                next_value = future.get((ticker,side,path[i+1]["time"]),payoff) if i+1<len(path) else payoff
                price = valuation(row,side,execution)
                decision_net = price-estimated_fee_cents(1,price,execution.rate) if price else None
                future[ticker,side,row["time"]] = next_value
                if decision_net is not None and decision_net>=forecast and i+1<len(path):
                    intent = dict(action="sell",side=side,time=row["time"],limit=price,quantity=1)
                    fill = executable(path[i+1],intent,execution)
                    if fill:
                        future[ticker,side,row["time"]] = fill[1]-estimated_fee_cents(1,fill[1],execution.rate)

    @staticmethod
    def features(row,side):
        probability = side_probability(row,side,CHALLENGER)
        return [probability, row["midpoint"] if side=="YES" else 1-row["midpoint"],
                row["remaining"]/900, float(row["spread"])/100,
                max(-5,min(5,row["normalized_distance"]))*(1 if side=="YES" else -1)]

    def value(self,row,side):
        model = self.models.get(row["band"])
        return min(100,max(0,float(model.predict([self.features(row,side)])[0]))) if model else None


def run(contracts, points, policy, execution, *, continuation=None, diagnostics=False, cutoff=None):
    cash = policy.cash
    spent = defaultdict(int)
    profits = defaultdict(int)
    trades, decisions = [], []
    evaluated, entered, seen = set(), set(), set()
    counts = Counter()
    origin = min((r["opened"] for r in contracts.values()),default=0)
    width = policy.duration*60
    cap = min(policy.trade,policy.limit//(policy.duration//MIN_DURATION))
    pending = position = None
    previous_signal = None
    observed_peak, observed_drawdown, marked = cash,0,0
    session_ids = {(m["opened"]-origin)//width for m in contracts.values()}

    def finish(proceeds, fee, reason, at):
        nonlocal position, cash, pending
        cash += proceeds-fee
        trade = dict(position,proceeds=proceeds,exit_fee=fee,exit_time=at,exit_reason=reason,
                     net=proceeds-fee-position["cost"],exit_price=proceeds//position["quantity"])
        trades.append(trade)
        profits[position["session"]]+=trade["net"]
        position = pending = None

    def settle(until):
        if position and position["market"].get("resolved") is not None and position["market"]["resolved"]<=until:
            market = position["market"]
            pays = market["label"]==(position["side"]=="YES")
            finish(100*position["quantity"] if pays else 0,0,"official_settlement",market["resolved"])

    for row in points:
        ticker, now = row["ticker"],row["time"]
        if ticker not in contracts or cutoff is not None and now>=cutoff:
            continue
        market = contracts[ticker]
        if not market["opened"]<=now<market["close"] or row.get("source_mode",execution.mode)!=execution.mode:
            continue
        session = (market["opened"]-origin)//width
        if market["close"]>origin+(session+1)*width:
            continue
        settle(now)
        if not position:
            observed_peak=max(observed_peak,cash)
            observed_drawdown=max(observed_drawdown,observed_peak-cash)
        elif ticker==position["ticker"]:
            price=valuation(row,position["side"],execution)
            opposite="NO" if position["side"]=="YES" else "YES"
            depth=(row.get("top") or {}).get(opposite,(0,0,0))[2]
            if price is not None and execution.depth(depth)>=position["quantity"]:
                qty=position["quantity"]
                equity=cash+qty*price-estimated_fee_cents(qty,price,execution.rate)
                observed_peak=max(observed_peak,equity)
                observed_drawdown=max(observed_drawdown,observed_peak-equity)
                marked+=1
        seen.add(ticker)
        if row.get("top"):
            evaluated.add(ticker)
        if pending and (ticker!=pending["ticker"] or now-pending["time"]>execution.maximum_delay):
            counts[pending["action"]+"_miss"]+=1
            pending = None
        if pending and now>pending["time"]:
            fill = executable(row,pending,execution)
            if fill:
                count,price = fill
                fee = estimated_fee_cents(count,price,execution.rate)
                counts[pending["action"]+"_fill"]+=1
                if pending["action"]=="sell":
                    finish(count*price,fee,pending["reason"],now)
                    continue
                cost = count*price+fee
                cash -= cost
                spent[session]+=cost
                assert cash>=0 and spent[session]<=policy.limit and cost<=cap
                position = dict(market=market,ticker=ticker,session=session,side=pending["side"],
                                quantity=count,price=price,cost=cost,entry_fee=fee,entry_time=now,
                                signal_time=pending["time"],probability=pending["probability"],edge=pending["edge"],
                                attainable_forecast=row.get("attainable_"+pending["side"].lower()),
                                regime=row.get("regime"),entry_band=row["band"],delay=now-pending["time"],entry_reason=policy.entry)
                counts["partial_entries"]+=count<pending["quantity"]
                entered.add(ticker)
                pending = None
                if policy.exit != "immediate":
                    continue
        if pending:
            continue
        if position:
            if ticker==position["ticker"]:
                reason = decision(row,position,policy,execution,continuation)
                if diagnostics:
                    price=valuation(row,position["side"],execution)
                    decisions.append(dict(ticker=ticker,time=now,decision=reason or "hold",
                                          probability=side_probability(row,position["side"],policy.probability),
                                          liquidation_price=price,remaining=row["remaining"],quote_time=row.get("quote_time")))
                if reason:
                    sell_time=row.get("prediction_time",now) if policy.probability=="frozen_prediction" else now
                    pending = dict(action="sell",reason=reason,ticker=ticker,time=sell_time,side=position["side"],
                                   limit=valuation(row,position["side"],execution),quantity=position["quantity"])
                    counts["sell_intents"]+=1
            continue
        if policy.entry=="no_trade" or ticker in entered:
            continue
        budget = min(cash,cap,policy.limit-spent[session])
        if budget<2:
            counts["budget_observations"]+=1
            continue
        if row["remaining"]<=execution.minimum_delay:
            counts["insufficient_time_observations"]+=1
            continue
        entry = offer(row,budget,policy,execution)
        if not entry:
            previous_signal = None
            counts["no_qualifying_signal_observations"] += 1
            continue
        edge,side,price,count,probability = entry
        if policy.entry=="confirmation":
            confirmed = (previous_signal and previous_signal[:2]==(ticker,side) and
                         0<now-previous_signal[2]<=execution.maximum_delay)
            previous_signal = ticker,side,now
            if not confirmed:
                continue
        signal_time=row.get("prediction_time",now) if policy.probability=="frozen_prediction" else now
        if signal_time>=market["close"]:
            continue
        pending = dict(action="buy",ticker=ticker,time=signal_time,side=side,limit=price,
                       quantity=count,edge=edge,cap=budget,probability=probability)
        counts["buy_intents"]+=1
    observed_end=max((m.get("resolved") or 0 for m in contracts.values()),default=0)
    settle(observed_end if cutoff is None else min(observed_end, cutoff))
    if pending:
        counts[pending["action"]+"_miss"]+=1
    metrics = summarize(contracts, trades, session_ids, profits, cash, seen, evaluated, entered, counts, position)
    metrics.update(roi_initial=metrics["net"]/policy.cash,
                   roi_entry_cost=metrics["net"]/sum(t["cost"] for t in trades) if trades else None,
                   marked_observations=marked, observed_liquidation_drawdown=max(observed_drawdown,metrics["drawdown"]))
    sold=[t for t in trades if t["exit_reason"]!="official_settlement" and t["attainable_forecast"] is not None]
    metrics["price_forecast_vs_simulated_sales"] = dict(
        count=len(sold),
        mean_predicted_cents=sum(t["attainable_forecast"] for t in sold)/len(sold) if sold else None,
        mean_sale_cents=sum(t["exit_price"] for t in sold)/len(sold) if sold else None,
    )
    return dict(policy=asdict(policy), metrics=metrics, trades=trades, decisions=decisions)


def summarize(contracts,trades,sessions,profits,cash,seen,evaluated,entered,counts,position):
    pnl = [trade["net"] for trade in trades]
    wins, losses = [p for p in pnl if p>0],[p for p in pnl if p<0]
    peak = cumulative = drawdown = streak = max_streak = 0
    daily = {int(row["opened"]//86400):[0,0] for row in contracts.values()}
    by_reason, by_band, by_regime, by_price, by_confidence = (defaultdict(lambda:[0,0]) for _ in range(5))
    for trade in trades:
        net = trade["net"]
        cumulative += net
        peak=max(peak,cumulative)
        drawdown=max(drawdown,peak-cumulative)
        streak=streak+1 if net<0 else 0
        max_streak=max(streak,max_streak)
        cell = daily[trade["market"]["opened"]//86400]
        cell[0]+=net
        cell[1]+=int(net>0)
        for group,key in ((by_reason,trade["exit_reason"]),(by_band,trade["entry_band"]),
                          (by_regime,trade.get("regime")),(by_price,trade["price"]//20),
                          (by_confidence,int(trade["probability"]*5))):
            group[str(key)][0]+=net
            group[str(key)][1]+=1
    zero_days={day:int(row[0]>0) for day,row in daily.items()}
    win_days = {day:[entry[1],sum(t["market"]["opened"]//86400==day for t in trades)]
                for day,entry in daily.items()}
    return dict(eligible=len(contracts),seen=len(seen),evaluated=len(evaluated),traded=len(entered),skipped=len(contracts)-len(entered),
                completed=len(trades), wins=len(wins), losses=len(losses), break_even=pnl.count(0),
                unresolved=int(position is not None), win_rate=len(wins)/len(pnl) if pnl else None,
                win_rate_interval=interval(calendar_blocks(win_days),mean=True) if pnl else None,
                participation=len(entered)/len(contracts) if contracts else 0, net=sum(pnl), remaining_cash=cash,
                net_interval=interval(calendar_blocks(daily)), fees=sum(t["entry_fee"]+t["exit_fee"] for t in trades),
                profit_factor=sum(wins)/-sum(losses) if losses else None, drawdown=drawdown,
                worst_losing_streak=max_streak, profitable_days=sum(zero_days.values()), days=len(daily),
                profitable_sessions=sum(value>0 for value in profits.values()), sessions=len(sessions),
                average_trade=sum(pnl)/len(pnl) if pnl else None, median_trade=median(pnl) if pnl else None,
                average_win=sum(wins)/len(wins) if wins else None, average_loss=sum(losses)/len(losses) if losses else None,
                net_per_session=sum(pnl)/len(sessions) if sessions else None,
                net_per_market=sum(pnl)/len(contracts) if contracts else None,
                delay_median=median([t["delay"] for t in trades]) if trades else None,
                breakdown=dict(exit_reason=dict(by_reason),time_bucket=dict(by_band),regime=dict(by_regime),
                               price_bucket=dict(by_price),confidence_bucket=dict(by_confidence)), **dict(counts))
