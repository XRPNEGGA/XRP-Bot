"""Estimated paper-trading fees; not a verified exchange fee schedule."""
from fractions import Fraction

def estimated_fee_cents(contracts: int, price_cents: int, rate=Fraction(7,100)):
    if type(contracts) is not int or contracts < 0:
        raise ValueError("Invalid contract count")
    if type(price_cents) is not int or not 0 <= price_cents <= 100:
        raise ValueError("Invalid price")
    if not isinstance(rate, Fraction) or rate < 0:
        raise ValueError("Invalid fee rate")
    fee = rate * contracts * price_cents * (100-price_cents) / 100
    return -(-fee.numerator // fee.denominator)

def affordable_contracts(budget_cents, price_cents, rate=Fraction(7,100)):
    if type(budget_cents) is not int or budget_cents < 0:
        raise ValueError("Invalid budget")
    if type(price_cents) is not int or not 1 <= price_cents <= 99:
        raise ValueError("Invalid entry price")
    lo, hi = 0, budget_cents // price_cents
    while lo < hi:
        mid = (lo+hi+1)//2
        if mid*price_cents + estimated_fee_cents(mid, price_cents, rate) <= budget_cents:
            lo = mid
        else:
            hi = mid-1
    return lo
