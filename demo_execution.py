"""Conservative simulated limit fills against public Kalshi depth."""
from decimal import Decimal, InvalidOperation
import time

import requests

from demo_fees import affordable_contracts

from market_analysis import KALSHI_BASE_URL


def book_fill(book, side, quantity, limit, *, selling, spending_cap=None):
    """Use only the best executable level with a 50% displayed-depth allowance."""
    book_side = side.lower() if selling else ("no" if side == "YES" else "yes")
    levels = []
    try:
        for price, size in book["orderbook_fp"][f"{book_side}_dollars"]:
            price = Decimal(str(price)) * 100
            size = Decimal(str(size))
            if price.is_finite() and size.is_finite() and 0 < price < 100 and size > 0:
                levels.append((price, size))
    except (KeyError, ValueError, InvalidOperation, TypeError):
        return None
    if not levels:
        return None
    price, size = max(levels)
    if not selling:
        price = 100 - price
    if price != price.to_integral_value():
        return None
    if (selling and price < limit) or (not selling and price > limit):
        return None
    if not selling and spending_cap is not None:
        quantity = affordable_contracts(spending_cap, int(price))
    filled = min(quantity, int(size / 2))
    # Model partial entries. Exits require a fill for the entire position.
    if not filled or (selling and filled != quantity):
        return None
    return filled, int(price)


def fetch_fill_book(ticker, closes_at, *, delay=1):
    if delay:
        time.sleep(delay)
    started = time.time()
    if started >= closes_at:
        return None
    try:
        response = requests.get(
            f"{KALSHI_BASE_URL}/markets/{ticker}/orderbook",
            params={"depth": 1}, timeout=3, allow_redirects=False,
        )
        if response.status_code != 200:
            return None
        payload = response.json()
    except (requests.RequestException, ValueError):
        return None
    now = time.time()
    if not started <= now < closes_at or now - started > 3:
        return None
    return payload


def simulate_fill(ticker, side, quantity, limit, *, selling, closes_at):
    payload = fetch_fill_book(ticker, closes_at)
    return book_fill(payload, side, quantity, limit, selling=selling) if payload is not None else None


def paired_execution():
    books = {}

    def execute(ticker, side, quantity, limit, *, selling, closes_at, spending_cap=None):
        if ticker not in books:
            books[ticker] = fetch_fill_book(ticker, closes_at), time.time()
        payload, observed = books[ticker]
        now = time.time()
        if payload is None or not observed <= now < closes_at or now - observed > 5:
            return None
        return book_fill(payload, side, quantity, limit, selling=selling, spending_cap=spending_cap)

    return execute


def guarded_execution(execute, stopped, permitted=lambda: True):
    def authorized():
        return (stopped is None or not stopped.is_set()) and permitted()
    def fill(*args, selling, **kwargs):
        if not selling and not authorized():
            return None
        result = execute(*args, selling=selling, **kwargs)
        return result if selling or authorized() else None
    return fill
