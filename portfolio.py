"""Financial views derived from the worker's persisted paper accounting."""
from demo_execution import book_fill
from demo_fees import estimated_fee_cents
from demo_market import cents, timestamp
from demo_strategy import exit_reason


def market_view(snapshot, now, ticker=None, side="YES"):
    try:
        age = now - timestamp(snapshot["timestamp"])
    except (KeyError, TypeError, AttributeError, ValueError):
        return {"status": "Market data unavailable"}
    if not 0 <= age <= 10:
        return {"status": "Market data stale"}
    for market in snapshot.get("kalshi_markets", []):
        if ticker and ticker != market.get("ticker"):
            continue
        try:
            opened, closed = (timestamp(market[key]) for key in ("open_time", "close_time"))
        except (KeyError, TypeError, AttributeError, ValueError):
            continue
        if opened <= now < closed:
            bid, ask = (cents(market.get(side.lower() + "_" + kind)) for kind in ("bid", "ask"))
            valid = bid is not None and ask is not None and bid <= ask
            return dict(ticker=market.get("ticker"), bid=bid if valid else None, ask=ask if valid else None,
                        midpoint=(bid+ask)/2 if valid else None, remaining=int(closed-now),
                        threshold=market.get("floor_strike"), closes_at=closed, observation=now-age,
                        status="Live displayed quotes" if valid else "Quotes unavailable")
    return {"status": "Awaiting settlement or next market"}


def mark(engine, snapshot, now):
    p = engine.position
    if not p:
        return 0
    price = executable_bid(p, snapshot, now)
    return None if price is None else p["quantity"] * price - estimated_fee_cents(p["quantity"], price)


def executable_bid(p, snapshot, now):
    quote = market_view(snapshot, now, p["ticker"], p["side"])
    if quote.get("bid") is None:
        return None
    observed, book = snapshot.get("paper_depth", {}).get(p["ticker"], (0, None))
    if book and 0 <= now-observed <= 8:
        fill = book_fill(book, p["side"], p["quantity"], 1, selling=True)
        return fill[1] if fill else None
    return None


def remember_chart(engine, snapshot, now):
    position = engine.position
    if not position:
        return
    quote = market_view(snapshot, now, position["ticker"], position["side"])
    observed, bid, ask = (quote.get(key) for key in ("observation", "bid", "ask"))
    if observed is None or bid is None or ask is None or observed < (position.get("entry_observed_at") or 0):
        return
    point = dict(time=round(observed*1000), bid=bid, ask=ask)
    series = position.setdefault("chart", [])
    if not series or point["time"]-series[-1]["time"] >= 10000:
        series.append(point)
        if len(series) > 96:
            del series[1]


def remember_equity(engine, snapshot, now):
    samples = engine.equity_samples
    if samples and now < samples[-1][0] + 300:
        return
    value = mark(engine, snapshot, now)
    if value is not None:
        engine.equity_samples = [row for row in samples if row[0] >= now - 90000]
        engine.equity_samples.append([now, engine.ledger.cash + value])


def paper_portfolio(engine, snapshot, now, strategy="Baseline", *, summary=False):
    value = mark(engine, snapshot, now)
    equity = None if value is None else engine.ledger.cash + value
    reference = next((v for t, v in reversed(engine.equity_samples) if now-86700 <= t <= now-86400), None)
    change = equity-reference if equity is not None and reference is not None else None
    ledger = engine.ledger
    view = dict(as_of=now, strategy=strategy, session_id=engine.session_id, equity=equity,
                positions=value, cash=ledger.available, reserved=ledger.reserved, credit=0, history_version=[len(ledger.entries), len(engine.history), len(ledger.reservation_events)],
                change=change, change_percent=100*change/reference if change is not None and reference else None)
    if summary:
        return view
    return dict(view, open=[engine.position] if engine.position else [],
                pending=ledger.pending_rows(),
                closed=list(reversed(engine.history)), all=ledger_events(engine, strategy),
                valuations=[dict(timestamp=t, equity=e) for t, e in engine.equity_samples])


def ledger_events(engine, strategy):
    ledger = engine.ledger
    cash = ledger.cash - sum((gross-fee if kind == "credit" else -gross-fee)
                             for kind, gross, fee in ledger.entries)
    events = [dict(id="initial", type="opening_balance", strategy=strategy, balance_after=cash)]
    if cash == 10000:
        events[0].update(type="initialization", net_cash=cash)
    trades = [*engine.history, *([engine.position] if engine.position else [])]
    purchases = {}
    for trade in trades:
        ticker = trade["ticker"]
        if ticker not in purchases:
            purchases[ticker] = dict(trade)
        else:
            purchases[ticker]["quantity"] += trade["quantity"]
    purchases = list(purchases.values())
    closed = iter(engine.history)
    reserved_fills = {row["entry_index"]:row for row in ledger.reservation_events
                      if row["type"]=="reservation_fill"}
    index = -1
    for sequence, (kind, gross, fee) in enumerate(ledger.entries):
        reservation = reserved_fills.get(sequence+1) if kind == "debit" else None
        if kind == "debit" and reservation is None:
            index += 1
        if kind == "credit":
            trade = next(closed, {})
        elif reservation:
            trade = {"session_id":reservation.get("session_id"),"quantity":reservation["quantity"],
                     "entry_observed_at":reservation["timestamp"]}
        else:
            trade = purchases[index] if 0 <= index < len(purchases) else {}
        net = gross-fee if kind == "credit" else -gross-fee
        events.append(dict(id=str(sequence + 1), trade_id=trade.get("ticker"),
                           type=("purchase" if kind == "debit" else trade.get("reason", "credit")),
                           timestamp=trade.get("entry_observed_at" if kind == "debit" else "exit_observed_at"),
                           ticker=trade.get("ticker"), session_id=trade.get("session_id"), side=trade.get("side"), quantity=trade.get("quantity"),
                           price=trade.get("entry" if kind == "debit" else "exit_price"), strategy=strategy,
                           gross=gross, fee=fee, net_cash=net, balance_before=cash, balance_after=cash+net))
        if reservation:
            events[-1]["order_id"] = reservation["order_id"]
        cash += net
    if not ledger.reservation_events:
        return list(reversed(events))
    by_entry = {}
    for event in ledger.reservation_events:
        row = dict(event, strategy=strategy)
        by_entry.setdefault(row.pop("entry_index"), []).append(row)
    ordered = []
    for index, event in enumerate(events):
        ordered.append(event)
        ordered.extend(by_entry.get(index, ()))
    return list(reversed(ordered))


def compact_trade(row):
    return {k: v for k, v in row.items() if k not in ("chart", "executable_candidates")}


def live_trade(engine, experiment, snapshot, now):
    accounts = [("Baseline", engine), ("Every Market", experiment.accounts["every_market"]),
                ("Selective", experiment.accounts["selective"])]
    positions = []
    for strategy, account in accounts:
        p = account.position
        if p:
            quote = market_view(snapshot, now, p["ticker"], p["side"])
            net = mark(account, snapshot, now)
            prediction = account.analysis.get(p["ticker"])
            if strategy != "Baseline" and experiment.signal and experiment.signal.get("ticker") == p["ticker"]:
                prediction = experiment.signal.get("probability")
            price = executable_bid(p, snapshot, now)
            positions.append(dict(p, strategy=strategy, quote=quote, executable_bid=price, liquidation=net, target=80,
                                  current_yes=prediction, unrealized=None if net is None else net-p["cost"],
                                  indicative_exit=exit_reason(quote.get("bid"), p["entry"], 0, quote["remaining"])
                                  if quote.get("remaining") is not None else None))
    market = market_view(snapshot, now)
    analysis = experiment.signal or {}
    ticker = market.get("ticker")
    prediction = analysis.get("probability") if analysis.get("ticker") == ticker else None
    if prediction is None:
        prediction = engine.analysis.get(ticker)
    market_no = market_view(snapshot, now, ticker, "NO") if ticker else {}
    market["no_ask"] = market_no.get("ask")
    market["no_bid"] = market_no.get("bid")
    markets = [analysis] if analysis else []
    trial = experiment.report(now, compact=True)
    context = {}
    if trial:
        context = dict(session_status=trial["status"], seconds=trial["remaining_seconds"],
                       accounts={name: {"remaining_budget": report["remaining_budget"]}
                                 for name, report in trial["accounts"].items()})
    if not (engine.active or experiment.pending_or_running(now)):
        decision = "Paper session inactive"
    elif prediction is None:
        decision = "Waiting for a current model prediction"
    else:
        decision = "Waiting for a qualifying signal and executable fill"
    spot = (snapshot or {}).get("binance", {})
    if isinstance(spot, dict):
        market.update(momentum_1m=spot.get("change_1m"), volatility=spot.get("volatility_1m"))
    closed = [{"strategy": strategy, **compact_trade(account.history[-1])} for strategy, account in accounts if account.history]
    return dict(positions=positions, market=market, prediction=prediction, analysis=markets, closed=closed,
                context=context, decision=decision, calibrated=False, active=engine.active or experiment.pending_or_running(now))
