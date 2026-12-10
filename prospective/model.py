"""Point-in-time observations and portable time-dependent logistic model artifacts."""
from collections import defaultdict
import math
from random import Random

from backtest import _metrics
from prospective.journal import epoch_ms

MODEL_NAMES = ("midpoint", "kalshi_time", "combined_time")
TIME_BUCKETS = (0, 60, 180, 360, 600, 900)


def book_top(payload):
    from decimal import Decimal, InvalidOperation

    try:
        book = payload["orderbook_fp"]
        top = {}
        for side in ("yes", "no"):
            levels = []
            for price, quantity in book[f"{side}_dollars"]:
                cents = Decimal(price) * 100
                size = Decimal(quantity)
                if cents.is_finite() and size.is_finite() and 0 < cents < 100 and size >= 1:
                    levels.append((cents, int(size)))
            best = max(levels)
            # Never skip a fractional best quote in favor of a worse whole-cent quote.
            if best[0] != best[0].to_integral_value():
                return None
            top[side] = (int(best[0]), best[1])
        yes_bid, yes_size = top["yes"]
        no_bid, no_size = top["no"]
    except (KeyError, TypeError, ValueError, InvalidOperation):
        return None
    if yes_bid + no_bid >= 100:
        return None
    return {
        "YES": (yes_bid, 100 - no_bid, no_size),
        "NO": (no_bid, 100 - yes_bid, yes_size),
    }


def bucket(remaining):
    for start, end in zip(TIME_BUCKETS, TIME_BUCKETS[1:]):
        if start < remaining <= end:
            return f"{start}-{end}s"
    return "outside"


def observe(event, market, prices):
    receipt = event["receipt_ms"]
    try:
        opened, close = epoch_ms(market["open_time"]), epoch_ms(market["close_time"])
    except (KeyError, AttributeError, ValueError, TypeError):
        return None
    request = event["payload"].get("request_ms")
    source = event.get("source_ms")
    if (close-opened != 900_000 or type(request) is not int or
            not opened <= request <= receipt < close or receipt-request > 2500 or
            source is not None and not request <= source <= receipt):
        return None
    top = book_top(event["payload"])
    if top is None:
        return None
    remaining = (close - receipt) / 1000
    bid, ask, _ = top["YES"]
    midpoint = (bid + ask) / 200
    # Observations after the book request could reflect later information than the quote.
    recent = [item for item in prices if request - 60_000 <= item[0] <= request and item[1] <= request]
    external = None
    regime = "unknown"
    if len(recent) >= 2:
        first, last = recent[0], recent[-1]
        if request - last[1] <= 5000 and request - first[0] >= 30_000:
            move = (last[2] / first[2] - 1) * 100
            spread = (max(p[2] for p in recent) / min(p[2] for p in recent) - 1) * 100
            strike = market.get("floor_strike")
            if isinstance(strike, (int, float)) and math.isfinite(strike) and strike > 0:
                distance = (last[2] / strike - 1) * 100
                external = [move, spread, distance, move * remaining / 900, distance * remaining / 900]
            regime = "volatile" if spread >= .15 else "rising" if move > .03 else "falling" if move < -.03 else "flat"
    features = [midpoint, (ask - bid) / 100, remaining / 900, midpoint * remaining / 900]
    return dict(ticker=event["ticker"], time=receipt, request=request, opened=opened, close=close,
                minute=int((receipt - opened) // 60000), time_bucket=bucket(remaining),
                price_bucket=f"{int(midpoint * 5) * 20}-{(int(midpoint * 5) + 1) * 20}c",
                regime=regime, midpoint=midpoint, top=top, kalshi_time=features,
                combined_time=features + external if external is not None else None)


def update_inputs(event, markets, prices):
    kind = event["kind"]
    if kind == "gap" and event["ticker"] in ("RECORDER", "XRPUSDT"):
        prices.clear()
    if kind == "market":
        markets[event["ticker"]] = event["payload"]
    if kind == "settlement":
        markets.pop(event["ticker"], None)
    if kind == "xrp" and event["source_ms"] is not None:
        try:
            price = float(event["payload"]["price"])
        except (KeyError, ValueError, TypeError):
            return
        if math.isfinite(price) and price > 0:
            point = (event["receipt_ms"], event["source_ms"], price)
            if prices and prices[-1][0] // 1000 == point[0] // 1000:
                prices[-1] = point
            else:
                prices.append(point)
            cutoff = event["receipt_ms"] - 65_000
            while prices and prices[0][0] < cutoff:
                del prices[0]


def training_data(events, cutoff):
    markets, prices, samples, labels = {}, [], {}, {}
    last_receipt = 0
    for event in events:
        receipt = event["receipt_ms"]
        if max(receipt, last_receipt) >= cutoff:
            continue
        if receipt < last_receipt and event["kind"] not in ("market", "settlement", "gap"):
            continue
        last_receipt = max(receipt, last_receipt)
        update_inputs(event, markets, prices)
        ticker = event["ticker"]
        if event["kind"] == "settlement" and event["payload"].get("result") in ("yes", "no"):
            labels[ticker] = (event["payload"]["result"] == "yes", last_receipt)
        if event["kind"] == "book" and ticker in markets:
            row = observe(event, markets[ticker], prices)
            if row:
                samples.setdefault((ticker, row["minute"]), row)
    return [dict(row, label=int(labels[ticker][0]), resolved=labels[ticker][1])
            for (ticker, _), row in samples.items() if ticker in labels]


def fit(rows, cutoff):
    from sklearn.linear_model import LogisticRegression
    from sklearn.preprocessing import StandardScaler

    # Fit comparison models on the same complete-case observations and contracts.
    usable = [r for r in rows if r["combined_time"] is not None and r["resolved"] < cutoff
              and r["opened"] <= r["time"] < r["close"] <= r["resolved"]]
    openings = sorted({(r["opened"], r["ticker"]) for r in usable})
    if len(openings) < 100:
        raise ValueError("Need at least 100 resolved prospective contracts with paired features")
    calibration_start = openings[int(len(openings) * .8)][0]
    train = [r for r in usable if r["resolved"] < calibration_start]
    calibration = [r for r in usable if r["opened"] >= calibration_start]
    if len({r["label"] for r in train}) < 2 or len({r["label"] for r in calibration}) < 2:
        raise ValueError("Both outcomes required in the fit and calibration periods")
    # Avoid silently freezing a near-expiry artifact because earlier coverage was absent.
    required = {f"{a}-{b}s" for a, b in zip(TIME_BUCKETS, TIME_BUCKETS[1:])}
    if any({r["time_bucket"] for r in split} != required for split in (train, calibration)):
        raise ValueError("Fit and calibration both need observations in every remaining-time bucket")
    models = {}
    for name in MODEL_NAMES[1:]:
        scaler = StandardScaler()
        x = scaler.fit_transform([r[name] for r in train])
        model = LogisticRegression(C=.1).fit(x, [r["label"] for r in train])
        scores = model.decision_function(scaler.transform([r[name] for r in calibration]))
        calibrator = LogisticRegression(C=1).fit(scores.reshape(-1, 1), [r["label"] for r in calibration])
        models[name] = dict(mean=scaler.mean_.tolist(), scale=scaler.scale_.tolist(),
                            coef=model.coef_[0].tolist(), intercept=float(model.intercept_[0]),
                            calibration_slope=float(calibrator.coef_[0][0]),
                            calibration_offset=float(calibrator.intercept_[0]))
    return dict(cutoff=cutoff, calibration_start=calibration_start, models=models)


def predict(artifact, row, name):
    if name == "midpoint":
        return row["midpoint"]
    model, vector = artifact["models"].get(name), row.get(name)
    if model is None or vector is None:
        return None
    logit = model["intercept"] + sum(
        c * (x - m) / s for c, x, m, s in zip(model["coef"], vector, model["mean"], model["scale"], strict=True)
    )
    logit = model["calibration_offset"] + model["calibration_slope"] * logit
    return 1 / (1 + math.exp(-max(-35, min(35, logit))))


def paired_interval(rows):
    daily = defaultdict(lambda: [0.0, 0])
    for row in rows:
        if "day" in row:
            delta = (row["p"]["combined_time"] - row["label"]) ** 2 - (row["p"]["kalshi_time"] - row["label"]) ** 2
            daily[row["day"]][0] += delta
            daily[row["day"]][1] += 1
    if len(daily) < 10:
        return None
    days = [daily[day] for day in range(min(daily), max(daily) + 1)]
    rng = Random(31)
    samples = []
    for _ in range(1000):
        total = count = 0
        for _ in range((len(days) + 1) // 2):
            start = rng.randrange(len(days))
            for index in (start, (start + 1) % len(days)):
                total += days[index][0]
                count += days[index][1]
        if count:
            samples.append(total / count)
    samples.sort()
    return [samples[int((len(samples)-1) * q)] for q in (.025, .975)] if samples else None


def score(rows):
    groups = defaultdict(list)
    for row in rows:
        for dimension in ("time_bucket", "price_bucket", "regime"):
            groups[f"{dimension}:{row[dimension]}"].append(row)
        groups["all"].append(row)
    output = {}
    for name, group in groups.items():
        metrics = {}
        for model in MODEL_NAMES:
            pairs = [(r["label"], r["p"][model]) for r in group if r["p"].get(model) is not None]
            if pairs:
                metrics[model] = _metrics(*zip(*pairs))
        paired = [r for r in group if all(r["p"].get(name) is not None for name in MODEL_NAMES)]
        if paired:
            output[name] = dict(models=metrics, paired_count=len(paired), paired=dict(
                brier_delta_ci95=paired_interval(paired),
                midpoint=_metrics([r["label"] for r in paired], [r["p"]["midpoint"] for r in paired]),
                kalshi_time=_metrics([r["label"] for r in paired], [r["p"]["kalshi_time"] for r in paired]),
                combined_time=_metrics([r["label"] for r in paired], [r["p"]["combined_time"] for r in paired]),
                combined_minus_kalshi_brier=sum(
                    (r["p"]["combined_time"] - r["label"]) ** 2 - (r["p"]["kalshi_time"] - r["label"]) ** 2
                    for r in paired
                ) / len(paired),
            ))
        else:
            output[name] = dict(models=metrics, paired_count=0)
    return output
