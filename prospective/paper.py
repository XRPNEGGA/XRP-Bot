"""Restart-safe shadow accounts. This module has no baseline or exchange access."""
import argparse
from collections import defaultdict
from contextlib import closing
from hashlib import sha256
import json
from pathlib import Path
import time

from demo_fees import affordable_contracts, estimated_fee_cents
from prospective.journal import Journal, connect, epoch_ms
from prospective.model import MODEL_NAMES, fit, observe, predict, score, training_data, update_inputs

DAY_MS = 86_400_000
CANDIDATES = (*MODEL_NAMES, "no_trade")


def freeze(artifact, start, days, *, session=500, resets=()):
    if days < 30 or start <= artifact["cutoff"]:
        raise ValueError("Freeze after training and allow at least 30 days")
    end = start + days * DAY_MS
    if type(session) is not int or not 500 <= session <= 10000:
        raise ValueError("Session cap must be between 500 and 10000 cents")
    if any(type(reset) is not int or not start < reset < end for reset in resets):
        raise ValueError("Explicit session resets must be inside the trial")
    return dict(version=1, artifact=artifact, start=start, end=end, resets=sorted(set(resets)),
                budget=500, session=session, delay=1000, max_wait=5000,
                slip=1, edge=10, max_spread=5, depth_fraction=.5)


def canonical(value):
    return json.dumps(value, sort_keys=True, separators=(",", ":"), allow_nan=False)


def strategy_digest():
    digest = sha256()
    for filename in ("paper.py", "model.py"):
        digest.update(Path(__file__).with_name(filename).read_bytes())
    digest.update(Path(__file__).resolve().parents[1].joinpath("demo_fees.py").read_bytes())
    return digest.hexdigest()


def account():
    return dict(cash=10000, spent=0, peak_cash=10000, drawdown=0, position=None, pending=None,
                entered=[], submitted=0, filled=0, partial=0, missed=0, settled=0, fees=0, net=0,
                total_fill_delay_ms=0, total_entry_cost=0, quantity_filled=0, slippage_cents=0, resets=0)


def entry_signal(row, probability, budget, manifest):
    choices = []
    for side, p in (("YES", probability), ("NO", 1 - probability)):
        bid, ask, depth = row["top"][side]
        limit = ask + manifest["slip"]
        if ask - bid > manifest["max_spread"] or not 1 <= limit < 100:
            continue
        target = affordable_contracts(budget, limit)
        quantity = min(target, int(depth * manifest["depth_fraction"]))
        if not quantity:
            continue
        edge = 100 * quantity * p - quantity * limit - estimated_fee_cents(quantity, limit)
        if edge >= quantity * manifest["edge"]:
            choices.append((edge, side, quantity, limit))
    return max(choices, default=None)


def on_book(state, row, p, manifest):
    receipt = row["time"]
    pending = state["pending"]
    if pending:
        if receipt > pending["expires"]:
            state["pending"] = None
            state["missed"] += 1
        elif row["ticker"] == pending["ticker"] and row["request"] >= pending["due"]:
            state["pending"] = None
            bid, ask, depth = row["top"][pending["side"]]
            price = ask + manifest["slip"]
            quantity = min(pending["quantity"], int(depth * manifest["depth_fraction"]))
            fee = estimated_fee_cents(quantity, price)
            cost = quantity * price + fee
            if not quantity or price > pending["limit"] or ask - bid > manifest["max_spread"] or cost > min(
                state["cash"], manifest["budget"], manifest["session"] - state["spent"]
            ):
                state["missed"] += 1
                return {"type": "miss", "reason": "depth_price_or_budget", "ticker": row["ticker"]}
            state["cash"] -= cost
            state["spent"] += cost
            state["fees"] += fee
            state["filled"] += 1
            state["quantity_filled"] += quantity
            state["slippage_cents"] += quantity * manifest["slip"]
            state["total_entry_cost"] += cost
            state["total_fill_delay_ms"] += receipt - pending["submitted_at"]
            state["partial"] += quantity < pending["quantity"]
            state["entered"].append(row["ticker"])
            state["position"] = dict(ticker=row["ticker"], quantity=quantity, side=pending["side"],
                                     cost=cost, price=price, fee=fee)
            return {"type": "fill", **state["position"]}
    if p is None or state["position"] or state["pending"] or row["ticker"] in state["entered"]:
        return None
    if receipt + manifest["delay"] >= min(row["close"], manifest["end"]):
        return None
    budget = min(state["cash"], manifest["budget"], manifest["session"] - state["spent"])
    if budget <= 0:
        return None
    choice = entry_signal(row, p, budget, manifest)
    if choice is None:
        return None
    edge, side, quantity, limit = choice
    state["submitted"] += 1
    state["pending"] = dict(ticker=row["ticker"], side=side, quantity=quantity, limit=limit,
                            submitted_at=receipt, due=receipt + manifest["delay"], expires=min(
                                receipt + manifest["max_wait"], row["close"] - 1, manifest["end"] - 1
                            ))
    return {"type": "intent", "edge_cents": edge, **state["pending"]}


def settle(state, ticker, outcome):
    pending = state["pending"]
    if pending and pending["ticker"] == ticker:
        state["pending"] = None
        state["missed"] += 1
    position = state["position"]
    if not position or position["ticker"] != ticker:
        return None
    proceeds = 100 * position["quantity"] if outcome.upper() == position["side"] else 0
    state["cash"] += proceeds
    net = proceeds - position["cost"]
    state["net"] += net
    state["settled"] += 1
    equity = state["cash"]
    state["peak_cash"] = max(state["peak_cash"], equity)
    state["drawdown"] = max(state["drawdown"], state["peak_cash"] - equity)
    state["position"] = None
    return {"type": "settlement", "ticker": ticker, "net": net, "proceeds": proceeds}


class Trial:
    def __init__(self, path, journal, manifest, *, create=False):
        if path.resolve() == journal.path.resolve() or (path.exists() and path.samefile(journal.path)):
            raise ValueError("Trial database must be separate from the recorder journal")
        if "strategy_sha256" in manifest and manifest["strategy_sha256"] != strategy_digest():
            raise ValueError("Frozen paper strategy source changed")
        self.path, self.journal, self.manifest = path, journal, manifest
        self.digest = sha256(canonical(manifest).encode()).hexdigest()
        if not create and not path.is_file():
            raise ValueError("Initialize the trial before running it")
        with closing(connect(path)) as db, db:
            if create:
                db.executescript("""
                CREATE TABLE IF NOT EXISTS trial (
                  id INTEGER PRIMARY KEY CHECK(id=1), digest TEXT, manifest TEXT, cursor INTEGER, state TEXT
                );
                CREATE TABLE IF NOT EXISTS evaluation (
                  ticker TEXT, minute INTEGER, observation TEXT, PRIMARY KEY(ticker, minute)
                );
                CREATE TABLE IF NOT EXISTS outcomes (ticker TEXT PRIMARY KEY, label INTEGER);
                CREATE TABLE IF NOT EXISTS activity (event_id INTEGER, strategy TEXT, payload TEXT);
                """)
                db.execute("INSERT OR IGNORE INTO trial VALUES (1,?,?,0,?)", (
                    self.digest, canonical(manifest), canonical(dict(accounts={k: account() for k in CANDIDATES},
                    markets={}, prices=[], receipt=0, next_reset=0, gaps={})),
                ))
            row = db.execute("SELECT digest FROM trial WHERE id=1").fetchone()
            if not row or row["digest"] != self.digest:
                raise ValueError("Manifest changed; create a separate trial")

    def advance(self):
        with closing(connect(self.path)) as db, db:
            db.execute("BEGIN IMMEDIATE")
            row = db.execute("SELECT cursor,state FROM trial WHERE id=1").fetchone()
            cursor, state = row["cursor"], json.loads(row["state"])
            count = 0
            for event in self.journal.events(cursor):
                cursor = event["id"]
                count += 1
                if event["kind"] not in ("market", "book", "xrp", "settlement", "gap"):
                    if count >= 512:
                        break
                    continue
                receipt = event["receipt_ms"]
                if receipt >= state["receipt"]:
                    for name in MODEL_NAMES:
                        pending = state["accounts"][name]["pending"]
                        if pending and receipt > pending["expires"]:
                            state["accounts"][name]["pending"] = None
                            state["accounts"][name]["missed"] += 1
                            db.execute("INSERT INTO activity VALUES (?,?,?)", (
                                cursor, name, canonical({"type": "miss", "reason": "expired",
                                                         "ticker": pending["ticker"]})))
                    self.apply_resets(db, state, event)
                    state["receipt"] = receipt
                    self.consume(db, state, event)
                else:
                    db.execute("INSERT INTO activity VALUES (?,?,?)", (
                        cursor, "journal", canonical({"type": "receipt_clock_regression"})))
                    if event["kind"] in ("market", "settlement", "gap"):
                        self.consume(db, state, dict(event, receipt_ms=state["receipt"]))
                if count >= 512:
                    break
            if count:
                db.execute("UPDATE trial SET cursor=?, state=? WHERE id=1", (cursor, canonical(state)))
            return count

    def apply_resets(self, db, state, event):
        resets = self.manifest.get("resets", ())
        while state["next_reset"] < len(resets) and resets[state["next_reset"]] <= event["receipt_ms"]:
            scheduled = resets[state["next_reset"]]
            state["next_reset"] += 1
            for name in MODEL_NAMES:
                account_state = state["accounts"][name]
                applied = account_state["position"] is None and account_state["pending"] is None
                if applied:
                    account_state["spent"] = 0
                    account_state["resets"] += 1
                db.execute("INSERT INTO activity VALUES (?,?,?)", (
                    event["id"], name, canonical(dict(type="session_reset", scheduled=scheduled, applied=applied)),
                ))

    def consume(self, db, state, event):
        update_inputs(event, state["markets"], state["prices"])
        ticker, receipt = event["ticker"], event["receipt_ms"]
        accounts = state["accounts"]
        if event["kind"] == "gap" and self.manifest["start"] <= receipt < self.manifest["end"]:
            state["gaps"][ticker] = state["gaps"].get(ticker, 0) + 1
        if event["kind"] == "settlement":
            result = event["payload"].get("result")
            if result not in ("yes", "no"):
                return
            db.execute("INSERT OR IGNORE INTO outcomes VALUES (?,?)", (ticker, int(result == "yes")))
            for name in MODEL_NAMES:
                action = settle(accounts[name], ticker, result)
                if action:
                    db.execute("INSERT INTO activity VALUES (?,?,?)", (event["id"], name, canonical(action)))
            return
        if not self.manifest["start"] <= receipt < self.manifest["end"]:
            return
        if event["kind"] != "book" or ticker not in state["markets"]:
            return
        row = observe(event, state["markets"][ticker], state["prices"])
        if row is None or row["opened"] < self.manifest["start"]:
            return
        p = {name: predict(self.manifest["artifact"], row, name) for name in MODEL_NAMES}
        db.execute("INSERT OR IGNORE INTO evaluation VALUES (?,?,?)", (ticker, row["minute"], canonical(dict(
            p=p, time_bucket=row["time_bucket"], price_bucket=row["price_bucket"], regime=row["regime"],
            day=receipt // DAY_MS,
        ))))
        for name in MODEL_NAMES:
            action = on_book(accounts[name], row, p[name], self.manifest)
            if action:
                db.execute("INSERT INTO activity VALUES (?,?,?)", (event["id"], name, canonical(action)))

    def baseline_summary(self, export):
        """Match a copied baseline ledger against the trial cohort, with no writes."""
        data = json.loads(export.read_text())
        tickers = {
            event["ticker"] for event in self.journal.events()
            if event["kind"] == "market"
            and self.manifest["start"] <= epoch_ms(event["payload"]["open_time"]) < self.manifest["end"]
        }
        history = [trade for trade in data["history"] if trade["ticker"] in tickers]
        net = peak = drawdown = 0
        for trade in history:
            net += trade["net"]
            peak = max(peak, net)
            drawdown = max(drawdown, peak - net)
        return dict(matched_closed_trades=len(history), net=net, realized_drawdown=drawdown,
                    fees=sum(trade["entry_fee"] + trade["exit_fee"] for trade in history),
                    limitation="Matched by contract opening; no baseline probability or fill-delay telemetry.")

    def report(self):
        with closing(connect(self.path)) as db:
            state = json.loads(db.execute("SELECT state FROM trial WHERE id=1").fetchone()["state"])
            rows = [dict(json.loads(r["observation"]), label=r["label"]) for r in db.execute(
                "SELECT observation,label FROM evaluation JOIN outcomes USING(ticker)"
            )]
            count = db.execute("SELECT COUNT(DISTINCT ticker) FROM evaluation").fetchone()[0]
            labeled = db.execute(
                "SELECT COUNT(DISTINCT ticker) FROM evaluation JOIN outcomes USING(ticker)"
            ).fetchone()[0]
            gaps = db.execute("SELECT COUNT(*) FROM activity WHERE strategy='journal'").fetchone()[0]
            db.execute("ATTACH DATABASE ? AS source", (self.journal.path.resolve().as_uri()+"?mode=ro",))
            daily = defaultdict(lambda: defaultdict(lambda: dict(fills=0, settlements=0, fees=0, net=0)))
            for day, name, payload in db.execute("""SELECT receipt_ms/86400000,strategy,activity.payload
                FROM activity JOIN source.events ON events.id=activity.event_id
                WHERE strategy!='journal'"""):
                action = json.loads(payload)
                counts = daily[day][name]
                if action["type"] == "fill":
                    counts["fills"] += 1
                    counts["fees"] += action["fee"]
                if action["type"] == "settlement":
                    counts["settlements"] += 1
                    counts["net"] += action["net"]
        for day in range(self.manifest["start"]//DAY_MS,
                         min(state["receipt"],self.manifest["end"]-1)//DAY_MS+1):
            for name in CANDIDATES:
                daily[day][name]
        account_metrics = {}
        for name, ledger in state["accounts"].items():
            metrics = dict(ledger)
            metrics["fill_rate"] = ledger["filled"] / ledger["submitted"] if ledger["submitted"] else None
            metrics["average_fill_delay_ms"] = ledger["total_fill_delay_ms"] / ledger["filled"] if ledger["filled"] else None
            account_metrics[name] = metrics
        return dict(manifest_sha256=self.digest, elapsed_window=state["receipt"] >= self.manifest["end"],
                    markets_observed=count, markets_labeled=labeled, clock_regressions=gaps, feed_gaps=state["gaps"],
                    accounts=account_metrics, daily_account_metrics=daily, probability_metrics=score(rows))


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    commands = parser.add_subparsers(dest="command", required=True)
    train = commands.add_parser("freeze")
    train.add_argument("journal", type=Path)
    train.add_argument("manifest", type=Path)
    train.add_argument("--cutoff", required=True)
    train.add_argument("--start", required=True)
    train.add_argument("--days", type=int, default=30)
    train.add_argument("--session-cents", type=int, default=500)
    train.add_argument("--reset-at", action="append", default=[], help="Explicit scheduled reset in ISO 8601; repeatable")
    for command in ("init", "follow", "report"):
        sub = commands.add_parser(command)
        sub.add_argument("journal", type=Path)
        sub.add_argument("manifest", type=Path)
        sub.add_argument("trial", type=Path)
        if command == "report":
            sub.add_argument("--baseline-export", type=Path, help="Read-only copy of the baseline JSON ledger")
        if command == "follow":
            sub.add_argument("--once", action="store_true")
    args = parser.parse_args()
    from prospective.journal import now_ms

    journal = Journal(args.journal)
    if args.command == "freeze":
        cutoff, start = epoch_ms(args.cutoff), epoch_ms(args.start)
        if cutoff > now_ms() or start <= now_ms():
            parser.error("Training cutoff must be in the past and forward start must be in the future")
        artifact = fit(training_data(journal.events(), cutoff), cutoff)
        manifest = freeze(artifact, start, args.days, session=args.session_cents,
                          resets=[epoch_ms(value) for value in args.reset_at])
        manifest["strategy_sha256"] = strategy_digest()
        manifest["frozen_at"] = now_ms()
        if manifest["frozen_at"] >= start:
            parser.error("Forward start elapsed during training; select a later start")
        with args.manifest.open("x") as stream:
            stream.write(canonical(manifest) + "\n")
        return
    manifest = json.loads(args.manifest.read_text())
    if args.command == "init" and not manifest.get("frozen_at", 0) <= now_ms() < manifest["start"]:
        parser.error("Initialize the immutable trial before its start")
    if args.command == "init" and not manifest.get("frozen_at"):
        parser.error("Use a manifest created by the freeze command")
    trial = Trial(args.trial, journal, manifest, create=args.command == "init")
    if args.command == "report":
        report = trial.report()
        if args.baseline_export:
            report["existing_baseline"] = trial.baseline_summary(args.baseline_export)
        print(json.dumps(report, indent=2, allow_nan=False))
    elif args.command == "follow":
        while True:
            if not trial.advance():
                if args.once:
                    break
                time.sleep(1)


if __name__ == "__main__":
    main()
