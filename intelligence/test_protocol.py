import json
from pathlib import Path
import sqlite3
from tempfile import TemporaryDirectory
import unittest

from intelligence.data import authoritative_label, observations, chronological
from intelligence.forecast import Forecast, CHALLENGER, metrics
from intelligence.journal import completed_positions, orderbook, prediction_log, read
from intelligence.replay import Execution, Policy, executable, official_taker_fee_centicents, run


def venue(opened=0, result="yes", t=60):
    return dict(market_ticker=f"KXXRP15M-FIXTURE-{opened}", market_open_ts=opened, market_close_ts=opened+900,
                feature_timestamp=opened+t, binance_last_candle_timestamp=opened+t,
                kalshi_candle_timestamp=opened+t, strike_type="greater_or_equal",
                floor_strike="1.0000", outcome=result, expiration_value="1.0000" if result=="yes" else "0.9999",
                settlement_ts=opened+920, settlement_value="1.0000" if result=="yes" else "0.0000",
                xrp_close=1.001 if result=="yes" else .999, binance_coverage=1,
                yes_bid=.34 if result=="no" else .58, yes_ask=.36 if result=="no" else .62,
                kalshi_volume=30,xrp_volume=700)


class ResearchTests(unittest.TestCase):
    def test_official_tie_uses_reported_threshold_and_result(self):
        row=venue()
        self.assertEqual(authoritative_label(row)[0],1)
        row["outcome"]="no"
        with self.assertRaises(ValueError):
            authoritative_label(row)
        row=venue()
        row["market_ticker"]="XRPPERP"
        with self.assertRaises(ValueError):
            authoritative_label(row)

    def test_future_missing_and_duplicate_observations(self):
        rows=[venue(t=60),venue(t=60),venue(t=120),venue(t=180),venue(t=240)]
        rows[2]["kalshi_candle_timestamp"]=121
        rows[3]["binance_last_candle_timestamp"]=181
        rows[4]["xrp_close"]=None
        result, _, audit = observations(rows)
        self.assertEqual(len(result),1)
        self.assertEqual(audit["invalid_timestamps"],2)
        self.assertEqual(audit["missing_spot"],1)
        self.assertEqual(audit["duplicate_timestamp"],1)
        self.assertNotIn("expiration_value",result[0])
        self.assertNotIn("outcome",result[0])

    def test_chronological_split_silos_contracts_and_purges_late_labels(self):
        raw=[venue(i*900,"no" if i%2 else "yes") for i in range(140)]
        data, contracts, _=observations(raw)
        splits,edges=chronological(contracts,data)
        sets=[set(cohort) for cohort,_ in splits.values()]
        self.assertEqual(sum(map(len,sets)), len(set.union(*sets)))
        for i,(cohort,_) in enumerate(splits.values()):
            if i<3:
                self.assertLess(max(m["resolved"] for m in cohort.values()),edges[i+1]-900)

    def test_time_dependent_models_and_calibration_reproducibility(self):
        raw=[venue(i*900,"yes" if i%3 else "no",t) for i in range(280) for t in (60,360,540,720,840)]
        data,_,_=observations(raw)
        fit=[r for r in data if r["opened"]<120*900]
        calibration=[r for r in data if 120*900<=r["opened"]<230*900]
        later=[r for r in data if r["opened"]>=230*900]
        model=Forecast(fit,calibration)
        score=model.score_rows(later)
        self.assertEqual({r["band"] for r in score},set(range(5)))
        self.assertTrue(all(0<r[CHALLENGER]<1 for r in score))
        self.assertEqual(model.score_rows(later[:30]),model.score_rows(later[:30]))
        # The final labels are not features or inputs to either fitted calibrator.
        flipped=model.score_rows([dict(r,label=1-r["label"]) for r in later])
        self.assertEqual([r[CHALLENGER] for r in score],[r[CHALLENGER] for r in flipped])
        self.assertEqual(metrics(score,CHALLENGER)["contracts"],50)

    def test_exit_waits_for_later_quote_and_policies_are_isolated(self):
        market=dict(ticker="A",opened=0,close=900,label=1,resolved=920)
        rows=[]
        for t,p,b in [(60,.87,34),(120,.87,34),(180,.25,55),(240,.25,55)]:
            rows.append(dict(ticker="A",time=t,remaining=900-t,band=4,buffer=.03,regime="fixture",
                             top={"YES":(b,b+2,1),"NO":(98-b,100-b,1)},**{CHALLENGER:p}))
        early=run({"A":market},rows,Policy(exit="buffered_value"),Execution(),diagnostics=True)
        hold=run({"A":market},rows,Policy(exit="settle"),Execution())
        self.assertEqual(early["trades"][0]["entry_time"],120)
        self.assertEqual(early["trades"][0]["exit_time"],240)
        self.assertEqual(hold["trades"][0]["exit_time"],920)
        self.assertGreater(hold["metrics"]["net"],early["metrics"]["net"])
        self.assertEqual(run({"A":market},rows,Policy(entry="no_trade"),Execution())["metrics"]["net"],0)
        self.assertEqual(early["decisions"][0]["remaining"],720)

    def test_no_same_quote_fill_and_observed_depth_cap(self):
        intent=dict(action="buy",side="YES",time=100,limit=40,cap=500,quantity=9)
        q=dict(time=100,request=100,top={"YES":(34,36,3),"NO":(64,66,3)})
        self.assertIsNone(executable(q,intent,Execution("observed_depth")))
        self.assertEqual(executable(dict(q,time=103,request=102),intent,Execution("observed_depth")),(1,37))
        self.assertIsNone(executable(dict(q,time=106,request=104),intent,Execution("observed_depth")))
        self.assertIsNone(orderbook({"orderbook_fp":{"yes_dollars":[[".501","9"]],"no_dollars":[[".48","9"]]}}))
        self.assertEqual(official_taker_fee_centicents(1,50),175)

    def test_unresolved_and_partial_exit_aggregation(self):
        got=completed_positions([
            dict(ticker="A",quantity=1,net=10,partial_exit=True,entry_fee=1),
            dict(ticker="A",quantity=2,net=-20,exit_fee=2),
            dict(ticker="B",quantity=1,net=5,partial_exit=True),
        ])
        self.assertEqual((got["completed"],got["losses"],got["unresolved"],got["fees"]),(1,1,1,3))

    def test_journal_retains_unresolved_and_rejects_future_data(self):
        with TemporaryDirectory() as tmp:
            path=Path(tmp)/"fixture.sqlite"
            with sqlite3.connect(path) as db:
                db.execute("create table events(id integer primary key, kind, ticker, source_ms, receipt_ms, payload)")
                ticker="KXXRP15M-FIXTURE-X"
                market=dict(open_time="2026-01-01T00:00:00Z",close_time="2026-01-01T00:15:00Z",
                            strike_type="greater_or_equal",floor_strike="1.0")
                opened=1767225600
                receipt=(opened+90)*1000
                quote=dict(request_ms=receipt-500,orderbook_fp={"yes_dollars":[[".42","10"]],"no_dollars":[[".55","12"]]})
                db.executemany("insert into events(kind,ticker,source_ms,receipt_ms,payload) values(?,?,?,?,?)",[
                    ("market",ticker,None,opened*1000,json.dumps(market)),
                    ("book",ticker,receipt+1,receipt,json.dumps(quote)),
                    ("book",ticker,None,receipt,json.dumps(quote))])
            contracts,books,failures=read(path,opened,opened+900)
            self.assertEqual((len(books),failures),(1,1))
            self.assertIsNone(contracts[ticker]["resolved"])
            result=run(contracts,books,Policy(edge=-100),Execution("observed_depth"),cutoff=opened+900)
            self.assertEqual(result["metrics"]["completed"],0)

    def test_prediction_log_rejects_unfrozen_and_after_observation(self):
        with TemporaryDirectory() as tmp:
            path=Path(tmp)/"forecast.jsonl"
            sample=dict(ticker="A",model_hash="version",observation_ms=2000,decision_ms=2100,latest_input_ms=1900,p_yes=.66)
            path.write_text(json.dumps(sample)+"\n")
            self.assertEqual(prediction_log(path,"version",1)["A",2000]["prediction_time"],2.1)
            with self.assertRaises(ValueError):
                prediction_log(path,"other",1)
            path.write_text(json.dumps(dict(sample,latest_input_ms=2200))+"\n")
            with self.assertRaises(ValueError):
                prediction_log(path,"version",1)
