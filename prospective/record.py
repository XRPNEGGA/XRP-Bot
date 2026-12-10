"""Standalone continuous recorder for public exchange market data."""
import argparse
import asyncio
import logging
import json
import os
from pathlib import Path
import time

import requests

from historical_collector import KALSHI_BASE, SERIES_TICKER
from prospective.journal import Journal, epoch_ms, now_ms

KALSHI_WS_PATH = "/trade-api/ws/v2"
KALSHI_STREAM = f"wss://external-api-ws.kalshi.com{KALSHI_WS_PATH}"
BINANCE_STREAM = "wss://data-stream.binance.vision/ws/xrpusdt@aggTrade"


def store_xrp(journal, trade, receipt):
    journal.append("xrp", "XRPUSDT", dict(trade, price=trade["p"], quantity=trade["q"]),
                   source_ms=int(trade["T"]), receipt_ms=receipt, key=f"binance:{trade['a']}")


async def binance_stream(journal):
    from websockets.asyncio.client import connect
    from websockets.exceptions import WebSocketException

    pause = 1
    while True:
        try:
            async with connect(BINANCE_STREAM, open_timeout=10, ping_interval=20) as stream:
                while True:
                    message = await asyncio.wait_for(stream.recv(), timeout=30)
                    receipt = now_ms()
                    try:
                        store_xrp(journal, json.loads(message), receipt)
                    except (KeyError, ValueError, TypeError):
                        journal.append("gap", "XRPUSDT", {"reason": "invalid_binance_event"})
                    pause = 1
        except (OSError, TimeoutError, WebSocketException, ValueError) as exc:
            journal.append("gap", "XRPUSDT", {"reason": type(exc).__name__})
            await asyncio.sleep(pause)
            pause = min(pause * 2, 60)


def kalshi_headers(key_id, private_key, timestamp):
    from base64 import b64encode
    from cryptography.hazmat.primitives import hashes
    from cryptography.hazmat.primitives.asymmetric import padding

    signature = private_key.sign(
        f"{timestamp}GET{KALSHI_WS_PATH}".encode(),
        padding.PSS(mgf=padding.MGF1(hashes.SHA256()), salt_length=padding.PSS.DIGEST_LENGTH),
        hashes.SHA256(),
    )
    return {"KALSHI-ACCESS-KEY": key_id, "KALSHI-ACCESS-TIMESTAMP": str(timestamp),
            "KALSHI-ACCESS-SIGNATURE": b64encode(signature).decode()}


async def kalshi_stream(journal, key_id, private_key):
    """Public market channels on Kalshi's authenticated WebSocket."""
    from websockets.asyncio.client import connect
    from websockets.exceptions import WebSocketException

    def tickers():
        return sorted(k for k, close in journal.load_state("markets", {}).items() if close > now_ms())

    pause = 1
    while True:
        active = tickers()
        if not active:
            await asyncio.sleep(2)
            continue
        try:
            async with connect(KALSHI_STREAM, additional_headers=kalshi_headers(key_id, private_key, now_ms()),
                               open_timeout=10) as stream:
                await stream.send(json.dumps({"id": 1, "cmd": "subscribe", "params": {
                    "channels": ["trade", "ticker"], "market_tickers": active,
                }}))
                checked = time.monotonic()
                while True:
                    try:
                        reply = await asyncio.wait_for(stream.recv(), timeout=3)
                    except TimeoutError:
                        reply = None
                    receipt = now_ms()
                    if reply:
                        frame = json.loads(reply)
                        kind = frame.get("type")
                        msg = frame.get("msg", {})
                        if kind == "error":
                            raise ValueError("Kalshi subscription rejected")
                        ticker = msg.get("market_ticker")
                        if ticker in active and kind in ("ticker", "trade"):
                            source = msg.get("ts_ms")
                            if source is None and type(msg.get("ts")) is int:
                                source = msg["ts"] * 1000
                            trade_id = msg.get("trade_id")
                            journal.append("trade" if kind == "trade" else "ticker", ticker, msg,
                                           receipt_ms=receipt, source_ms=source,
                                           key=f"kalshi:{trade_id}" if trade_id else None)
                        pause = 1
                    if time.monotonic() - checked >= 3:
                        if tickers() != active:
                            break
                        checked = time.monotonic()
        except (OSError, TimeoutError, WebSocketException, TypeError, ValueError) as exc:
            journal.append("gap", "KALSHI_WS", {"reason": type(exc).__name__})
            await asyncio.sleep(pause)
            pause = min(60, pause * 2)


class Kalshi:
    def __init__(self, journal, session, *, minimum_spacing=.5):
        self.journal = journal
        self.session = session
        self.next_request = 0
        self.minimum_spacing = minimum_spacing
        self.auxiliary_due = 0

    def get(self, path, params=None):
        time.sleep(max(0, self.next_request - time.monotonic()))
        started = now_ms()
        self.next_request = time.monotonic() + self.minimum_spacing
        response = self.session.get(KALSHI_BASE + path, params=params, timeout=8)
        receipt = now_ms()
        if response.status_code == 429:
            try:
                delay = max(1, float(response.headers.get("Retry-After", "5")))
            except ValueError:
                delay = 5
            self.next_request = max(self.next_request, time.monotonic() + delay)
        response.raise_for_status()
        return response.json(), receipt, started

    def cycle(self, auxiliary_seconds=0):
        active = self.journal.load_state("markets", {})
        now = now_ms()
        rollover = not any(close > now for close in active.values())
        auxiliary = time.monotonic() >= self.auxiliary_due
        if rollover or auxiliary:
            data, receipt, started = self.get("/markets", {
                "series_ticker": SERIES_TICKER, "status": "open", "limit": 100,
            })
            self.journal.append("discovery", SERIES_TICKER, dict(data, request_ms=started), receipt_ms=receipt)
        else:
            data = {"markets": []}
        for market in data["markets"]:
            ticker = market["ticker"]
            close = epoch_ms(market["close_time"])
            revision = [market.get(key) for key in ("open_time", "close_time", "floor_strike", "strike_type")]
            previous = self.journal.load_state(f"metadata:{ticker}", None)
            if ticker not in active or previous != revision:
                self.journal.append("market", ticker, market, receipt_ms=receipt)
                self.journal.save_state(f"metadata:{ticker}", revision)
            active[ticker] = close
        self.journal.save_state("markets", active)
        # Books first so recovery of delayed settlements cannot starve active windows.
        for ticker, close in dict(active).items():
            if close > now_ms():
                book, receipt, started = self.get(f"/markets/{ticker}/orderbook", {"depth": 10})
                self.journal.append("book", ticker, dict(book, request_ms=started), receipt_ms=receipt)
        if not auxiliary:
            return
        self.auxiliary_due = time.monotonic() + auxiliary_seconds
        expired = sorted(k for k, close in active.items() if close <= now_ms())
        rotation = self.journal.load_state("settlement_rotation", 0)
        if expired:
            start = rotation % len(expired)
            expired = (expired[start:] + expired[:start])[:2]
            self.journal.save_state("settlement_rotation", rotation + len(expired))
        for ticker in expired:
            current, receipt, _ = self.get(f"/markets/{ticker}")
            market = current["market"]
            if market.get("status") in ("settled", "finalized") and market.get("result") in ("yes", "no"):
                # Expiration value is the official published outcome reference when populated.
                self.journal.append("settlement", ticker, market, receipt_ms=receipt, key=f"settled:{ticker}")
                if self.save_trades(ticker):
                    del active[ticker]
                    self.journal.save_state("markets", active)
        for ticker, close in active.items():
            if close > now_ms():
                self.save_trades(ticker)

    def save_trades(self, ticker):
        state_key = f"trade_cursor:{ticker}"
        progress = self.journal.load_state(state_key, None)
        if progress is None:
            previous = self.journal.load_state(f"trades:{ticker}", None)
            progress = dict(previous=previous, latest=previous, cursor=None)
        for _ in range(2):
            params = {"ticker": ticker, "limit": 100}
            if progress["previous"] is not None:
                params["min_ts"] = progress["previous"] // 1000
            if progress["cursor"]:
                params["cursor"] = progress["cursor"]
            try:
                data, receipt, _ = self.get("/markets/trades", params)
            except requests.HTTPError as exc:
                if progress["cursor"] and exc.response is not None and exc.response.status_code == 400:
                    self.journal.save_state(state_key, None)
                    self.journal.append("gap", ticker, {"reason": "expired_kalshi_trade_cursor"})
                    return False
                raise
            for trade in data["trades"]:
                occurred = epoch_ms(trade["created_time"])
                self.journal.append("trade", ticker, trade, source_ms=occurred, receipt_ms=receipt,
                                    key=f"kalshi:{trade['trade_id']}")
                progress["latest"] = max(progress["latest"] or 0, occurred)
            cursor = data.get("cursor")
            if not cursor:
                self.journal.save_state(f"trades:{ticker}", progress["latest"])
                self.journal.save_state(state_key, None)
                return True
            if cursor == progress["cursor"]:
                self.journal.append("gap", ticker, {"reason": "stalled_kalshi_trade_cursor"})
                self.journal.save_state(state_key, None)
                return False
            progress["cursor"] = cursor
            self.journal.save_state(state_key, progress)
        return False


async def run(journal, poll_seconds, kalshi_credentials=None):
    async def kalshi_loop():
        with requests.Session() as session:
            client = Kalshi(journal, session)
            while True:
                start = time.monotonic()
                try:
                    await asyncio.to_thread(client.cycle, 10 if poll_seconds < 2 else 0)
                except (requests.RequestException, KeyError, ValueError, TypeError) as exc:
                    journal.append("gap", "KALSHI", {"reason": type(exc).__name__})
                await asyncio.sleep(max(0, poll_seconds - (time.monotonic() - start)))

    journal.append("gap", "RECORDER", {"reason": "recorder_start_or_restart"})
    tasks = [binance_stream(journal), kalshi_loop()]
    if kalshi_credentials:
        tasks.append(kalshi_stream(journal, *kalshi_credentials))
    await asyncio.gather(*tasks)


def import_benchmark(journal, stream):
    """Journal an authorized external benchmark relay without assuming its availability."""
    for line in stream:
        record = json.loads(line)
        if record.get("symbol") != "XRPUSD_RTI" or not record.get("source_id"):
            raise ValueError("Expected an identified XRPUSD_RTI observation")
        source_ms = epoch_ms(record["source_time"])
        from decimal import Decimal
        value = Decimal(str(record["value"]))
        if not value.is_finite() or value <= 0:
            raise ValueError("Invalid benchmark value")
        journal.append("benchmark", "XRPUSD_RTI", {"price": str(value), "source_id": record["source_id"]},
                       source_ms=source_ms, key=f"benchmark:{source_ms}:{record['source_id']}")



def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("journal", type=Path)
    parser.add_argument("--poll-seconds", type=float, default=3)
    parser.add_argument("--smoke-seconds", type=float, help="Stop after a short local smoke test")
    parser.add_argument("--benchmark-stdin", action="store_true", help="Ingest an authorized XRPUSD_RTI JSONL relay")
    parser.add_argument("--kalshi-stream", action="store_true", help="Use market-data WebSocket in addition to REST depth")
    args = parser.parse_args()
    if args.poll_seconds < 1 or (args.smoke_seconds is not None and args.smoke_seconds <= 0):
        parser.error("Set a poll interval of at least one second and a positive smoke duration")
    if args.benchmark_stdin:
        import sys
        import_benchmark(Journal(args.journal), sys.stdin)
        return
    credentials = None
    if args.kalshi_stream:
        from cryptography.hazmat.primitives.serialization import load_pem_private_key
        key_id, key_file = os.environ.get("KALSHI_READ_KEY_ID"), os.environ.get("KALSHI_READ_KEY_FILE")
        if not key_id or not key_file:
            parser.error("Kalshi streaming requires KALSHI_READ_KEY_ID and KALSHI_READ_KEY_FILE")
        credentials = key_id, load_pem_private_key(Path(key_file).read_bytes(), password=None)
    try:
        asyncio.run(asyncio.wait_for(run(Journal(args.journal), args.poll_seconds, credentials), args.smoke_seconds))
    except TimeoutError:
        logging.info("Bounded recorder smoke test completed")


if __name__ == "__main__":
    main()
