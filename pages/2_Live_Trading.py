
import streamlit as st
import requests
import plotly.graph_objects as go
from datetime import datetime, timezone

BASE_URL = "https://external-api.kalshi.com/trade-api/v2"
SERIES = "KXXRP15M"

st.markdown("""
<style>
.stApp {
    background: #030308;
    color: #00BFFF;
}
.block-container {
    max-width: 1050px;
    padding-top: 0.8rem;
}
h1, h2, h3, p, label {
    color: #00BFFF;
}
div[data-testid="stMetric"] {
    background: #090914;
    border: 1px solid #29213D;
    border-radius: 9px;
    padding: 9px;
}
div[data-testid="stMetricValue"] {
    font-size: 1.15rem;
}
</style>
""", unsafe_allow_html=True)

st.title("XRP LIVE TRADING")
st.caption("KALSHI CONTRACT PRICE MONITOR")
st.divider()


@st.cache_data(ttl=15)
def get_markets():
    response = requests.get(
        f"{BASE_URL}/markets",
        params={
            "series_ticker": SERIES,
            "status": "open",
            "limit": 100
        },
        timeout=10
    )
    response.raise_for_status()
    return response.json().get("markets", [])


def get_market(ticker):
    response = requests.get(
        f"{BASE_URL}/markets/{ticker}",
        timeout=10
    )
    response.raise_for_status()
    return response.json()["market"]


def number(value):
    try:
        return float(value)
    except (TypeError, ValueError):
        return None


def get_side_prices(market, side):
    if side == "YES":
        bid = number(market.get("yes_bid_dollars"))
        ask = number(market.get("yes_ask_dollars"))
        last = number(market.get("last_price_dollars"))
    else:
        bid = number(market.get("no_bid_dollars"))
        ask = number(market.get("no_ask_dollars"))
        yes_last = number(market.get("last_price_dollars"))
        last = 1 - yes_last if yes_last is not None else None

    if bid is not None and ask is not None:
        midpoint = (bid + ask) / 2
    else:
        midpoint = last

    return bid, ask, midpoint


if "kalshi_history" not in st.session_state:
    st.session_state.kalshi_history = []

if "kalshi_chart_key" not in st.session_state:
    st.session_state.kalshi_chart_key = None


@st.fragment(run_every=3)
def live_kalshi_chart():
    try:
        markets = get_markets()

        if not markets:
            st.warning("No open XRP contracts found.")
            return

        market_options = {
            item["ticker"]: item
            for item in markets
        }

        ticker = st.selectbox(
            "SELECT XRP 15-MINUTE CONTRACT",
            list(market_options.keys()),
            key="kalshi_selected_market"
        )

        side = st.radio(
            "CONTRACT SIDE",
            ["YES", "NO"],
            horizontal=True,
            key="kalshi_selected_side"
        )

        chart_key = f"{ticker}_{side}"

        if st.session_state.kalshi_chart_key != chart_key:
            st.session_state.kalshi_history = []
            st.session_state.kalshi_chart_key = chart_key

        market = get_market(ticker)

        bid, ask, midpoint = get_side_prices(
            market,
            side
        )

        if midpoint is None:
            st.warning("Waiting for available contract prices.")
            return

        current_cents = midpoint * 100

        history = st.session_state.kalshi_history

        history.append({
            "time": datetime.now(timezone.utc),
            "price": current_cents
        })

        st.session_state.kalshi_history = history[-300:]

        a, b, c = st.columns(3)

        a.metric(
            f"{side} PRICE",
            f"{current_cents:.1f}¢"
        )

        b.metric(
            "BEST BID",
            f"{bid * 100:.1f}¢" if bid is not None else "N/A"
        )

        c.metric(
            "BEST ASK",
            f"{ask * 100:.1f}¢" if ask is not None else "N/A"
        )

        st.subheader(
            f"{side} CONTRACT PRICE"
        )

        chart_data = st.session_state.kalshi_history

        fig = go.Figure()

        fig.add_trace(go.Scatter(
            x=[point["time"] for point in chart_data],
            y=[point["price"] for point in chart_data],
            mode="lines",
            name=f"{side} price",
            line=dict(
                color="#9B6DFF",
                width=3
            ),
            fill="tozeroy",
            fillcolor="rgba(139,92,246,0.10)"
        ))

        fig.update_layout(
            height=500,
            paper_bgcolor="#030308",
            plot_bgcolor="#030308",
            font=dict(
                color="#D8CCFF",
                size=12
            ),
            margin=dict(
                l=15,
                r=20,
                t=15,
                b=35
            ),
            hovermode="x unified",
            showlegend=False,
            xaxis=dict(
                title="TIME",
                showgrid=False,
                tickfont=dict(size=11)
            ),
            yaxis=dict(
                title="CONTRACT PRICE (CENTS)",
                range=[0, 100],
                dtick=10,
                ticksuffix="¢",
                showgrid=True,
                gridcolor="#29213D",
                tickfont=dict(size=12)
            )
        )

        st.plotly_chart(
            fig,
            use_container_width=True,
            config={
                "displayModeBar": False,
                "scrollZoom": False
            }
        )

        st.caption(
            f"MARKET: {ticker} • SIDE: {side} • "
            "Refreshes every 3 seconds"
        )

        st.divider()

        st.subheader("POSITION TRACKING")

        st.info(
            "NO VERIFIED POSITION LINKED. "
            "This chart currently follows the selected public "
            "contract, not an executed bot trade."
        )

        st.metric("OPEN POSITION P&L", "NOT CONNECTED")

    except Exception as error:
        st.error(f"Kalshi market error: {error}")


live_kalshi_chart()
