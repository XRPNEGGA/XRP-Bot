
from math import floor


# Built-in risk limits. These are not user settings.
MIN_EDGE_CENTS = 3.0
MAX_BUDGET_FRACTION_PER_TRADE = 0.40
MAX_TRADE_SIZE_MULTIPLIER = 2.0


def evaluate_opportunity(
    side,
    estimated_probability,
    executable_price,
    fee_per_contract,
    base_trade_size,
    remaining_session_budget,
    available_contracts,
    probability_is_calibrated=False,
    market_data_is_fresh=False,
    liquidity_is_verified=False,
):
    """
    Simulation-only decision and position-sizing engine.

    Prices and probabilities are decimals:
    0.60 means 60 cents or 60%.

    Returns a decision and proposed allocation.
    Does not place orders.
    """

    def no_trade(reason):
        return {
            "decision": "NO TRADE",
            "reason": reason,
            "side": None,
            "contracts": 0,
            "allocation": 0.0,
            "edge_cents": None,
        }

    side = str(side).upper()

    if side not in ("YES", "NO"):
        return no_trade("Invalid contract side.")

    if not probability_is_calibrated:
        return no_trade("Probability model is not validated.")

    if not market_data_is_fresh:
        return no_trade("Market data is stale or unavailable.")

    if not liquidity_is_verified:
        return no_trade("Executable liquidity is not verified.")

    try:
        probability = float(estimated_probability)
        price = float(executable_price)
        fee = float(fee_per_contract)
        base_size = float(base_trade_size)
        remaining = float(remaining_session_budget)
        liquidity = int(available_contracts)
    except (TypeError, ValueError):
        return no_trade("Invalid market or budget inputs.")

    if not 0 < probability < 1:
        return no_trade("Invalid probability estimate.")

    if not 0 < price < 1:
        return no_trade("Invalid executable contract price.")

    if fee < 0 or base_size <= 0 or remaining <= 0:
        return no_trade("Invalid fee or budget.")

    if liquidity <= 0:
        return no_trade("Insufficient available liquidity.")

    # Expected value per contract after estimated fees.
    edge = probability - price - fee
    edge_cents = edge * 100

    if edge_cents < MIN_EDGE_CENTS:
        return no_trade("Expected edge is too small after fees.")

    # Scale allocation according to the measured edge.
    if edge_cents < 5:
        multiplier = 0.5
    elif edge_cents < 8:
        multiplier = 1.0
    elif edge_cents < 12:
        multiplier = 1.5
    else:
        multiplier = MAX_TRADE_SIZE_MULTIPLIER

    desired_allocation = base_size * multiplier

    # Never risk the entire remaining session budget in one trade.
    maximum_allocation = (
        remaining * MAX_BUDGET_FRACTION_PER_TRADE
    )

    allocation_limit = min(
        desired_allocation,
        maximum_allocation
    )

    # Include fees when calculating the affordable contract count.
    cost_per_contract = price + fee

    contracts = floor(
        allocation_limit / cost_per_contract
    )

    # Never exceed verified available liquidity.
    contracts = min(contracts, liquidity)

    if contracts < 1:
        return no_trade(
            "Budget is too small for one contract at this price."
        )

    actual_allocation = contracts * cost_per_contract

    return {
        "decision": "TRADE",
        "reason": "Opportunity passed the current simulation checks.",
        "side": side,
        "contracts": contracts,
        "allocation": round(actual_allocation, 2),
        "edge_cents": round(edge_cents, 2),
        "sizing_multiplier": multiplier,
    }
