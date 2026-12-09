
import streamlit as st
import plotly.graph_objects as go
from market_data import get_chart_data, get_binance_data

st.set_page_config(
    page_title="XRP Live Trading",
    page_icon="📈",
    layout="wide"
)

PURPLE = "#8B5CF6"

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

st.title("XRP LIVE TRADING")
st.caption("KALSHI • XRP • MARKET MONITOR")

st.divider()

@st.fragment(run_every=5)
def live_chart():
    timeframe = st.radio(
        "CHART TIMEFRAME",
        [
            "1 Month",
            "1 Week",
            "1 Day",
            "4 Hours",
            "1 Hour",
            "15 Minutes",
            "5 Minutes",
            "1 Minute",
            "Live"
        ],
        index=8,
        horizontal=True,
        key="live_chart_timeframe"
    )

    try:
        market = get_binance_data()
        history = get_chart_data(timeframe)

        if not history:
            st.warning("Waiting for chart data.")
            return

        prices = [point["price"] for point in history]
        times = [point["time"] for point in history]

        high_price = max(prices)
        low_price = min(prices)
        change = (prices[-1] / prices[0] - 1) * 100

        st.markdown("### XRP / USDT")

        a, b, c = st.columns(3)
        a.metric("CURRENT PRICE", f"${market['price']:.5f}")
        b.metric("PERIOD HIGH", f"${high_price:.5f}")
        c.metric("PERIOD LOW", f"${low_price:.5f}")

        fig = go.Figure()

        fig.add_trace(go.Scatter(
            x=times,
            y=prices,
            mode="lines",
            line=dict(
                color="rgba(139,92,246,0.16)",
                width=9
            ),
            hoverinfo="skip",
            showlegend=False
        ))

        fig.add_trace(go.Scatter(
            x=times,
            y=prices,
            mode="lines",
            name="XRP",
            line=dict(
                color=PURPLE,
                width=2.5
            ),
            fill="tozeroy",
            fillcolor="rgba(139,92,246,0.07)"
        ))

        fig.update_layout(
            height=480,
            paper_bgcolor="#030308",
            plot_bgcolor="#030308",
            font=dict(color="#B9A1F5"),
            margin=dict(l=15, r=15, t=25, b=15),
            hovermode="x unified",
            showlegend=False,
            xaxis=dict(
                showgrid=False,
                title=None,
                rangeslider=dict(visible=False)
            ),
            yaxis=dict(
                showgrid=True,
                gridcolor="#29213D",
                title=None,
                tickprefix="$"
            )
        )

        st.plotly_chart(
            fig,
            use_container_width=True,
            config={"displayModeBar": False},
            key="xrp_live_price_chart"
        )

        st.caption(
            f"BINANCE XRPUSDT • {timeframe.upper()} • "
            "Refreshes every 5 seconds"
        )

    except Exception as error:
        st.error(f"Market data error: {error}")


live_chart()

st.divider()

# LIVE PROFIT AND LOSS
st.subheader("LIVE BOT PROFIT / LOSS")

st.metric(
    "CURRENT OPEN TRADE P&L",
    "NOT CONNECTED",
    help="Will display actual Kalshi position profit/loss after fill and position tracking is implemented."
)

st.caption(
    "Actual profit and loss will be connected to Kalshi fills, "
    "position values, fees and settlements. No simulated profit is shown."
)

st.divider()

st.subheader("BOT ACTIVITY")
st.info("No verified live trading activity yet.")
