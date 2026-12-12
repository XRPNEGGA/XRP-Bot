"""Paired out-of-time diagnostics for prices, execution gates and feature value."""
import argparse
from collections import Counter, defaultdict
from dataclasses import replace
from fractions import Fraction
from pathlib import Path

import numpy as np
from sklearn.ensemble import HistGradientBoostingRegressor

from intelligence.attainable import SIDES, examples, features, paths, targets, transitions
from intelligence.data import chronological, load_cache
from intelligence.forecast import CHALLENGER, Forecast, brier_delta, calendar_blocks, interval, metrics
from intelligence.replay import Execution, Policy, assess_offer, executable, run
from intelligence.study import canonical


def quantiles(values):
    return dict(n=len(values), p0_p10_p50_p90_p100=[
        float(v) for v in np.quantile(values, [0, .1, .5, .9, 1])
    ] if len(values) else [])


def gates(rows, contracts, execution):
    policy = Policy(entry_below=40, price_target=80, exit="price_target", edge=3, require_buffer=True)
    counts = Counter()
    volumes = defaultdict(list)
    paired = {(first["ticker"], first["time"]): second
              for group in paths(rows).values() for first, second in zip(group, group[1:])}
    for row in rows:
        for side in SIDES:
            level = (row["top"] or {}).get(side)
            if level is None:
                counts["missing_proxy_quote"] += 1
                continue
            if row["remaining"] <= execution.minimum_delay:
                counts["insufficient_time"] += 1
                continue
            reason, detail = assess_offer(row, side, level, policy.trade, policy, execution)
            counts[reason] += 1
            if detail is None:
                continue
            edge, _, price, count, probability, raw, buffer = detail
            volumes["probability"].append(probability)
            volumes["raw_edge_cents"].append(raw)
            if edge is not None:
                volumes["buffered_edge_cents"].append(edge)
                volumes["buffer_probability_points"].append(buffer * 100)
            if raw >= policy.edge:
                counts["counterfactual_passing_raw_edge"] += 1
                counts["lost_to_buffer" if reason != "accepted" else "survives_buffer"] += 1
                later = paired.get((row["ticker"], row["time"]))
                intent = dict(action="buy", side=side, time=row["time"], limit=price,
                              cap=policy.trade, quantity=count)
                if later is not None and executable(later, intent, execution):
                    counts["counterfactual_raw_edge_and_delayed_proxy"] += 1
    return dict(side_observations=2*len(rows), first_gate=dict(counts),
                distributions={key: quantiles(values) for key, values in volumes.items()},
                replay={name: {k: result.get(k,0) for k in ("buy_intents","buy_fill","buy_miss","net","fees")}
                        for name,p in (("filtered",policy),("without_buffer",replace(policy,require_buffer=False)),
                                       ("price_only",replace(policy,require_buffer=False,edge=-100)))
                        for result in (run(contracts,rows,p,execution)["metrics"],)})


def sale_error(scored, execution):
    samples = {part: list(examples(scored[part], targets(scored[part], execution)))
               for part in ("fit", "calibrate", "evaluate")}

    def design(items):
        # Market midpoint replaces the stacked settlement model's in-sample
        # prediction. This preserves the feature's scale and time availability.
        return [features(dict(row, **{CHALLENGER: row["midpoint"]}), side) for row, side, _ in items]

    if any(not items for items in samples.values()):
        return {"unavailable": "No matched future quote pairs in one or more cohorts"}
    model = HistGradientBoostingRegressor(loss="quantile",quantile=.5,max_iter=65,
        max_leaf_nodes=12,l2_regularization=4,random_state=21)
    model.fit(design(samples["fit"]), [target for _, _, target in samples["fit"]])
    output = {}
    radius = None
    for part in ("calibrate", "evaluate"):
        items = samples[part]
        y = np.asarray([target for _,_,target in items])
        pred = np.clip(model.predict(design(items)), 1, 99)
        mid = np.asarray([100*(row["midpoint"] if side=="YES" else 1-row["midpoint"]) for row,side,_ in items])
        errors = abs(pred-y)
        maxima = defaultdict(float)
        by_band = defaultdict(list)
        for (row,_,_), error in zip(items,errors):
            maxima[row["ticker"]] = max(maxima[row["ticker"]],error)
            by_band[row["band"]].append(error)
        if radius is None:
            radius = float(np.quantile(list(maxima.values()),.90,method="higher"))
        output[part] = dict(rows=len(items), contracts=len(maxima), row_error=quantiles(errors),
            market_max_error=quantiles(list(maxima.values())), market_coverage=float(np.mean(np.array(list(maxima.values()))<=radius)),
            row_coverage=float(np.mean(errors<=radius)), radius=radius,
            mae=float(errors.mean()), midpoint_mae=float(abs(mid-y).mean()),
            horizon_error={band:quantiles(values) for band,values in by_band.items()})
    return output


def movement(rows, contracts, execution):
    labels = targets(rows, execution)
    result = transitions(rows, labels, execution)
    daily = defaultdict(list)
    for row in rows:
        daily[row["opened"]//86400].append(row)
    daily_counts = {day:transitions(group,labels,execution) for day,group in daily.items()}
    all_paths=paths(rows)
    for side in SIDES:
        displayed={str(level):0 for level in (50,60,70,80,90)}
        n=0
        for group in all_paths.values():
            values=[100*(row["midpoint"] if side=="YES" else 1-row["midpoint"]) for row in group]
            idx=next((i for i,value in enumerate(values) if value<40),None)
            if idx is None:
                continue
            n+=1
            peak=max(values[idx+1:],default=0)
            for level in displayed:
                displayed[level]+=peak>=int(level)
        result[side]["displayed_midpoint"] = dict(below40_contracts=n, crossings=displayed)
        result[side]["proxy_80_fraction_day_block_interval"] = interval(calendar_blocks({
            day:(counts[side].get("80",0),counts[side].get("proxy_entries",0))
            for day,counts in daily_counts.items()}),mean=True)
    return dict(eligible_contracts=len(contracts), scored_contracts=len(all_paths), results=result)


def audit(cache, evaluation_start=None):
    points, contracts, coverage = load_cache(cache)
    parts, boundaries = chronological(contracts,points,evaluation_start=evaluation_start)
    forecast = Forecast(parts["fit"][1],parts["calibrate"][1])
    scored = {part:forecast.score_rows(data[1]) for part,data in parts.items()}
    rows = scored["evaluate"]
    for row in rows:
        row["midpoint_blend"] = .75*row["market_midpoint"]+.25*row[CHALLENGER]
    fields = ("market_midpoint","market_ridge","empirical_average","minus_market","minus_threshold",
              "threshold_ridge","combined_ridge","combined_ridge_platt","combined_ridge_isotonic",
              "boosted","forest","bucket_ridge","midpoint_blend")
    panels = {"all": rows}
    for group in ("band","regime"):
        for value in {r[group] for r in rows}:
            panels[f"{group}_{value}"] = [r for r in rows if r[group]==value]
    windows = Counter(m["opened"]//86400 for m in contracts.values())
    execution=Execution()
    return dict(audit=dict(coverage), boundaries=boundaries,
        calendar_windows=dict(windows), expected_windows=(max(m["close"] for m in contracts.values())-min(m["opened"] for m in contracts.values()))//900,
        sample={key:dict(contracts=len(parts[key][0]),quoted_contracts=len({r["ticker"] for r in value}),rows=len(value))
                for key,value in scored.items()},
        evaluation_spot_age_seconds=quantiles([r["time"]-r["spot_time"] for r in rows]),
        settlement={panel:{field:dict(metrics(data,field),paired_delta=brier_delta(data,field))
                           for field in fields} for panel,data in panels.items()},
        sale_price=sale_error(scored,execution),
        evidence={name:gates(rows,parts["evaluate"][0],case) for name,case in
                  (("primary",execution),("stress",replace(execution,adverse=2,rate=Fraction(9,100))))},
        movement_evaluation=movement(rows,parts["evaluate"][0],execution),
        movement_all=movement([dict(row) for row in points if row["midpoint"] is not None],contracts,execution))


def main():
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument("cache",type=Path)
    parser.add_argument("output",type=Path)
    parser.add_argument("--evaluation-start",type=int)
    args=parser.parse_args()
    args.output.write_bytes(canonical(audit(args.cache,args.evaluation_start))+b"\n")


if __name__=="__main__":
    main()
