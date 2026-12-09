
import streamlit as st
import plotly.graph_objects as go
from market_data import get_chart_data, get_binance_data

PURPLE = "#8B5CF6"

st.markdown("""
<style>
.stApp {
    background: #030308;
    color: #00BFFF;
}
.block-container {
    max-width: 1050px;
    padding-top: 0.8rem;
    padding-bottom: 1rem;
}
header {
    background: transparent !important;
}
h1 {
    font-size: 1.55rem !important;
    margin-bottom: 0 !important;
}
h2 {
    font-size: 1.05rem !important;
}
h3 {
    font-size: 0.9rem !important;
}
p, label, .stCaption {
    font-size: 0.78rem !important;
}
div[data-testid="stMetric"] {
    background: #090914;
    border: 1px solid #29213D;
    border-radius: 8px;
    padding: 7px 10px;
}
div[data-testid="stMetricLabel"] {
    font-size: 0.68rem !important;
}
div[data-testid="stMetricValue"] {
    font-size: 1.05rem !important;
}
div[data-testid="stRadio"] label {
    font-size: 0.72rem !important;
}
hr {
    margin: 0.45rem 0 !important;
}
</style>
""", unsafe_allow_html=True)

st.title("XRP LIVE TRADING")
st.caption("BINANCE XRPUSDT • LIVE MARKET MONITOR")


@st.fragment(run_every=5)
def live_terminal():
    try:
        market = get_binance_data()

        price_col, change_col, volume_col = st.columns(3)

        price_col.metric(
            "XRP PRICE",
            f"${market['price']:.5f}"
        )
        change_col.metric(
            "24H CHANGE",
            f"{market['change_24h']:+.2f}%"
        )
        volume_col.metric(
            "1M CHANGE",
            f"{market['change_1m']:+.3f}%"
        )

        timeframe = st.radio(
            "TIMEFRAME",
            [
                "1 Month", "1 Week", "1 Day",
                "4 Hours", "1 Hour", "15 Minutes",
                "5 Minutes", "1 Minute", "Live"
            ],
            index=8,
            horizontal=True,
            key="live_chart_timeframe"
        )

        history = get_chart_data(timeframe)

        if not history:
            st.warning("Waiting for chart data.")
            return

        prices = [point["price"] for point in history]
        times = [point["time"] for point in history]

        fig = go.Figure()

        fig.add_trace(go.Scatter(
            x=times,
            y=prices,
            mode="lines",
            line=dict(
                color="rgba(139,92,246,0.13)",
                width=7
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
                width=2
            ),
            fill="tozeroy",
            fillcolor="rgba(139,92,246,0.055)"
        ))

        fig.update_layout(
            height=390,
            autosize=True,
            paper_bgcolor="#030308",
            plot_bgcolor="#030308",
            font=dict(
                color="#B9A1F5",
                size=10
            ),
            margin=dict(
                l=8,
                r=8,
                t=12,
                b=8
            ),
            hovermode="x unified",
            showlegend=False,
            xaxis=dict(
                showgrid=False,
                title=None,
                tickfont=dict(size=9)
            ),
            yaxis=dict(
                showgrid=True,
                gridcolor="#211B35",
                title=None,
                tickprefix="$",
                tickfont=dict(size=9),
                side="right"
            )
        )

        st.plotly_chart(
            fig,
            use_container_width=True,
            config={
                "displayModeBar": False,
                "scrollZoom": False
            },
            key="xrp_live_price_chart"
        )

        st.caption(
            f"BINANCE XRPUSDT • {timeframe.upper()} • "
            "Refreshes every 5 seconds"
        )

        st.divider()

        st.subheader("LIVE PROFIT / LOSS")

        st.metric(
            "OPEN POSITION P&L",
            "NOT CONNECTED"
        )

        st.caption(
            "Waiting for verified Kalshi order fills "
            "and position tracking."
        )

        st.divider()

        st.subheader("TRADE ACTIVITY")
        st.info("No verified live trading activity yet.")

    except Exception as error:
        st.error(f"Market data error: {error}")


live_terminal()
