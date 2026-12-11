"""In-memory paper execution at supplied quotes; no live orders."""
from demo_ledger import DemoLedger
from demo_strategy import choose_entry, entry_choices, exit_reason
from demo_fees import estimated_fee_cents

class DemoEngine:
    def __init__(self):
        self.ledger = DemoLedger()
        self.position = None
        self.history = []
        self.active = False
        self.traded = set()
        self.analysis = {}
        self.equity_samples = []
        self.service_config = None

    @property
    def session_id(self):
        return self.ledger.session_id

    @session_id.setter
    def session_id(self, value):
        self.ledger.session_id = value

    def step(self, ticker, probability, quotes, budget, limit, age, remaining, *, execution=None, allow_fallback=False, audit=None, observed_at=None):
        if self.position:
            p = self.position
            if p["ticker"] != ticker:
                return
            bid = quotes.get(p["side"], (None,None))[0]
            reason = exit_reason(bid,p["entry"],age,remaining)
            if reason:
                quantity = p["quantity"]
                if execution is not None:
                    fill = execution(ticker, p["side"], quantity, bid, selling=True)
                    if fill is None:
                        return
                    quantity, bid = fill
                self.close(quantity*bid,estimated_fee_cents(quantity,bid),reason, observed_at)
            return
        if not self.active or not ticker or ticker in self.traded:
            return
        available = min(budget, limit - self.ledger.spent-self.ledger.reserved, self.ledger.available)
        if available <= 0:
            if audit is not None:
                audit["reason"] = "budget_or_cash_exhausted"
            return
        requested_quantity = None
        if audit is None:
            choice = choose_entry(probability, quotes, available, age, remaining)
            if choice is None:
                return
            _, side, n, ask, _ = choice
            requested_quantity = n
            lower_confidence = False
            if execution is not None:
                fill = execution(ticker, side, n, ask, selling=False)
                if fill is None:
                    return
                n, ask = fill
        else:
            choice = comparison_entry(ticker, probability, quotes, available, age, remaining,
                                      execution, allow_fallback, audit)
            if choice is None:
                return
            _, side, n, ask, lower_confidence = choice
        fee = estimated_fee_cents(n,ask)
        self.ledger.debit(n*ask,fee,budget,limit)
        self.position = dict(ticker=ticker,side=side,quantity=n,entry=ask,cost=n*ask+fee,entry_fee=fee)
        if requested_quantity is not None and n < requested_quantity:
            self.position.update(partial_fill=True, requested_quantity=requested_quantity)
        self.position.update(lower_confidence=bool(lower_confidence), entry_observed_at=observed_at,
                             requested_amount=budget, session_id=self.session_id, predicted_yes=probability,
                             predicted_probability=probability if side == "YES" else 1-probability,
                             entry_reason="standard_signal", signal_quote_cents=quotes[side][1])
        if audit is not None:
            self.position.update(predicted_yes=probability, predicted_probability=probability if side == "YES" else 1-probability,
                                 entry_reason=audit["reason"], expected_net_cents=choice[0],
                                 per_trade_cap_cents=available, signal_quote_cents=quotes[side][1],
                                 executable_candidates=audit["candidates"])
        self.traded.add(ticker)

    def close(self, proceeds, fee, reason, observed_at=None, *, quantity=None, execution_id=None):
        key = ("exit:" + execution_id) if execution_id else None
        if key and key in self.ledger.execution_ids:
            return False
        if self.position is None:
            raise ValueError("No position")
        position = self.position
        held = position["quantity"]
        count = held if quantity is None else quantity
        if quantity is not None and not key:
            if observed_at is None:
                raise ValueError("An explicit execution ID or timestamp is required for a sized exit")
            key = f"exit:{position['ticker']}:{observed_at}:{count}:{proceeds}:{fee}"
            if key in self.ledger.execution_ids:
                return False
        if type(count) is not int or not 0 < count <= held:
            raise ValueError("Exit quantity exceeds position")
        cost = position["cost"] * count // held
        entry_fee = position["entry_fee"] * count // held
        self.ledger.credit(proceeds,fee)
        record = dict(position, quantity=count, cost=cost, entry_fee=entry_fee,
                      proceeds=proceeds, exit_fee=fee, exit_price=proceeds // count,
                      reason=reason, exit_observed_at=observed_at, net=proceeds-fee-cost)
        if count < held:
            record["partial_exit"] = True
            if "chart" in record:
                record["chart"] = list(record["chart"])
            position.update(quantity=held-count, cost=position["cost"]-cost,
                            entry_fee=position["entry_fee"]-entry_fee)
        else:
            self.position = None
        if key:
            self.ledger.execution_ids.add(key)
            record["execution_id"] = key
        self.history.append(record)
        if len(self.history) > 24:
            self.history[-25].pop("chart", None)
        return True

    def settle(self, ticker, result, observed_at=None):
        if self.position is None or self.position["ticker"] != ticker or result not in ("YES","NO"):
            return
        self.close(100*self.position["quantity"] if result == self.position["side"] else 0,0,"settlement", observed_at)
        self.history[-1]["settlement_outcome"] = result


def comparison_entry(ticker, probability, quotes, budget, age, remaining, execution, allow_fallback, audit):
    choices = entry_choices(probability, quotes, budget, age, remaining)
    audit["prediction_yes"] = probability
    if not choices:
        # A wide or malformed quote differs from a valid quote that exceeds the available amount.
        audit["reason"] = ("per_trade_amount_cannot_buy_one_contract"
                           if entry_choices(probability, quotes, 100, age, remaining)
                           else "no_valid_quote_within_price_and_spread_limits")
        return None
    fallback_window = allow_fallback and 15 <= remaining <= 45
    fills = []
    qualified = False
    for estimated, side, quantity, ask, _ in choices:
        standard_signal = estimated >= 10 * quantity
        qualified |= standard_signal
        if not standard_signal and not fallback_window:
            continue
        fill = execution(ticker, side, quantity, ask, selling=False, spending_cap=budget)
        if fill is None:
            continue
        count, price = fill
        cost = count * price + estimated_fee_cents(count, price)
        if not 0 < count or cost > budget or price > ask:
            continue
        side_probability = probability if side == "YES" else 1 - probability
        net = count * side_probability * 100 - cost
        lower = not standard_signal or net < 10 * count
        if not lower or fallback_window:
            fills.append((not lower, net, side, count, price))
    if not fills:
        audit["reason"] = ("no_executable_fill_at_signal_limit" if qualified or fallback_window
                           else "no_standard_signal" if not allow_fallback else "no_standard_signal_outside_fallback_window")
        return None
    audit["candidates"] = [
        dict(side=side, expected_net_cents=net, quantity=quantity, price=price, standard=standard)
        for standard, net, side, quantity, price in sorted(fills, reverse=True)
    ]
    standard, net, side, quantity, price = max(fills)
    audit["reason"] = "standard_signal" if standard else "best_executable_fallback_expected_net"
    return net, side, quantity, price, not standard
