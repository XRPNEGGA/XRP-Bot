"""Accelerated synthetic-input validation for the production paper logic."""
import argparse
import csv
from datetime import datetime, timezone
import json
from pathlib import Path
import subprocess
import sys
from tempfile import TemporaryDirectory
from unittest.mock import patch

from demo_execution import book_fill
from demo_fees import affordable_contracts, estimated_fee_cents
from demo_service import PaperService
from demo_store import engine_data
from paper_experiment import STRATEGIES

DURATIONS = (45, 60, 300, 720, 1440, 2880)
START = 1800000000
SCENARIOS = ("eligible", "faults")
FIXTURE_FAULTS = (
    "zero displayed depth", "model unavailable", "snapshot 11 seconds old",
    "market missing from feed", "late book price moved beyond quote limit",
    "reduced displayed depth", "spread exceeds safety gate", "none",
)


def iso(seconds):
    return datetime.fromtimestamp(seconds, timezone.utc).isoformat()


def activate(wrapper, duration, budget):
    with patch("paper_experiment.time.time", return_value=START - 1):
        wrapper.control({"action": "start_comparison", "minutes": duration,
                         "budget": budget, "limit": budget * (duration // 15)})
    wrapper.advance_windows(START-1, model_ready=True, snapshot=read_fixture(-1,899,"eligible")[2])
    wrapper.advance_windows(START, model_ready=True, snapshot=read_fixture(0,0,"eligible")[2])


def read_fixture(index, offset, scenario):
    ticker = f"FIXTURE-XRP-{index+1:03d}"
    opened = START + index * 900
    now = opened + offset
    late = offset == 865
    fault = (index % 8) if scenario == "faults" else -1
    # Alternate YES and NO winners, including cases where the stronger expected
    # return is on the lower-probability side because the contract costs less.
    yes = index % 2 == 0
    weak = index % 4 in (1, 2)
    p_yes = (.40 if yes else .60) if weak else (.88 if yes else .12)
    if fault in (0, 2, 6):
        p_yes = (.40 if yes else .60)
    if offset < 120:
        p_yes = None
    if fault == 1:
        p_yes = None
    ask_yes, ask_no = (.35, .67) if yes else (.67, .35)
    bid_yes, bid_no = ask_yes - .02, ask_no - .02
    # Force one or both quotations out of the spread guard, depending on fixture.
    if fault == 6:
        bid_yes, bid_no = .05, .05
    # After eligible entries, provide a documented price-target exit for a subset.
    if offset == 600 and index % 4 == 0:
        bid_yes, bid_no = (.81, .15) if yes else (.15, .81)
        ask_yes, ask_no = bid_yes + .02, bid_no + .02
    rows = [] if fault == 3 else [dict(
        ticker=ticker, open_time=iso(opened), close_time=iso(opened+900), status="active",
        yes_bid=round(bid_yes, 2), yes_ask=round(ask_yes, 2),
        no_bid=round(bid_no, 2), no_ask=round(ask_no, 2),
    )]
    snapshot = {"timestamp": iso(now - (11 if fault == 2 else 0)), "kalshi_markets": rows}

    # Same book captured for both simulated accounts at this decision time.
    size = 0 if fault == 0 else 40 if fault == 5 else 2000
    # Improve the 35-cent entry to 23 cents so whole-contract sizing at the
    # executable price, and not the stale signal price, is exercised.
    if offset == 600 and index % 4 == 0:
        no_depth, yes_depth = bid_no, bid_yes
    else:
        no_depth, yes_depth = (.65, .34) if weak and yes else (.34, .65) if weak else (
            (.77, .22) if yes else (.22, .77)
        )
    book = {"orderbook_fp": {
        "yes_dollars": [[f"{yes_depth:.2f}", str(size)]],
        "no_dollars": [[f"{no_depth:.2f}", str(size)]],
    }}
    if fault == 4 and late:
        # The selected side is executable earlier, but the late quote moved
        # through the original buy limit before execution.
        book = {"orderbook_fp": {"yes_dollars": [[".10", "2000"]], "no_dollars": [[".10", "2000"]]}}
    return ticker, now, snapshot, p_yes, book


def phase(directory, duration, scenario, first):
    budget = 50 if duration >= 1440 else 200 if duration == 720 else 500
    wrapper = PaperService(directory / "paper.json", "validation-fixture-token-32-characters")
    if first:
        activate(wrapper, duration, budget)
    exp = wrapper.experiment
    markets = duration // 15
    checkpoint = markets // 2
    if not first:
        checkpoint_state = json.loads((directory / "restart.json").read_text())
        expected = checkpoint_state["report"]
        assert {name: engine_data(account) for name, account in exp.accounts.items()} == checkpoint_state["accounts"]

        restored = exp.report(START + checkpoint * 900 + 865)
        # Live signal telemetry is intentionally recalculated after restart.
        restored.pop("signal")
        expected.pop("signal")
        assert restored == expected, "restored report differed"
        assert any(a.position for a in exp.accounts.values()), "expected an open position at restart"

    def settle(ticker):
        index = int(ticker.rsplit("-", 1)[1]) - 1
        # Vary outcomes independently of the picker and test fees on losses as well.
        return {"ticker": ticker, "status": "finalized",
                "result": "yes" if index % 3 == 0 else "no"}

    sizing, fallback = [], []
    for slot in range(0 if first else checkpoint, checkpoint + 1 if first else markets):
        for offset in (5, 120, 600, 865, 890):
            if not first and slot == checkpoint and offset <= 865:
                continue
            # Always checkpoint with an open late entry while keeping the overall
            # fault series deterministic on either side of the restart.
            case = "eligible" if slot == checkpoint else scenario
            ticker, now, snapshot, probability, book = read_fixture(slot, offset, case)
            if slot == checkpoint:
                probability = .40 if slot % 2 == 0 else .60
                if slot % 4 == 0 and offset == 600:
                    snapshot = read_fixture(slot, 120, case)[2]
                    snapshot["timestamp"] = iso(now)
            pending = {}

            def execution(t, side, quantity, limit, *, selling, closes_at, spending_cap=None):
                assert t == ticker and now < closes_at
                result = book_fill(book, side, quantity, limit, selling=selling, spending_cap=spending_cap)
                if result and not selling:
                    count, price = result
                    pending[side] = (count, price, spending_cap)
                return result

            with patch("paper_experiment.live_probabilities", return_value={} if probability is None else {ticker: probability}):
                exp.cycle(None, snapshot, settle_market=settle, clock=lambda: now, execution=execution)
            # Compare recorded order size with the independently calculated
            # maximum from virtual cap, observed fill price, and shown depth.
            for name, account in exp.accounts.items():
                assert account.ledger.spent <= exp.session["limit"]
                if not account.position or account.position.get("entry_observed_at") != now:
                    continue
                p = account.position
                count, price, cap = pending[p["side"]]
                assert p["quantity"] == count and p["cost"] == count*price+estimated_fee_cents(count, price)
                opposite = "no" if p["side"] == "YES" else "yes"
                depth = int(book["orderbook_fp"][opposite+"_dollars"][0][1]) // 2
                assert count == min(depth, affordable_contracts(cap, price))
                assert p["cost"] <= budget
                next_cost = (count + 1) * price + estimated_fee_cents(count + 1, price)
                assert count == depth or next_cost > cap
                assert account.ledger.spent <= (slot+1) * budget
                sizing.append(p["cost"])
                if p["lower_confidence"]:
                    ranked = p["executable_candidates"]
                    assert ranked[0]["side"] == p["side"] and ranked[0]["expected_net_cents"] == p["expected_net_cents"]
                    assert 15 <= slot*900+START+900-now <= 45
                    fallback.append(len(ranked))
            if first and slot == checkpoint and offset == 865:
                break

    if first:
        assert any(a.position for a in exp.accounts.values())
        (directory / "restart.json").write_text(json.dumps({
            "report": exp.report(START + checkpoint*900 + 865),
            "accounts": {name: engine_data(account) for name, account in exp.accounts.items()},
        }))
        (directory / "checks.json").write_text(json.dumps([sizing, fallback]))
        return
    prior_sizing, prior_fallback = json.loads((directory / "checks.json").read_text())
    expires = START + duration * 60
    old_totals = [len(exp.session["slots"][name]) for name in STRATEGIES]
    _, _, after, _, _ = read_fixture(markets, 120, "eligible")
    exp.cycle(None, after, settle_market=settle, clock=lambda: expires + 120,
              execution=lambda *args, **kwargs: (_ for _ in ()).throw(AssertionError("post-expiration execution")))
    result = exp.report(expires + 120)
    assert result["status"] == "complete" and result["remaining_seconds"] == 0
    for name, total in zip(STRATEGIES, old_totals):
        assert result["accounts"][name]["traded"] == total
        assert result["accounts"][name]["completed"] == total
        assert result["accounts"][name]["position"] is None
    if scenario == "eligible":
        assert result["accounts"]["every_market"]["completed"] == markets
    assert wrapper.engine.ledger.cash == 10000 and not wrapper.engine.history
    assert wrapper.state()["real_mode_locked"]
    output = dict(report=result, budget=budget, session_limit=exp.session["limit"], restart=True,
                  sizing_checked=len(sizing + prior_sizing),
                  fallback_checked=len(fallback + prior_fallback),
                  two_side_fallback_checked=sum(n == 2 for n in fallback + prior_fallback),
                  trades={name: a.history for name,a in exp.accounts.items()})
    (directory / "result.json").write_text(json.dumps(output))


def run(output):
    output.mkdir(parents=True, exist_ok=True)
    summaries, trades, skipped = [], [], []
    for duration in DURATIONS:
        for scenario in SCENARIOS:
            with TemporaryDirectory() as folder:
                directory = Path(folder)
                for stage in ("first", "second"):
                    subprocess.run([sys.executable, "-B", "-m", "validation.every_market_sessions",
                                    str(directory), "--phase", stage, "--duration", str(duration),
                                    "--scenario", scenario], check=True)
                result = json.loads((directory / "result.json").read_text())
            for name, stats in result["report"]["accounts"].items():
                common = dict(duration_minutes=duration, scenario=scenario, strategy=name)
                for row in result["trades"][name]:
                    row["market"] = row["slot"] + 1
                    row["exit_reason"] = row.pop("reason")
                    row["executable_candidates"] = json.dumps(row["executable_candidates"], separators=(",", ":"))
                    trades.append(dict(common, **row))
                for item in stats["skip_audit"]:
                    slot = item["slot"]
                    checkpoint = duration // 15 // 2
                    fault = FIXTURE_FAULTS[slot % 8] if scenario == "faults" and slot != checkpoint else "none"
                    skipped.append(dict(common, window=item["slot"]+1, ticker=item["ticker"],
                                        fixture_condition=fault, final_reason=item["last_reason"], observations=json.dumps(item["reasons"], sort_keys=True)))
                summaries.append(dict(common, trade_amount_cents=result["budget"],
                                      session_limit_cents=result["session_limit"],
                                      **{k:v for k,v in stats.items() if k not in ("skip_audit", "position")}))
            print(duration, scenario, result["sizing_checked"], result["fallback_checked"], result["two_side_fallback_checked"])
    for filename, rows in (("session-summary.csv", summaries), ("trades.csv", trades), ("skipped-markets.csv", skipped)):
        with (output / filename).open("w", newline="") as file:
            writer = csv.DictWriter(file, fieldnames=list(dict.fromkeys(key for row in rows for key in row)), lineterminator="\n")
            writer.writeheader()
            writer.writerows(rows)


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("output", type=Path)
    parser.add_argument("--phase", choices=("first", "second"))
    parser.add_argument("--duration", type=int)
    parser.add_argument("--scenario", choices=SCENARIOS)
    args = parser.parse_args()
    if args.phase:
        phase(args.output, args.duration, args.scenario, args.phase == "first")
    else:
        run(args.output)
