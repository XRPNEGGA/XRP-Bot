"""Read-only market adapter. Probability must come from an independent model."""
from datetime import datetime
from decimal import Decimal, InvalidOperation
import math
from functools import partial

def timestamp(value):
    return datetime.fromisoformat(value.replace("Z","+00:00")).timestamp()

def cents(value):
    try:
        n = Decimal(str(value))*100
        if n.is_finite() and 0 <= n <= 100 and n == n.to_integral_value():
            return int(n)
    except (InvalidOperation, ValueError, TypeError):
        pass
    return None

def apply_snapshot(engine, snapshot, probabilities, now, budget, limit, *, execution=None, allow_fallback=False, audit=None):
    try:
        age = now-timestamp(snapshot["timestamp"])
    except (KeyError, ValueError, TypeError, AttributeError):
        return "invalid_snapshot"
    if not math.isfinite(age) or not 0 <= age <= 10:
        return "stale_snapshot"
    evaluated = False
    for market in snapshot.get("kalshi_markets", []):
        ticker = market.get("ticker")
        if engine.position and ticker != engine.position["ticker"]:
            continue
        if not ticker:
            continue
        try:
            closes_at = timestamp(market["close_time"])
            remaining = closes_at-now
            if timestamp(market["open_time"]) > now or remaining <= 0:
                continue
        except (KeyError, ValueError, TypeError, AttributeError):
            continue
        p = probabilities.get(ticker)
        if not engine.position and (not isinstance(p,(int,float)) or not math.isfinite(p) or not 0 <= p <= 1):
            continue
        quotes = {side: tuple(cents(market.get(side.lower()+"_"+field)) for field in ("bid","ask")) for side in ("YES","NO")}
        managing_position = engine.position is not None
        simulate = partial(execution, closes_at=closes_at) if execution is not None else None
        engine.step(ticker,p,quotes,budget,limit,age,remaining,execution=simulate, allow_fallback=allow_fallback,
                    audit=audit.setdefault(ticker, {}) if audit is not None else None, observed_at=now)
        if not managing_position and engine.position is not None and audit is None:
            engine.position["market_closes_at"] = closes_at
        evaluated = True
        if managing_position or engine.position is not None:
            break
    return "processed" if evaluated else "no_eligible_market"

def apply_settlement(engine, market, observed_at=None):
    if market.get("status") not in ("settled","finalized"):
        return
    result = market.get("result")
    if result in ("yes","no"):
        engine.settle(market.get("ticker"),result.upper(), observed_at)
