"""Build point-in-time features and run a fixed, offline research protocol."""
import argparse
from collections import defaultdict
from dataclasses import asdict, replace
from fractions import Fraction
import gzip
import hashlib
import json
import math
from pathlib import Path
from statistics import mean, pstdev

from backtest import _features, _metrics
from demo_market import cents
from demo_model import PaperProbabilityModel
from research.replay import Execution, Rule, simulate, summarize


MODELS = {
    "logistic_xrp": (0, 1, 2, 3),
    "logistic_kalshi": (4, 5, 6),
    "logistic_combined": tuple(range(7)),
    "ridge": tuple(range(13)),
    "ridge_no_strike": tuple(i for i in range(13) if i != 11),
    "ridge_no_momentum": (0, 1, 2, 3, 4, 5, 6, 10, 11, 12),
    "ridge_no_kalshi": (0, 1, 2, 3, 7, 8, 9, 10, 11, 12),
    "boosted": tuple(range(13)),
    "forest": tuple(range(13)),
}


def align(rows):
    grouped = defaultdict(dict)
    audit = defaultdict(int)
    for row in rows:
        audit["rows"] += 1
        ts = row["feature_timestamp"]
        last = row["binance_last_candle_timestamp"]
        quote_ts = row.get("kalshi_candle_timestamp")
        if not row["market_open_ts"] < last <= ts < row["market_close_ts"]:
            audit["rejected_price_time"] += 1
            continue
        if quote_ts is not None and quote_ts > ts:
            audit["rejected_future_quote"] += 1
            continue
        if row.get("outcome") not in ("yes", "no") or _features(row) is None:
            audit["rejected_outcome_or_features"] += 1
            continue
        key = row["market_ticker"]
        if ts in grouped[key]:
            audit["duplicate_rows"] += 1
        grouped[key][ts] = row
    markets = []
    for ticker, observed in grouped.items():
        ticks, prices, seen_candle = [], [], None
        for ts, row in sorted(observed.items()):
            last = row["binance_last_candle_timestamp"]
            if ts - last > 60:
                audit["stale_xrp"] += 1
                continue
            if last != seen_candle:
                prices.append(row["xrp_close"])
                seen_candle = last
            raw = _features(row)
            move = raw[0]
            returns = [(b / a - 1) * 100 for a, b in zip(prices[-5:-1], prices[-4:])] if len(prices) >= 5 else [
                (b / a - 1) * 100 for a, b in zip(prices, prices[1:])
            ]
            recent = returns[-3:]
            momentum = sum(recent)
            accel = recent[-1] - recent[-2] if len(recent) > 1 else 0
            consistency = mean((x > 0) - (x < 0) for x in recent) if recent else 0
            volatility = pstdev(returns) if len(returns) > 1 else 0
            strike = row.get("floor_strike")
            distance = (row["xrp_close"] / strike - 1) * 100 if strike and strike > 0 else None
            audit["missing_strike"] += distance is None
            left = row["market_close_ts"] - ts
            bid, ask = cents(row.get("yes_bid")), cents(row.get("yes_ask"))
            quotes = None
            if quote_ts := row.get("kalshi_candle_timestamp"):
                if ts - quote_ts <= 10 and bid is not None and ask is not None and bid <= ask:
                    quotes = {"YES": (bid, ask), "NO": (100 - ask, 100 - bid)}
            audit["missing_or_stale_quotes"] += quotes is None
            midpoint = (bid + ask) / 200 if quotes else None
            # Keep the original seven features, but never feed stale Kalshi quotes to new models.
            if not quotes:
                raw[4:7] = [None, None, None]
            volume = row.get("kalshi_volume") if quotes else None
            if quotes and ask - bid > 5:
                condition = "wide spread"
            elif quotes and volume is not None and volume == 0:
                condition = "zero candle volume"
            elif move * momentum < 0:
                condition = "reversal"
            elif volatility >= .12:
                condition = "high volatility"
            elif move >= .10:
                condition = "rising"
            elif move <= -.10:
                condition = "falling"
            else:
                condition = "sideways"
            ticks.append(dict(time=ts, remaining=left, quotes=quotes, row=row, condition=condition,
                              signals=(move, momentum, accel, volatility, distance, midpoint, volume, consistency),
                              features=raw + [momentum, accel, consistency, volatility, distance, left / 900], p={}))
        if ticks:
            first = ticks[0]["row"]
            settled = first.get("settlement_ts")
            audit["markets_missing_resolution_time"] += settled is None
            markets.append(dict(ticker=ticker, open=first["market_open_ts"], close=first["market_close_ts"],
                                day=first["market_open_ts"] // 86400,
                                settled=settled if settled is not None else math.inf,
                                outcome=first["outcome"].upper(), ticks=ticks))
    markets.sort(key=lambda market: (market["open"], market["ticker"]))
    return markets, dict(audit)


def probabilities(training, scoring, names=None):
    import numpy as np
    from sklearn.ensemble import HistGradientBoostingClassifier, RandomForestClassifier
    from sklearn.impute import SimpleImputer
    from sklearn.linear_model import LogisticRegression
    from sklearn.pipeline import make_pipeline
    from sklearn.preprocessing import StandardScaler

    start = scoring[0]["open"]
    training = [m for m in training if max(m["settled"], m["close"]) < start]
    if len(training) < 50:
        raise ValueError("Too few fully resolved contracts before scoring")
    first = int(len(training) * .8)
    train, calibration = training[:first], training[first:]
    cut = calibration[0]["open"]
    train = [m for m in train if max(m["settled"], m["close"]) < cut]
    existing = PaperProbabilityModel()
    reference = [t["row"] for m in training for t in m["ticks"] if t["remaining"] == 180]
    if not existing.fit(reference, start):
        raise ValueError("Original model could not be fitted")
    samples = [t for m in scoring for t in m["ticks"]]
    for tick in samples:
        move, momentum, _, vol, distance, mid, *_ = tick["signals"]
        sigma = vol * math.sqrt(tick["remaining"] / 60)
        threshold = (.5 + .5 * math.erf(distance / (sigma * math.sqrt(2)))
                     if distance is not None and sigma > 0 else None)
        tick["p"].update(
            existing=existing.predict(tick["row"], tick["time"]),
            midpoint=mid,
            distance_vol=threshold,
            momentum=.5 + .4 * math.tanh(2 * (move + momentum)),
            vol_rule=.5 + .4 * math.tanh(momentum / max(.05, vol)),
        )
    test_x = np.asarray([t["features"] for t in samples], dtype=float)
    x = np.asarray([t["features"] for m in train for t in m["ticks"]], dtype=float)
    y = np.asarray([m["outcome"] == "YES" for m in train for _ in m["ticks"]])
    cal_x = np.asarray([t["features"] for m in calibration for t in m["ticks"]], dtype=float)
    cal_y = np.asarray([m["outcome"] == "YES" for m in calibration for _ in m["ticks"]])
    for name, columns in MODELS.items():
        if names is not None and name not in names:
            continue
        if name == "boosted":
            estimator = HistGradientBoostingClassifier(max_iter=60, max_leaf_nodes=12, l2_regularization=2, random_state=23)
        elif name == "forest":
            estimator = make_pipeline(SimpleImputer(strategy="median"),
                                      RandomForestClassifier(n_estimators=48, max_depth=7, min_samples_leaf=50, n_jobs=2, random_state=23))
        else:
            estimator = make_pipeline(SimpleImputer(strategy="median"), StandardScaler(),
                                      LogisticRegression(C=.1 if name.startswith("ridge") else 1))
        estimator.fit(x[:, columns], y)
        predicted = estimator.predict_proba(test_x[:, columns])[:, 1]
        for tick, p in zip(samples, predicted):
            tick["p"][name] = float(p)
        if name == "ridge":
            calibrator = LogisticRegression(C=1)
            calibration_scores = estimator.predict_proba(cal_x[:, columns])[:, 1]
            calibrator.fit(calibration_scores.reshape(-1, 1), cal_y)
            calibrated = calibrator.predict_proba(predicted.reshape(-1, 1))[:, 1]
            for tick, p in zip(samples, calibrated):
                tick["p"]["calibrated"] = float(p)
                if tick["p"]["midpoint"] is not None:
                    tick["p"]["ensemble"] = (float(p) + tick["p"]["midpoint"]) / 2


def model_scores(markets):
    data = [(m["outcome"] == "YES", t) for m in markets for t in m["ticks"] if t["quotes"]]
    names = sorted(set().union(*(t["p"] for _, t in data)))
    result = {}
    for name in names:
        pairs = [(int(label), tick["p"][name]) for label, tick in data if tick["p"].get(name) is not None]
        if not pairs:
            continue
        labels, predictions = zip(*pairs)
        result[name] = _metrics(labels, predictions)
        for group, match in (
            ("early", lambda t: t["remaining"] > 600),
            ("late", lambda t: t["remaining"] <= 180),
        ):
            group_pairs = [(int(y), t["p"][name]) for y, t in data if match(t) and t["p"].get(name) is not None]
            if group_pairs:
                result[name][group] = _metrics(*zip(*group_pairs))
    return result


def candidates():
    base = Rule()
    rules = {"original_variable": base, "original_180": replace(base, lag=180),
             "original_60": replace(base, lag=60), "no_trade": replace(base, edge=101)}
    for model in (*MODELS, "midpoint", "momentum", "vol_rule", "distance_vol", "calibrated", "ensemble"):
        rules[model] = replace(base, model=model)
    for field, values in {
        "edge": (3, 6, 14, 18), "confidence": (.55, .65, .75),
        "payout_multiple": (1.5, 2, 2.5), "max_ask": (39, 49, 59, 69),
        "spread": (2, 3, 7), "confirmation": (2, 3),
        "filter": ("agreement", "momentum", "trend", "reversal_guard", "strike", "volume",
                   "volatility_adjusted", "disagreement", "stage"),
    }.items():
        for value in values:
            rules[f"{field}_{value}"] = replace(base, **{field: value})
    exits = ["hold", "no_below_cost", "time", "dynamic", "trailing", "momentum", "probability",
             "volatility", "break_even", "emergency", "combined",
             *(f"profit_{x}" for x in (10, 15, 20, 25, 30, 50, 75, 100))]
    for policy in exits:
        rules[f"exit_{policy}"] = replace(base, exit=policy)
    for model in ("ridge", "calibrated", "boosted"):
        for policy in ("hold", "combined"):
            for edge in (6, 10, 14):
                rules[f"{model}_{policy}_{edge}"] = Rule(model=model, exit=policy, edge=edge, spread=3)
    for model in ("calibrated", "ensemble"):
        for haircut in (.03, .06):
            for exit_policy in ("hold", "sell_vs_hold"):
                rules[f"adaptive_{model}_{haircut}_{exit_policy}"] = Rule(
                    model=model, edge=6, spread=3, haircut=haircut, disagreement=.15,
                    confirmation=2, filter="stage", exit=exit_policy,
                )
    return rules


def audit_original(markets, trades):
    by_ticker = {m["ticker"]: m for m in markets}
    early = [t for t in trades if t["remaining"] > 600]
    late = [t for t in trades if t["remaining"] <= 180]
    matched = []
    for subset in (trades, early, late):
        matching = [t for t in subset if t["side"] == by_ticker[t["ticker"]]["outcome"]]
        matched.append(dict(trades=len(subset), average_predicted=mean(t["probability"] for t in subset) if subset else None,
                            settlement_win_rate=len(matching) / len(subset) if subset else None,
                            average_price=mean(t["price"] for t in subset) if subset else None,
                            average_spread=mean(t["spread"] for t in subset) if subset else None,
                            perceived_edge=mean(t["expected_edge"] for t in subset) if subset else None,
                            net=sum(t["net"] for t in subset), fees=sum(t["fees"] for t in subset)))
    return dict(all=matched[0], early=matched[1], late=matched[2])


def run(rows, *, fixed_shortlist=None):
    markets, audit = align(rows)
    n = len(markets)
    boundaries = [int(n * f) for f in (.5, .6, .7, .8)]
    validation = []
    rolling = []
    for a, b in zip(boundaries, boundaries[1:]):
        test = markets[a:b]
        probabilities(markets[max(0, a - boundaries[0]):a], test)
        rolling.append(test)
        validation.extend(test)
    holdout = markets[boundaries[-1]:]
    rules = candidates()
    fees_slip = Execution(slip=1, fee_rate=Fraction(9, 100))
    results = {}
    for name, rule in rules.items():
        trades, _ = simulate(validation, rule, fees_slip)
        fold_nets = []
        for period in rolling:
            lo, hi = period[0]["open"], period[-1]["open"]
            fold_nets.append(sum(t["net"] for t in trades if lo <= t["open"] <= hi))
        results[name] = dict(rule=asdict(rule), conservative=summarize(validation, trades, bootstrap=True),
                             nominal=summarize(validation, simulate(validation, rule)[0]), fold_nets=fold_nets)
    # One-sided exact fold sign test, with Holm's family-wise adjustment. Three
    # folds cannot establish significance even before correction.
    p_values = []
    for name, result in results.items():
        signs = [net for net in result["fold_nets"] if net]
        positive = sum(net > 0 for net in signs)
        p_value = sum(math.comb(len(signs), k) for k in range(positive, len(signs) + 1)) / 2 ** len(signs)
        p_values.append((p_value, name))
    adjusted = 0
    for index, (p_value, name) in enumerate(sorted(p_values)):
        adjusted = min(1, max(adjusted, (len(p_values) - index) * p_value))
        results[name]["holm_fold_sign_p"] = adjusted
    # Freeze rankings using validation only. Avoid selecting fixed-time references or near-identical variants.
    ranks = sorted(
        (name for name, result in results.items() if result["rule"]["lag"] is None
         and result["conservative"]["trades"] >= 30),
        key=lambda name: (
            sum(net > 0 for net in results[name]["fold_nets"]),
            min(results[name]["fold_nets"]),
            results[name]["conservative"]["net"],
        ), reverse=True,
    )
    shortlist = []
    models = set()
    for name in ranks:
        if rules[name].model not in models:
            shortlist.append(name)
            models.add(rules[name].model)
        if len(shortlist) == 3:
            break
    if fixed_shortlist is not None:
        shortlist = list(dict.fromkeys(fixed_shortlist))
        if not shortlist or any(name not in rules for name in shortlist):
            raise ValueError("The fixed shortlist must contain known rule names")
    probabilities(markets[boundaries[-1] - boundaries[0]:boundaries[-1]], holdout)
    evaluations = {}
    for name in dict.fromkeys(["original_variable", "original_180", "original_60", "no_trade", *shortlist]):
        rule = rules[name]
        cases = {
            "nominal": Execution(), "fees_slip": fees_slip, "slip_2": Execution(slip=2),
            "next_minute": Execution(delay=True, slip=1), "low_depth": Execution(max_quantity=1),
            "miss_stale": Execution(miss=.15, stale=.1, slip=1),
        }
        evaluation = {}
        for case, execution in cases.items():
            trades, _ = simulate(holdout, rule, execution)
            evaluation[case] = summarize(holdout, trades, bootstrap=True)
            if case == "nominal" and name.startswith("original"):
                evaluation["diagnostics"] = audit_original(holdout, trades)
        for session in (500, 10000):
            for reset in (False, True):
                days = {m["day"] for m in holdout} if reset else ()
                trades, ledger = simulate(holdout, rule, fees_slip, session=session, reset_days=days)
                evaluation[f"account_{session}_{'explicit_daily_reset' if reset else 'no_reset'}"] = dict(
                    metrics=summarize(holdout, trades), ledger=ledger)
        protected, ledger = simulate(
            holdout, rule, fees_slip, session=10000,
            reset_days={m["day"] for m in holdout},
            protection=dict(daily_loss=500, daily_spend=2000, drawdown=1000, loss_streak=3),
        )
        evaluation["hypothetical_protection"] = dict(metrics=summarize(holdout, protected), ledger=ledger)
        evaluations[name] = evaluation
    validation_models = model_scores(validation)
    holdout_models = model_scores(holdout)
    original_split = int(n * .70)
    original = markets[original_split:]
    # Refit the legacy model on the published split, after recording all frozen holdout outputs.
    probabilities(markets[:original_split], original, names=())
    original_reproduction = {}
    for name in ("original_variable", "original_180", "original_60"):
        trades, _ = simulate(original, rules[name])
        original_reproduction[name] = dict(metrics=summarize(original, trades, bootstrap=True),
                                           diagnostics=audit_original(original, trades))
    return dict(
        original_reproduction=original_reproduction,
        data=dict(markets=n, first=markets[0]["open"], last=markets[-1]["close"], audit=audit),
        periods=dict(validation=[(p[0]["open"], p[-1]["close"], len(p)) for p in rolling],
                     holdout=(holdout[0]["open"], holdout[-1]["close"], len(holdout))),
        validation_models=validation_models, holdout_models=holdout_models,
        candidates=results, shortlist=shortlist, holdout=evaluations,
    )


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--input", type=Path, required=True, help="Gzipped JSON cache outside the repository")
    parser.add_argument("--output", type=Path, required=True)
    parser.add_argument("--collect-days", type=int, help="Rebuild the input from public data before running")
    parser.add_argument("--fixed-shortlist", nargs="+", help="Reuse rule names from a frozen primary run")
    args = parser.parse_args()
    if args.collect_days:
        from historical_collector import collect_historical_data
        with gzip.open(args.input, "wt") as stream:
            json.dump(collect_historical_data(args.collect_days), stream, allow_nan=False)
    with gzip.open(args.input, "rt") as stream:
        rows = json.load(stream)
    report = run(rows, fixed_shortlist=args.fixed_shortlist)
    report["input_sha256"] = hashlib.sha256(args.input.read_bytes()).hexdigest()
    args.output.write_text(json.dumps(report, allow_nan=False, indent=2) + "\n")


if __name__ == "__main__":
    main()
