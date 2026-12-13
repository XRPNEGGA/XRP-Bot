"""Read-only reconstruction of completed Kalshi trades."""

from decimal import Decimal, InvalidOperation
from datetime import datetime


def number(value):
    try:
        result = Decimal(str(value))
        return result if result.is_finite() else None
    except (InvalidOperation, ValueError, TypeError):
        return None


def reconstruct_trade(settlement, fills, position):
    """Reconstruct a completed single-direction market trade.

    Financial results are published only when they reconcile
    with the exchange-reported realized profit and fees.
    """
    if not fills or not position:
        return None

    ticker = settlement.get("ticker")
    zero = Decimal("0")

    if not ticker or position.get("ticker") != ticker:
        return None

    if number(position.get("position_fp")) != zero:
        return None

    try:
        fills = sorted(
            fills,
            key=lambda f: datetime.fromisoformat(
                f["created_time"].replace("Z", "+00:00")
            ),
        )
    except (KeyError, ValueError, TypeError):
        return None

    direction = None
    quantity = zero
    purchased = zero
    sold = zero
    purchase_cost = zero
    sale_proceeds = zero
    entry_fees = zero
    exit_fees = zero
    seen = set()

    for fill in fills:
        if fill.get("ticker", fill.get("market_ticker")) != ticker:
            return None

        identity = fill.get("fill_id")
        if not identity:
            return None
        if identity in seen:
            continue
        seen.add(identity)

        side = fill.get("side")
        action = fill.get("action")
        count = number(fill.get("count_fp"))
        fee = number(fill.get("fee_cost"))

        if side not in ("yes", "no"):
            return None
        if action not in ("buy", "sell"):
            return None
        if count is None or count <= zero:
            return None
        if fee is None or fee < zero:
            return None

        if direction is None:
            if action != "buy":
                return None
            direction = side

        price = number(
            fill.get(direction + "_price_dollars")
        )

        if price is None or not zero <= price <= 1:
            return None

        if action == "buy" and side == direction:
            quantity += count
            purchased += count
            purchase_cost += count * price
            entry_fees += fee

        elif action == "sell":
            if count > quantity:
                return None
            quantity -= count
            sold += count
            sale_proceeds += count * price
            exit_fees += fee

        else:
            return None

    revenue = number(settlement.get("revenue_dollars"))

    if revenue is None:
        legacy = settlement.get("revenue")
        if type(legacy) is not int:
            return None
        revenue = Decimal(legacy) / 100

    if revenue < zero:
        return None

    if quantity == zero and revenue != zero:
        return None

    gross_proceeds = sale_proceeds + revenue
    total_cost = purchase_cost + entry_fees
    net_proceeds = gross_proceeds - exit_fees
    net = net_proceeds - total_cost

    reported_pnl = number(
        position.get("realized_pnl_dollars")
    )
    reported_fees = number(
        position.get("fees_paid_dollars")
    )

    if reported_pnl is None or reported_fees is None:
        return None

    tolerance = Decimal("0.0001")

    if abs(entry_fees + exit_fees - reported_fees) > tolerance:
        return None

    if abs(net - (reported_pnl - reported_fees)) > tolerance:
        return None

    if total_cost <= zero:
        return None

    early_exit = quantity == zero

    return {
        "ticker": ticker,
        "side": direction,
        "quantity": float(purchased),
        "cost": float(total_cost * 100),
        "proceeds": float(gross_proceeds * 100),
        "entry_fee": float(entry_fees * 100),
        "exit_fee": float(exit_fees * 100),
        "net": float(net * 100),
        "return_percent": float(net / total_cost * 100),
        "reason": "early_exit" if early_exit else "settlement",
        "created_time": fills[0]["created_time"],
        "settled_time": (
            fills[-1]["created_time"]
            if early_exit
            else settlement.get("settled_time")
        ),
        "source": "/portfolio/settlements",
        "verified": True,
    }


def reconstruct_cycles(settlement, fills, position):
    """Reconstruct separate completed trading cycles.

    Publish results only when the combined profit and fees
    reconcile with Kalshi's reported market totals.
    """
    if not fills or not position:
        return None

    ticker = settlement.get("ticker")
    zero = Decimal("0")
    tolerance = Decimal("0.0001")

    if position.get("ticker") != ticker:
        return None

    if number(position.get("position_fp")) != zero:
        return None

    try:
        fills = sorted(
            fills,
            key=lambda f: datetime.fromisoformat(
                f["created_time"].replace("Z", "+00:00")
            ),
        )
    except (KeyError, ValueError, TypeError):
        return None

    cycles = []
    current = []
    direction = None
    quantity = zero
    seen = set()

    for fill in fills:
        identity = fill.get("fill_id")
        count = number(fill.get("count_fp"))
        side = fill.get("side")
        action = fill.get("action")

        if not identity or count is None or count <= zero:
            return None

        if identity in seen:
            continue
        seen.add(identity)

        if side not in ("yes", "no"):
            return None

        if action == "buy":
            if quantity == zero:
                direction = side

            if side != direction:
                return None

            quantity += count

        elif action == "sell":
            if quantity == zero or count > quantity:
                return None

            quantity -= count

        else:
            return None

        current.append(fill)

        if quantity == zero:
            cycles.append(current)
            current = []
            direction = None

    if current:
        return None

    if not cycles:
        return None

    revenue = number(settlement.get("revenue_dollars"))

    if revenue is None:
        legacy = settlement.get("revenue")
        if type(legacy) is not int:
            return None
        revenue = Decimal(legacy) / 100

    if revenue != zero:
        return None

    results = []
    combined_pnl = zero
    combined_fees = zero

    for index, cycle in enumerate(cycles, 1):
        direction = cycle[0]["side"]
        cost = zero
        proceeds = zero
        fees = zero

        for fill in cycle:
            price = number(
                fill.get(direction + "_price_dollars")
            )
            count = number(fill.get("count_fp"))
            fee = number(fill.get("fee_cost"))

            if price is None or not zero <= price <= 1:
                return None

            if fee is None or fee < zero:
                return None

            if fill["action"] == "buy":
                cost += price * count
            else:
                proceeds += price * count

            fees += fee

        pnl = proceeds - cost
        combined_pnl += pnl
        combined_fees += fees

        row = reconstruct_trade(
            {
                "ticker": ticker,
                "revenue_dollars": "0",
                "settled_time": cycle[-1]["created_time"],
            },
            cycle,
            {
                "ticker": ticker,
                "position_fp": "0",
                "realized_pnl_dollars": str(pnl),
                "fees_paid_dollars": str(fees),
            },
        )

        if row is None:
            return None

        row["cycle_id"] = index
        row["id"] = f"{ticker}-cycle-{index}"
        results.append(row)

    reported_pnl = number(
        position.get("realized_pnl_dollars")
    )
    reported_fees = number(
        position.get("fees_paid_dollars")
    )

    if reported_pnl is None or reported_fees is None:
        return None

    if abs(combined_pnl - reported_pnl) > tolerance:
        return None

    if abs(combined_fees - reported_fees) > tolerance:
        return None

    return results
