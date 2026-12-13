"""Run the frozen retrospective protocol or evaluate a read-only prospective export."""
import argparse
from dataclasses import replace
from fractions import Fraction
import hashlib
import json
from pathlib import Path
import resource
from statistics import median
import time
from collections import Counter,defaultdict

import numpy
import sklearn

from intelligence.data import chronological, HORIZONS, load_cache
from intelligence.forecast import FEATURES, CHALLENGER, Forecast, brier_delta, metrics, vector
from intelligence.journal import prospective_report, utc
from intelligence.replay import Continuation, EDGE_GRID, EXIT_NAMES, Execution, Policy, official_taker_fee_centicents, run, SESSION_MINUTES, TARGETS

VERSION = "average-residual-stopping-v1"


def canonical(value):
    return json.dumps(value,sort_keys=True,separators=(",",":"),allow_nan=False).encode()


def sha(value):
    return hashlib.sha256(canonical(value)).hexdigest()


def spec_token():
    return dict(version=VERSION, horizons=HORIZONS, embargo_seconds=900,
                candidate_features=FEATURES, challenger=CHALLENGER, entry_edge_grid=EDGE_GRID,
                participation_targets=TARGETS, exits=EXIT_NAMES, session_minutes=SESSION_MINUTES,
                selection="closest participation on development, prefer higher edge on tie; predeclared challenger",
                costs={"primary":"one-minute delayed whole-contract proxy, one-contract cap, one-cent adverse price, full-cent conservative fee",
                       "stress":"two-cent adverse price and 9% fee coefficient"})


def group_metrics(rows, field):
    groups=defaultdict(list)
    for row in rows:
        for group,key in (("remaining",row["band"]),("volatility",row["regime"]),("ask_quintile",int(row["ask"]*5)),
                          ("predicted_quintile",int(row[field]*5))):
            groups[group+":"+str(key)].append(row)
    return {key:metrics(group,field) for key,group in groups.items()}


def choose_edges(development, markets, model, execution):
    outcomes = {edge:run(markets,development,Policy(probability=model,edge=edge),execution)["metrics"]
                for edge in EDGE_GRID}
    selected = {str(target):min(EDGE_GRID,key=lambda edge:(abs(outcomes[edge]["participation"]-target),-edge))
                for target in TARGETS}
    return selected,outcomes


def execute(cache, evaluation_start=None):
    read_started=time.perf_counter()
    rows,markets,audit = load_cache(cache)
    partitions, edges = chronological(markets,rows,evaluation_start=evaluation_start)
    fit,cal,dev,ev = (partitions[key][1] for key in ("fit","calibrate","develop","evaluate"))
    read_seconds=time.perf_counter()-read_started
    model=Forecast(fit,cal)
    before=time.perf_counter()
    development, evaluation = model.score_rows(dev),model.score_rows(ev)
    infer_seconds = time.perf_counter()-before
    names = list(model.raw(evaluation[:1]))+list(model.calibrators)
    predictions = {field:dict(metrics(evaluation,field), paired_brier_delta_95=brier_delta(evaluation,field))
                   for field in names}
    groups = {key:group_metrics(evaluation,key) for key in ("market_midpoint","threshold_ridge",CHALLENGER)}
    main_exec=Execution()
    stressed=Execution(adverse=2,rate=Fraction(9,100))
    dev_markets, ev_markets = partitions["develop"][0], partitions["evaluate"][0]
    policy_selection, entry_screen = choose_edges(development, dev_markets, CHALLENGER, main_exec)
    fit_start=time.perf_counter()
    continuation = Continuation(development,main_exec)
    continuation_fit=time.perf_counter()-fit_start
    base=Policy()
    configurations={
        "no_trade":replace(base,entry="no_trade"),
        "market_signal_settlement":replace(base,probability="market_midpoint"),
        "threshold_signal_settlement":replace(base,probability="threshold_ridge"),
        "confirmation_settlement":replace(base,entry="confirmation"),
        **{key:replace(base,exit=key) for key in EXIT_NAMES},
        **{"participation_"+target:replace(base,edge=edge) for target,edge in policy_selection.items()},
        **{f"duration_{minutes}":replace(base,duration=minutes) for minutes in SESSION_MINUTES},
    }
    strategy = {}
    detailed = {}
    for name,policy in configurations.items():
        primary = run(ev_markets,evaluation,policy,main_exec,continuation=continuation,
                      diagnostics=name in ("buffered_value","fitted_stopping"))
        stress = run(ev_markets,evaluation,policy,stressed,continuation=continuation)
        fee_centicents = sum(official_taker_fee_centicents(t["quantity"],t["price"])+
                             (official_taker_fee_centicents(t["quantity"],t["exit_price"])
                              if t["exit_reason"]!="official_settlement" else 0)
                             for t in primary["trades"])
        repriced = 100*(primary["metrics"]["net"]+primary["metrics"]["fees"])-fee_centicents
        strategy[name] = dict(policy=primary["policy"],primary=primary["metrics"],stress=stress["metrics"],
                              unchanged_fills_centicent_fee_net=repriced/100)
        if name in ("settle","buffered_value","fitted_stopping"):
            detailed[name] = dict(trades=primary["trades"],decisions=primary["decisions"])
    sample=evaluation[len(evaluation)//2]
    identity=model.models["combined_ridge"]
    cases=[]
    for _ in range(100):
        start=time.perf_counter_ns()
        identity.predict_proba([vector(sample,FEATURES["combined_ridge"],"combined_ridge")])
        cases.append((time.perf_counter_ns()-start)/1000)
    population={name: dict(contracts=len(group), rows=len(rr), quote_rows=sum(r["midpoint"] is not None for r in rr),
                          horizon_rows=dict(Counter(r["band"] for r in rr))) for name,(group,rr) in partitions.items()}
    provenance=spec_token()
    code = hashlib.sha256()
    for file in ("data.py","forecast.py","replay.py","journal.py","study.py"):
        code.update(file.encode()+b"\0"+Path(__file__).with_name(file).read_bytes())
    cache_hash=hashlib.file_digest
    with open(cache,"rb") as stream:
        digest=cache_hash(stream,"sha256").hexdigest()
    metadata=dict(version=VERSION, configuration=provenance,configuration_sha256=sha(provenance),
                  cache_sha256=digest, source_sha256=code.hexdigest(), python=__import__("platform").python_version(),numpy=numpy.__version__,sklearn=sklearn.__version__,
                  chronology=edges, partitions=population, coverage=dict(audit),
                  evaluation_origin="retrospective inspected cache" if evaluation_start is None else "operator-supplied cutoff; independence must be documented",
                  rss_peak_kib=resource.getrusage(resource.RUSAGE_SELF).ru_maxrss,
                  read_seconds=round(read_seconds,3),fit_seconds=model.fit_sizes,
                  inference_rows=len(development)+len(evaluation),inference_seconds=round(infer_seconds,3),
                  ridge_inference_median_us=round(median(cases),3), continuation_fit_seconds=round(continuation_fit,3))
    return dict(metadata=metadata,predictions=predictions, groups=groups, policy_selection=policy_selection,
                development_entry_grid=entry_screen, strategies=strategy),detailed


def main():
    parser=argparse.ArgumentParser(description=__doc__)
    sub=parser.add_subparsers(dest="command",required=True)
    retrospective=sub.add_parser("historical")
    retrospective.add_argument("cache",type=Path)
    retrospective.add_argument("output",type=Path)
    retrospective.add_argument("--evaluation-start")
    retrospective.add_argument("--decision-output",type=Path)
    forward=sub.add_parser("forward-report")
    forward.add_argument("journal",type=Path)
    forward.add_argument("manifest",type=Path)
    forward.add_argument("output",type=Path)
    forward.add_argument("--prediction-log",type=Path)
    forward.add_argument("--baseline-export",type=Path)
    forward.add_argument("--comparison-export",type=Path)
    args=parser.parse_args()
    if args.command=="historical":
        data,details=execute(args.cache,utc(args.evaluation_start) if args.evaluation_start else None)
        if args.decision_output:
            args.decision_output.write_bytes(canonical(details)+b"\n")
    else:
        from prospective.research_registry import (
            locked_registry, load_registry, complete, atomic_write
        )

        import hashlib

        key = hashlib.sha256(
            args.manifest.read_bytes()
        ).hexdigest()

        with locked_registry() as root:
            registry = load_registry(root)

            if key not in registry["active"]:
                raise ValueError(
                    "Research must be registered before collection begins"
                )

            saved = root / "active" / (key + ".json")

            if saved.read_bytes() != args.manifest.read_bytes():
                raise ValueError("Research manifest mismatch")


        data = prospective_report(
            args.journal,
            args.manifest,
            args.prediction_log,
            args.baseline_export,
            args.comparison_export
        )

        atomic_write(args.output, canonical(data)+b"\n")

        try:
            complete(key, args.output)
            print("Research completed and archived")
        except ValueError as exc:
            print(f"Research remains protected: {exc}")

        return

    args.output.write_bytes(canonical(data)+b"\n")


if __name__=="__main__":
    main()
