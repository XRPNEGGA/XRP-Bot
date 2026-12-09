"""Leakage-aware chronological backtest for the XRP 15-minute research dataset.

This module evaluates probabilities only. It does not generate orders or P&L.
The Binance XRPUSDT features remain a proxy for Kalshi's CF Benchmarks
XRPUSD_RTI settlement reference, so reported scores are research diagnostics,
not a validated trading edge.
"""

import math
import statistics

FEATURE_NAMES = (
    "xrp_return_pct",
    "xrp_range_pct",
    "xrp_close_location",
    "log_xrp_volume",
    "kalshi_yes_mid",
    "kalshi_yes_spread",
    "log_kalshi_volume",
)
TRAIN_FRACTION = 0.70
VALIDATION_FRACTION = 0.15
MIN_DATASET_ROWS = 50
LOGISTIC_ITERATIONS = 1200
LOGISTIC_LEARNING_RATE = 0.08
LOGISTIC_L2 = 1.0
EPSILON = 1e-9


def _number(value):
    try:
        result = float(value)
    except (TypeError, ValueError):
        return None
    return result if math.isfinite(result) else None


def _market_midpoint(row):
    bid = _number(row.get("yes_bid"))
    ask = _number(row.get("yes_ask"))
    if bid is not None and ask is not None and 0 <= bid <= ask <= 1:
        return (bid + ask) / 2.0
    price = _number(row.get("kalshi_price"))
    if price is not None and 0 <= price <= 1:
        return price
    return None


def _features(row):
    open_price = _number(row.get("xrp_open"))
    high = _number(row.get("xrp_high"))
    low = _number(row.get("xrp_low"))
    close = _number(row.get("xrp_close"))
    volume = _number(row.get("xrp_volume"))
    kalshi_volume = _number(row.get("kalshi_volume"))

    if (
        open_price is None or high is None or low is None or close is None
        or open_price <= 0 or high < low or close <= 0
    ):
        return None

    candle_range = max(0.0, high - low)
    close_location = (
        (close - low) / candle_range if candle_range > 0 else 0.5
    )
    close_location = min(1.0, max(0.0, close_location))

    return [
        ((close / open_price) - 1.0) * 100.0,
        (candle_range / open_price) * 100.0,
        close_location,
        math.log1p(max(0.0, volume or 0.0)),
        _market_midpoint(row),
        (
            max(0.0, _number(row.get("yes_ask")) - _number(row.get("yes_bid")))
            if _number(row.get("yes_ask")) is not None
            and _number(row.get("yes_bid")) is not None
            else None
        ),
        math.log1p(max(0.0, kalshi_volume or 0.0)),
    ]


def _prepare_rows(rows):
    unique = {}
    for row in rows or []:
        ticker = str(row.get("market_ticker") or "")
        outcome = row.get("outcome")
        timestamp = _number(row.get("feature_timestamp"))
        vector = _features(row)
        if not ticker or outcome not in ("yes", "no") or timestamp is None or vector is None:
            continue
        unique[ticker] = {
            "ticker": ticker,
            "timestamp": int(timestamp),
            "label": 1 if outcome == "yes" else 0,
            "features": vector,
            "market_probability": vector[4],
        }
    return sorted(unique.values(), key=lambda item: (item["timestamp"], item["ticker"]))


def _median(values):
    present = [value for value in values if value is not None]
    return statistics.median(present) if present else 0.0


def _fit_preprocessor(train_rows):
    medians = []
    means = []
    scales = []
    for index in range(len(FEATURE_NAMES)):
        median = _median([row["features"][index] for row in train_rows])
        values = [
            row["features"][index] if row["features"][index] is not None else median
            for row in train_rows
        ]
        mean = sum(values) / len(values)
        variance = sum((value - mean) ** 2 for value in values) / len(values)
        scale = math.sqrt(variance) or 1.0
        medians.append(median)
        means.append(mean)
        scales.append(scale)
    return medians, means, scales


def _transform(rows, preprocessor):
    medians, means, scales = preprocessor
    matrix = []
    for row in rows:
        vector = []
        for index, value in enumerate(row["features"]):
            filled = medians[index] if value is None else value
            vector.append((filled - means[index]) / scales[index])
        matrix.append(vector)
    return matrix


def _sigmoid(value):
    value = max(-35.0, min(35.0, value))
    return 1.0 / (1.0 + math.exp(-value))


def _fit_logistic(matrix, labels):
    feature_count = len(FEATURE_NAMES)
    weights = [0.0] * feature_count
    bias = 0.0
    count = len(labels)

    for _ in range(LOGISTIC_ITERATIONS):
        weight_gradient = [0.0] * feature_count
        bias_gradient = 0.0
        for vector, label in zip(matrix, labels):
            probability = _sigmoid(
                bias + sum(weight * value for weight, value in zip(weights, vector))
            )
            error = probability - label
            bias_gradient += error
            for index, value in enumerate(vector):
                weight_gradient[index] += error * value

        bias -= LOGISTIC_LEARNING_RATE * bias_gradient / count
        for index in range(feature_count):
            gradient = weight_gradient[index] / count + LOGISTIC_L2 * weights[index] / count
            weights[index] -= LOGISTIC_LEARNING_RATE * gradient

    return bias, weights


def _predict(matrix, model):
    bias, weights = model
    return [
        _sigmoid(bias + sum(weight * value for weight, value in zip(weights, vector)))
        for vector in matrix
    ]


def _auc(labels, probabilities):
    positives = sum(labels)
    negatives = len(labels) - positives
    if not positives or not negatives:
        return None
    ordered = sorted(zip(probabilities, labels), key=lambda item: item[0])
    rank_sum = 0.0
    index = 0
    while index < len(ordered):
        end = index + 1
        while end < len(ordered) and ordered[end][0] == ordered[index][0]:
            end += 1
        average_rank = ((index + 1) + end) / 2.0
        rank_sum += average_rank * sum(label for _, label in ordered[index:end])
        index = end
    return (rank_sum - positives * (positives + 1) / 2.0) / (positives * negatives)


def _metrics(labels, probabilities):
    if not labels:
        return {"count": 0}
    clipped = [min(1.0 - EPSILON, max(EPSILON, p)) for p in probabilities]
    brier = sum((p - y) ** 2 for p, y in zip(clipped, labels)) / len(labels)
    log_loss = -sum(
        y * math.log(p) + (1 - y) * math.log(1 - p)
        for p, y in zip(clipped, labels)
    ) / len(labels)
    bins = [[] for _ in range(10)]
    for label, probability in zip(labels, clipped):
        bins[min(9, int(probability * 10))].append((label, probability))
    ece = sum(
        len(bucket) / len(labels)
        * abs(
            sum(item[0] for item in bucket) / len(bucket)
            - sum(item[1] for item in bucket) / len(bucket)
        )
        for bucket in bins if bucket
    )
    return {
        "count": len(labels),
        "yes_rate": round(sum(labels) / len(labels), 6),
        "accuracy_at_50pct": round(
            sum((p >= 0.5) == bool(y) for p, y in zip(clipped, labels)) / len(labels),
            6,
        ),
        "brier_score": round(brier, 6),
        "log_loss": round(log_loss, 6),
        "roc_auc": round(_auc(labels, clipped), 6) if _auc(labels, clipped) is not None else None,
        "expected_calibration_error_10_bins": round(ece, 6),
    }


def _slice_summary(rows):
    if not rows:
        return {"count": 0, "start_timestamp": None, "end_timestamp": None}
    return {
        "count": len(rows),
        "start_timestamp": rows[0]["timestamp"],
        "end_timestamp": rows[-1]["timestamp"],
    }


def run_chronological_backtest(rows):
    """Fit on the oldest 70%; report later validation and untouched test periods."""
    prepared = _prepare_rows(rows)
    count = len(prepared)
    if count < MIN_DATASET_ROWS:
        return {
            "status": "insufficient_data",
            "usable_rows": count,
            "minimum_rows_required": MIN_DATASET_ROWS,
            "probability_model_validated": False,
            "live_trading_enabled": False,
        }

    train_end = int(count * TRAIN_FRACTION)
    validation_end = int(count * (TRAIN_FRACTION + VALIDATION_FRACTION))
    train = prepared[:train_end]
    validation = prepared[train_end:validation_end]
    test = prepared[validation_end:]

    preprocessor = _fit_preprocessor(train)
    train_matrix = _transform(train, preprocessor)
    validation_matrix = _transform(validation, preprocessor)
    test_matrix = _transform(test, preprocessor)

    model = _fit_logistic(train_matrix, [row["label"] for row in train])
    model_probabilities = {
        "train": _predict(train_matrix, model),
        "validation": _predict(validation_matrix, model),
        "test": _predict(test_matrix, model),
    }
    partitions = {"train": train, "validation": validation, "test": test}

    results = {}
    for name, partition in partitions.items():
        labels = [row["label"] for row in partition]
        model_scores = model_probabilities[name]
        market_pairs = [
            (row["label"], row["market_probability"])
            for row in partition if row["market_probability"] is not None
        ]
        market_metrics = (
            _metrics(
                [item[0] for item in market_pairs],
                [item[1] for item in market_pairs],
            )
            if market_pairs else {"count": 0}
        )
        results[name] = {
            "period": _slice_summary(partition),
            "logistic_model": _metrics(labels, model_scores),
            "kalshi_midpoint_baseline": market_metrics,
            "market_midpoint_coverage": round(
                len(market_pairs) / len(partition), 6
            ) if partition else 0.0,
        }

    test_model = results["test"]["logistic_model"]
    test_market = results["test"]["kalshi_midpoint_baseline"]
    model_beats_market_brier = (
        test_model.get("brier_score") is not None
        and test_market.get("brier_score") is not None
        and test_model["brier_score"] < test_market["brier_score"]
    )

    return {
        "status": "completed",
        "usable_rows": count,
        "feature_names": list(FEATURE_NAMES),
        "split": {
            "method": "chronological",
            "train_fraction": TRAIN_FRACTION,
            "validation_fraction": VALIDATION_FRACTION,
            "test_fraction": round(1.0 - TRAIN_FRACTION - VALIDATION_FRACTION, 6),
            "training_rows": len(train),
            "validation_rows": len(validation),
            "test_rows": len(test),
        },
        "results": results,
        "test_logistic_brier_beats_kalshi_midpoint": model_beats_market_brier,
        "interpretation": (
            "Research-only comparison. The model is trained only on the oldest "
            "70%; validation and test are later in time. No trade simulation "
            "or parameter selection is performed on the test period."
        ),
        "settlement_source_warning": (
            "Labels are Kalshi's resolved outcomes, but XRP price features use "
            "Binance XRPUSDT rather than CF Benchmarks XRPUSD_RTI."
        ),
        "probability_model_validated": False,
        "live_trading_enabled": False,
        "trade_simulation_enabled": False,
    }
