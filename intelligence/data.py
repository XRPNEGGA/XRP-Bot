"""Point-in-time features and official labels for the existing minute cache."""
from collections import Counter, defaultdict
from decimal import Decimal, InvalidOperation
import gzip
import json
import math
from statistics import pstdev

HORIZONS = ((0, 60), (60, 180), (180, 360), (360, 600), (600, 900))
MINUTE = 60
SERIES = "KXXRP15M-"


def number(value):
    return value if type(value) in (int, float) and math.isfinite(value) else None


def decimal(value):
    try:
        result = Decimal(str(value))
        return result if result.is_finite() else None
    except InvalidOperation:
        return None


def horizon(seconds):
    return next((index for index, (low, high) in enumerate(HORIZONS) if low < seconds <= high), None)


def authoritative_label(row):
    """A public result is the label; published resolution metadata only audits it."""
    ticker = row.get("market_ticker")
    if not isinstance(ticker, str) or not ticker.startswith(SERIES):
        raise ValueError("Incorrect contract series")
    result = row.get("outcome")
    closed = number(row.get("market_close_ts"))
    available = number(row.get("settlement_ts"))
    strike = decimal(row.get("floor_strike"))
    if (result not in ("yes", "no") or row.get("strike_type") != "greater_or_equal" or
            closed is None or available is None or available < closed or strike is None or strike <= 0):
        raise ValueError("Official settlement or threshold unavailable")
    label = int(result == "yes")
    expiration = decimal(row.get("expiration_value"))
    payout = decimal(row.get("settlement_value"))
    if expiration is not None and int(expiration >= strike) != label:
        raise ValueError("Reported benchmark conflicts with settled result")
    if payout is not None and payout != label:
        raise ValueError("Payout conflicts with settled result")
    return label, available, expiration, strike


def averaging_scale(remaining):
    # Idealized diffusion variance for the mean of a 60s window with known
    # proxy state at the start of the decision. It is a feature, not a normal CDF.
    if remaining >= 60:
        return math.sqrt((remaining-40)/60)
    return math.sqrt((remaining/60)**3/3)


def ema(values, span):
    result = values[0]
    alpha = 2/(span+1)
    for value in values[1:]:
        result += alpha*(value-result)
    return result


def observations(raw):
    by_ticker = defaultdict(list)
    audit = Counter(input_rows=len(raw))
    for row in raw:
        ticker = row.get("market_ticker")
        if isinstance(ticker, str) and ticker.startswith(SERIES):
            by_ticker[ticker].append(row)
        else:
            audit["wrong_series"] += 1
    output = []
    eligible = {}
    for ticker, rows in by_ticker.items():
        try:
            labels = [authoritative_label(row) for row in rows]
            first = labels[0]
            if any(item != first for item in labels):
                raise ValueError("Conflicting metadata within market")
            label, available, expiration, strike = first
            opened = number(rows[0].get("market_open_ts"))
            closed = number(rows[0].get("market_close_ts"))
            if opened is None or closed-opened != 900 or any(
                (row.get("market_open_ts"), row.get("market_close_ts")) != (opened, closed) for row in rows
            ):
                raise ValueError("Invalid fifteen-minute window")
        except ValueError:
            audit["rejected_contracts"] += 1
            continue
        eligible[ticker] = dict(ticker=ticker, opened=opened, close=closed, label=label, resolved=available)
        recent = []
        seen = set()
        for row in sorted(rows, key=lambda row: number(row.get("feature_timestamp")) or 0):
            t, spot = number(row.get("feature_timestamp")), number(row.get("xrp_close"))
            source, quote_time = number(row.get("binance_last_candle_timestamp")), number(row.get("kalshi_candle_timestamp"))
            if (t is None or not opened < t < closed or source is None or not opened < source <= t or
                    t-source > MINUTE or quote_time is not None and quote_time > t):
                audit["invalid_timestamps"] += 1
                continue
            if t in seen:
                audit["duplicate_timestamp"] += 1
                continue
            seen.add(t)
            if spot is None or spot <= 0 or (number(row.get("binance_coverage")) or 0) < .90:
                audit["missing_spot"] += 1
                continue
            if not recent or source > recent[-1][0]:
                recent.append((source, spot))
            closes = [value for _, value in recent[-8:]]
            returns = [math.log(b/a)*1e4 for a,b in zip(closes,closes[1:])]
            vol = pstdev(returns) if len(returns) >= 2 else 0
            remaining = closed-t
            distance = math.log(spot/float(strike))*1e4
            scale = max(2.0, vol)*averaging_scale(remaining)
            bid, ask = number(row.get("yes_bid")), number(row.get("yes_ask"))
            midpoint = (bid+ask)/2 if bid is not None and ask is not None and 0 <= bid <= ask <= 1 and quote_time == t else None
            top = None
            volume = number(row.get("kalshi_volume"))
            if midpoint is None:
                audit["missing_fresh_quote"] += 1
            elif (round(bid*100, 7).is_integer() and round(ask*100, 7).is_integer()
                  and 0 < bid <= ask < 1 and volume is not None and volume > 0):
                b, a = round(bid*100), round(ask*100)
                # Historical quote proxy, not demonstrated execution or measured depth.
                top = {"YES": (b, a, 1), "NO": (100-a, 100-b, 1)}
            else:
                audit["missing_proxy_execution"] += 1
            latest = returns[-1] if returns else 0
            advance = latest-returns[-2] if len(returns)>1 else 0
            total_moves = sum(abs(value) for value in returns)
            rsi = sum(max(0,value) for value in returns)/total_moves if total_moves else .5
            center = sum(closes)/len(closes)
            deviation = pstdev(closes)
            band = (spot-center)/deviation if deviation else 0
            day_phase = t%86400*math.tau/86400
            result = eligible[ticker]
            output.append(dict(result, time=t, spot_time=source, quote_time=quote_time, remaining=remaining,
                               band=horizon(remaining), midpoint=midpoint, spread=(ask-bid)*100 if midpoint is not None else None,
                               ask=ask if midpoint is not None else None, top=top,
                               normalized_distance=distance/scale,
                               residual=math.log(float(expiration)/spot)*1e4/scale if expiration and expiration>0 else None,
                               market=[remaining/900],
                               threshold=[distance, distance/scale, vol, float(len(returns)<2)],
                               momentum=[latest,advance,sum(returns[-3:]),rsi,math.log(ema(closes,3)/ema(closes,7))*1e4,band,
                                         math.log1p(max(0,number(row.get("xrp_volume")) or 0)),math.sin(day_phase),math.cos(day_phase)],
                               regime="missing_vol" if len(returns)<2 else "high_vol" if vol>=8 else "low_vol"))
    audit.update(eligible_contracts=len(eligible), usable_rows=len(output),
                 executable_proxy_rows=sum(row["top"] is not None for row in output))
    return sorted(output, key=lambda row: (row["time"], row["ticker"])), eligible, audit


def load_cache(path):
    with gzip.open(path, "rt") as stream:
        return observations(json.load(stream))


def chronological(contracts, rows, *, embargo=900, evaluation_start=None):
    markets = sorted(contracts.values(), key=lambda row: row["opened"])
    if len(markets) < 100:
        raise ValueError("At least 100 resolved contracts are required")
    outer = evaluation_start if evaluation_start is not None else markets[int(.85*len(markets))]["opened"]
    earlier = [market for market in markets if market["opened"] < outer]
    if len(earlier)<80:
        raise ValueError("Insufficient pre-evaluation markets")
    edges = [markets[0]["opened"], earlier[int(.65*len(earlier))]["opened"],
             earlier[int(.82*len(earlier))]["opened"], outer, markets[-1]["close"]+1]
    if any(a>=b for a,b in zip(edges,edges[1:])):
        raise ValueError("Empty chronological interval")
    parts = {}
    for i,name in enumerate(("fit","calibrate","develop","evaluate")):
        lo, hi = edges[i:i+2]
        cohort = {r["ticker"]:r for r in markets if lo<=r["opened"]<hi and (i==3 or r["resolved"]<hi-embargo)}
        parts[name] = (cohort, [row for row in rows if row["ticker"] in cohort])
        if not cohort or {m["label"] for m in cohort.values()} != {0,1}:
            raise ValueError("Every split requires contracts with both results")
    return parts, edges
