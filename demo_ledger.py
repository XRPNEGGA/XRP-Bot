"""Virtual accounting only. No exchange credentials or order execution."""
from dataclasses import dataclass, field
import time

@dataclass
class DemoLedger:
    cash: int = 10000
    spent: int = 0
    entries: list = field(default_factory=list)

    reservations: dict = field(default_factory=dict)
    reservation_events: list = field(default_factory=list)
    execution_ids: set = field(default_factory=set)
    session_id: str = "initial"

    def reservation_session(self, order_id):
        return next((row.get("session_id") for row in reversed(self.reservation_events)
                     if row["order_id"]==order_id and row["type"]=="reservation"), None)

    def pending_rows(self):
        return [dict(order, id=key, session_id=self.reservation_session(key))
                for key, order in self.reservations.items()]

    def record_reservation(self, order_id, kind, amount, before, quantity):
        self.reservation_events.append(dict(
            id=f"reservation:{order_id}:{len(self.reservation_events)+1}", order_id=order_id,
            type=kind, timestamp=time.time(), quantity=quantity, reserved_amount=amount,
            net_cash=0, available_before=before, available_after=self.available,
            entry_index=len(self.entries),
            session_id=self.session_id if kind=="reservation" else self.reservation_session(order_id),
        ))

    @property
    def reserved(self):
        return sum(order["amount"] for order in self.reservations.values())

    @property
    def available(self):
        return self.cash - self.reserved

    def reserve(self, order_id, amount, quantity, budget, limit):
        if (not isinstance(order_id, str) or not order_id or any(row["order_id"] == order_id for row in self.reservation_events) or order_id in self.reservations or
                any(type(x) is not int for x in (amount, quantity, budget, limit)) or
                quantity <= 0 or not 0 < amount <= min(self.available, budget, limit-self.spent-self.reserved)):
            raise ValueError("Invalid or unfunded reservation")
        before = self.available
        self.reservations[order_id] = {"amount": amount, "quantity": quantity}
        self.record_reservation(order_id, "reservation", amount, before, quantity)

    def release(self, order_id):
        before = self.available
        order = self.reservations.pop(order_id, None)
        if not order:
            return 0
        if order["amount"]:
            self.record_reservation(order_id, "reservation_release", order["amount"], before, order["quantity"])
        return order["amount"]

    def release_outstanding(self):
        saved = dict(self.reservations), len(self.reservation_events)
        for order_id in saved[0]:
            self.release(order_id)
        return saved

    def restore_reservations(self, saved):
        self.reservations, event_count = saved
        del self.reservation_events[event_count:]

    def debit(self, cost: int, fee: int, budget: int, limit: int, *, order_id=None, quantity=None, execution_id=None):
        if order_id is not None and (not isinstance(execution_id, str) or not execution_id):
            raise ValueError("Reserved fills require a stable execution identifier")
        key = ("buy:" + execution_id) if execution_id else None
        if key and key in self.execution_ids:
            return False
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
        before = self.available
        self.cash -= total
        self.spent += total
        self.entries.append(("debit", cost, fee))
        if order:
            order["quantity"] -= quantity
            order["amount"] -= total
            self.record_reservation(order_id, "reservation_fill", total, before, quantity)
            if not order["quantity"]:
                self.release(order_id)
        if key:
            self.execution_ids.add(key)
        return True

    def credit(self, proceeds: int, fee: int):
        if any(type(x) is not int or x < 0 for x in (proceeds, fee)) or fee > proceeds:
            raise ValueError("Invalid proceeds")
        self.cash += proceeds - fee
        self.entries.append(("credit", proceeds, fee))
