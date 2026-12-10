"""Virtual accounting only. No exchange credentials or order execution."""
from dataclasses import dataclass, field

@dataclass
class DemoLedger:
    cash: int = 10000
    spent: int = 0
    entries: list = field(default_factory=list)

    reservations: dict = field(default_factory=dict)

    @property
    def reserved(self):
        return sum(order["amount"] for order in self.reservations.values())

    @property
    def available(self):
        return self.cash - self.reserved

    def reserve(self, order_id, amount, quantity, budget, limit):
        if (not isinstance(order_id, str) or not order_id or order_id in self.reservations or
                any(type(x) is not int for x in (amount, quantity, budget, limit)) or
                quantity <= 0 or not 0 < amount <= min(self.available, budget, limit-self.spent-self.reserved)):
            raise ValueError("Invalid or unfunded reservation")
        self.reservations[order_id] = {"amount": amount, "quantity": quantity}

    def release(self, order_id):
        order = self.reservations.pop(order_id, None)
        return order["amount"] if order else 0

    def debit(self, cost: int, fee: int, budget: int, limit: int, *, order_id=None, quantity=None):
        if any(type(x) is not int or x < 0 for x in (cost, fee, budget, limit)):
            raise ValueError("Amounts must be nonnegative integer cents")
        total = cost + fee
        order = self.reservations.get(order_id)
        if order_id is not None and (not order or total > order["amount"] or type(quantity) is not int or
                                     not 0 < quantity <= order["quantity"] or
                                     (quantity < order["quantity"] and total == order["amount"])):
            raise ValueError("Invalid reserved fill")
        committed = self.reserved - (order["amount"] if order else 0)
        if cost == 0 or total > min(self.cash-committed, budget, limit-self.spent-committed):
            raise ValueError("Insufficient funds or spending limit")
        self.cash -= total
        self.spent += total
        self.entries.append(("debit", cost, fee))
        if order:
            order["quantity"] -= quantity
            order["amount"] -= total
            if not order["quantity"]:
                self.release(order_id)

    def credit(self, proceeds: int, fee: int):
        if any(type(x) is not int or x < 0 for x in (proceeds, fee)) or fee > proceeds:
            raise ValueError("Invalid proceeds")
        self.cash += proceeds - fee
        self.entries.append(("credit", proceeds, fee))
