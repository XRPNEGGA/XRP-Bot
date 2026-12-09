
import streamlit as st
import requests
from market_data import get_binance_data

st.set_page_config(
    page_title="XRP Market Comparison",
    page_icon="⚖️",
    layout="wide"
)

KALSHI_BASE = "https://external-api.kalshi.com/trade-api/v2"
SERIES = "KXXRP15M"

st.markdown("""
<style>
.stApp {
    background: #030308;
    color: #00BFFF;
}
header, footer, #MainMenu {
    visibility: hidden;
}
.block-container {
    max-width: 1200px;
    padding-top: 2rem;
}
h1, h2, h3, p, label {
    color: #00BFFF;
}
div[data-testid="stMetric"] {
    background: #090914;
    border: 1px solid #29213D;
    border-radius: 12px;
    padding: 14px;
}
</style>
""", unsafe_allow_html=True)

st.title("XRP MARKET COMPARISON")
st.caption("BINANCE SPOT  •  KALSHI CONTRACTS")
st.divider()


def get_kalshi_markets():
    response = requests.get(
        f"{KALSHI_BASE}/markets",
        params={
            "series_ticker": SERIES,
            "status": "open",
            "limit": 100
        },
        timeout=10
    )
    response.raise_for_status()
    return response.json().get("markets", [])


def dollars(value):
    if value is None:
        return None
    try:
        return float(value)
    except (TypeError, ValueError):
        return None


def money(value):
    if value is None:
        return "N/A"
    return f"${value:.4f}"


@st.fragment(run_every=5)
def comparison_panel():
    left, right = st.columns(2)

    try:
        binance = get_binance_data()
        with left:
            st.subheader("BINANCE XRP SPOT")
            st.metric(
                "XRP / USDT",
                f"${binance['price']:.5f}"
            )
            st.metric(
                "24 HOUR CHANGE",
                f"{binance['change_24h']:+.2f}%"
            )
            st.metric(
                "1 MINUTE CHANGE",
                f"{binance['change_1m']:+.3f}%"
            )
            st.caption("Source: Binance public market data")
    except Exception as error:
        binance = None
        with left:
            st.error(f"Binance feed unavailable: {error}")

    try:
        markets = get_kalshi_markets()

        with right:
            st.subheader("KALSHI XRP CONTRACTS")

            if not markets:
                st.warning(
                    "No open markets found for this series."
                )
                st.caption(f"Series searched: {SERIES}")
                return

            market_options = {
                market["ticker"]: market
                for market in markets
            }

            selected_ticker = st.selectbox(
                "SELECT XRP CONTRACT",
                list(market_options.keys())
            )

            market = market_options[selected_ticker]

            yes_bid = dollars(
                market.get("yes_bid_dollars")
            )
            yes_ask = dollars(
                market.get("yes_ask_dollars")
            )
            no_bid = dollars(
                market.get("no_bid_dollars")
            )
            no_ask = dollars(
                market.get("no_ask_dollars")
            )

            yes_mid = (
                (yes_bid + yes_ask) / 2
                if yes_bid is not None
                and yes_ask is not None
                else None
            )

            st.write(market.get("title", selected_ticker))

            st.metric("YES BID", money(yes_bid))
            st.metric("YES ASK", money(yes_ask))
            st.metric("YES MIDPOINT", money(yes_mid))

            st.metric("NO BID", money(no_bid))
            st.metric("NO ASK", money(no_ask))

            st.caption(
                f"Volume: {market.get('volume_fp', 'N/A')} contracts"
            )
            st.caption(
                f"Open interest: "
                f"{market.get('open_interest_fp', 'N/A')}"
            )
            st.caption(f"Market status: {market.get('status', 'Unknown')}")

            st.caption("Source: Kalshi public market data")

    except Exception as error:
        with right:
            st.error(f"Kalshi feed unavailable: {error}")

    st.divider()
    st.subheader("SIGNAL AGREEMENT")
    st.warning(
        "NOT CALCULATED YET — Binance momentum and Kalshi "
        "contract prices are displayed separately. A verified "
        "probability model and fee/liquidity checks are still required."
    )

    st.caption(
        "This page is read-only. It does not place orders or "
        "recommend a trade."
    )


comparison_panel()
