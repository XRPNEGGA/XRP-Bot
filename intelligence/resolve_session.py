"""Reconcile early-exit records with official public results on an exported copy."""
import argparse
import json
from pathlib import Path
import re
import time

import requests

from intelligence.public_resolution import KALSHI, public_get


def resolve(report, fetch):
    outcomes={}
    for trade in report.get("trades", []):
        ticker=trade.get("ticker")
        if trade.get("settlement_outcome") or not isinstance(ticker,str) or not re.fullmatch(r"KXXRP15M-[A-Z0-9-]+",ticker):
            continue
        if ticker not in outcomes:
            try:
                market=fetch(ticker)
                result=market.get("result")
                outcomes[ticker]=(result.upper() if market.get("ticker")==ticker and
                                  market.get("status") in ("settled","finalized") and result in ("yes","no") else None)
            except (requests.RequestException, KeyError, TypeError, ValueError):
                outcomes[ticker]=None
        if outcomes[ticker]:
            trade.update(settlement_outcome=outcomes[ticker],settlement_source="Kalshi official market result")
    return report


def main():
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument("export",type=Path)
    parser.add_argument("output",type=Path)
    args=parser.parse_args()
    data=json.loads(args.export.read_text())
    report=data["report"] if "report" in data else data
    if not isinstance(report,dict):
        parser.error("Input must contain an exported session report")
    with requests.Session() as session:
        def fetch(ticker):
            time.sleep(.5)
            try:
                return public_get(session,KALSHI+"/markets/"+ticker)["market"]
            except requests.HTTPError as exc:
                if exc.response is None or exc.response.status_code != 404:
                    raise
                return public_get(session,KALSHI+"/historical/markets/"+ticker)["market"]
        resolve(report,fetch)
    with args.output.open("x") as out:
        json.dump(data,out,indent=2,allow_nan=False)


if __name__=="__main__":
    main()
