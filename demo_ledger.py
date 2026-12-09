"""Virtual accounting only. No exchange credentials or order execution."""
from dataclasses import dataclass, field

@dataclass
class DemoLedger:
    cash: int = 10000
    spent: int = 0
    entries: list = field(default_factory=list)

    def debit(self, cost: int, fee: int, budget: int, limit: int):
        if any(type(x) is not int or x < 0 for x in (cost, fee, budget, limit)):
            raise ValueError("Amounts must be nonnegative integer cents")
        total = cost + fee
        if cost == 0 or total > min(self.cash, budget, limit-self.spent):
            raise ValueError("Insufficient funds or spending limit")
        self.cash -= total
        self.spent += total
        self.entries.append(("debit", cost, fee))

    def credit(self, proceeds: int, fee: int):
        if any(type(x) is not int or x < 0 for x in (proceeds, fee)) or fee > proceeds:
            raise ValueError("Invalid proceeds")
        self.cash += proceeds - fee
        self.entries.append(("credit", proceeds, fee))
