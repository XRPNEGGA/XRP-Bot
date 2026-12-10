"""Pure experimental decision policy; no execution or validated edge."""
import math
from demo_fees import estimated_fee_cents, affordable_contracts

def entry_choices(probability, quotes, budget, age_seconds, remaining_seconds):
    if not all(math.isfinite(x) for x in (probability, age_seconds, remaining_seconds)):
        return []
    if not 0 <= probability <= 1 or not 0 <= age_seconds <= 10 or remaining_seconds <= 0:
        return []
    candidates = []
    for side, p in (("YES", probability), ("NO", 1-probability)):
        bid, ask = quotes.get(side, (None, None))
        if type(bid) is not int or type(ask) is not int or not 0 <= bid <= ask < 80 or ask < 1 or ask-bid > 5:
            continue
        n = affordable_contracts(budget, ask)
        if not n:
            continue
        cost = n*ask + estimated_fee_cents(n, ask)
        expected = n*p*100-cost
        candidates.append((expected, side, n, ask, cost))
    return candidates


def choose_entry(probability, quotes, budget, age_seconds, remaining_seconds, *, lower_confidence=False):
    choices = entry_choices(probability, quotes, budget, age_seconds, remaining_seconds)
    return max((choice for choice in choices if lower_confidence or choice[0] >= 10 * choice[2]), default=None)

def exit_reason(bid, entry, age_seconds, remaining_seconds):
    if not all(math.isfinite(x) for x in (age_seconds, remaining_seconds)):
        return None
    if type(bid) is not int or not 1 <= bid <= 99 or not 0 <= age_seconds <= 10 or remaining_seconds <= 0:
        return None
    if bid >= 80:
        return "target"
    if bid <= entry-10:
        return "loss_limit"
    if remaining_seconds <= 60:
        return "expiry_protection"
    return None
