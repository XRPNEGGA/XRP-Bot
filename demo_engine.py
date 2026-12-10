"""In-memory paper execution at supplied quotes; no live orders."""
from demo_ledger import DemoLedger
from demo_strategy import choose_entry, exit_reason
from demo_fees import estimated_fee_cents

class DemoEngine:
    def __init__(self):
        self.ledger = DemoLedger()
        self.position = None
        self.history = []
        self.active = False
        self.traded = set()

    def step(self, ticker, probability, quotes, budget, limit, age, remaining, *, execution=None, allow_fallback=False):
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
                self.close(quantity*bid,estimated_fee_cents(quantity,bid),reason)
            return
        if not self.active or not ticker or ticker in self.traded:
            return
        available = min(budget,limit-self.ledger.spent,self.ledger.cash)
        if available <= 0:
            return
        choice = choose_entry(probability,quotes,available,age,remaining)
        lower_confidence = choice is None and allow_fallback and 15 <= remaining <= 45
        if lower_confidence:
            choice = choose_entry(probability, quotes, available, age, remaining, lower_confidence=True)
        if choice is None:
            return
        _, side, n, ask, _ = choice
        if execution is not None:
            fill = execution(ticker, side, n, ask, selling=False)
            if fill is None:
                return
            n, ask = fill
        fee = estimated_fee_cents(n,ask)
        self.ledger.debit(n*ask,fee,budget,limit)
        self.position = dict(ticker=ticker,side=side,quantity=n,entry=ask,cost=n*ask+fee,entry_fee=fee)
        self.position["lower_confidence"] = bool(lower_confidence)
        self.traded.add(ticker)

    def close(self, proceeds, fee, reason):
        if self.position is None:
            raise ValueError("No position")
        self.ledger.credit(proceeds,fee)
        self.history.append(dict(self.position,proceeds=proceeds,exit_fee=fee,reason=reason,net=proceeds-fee-self.position["cost"]))
        self.position = None

    def settle(self, ticker, result):
        if self.position is None or self.position["ticker"] != ticker or result not in ("YES","NO"):
            return
        self.close(100*self.position["quantity"] if result == self.position["side"] else 0,0,"settlement")
