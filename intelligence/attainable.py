"""Contract quote transitions and delayed-sale price forecasts (offline)."""
from collections import Counter, defaultdict
from dataclasses import replace
from fractions import Fraction
import argparse
import hashlib
import json
from pathlib import Path

import numpy as np
from sklearn.ensemble import HistGradientBoostingRegressor
from sklearn.linear_model import Ridge

from intelligence.data import chronological, load_cache
from intelligence.forecast import Forecast, CHALLENGER, metrics, brier_delta
from intelligence.replay import Execution, Policy, executable, run
from intelligence.study import canonical, sha

LEVELS = (50,60,70,80,90)
SIDES = ("YES","NO")
VERSION = "below40-attainable-v1"


def paths(points):
    grouped=defaultdict(list)
    for row in points:
        grouped[row["ticker"]].append(row)
    return grouped


def delayed_sale(first, second, side, execution):
    # A limit placed at the smaller observed bid would survive this pair.
    # The max across future pairs is a label, never an execution decision.
    if not first["top"] or not second["top"]:
        return None
    price=min(first["top"][side][0],second["top"][side][0])-execution.adverse
    if price<1:
        return None
    fill=executable(second,dict(action="sell",side=side,time=first["time"],limit=price,quantity=1),execution)
    return price if fill else None


def targets(points, execution):
    labels={}
    for ticker,group in paths(points).items():
        for side in SIDES:
            best=None
            for first,second in reversed(list(zip(group,group[1:]))):
                labels[ticker,first["time"],side]=best
                level=delayed_sale(first,second,side,execution)
                if level is not None:
                    best=max(level,best or 0)
    return labels


def features(row,side):
    yes=side=="YES"
    bid, ask = row["top"][side][:2]
    return [bid,ask,ask-bid,row["remaining"]/900,
            (row[CHALLENGER] if yes else 1-row[CHALLENGER])*100,
            row["normalized_distance"]*(1 if yes else -1),
            row["threshold"][2], *row["momentum"][:3]]


def examples(rows, labels):
    for row in rows:
        if row["top"]:
            for side in SIDES:
                target=labels.get((row["ticker"],row["time"],side))
                if target is not None:
                    yield row,side,target


def transitions(rows, labels, execution):
    output={}
    for side in SIDES:
        counts=Counter()
        for group in paths(rows).values():
            for first,second in zip(group,group[1:]):
                if not first["top"]:
                    continue
                price=first["top"][side][1]+execution.adverse
                if price>=40:
                    continue
                counts["below40_quote"]+=1
                intent=dict(action="buy",side=side,time=first["time"],limit=price,cap=500,quantity=1)
                if not executable(second,intent,execution):
                    counts["missed_entry_quotes"]+=1
                    continue
                counts["proxy_entries"]+=1
                peak=labels.get((second["ticker"],second["time"],side))
                if peak is None:
                    counts["unknown_future_quote"]+=1
                else:
                    for threshold in LEVELS:
                        counts[str(threshold)]+=peak>=threshold
                counts["settled_in_side"]+=int(second["label"]==(side=="YES"))
                break
        output[side]=dict(counts)
    return output


def run_study(cache):
    points,contracts,audit=load_cache(cache)
    parts,edges=chronological(contracts,points)
    model=Forecast(parts["fit"][1],parts["calibrate"][1])
    scored={key:model.score_rows(part[1]) for key,part in parts.items()}
    execution=Execution()
    labels={key:targets(rows,execution) for key,rows in scored.items()}
    fit=list(examples(scored["fit"],labels["fit"]))
    cal=list(examples(scored["calibrate"],labels["calibrate"]))
    ev=list(examples(scored["evaluate"],labels["evaluate"]))
    train_x=[features(row,side) for row,side,_ in fit]
    train_y=[target for _,_,target in fit]
    models={"ridge":Ridge(alpha=100).fit(train_x,train_y),
            "median_boosted":HistGradientBoostingRegressor(loss="quantile",quantile=.5,max_iter=65,
                max_leaf_nodes=12,l2_regularization=4,random_state=21).fit(train_x,train_y)}
    assessment={}
    ev_y=np.array([target for _,_,target in ev])
    cal_y=np.array([target for _,_,target in cal])
    for name,estimate in models.items():
        predict=lambda data:np.clip(estimate.predict([features(row,side) for row,side,_ in data]),1,99)
        c=predict(cal)
        e=predict(ev)
        error=abs(e-ev_y)
        # Marginal empirical calibration only. Market-level aggregation reduces
        # dependence of multiple same-contract scores, but cannot fix regime drift.
        per_market=defaultdict(float)
        for (row,_,_), deviation in zip(cal,abs(c-cal_y)):
            ticker=row["ticker"]
            per_market[ticker]=max(per_market[ticker],deviation)
        radius=float(np.quantile(list(per_market.values()),.90,method="higher"))
        assessment[name]={"mae_cents":float(error.mean()),"bias_cents":float((e-ev_y).mean()),
                          "radius_cents":radius,"evaluation_row_coverage":float(np.mean(error<=radius))}
    midpoint=np.array([(row["midpoint"] if side=="YES" else 1-row["midpoint"])*100 for row,side,_ in ev])
    assessment["midpoint_persistence"]={"mae_cents":float(abs(midpoint-ev_y).mean())}
    forecast_rows=[(row,side) for row in scored["evaluate"] if row["top"] for side in SIDES]
    predictions=np.clip(models["median_boosted"].predict([features(row,side) for row,side in forecast_rows]),1,99)
    for (row,side),prediction in zip(forecast_rows,predictions):
        row["attainable_"+side.lower()]=float(prediction)
    base=Policy(entry_below=40,price_target=80,exit="price_target",edge=3,require_buffer=True)
    candidates={
        "filtered_40_80":base,"adaptive_40_80":replace(base,exit="adaptive_price"),
        "fixed_40_80_no_value_filter":replace(base,edge=-100,require_buffer=False),
        "adaptive_40_no_value_filter":replace(base,edge=-100,require_buffer=False,exit="adaptive_price"),
        "hold_40_no_value_filter":replace(base,edge=-100,require_buffer=False,exit="settle"),
        "immediate_40_no_value_filter":replace(base,edge=-100,require_buffer=False,exit="immediate"),
        "immediate_40_with_evidence":replace(base,exit="immediate"),
        "hold_40":replace(base,exit="settle"),"target_70":replace(base,price_target=70),
        "entry_35":replace(base,entry_below=35),"entry_45":replace(base,entry_below=45),
        "market_signal":replace(base,probability="market_midpoint"),
        "distance_signal":replace(base,probability="threshold_ridge"),
        "approved_exit_rule_proxy":Policy(edge=10,exit="legacy_exit_proxy"),
        "no_trade":replace(base,entry="no_trade"),
        **{f"adaptive_{duration}min":replace(base,exit="adaptive_price",duration=duration)
           for duration in (45,300,720,1440,2880)},
    }
    rows=scored["evaluate"]
    full={}
    for name,policy in candidates.items():
        full[name]={"policy":policy.__dict__}
        for case,cost in (("primary",execution),("stress",Execution(adverse=2,rate=Fraction(9,100)))):
            result=run(parts["evaluate"][0],rows,policy,cost)
            full[name][case]=result["metrics"]
    with cache.open("rb") as file:
        cache_hash=hashlib.file_digest(file,"sha256").hexdigest()
    return dict(version=VERSION,boundaries=edges,cache_sha256=cache_hash,audit=dict(audit),
                retrospective_previously_inspected=True,configuration_sha256=sha({n:p.__dict__ for n,p in candidates.items()}),
                forecast_sample={key:len({r["ticker"] for r in scored[key]}) for key in scored},
                settlement={field:dict(metrics(rows,field), paired_brier_difference_interval=brier_delta(rows,field))
                            for field in ("market_midpoint","threshold_ridge",CHALLENGER)},
                attainable=assessment, evaluation_target_rows=len(ev), calibration_target_rows=len(cal),
                transitions=transitions(rows,labels["evaluate"],execution), strategies=full)


def main():
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument("cache",type=Path)
    parser.add_argument("output",type=Path)
    args=parser.parse_args()
    args.output.write_bytes(canonical(run_study(args.cache))+b"\n")


if __name__=="__main__":
    main()
